"""Local-only PumpLab runtime. No cloud SDK, Jupyter, account, or internet required."""
from __future__ import annotations
import argparse,base64,contextlib,hashlib,http.server,importlib.abc,importlib.util,json,mimetypes,os,re,secrets,shutil,socket,subprocess,sys,tempfile,threading,time,urllib.parse,webbrowser
from pathlib import Path

APP=Path(__file__).resolve().parents[1]
MAX_BODY=64*1024*1024

def atomic(path,value):
 path=Path(path);path.parent.mkdir(parents=True,exist_ok=True);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(value,ensure_ascii=False,allow_nan=False),encoding='utf-8');os.replace(tmp,path)

def payload_root():
 return Path(sys._MEIPASS)/'payload' if getattr(sys,'frozen',False) else APP

def prepare(workspace):
 workspace=Path(workspace).resolve();core=workspace/'apps/pumplab';core.mkdir(parents=True,exist_ok=True);source=payload_root()
 for pattern in ['*.py','*.json','notebook.ipynb','src/*.json']:
  for p in source.glob(pattern):
   if p.name.startswith(('test_','export_','prepare_','validate_')):continue
   target=core/p.relative_to(source);target.parent.mkdir(parents=True,exist_ok=True)
   if not target.exists() or target.read_bytes()!=p.read_bytes():shutil.copyfile(p,target)
 return core

class CoreFinder(importlib.abc.MetaPathFinder):
 def __init__(self,core):self.core=Path(core)
 def find_spec(self,fullname,path=None,target=None):
  p=self.core/(fullname+'.py')
  if '.' not in fullname and p.is_file():return importlib.util.spec_from_file_location(fullname,p)

def deny_external_network():
 original_connect=socket.socket.connect;original_getaddr=socket.getaddrinfo
 def local(host):return host in ['localhost','127.0.0.1','::1']
 def connect(sock,address):
  if isinstance(address,tuple) and not local(address[0]):raise OSError('PumpLab Portable: интернет отключён; используйте локальный файл источника')
  return original_connect(sock,address)
 def getaddr(host,*args,**kwargs):
  if not local(host):raise OSError('PumpLab Portable: внешние сетевые запросы отключены')
  return original_getaddr(host,*args,**kwargs)
 socket.socket.connect=connect;socket.getaddrinfo=getaddr

def actions(core):
 result={}
 for cell in json.loads((core/'notebook.ipynb').read_text(encoding='utf-8'))['cells']:
  tags=cell.get('metadata',{}).get('tags',[])
  key='primary' if cell.get('id')=='cobuild-action' else next((t[7:] for t in tags if t.startswith('action:')),None)
  if key:result[key]=''.join(cell['source'])
 return result

def worker(job_path):
 job_path=Path(job_path);job=json.loads(job_path.read_text(encoding='utf-8'));workspace=Path(job['workspace']);core=workspace/'apps/pumplab';os.chdir(workspace);sys.path.insert(0,str(core));sys.meta_path.insert(0,CoreFinder(core));os.environ['MPLBACKEND']='Agg';os.environ['MPLCONFIGDIR']=str(workspace/'cache/matplotlib');deny_external_network()
 out=Path(job['outdir']);out.mkdir(parents=True,exist_ok=True)
 scope=dict(params_json=json.dumps(job['params'],ensure_ascii=False,allow_nan=False),outdir=str(out),dirName='pumplab',main_export_root=str(workspace/'exports'))
 for slot,ref in job['inputs'].items():
  if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*',slot) or slot in scope:raise ValueError('Недопустимый слот')
  scope[slot]=str(workspace/ref['path'])
 try:
  exec(compile(actions(core)[job['actionId']],'<PumpLab action>','exec'),scope)
  files=[p for p in out.rglob('*') if p.is_file()];errors=[]
  for p in files:
   if p.suffix=='.json':
    try:
     value=json.loads(p.read_text(encoding='utf-8'))
     if isinstance(value,dict) and value.get('error'):errors.append(str(value['error']))
    except (ValueError,UnicodeError):pass
  if not files:raise ValueError('Расчёт не создал файлов; подробности в журнале запуска')
  atomic(job_path.parent/'report.json',dict(ok=not errors,errors=errors))
 except BaseException as e:
  import traceback
  traceback.print_exc();atomic(job_path.parent/'report.json',dict(ok=False,errors=[f'{type(e).__name__}: {e}']));return 1
 return 0

class Runtime:
 def __init__(self,workspace):
  self.root=Path(workspace).resolve();self.core=prepare(self.root);self.lock=threading.RLock();self.token=secrets.token_urlsafe(32);self.proc=None;self.server=None;self.closed=False
  path=self.root/'state.json'
  self.state=json.loads(path.read_text(encoding='utf-8')) if path.exists() else dict(params={},inputs={},outputFiles={},phase='pending',elapsedSeconds=0)
  if self.state.get('phase')=='running':self.state.update(phase='error',lastError='Предыдущий расчёт был прерван; повторите запуск')
  self.persist()
 def persist(self):atomic(self.root/'state.json',self.state)
 def snapshot(self):
  with self.lock:
   v=json.loads(json.dumps(self.state));v['actions']=list(actions(self.core));v['offline']=True
   if v.get('phase')=='running':v['elapsedSeconds']=int(time.time()-v.get('startedAt',time.time()))
   if v.get('lastJob'):
    p=self.root/'jobs'/v['lastJob']/'log.txt'
    if p.exists():v['log']=p.read_text(encoding='utf-8',errors='replace')[-60000:]
   return v
 def safe_file(self,path):
  p=(self.root/path).resolve()
  if not p.is_relative_to(self.root) or not p.is_file():raise ValueError('Файл не найден или вне локального рабочего каталога')
  return p
 def upload(self,slot,name,data):
  if not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,80}',slot):raise ValueError('Недопустимый слот')
  name=Path(name.replace('\\','/')).name or 'input';digest=hashlib.sha256(data).hexdigest();rel=Path('inputs')/digest/name;p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data);ref=dict(path=rel.as_posix(),name=name,size=len(data),sha256=digest)
  with self.lock:self.state['inputs'][slot]=ref;self.persist()
  return ref
 def start(self,action):
  with self.lock:
   if action not in actions(self.core):raise ValueError('Неизвестное действие')
   if self.state['phase']=='running':raise RuntimeError('Другой расчёт уже выполняется')
   ident=time.strftime('%Y%m%d_%H%M%S')+'_'+secrets.token_hex(4);folder=self.root/'jobs'/ident;out=folder/'output';out.mkdir(parents=True)
   job=dict(workspace=str(self.root),outdir=str(out),params=self.state['params'],inputs=self.state['inputs'],actionId=action);atomic(folder/'job.json',job)
   self.state.update(phase='running',lastJob=ident,actionId=action,startedAt=time.time(),elapsedSeconds=0,lastError='');self.persist()
   args=[sys.executable,'--worker',str(folder/'job.json')] if getattr(sys,'frozen',False) else [sys.executable,str(Path(__file__).resolve()),'--worker',str(folder/'job.json')]
   with (folder/'log.txt').open('wb') as log:self.proc=subprocess.Popen(args,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONIOENCODING':'utf-8','PYTHONUNBUFFERED':'1','MPLBACKEND':'Agg'},creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
   threading.Thread(target=self.finish,args=(folder,self.proc),daemon=True).start()
  return ident
 def finish(self,folder,proc):
  code=proc.wait()
  with self.lock:
   report=json.loads((folder/'report.json').read_text(encoding='utf-8')) if (folder/'report.json').exists() else dict(ok=False,errors=['Расчёт прерван или завершился без отчёта; см. журнал'])
   for p in (folder/'output').rglob('*'):
    if p.is_file():self.state['outputFiles'][p.name]=dict(path=p.relative_to(self.root).as_posix(),name=p.name,size=p.stat().st_size)
   self.state.update(phase='complete' if report['ok'] and code==0 else 'error',lastError='; '.join(report['errors']),elapsedSeconds=int(time.time()-self.state['startedAt']));self.persist()
 def close(self):
  self.closed=True
  if self.proc and self.proc.poll() is None:self.proc.terminate();self.proc.wait(timeout=15)
  if self.server:self.server.shutdown()

class Handler(http.server.BaseHTTPRequestHandler):
 server_version='PumpLabLocal/1'
 def log_message(self,*args):pass
 @property
 def rt(self):return self.server.runtime
 def reply(self,value,status=200,ctype='application/json; charset=utf-8'):
  data=json.dumps(value,ensure_ascii=False,allow_nan=False).encode('utf-8') if not isinstance(value,bytes) else value
  self.send_response(status);self.send_header('Content-Type',ctype);self.send_header('Content-Length',str(len(data)));self.send_header('X-Content-Type-Options','nosniff');self.send_header('Cache-Control','no-store');self.send_header('Content-Security-Policy',"default-src 'self' data: blob:; script-src 'self' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src 'self'; object-src 'none'; frame-ancestors 'none'");self.end_headers();self.wfile.write(data)
 def allowed(self):
  host=f'127.0.0.1:{self.server.server_port}'
  if self.headers.get('Host')!=host:return False
  if self.headers.get('Origin') not in [None,'http://'+host]:return False
  if self.headers.get('Sec-Fetch-Site')=='cross-site':return False
  return secrets.compare_digest(self.headers.get('X-PumpLab-Token',''),self.rt.token)
 def do_GET(self):
  try:
   url=urllib.parse.urlsplit(self.path)
   if url.path.startswith('/api/'):
    if not self.allowed():return self.reply(dict(error='Доступ запрещён'),403)
    if url.path=='/api/state':return self.reply(self.rt.snapshot())
    if url.path=='/api/file':
     rel=urllib.parse.parse_qs(url.query).get('path',[''])[0];p=self.rt.safe_file(rel)
     # Only explicit input/output references are downloadable, never state/token files.
     refs=list(self.rt.state['inputs'].values())+list(self.rt.state['outputFiles'].values())
     if rel not in {v['path'] for v in refs}:return self.reply(dict(error='Нет ссылки на файл'),403)
     return self.reply(p.read_bytes(),ctype=mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
    return self.reply(dict(error='Неизвестный API'),404)
   if self.headers.get('Host')!=f'127.0.0.1:{self.server.server_port}':return self.reply(dict(error='Неверный Host'),403)
   root=Path(sys._MEIPASS)/'web' if getattr(sys,'frozen',False) else APP/'desktop/web-dist'
   name='index.html' if url.path=='/' else urllib.parse.unquote(url.path).lstrip('/');p=(root/name).resolve()
   if not p.is_relative_to(root.resolve()) or not p.is_file():return self.reply(b'Not found',404,'text/plain')
   return self.reply(p.read_bytes(),ctype=mimetypes.guess_type(p.name)[0] or 'application/octet-stream')
  except (ValueError,OSError) as e:self.reply(dict(error=str(e)),400)
 def do_POST(self):
  try:
   if not self.allowed():return self.reply(dict(error='Доступ запрещён'),403)
   length=int(self.headers.get('Content-Length','0'))
   if not 0<=length<=MAX_BODY:return self.reply(dict(error='Максимальный размер запроса 64 МБ'),413)
   data=self.rfile.read(length);url=urllib.parse.urlsplit(self.path)
   if url.path=='/api/upload':
    q=urllib.parse.parse_qs(url.query);return self.reply(self.rt.upload(q.get('slot',[''])[0],urllib.parse.unquote(self.headers.get('X-Filename','input')),data))
   value=json.loads(data or b'{}')
   if url.path=='/api/state':
    with self.rt.lock:
     if 'params' in value:
      if not isinstance(value['params'],dict):raise ValueError('params: нужен объект')
      self.rt.state['params']=value['params']
     if 'clearInput' in value:self.rt.state['inputs'].pop(value['clearInput'],None)
     self.rt.persist()
    return self.reply(self.rt.snapshot())
   if url.path=='/api/run':return self.reply(dict(jobId=self.rt.start(value.get('actionId','primary'))),202)
   if url.path=='/api/write':
    if self.rt.state['phase']=='running':raise RuntimeError('Дождитесь завершения расчёта')
    content=base64.b64decode(value['base64'],validate=True);name=Path(value['name'].replace('\\','/')).name;slot=value['slot']
    if not name or not isinstance(slot,str):raise ValueError('Недопустимое имя/слот')
    p=self.rt.root/'edited'/hashlib.sha256(content).hexdigest()/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(content)
    with self.rt.lock:self.rt.state['outputFiles'][slot]=dict(path=p.relative_to(self.rt.root).as_posix(),name=name,size=len(content));self.rt.persist()
    return self.reply(self.rt.state['outputFiles'][slot])
   if url.path=='/api/quit':
    self.reply(dict(ok=True));threading.Thread(target=self.rt.close,daemon=True).start();return
   self.reply(dict(error='Неизвестный API'),404)
  except RuntimeError as e:self.reply(dict(error=str(e)),409)
  except (ValueError,KeyError,OSError) as e:self.reply(dict(error=str(e)),400)

@contextlib.contextmanager
def single_instance(root):
 root.mkdir(parents=True,exist_ok=True);f=(root/'instance.lock').open('a+b');f.seek(0);f.write(b'1');f.flush();f.seek(0)
 try:
  if os.name=='nt':
   import msvcrt
   msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
  else:
   import fcntl
   fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
 except OSError:f.close();raise RuntimeError('Этот локальный каталог уже открыт другим экземпляром PumpLab')
 try:yield
 finally:f.close()

def self_test():
 with tempfile.TemporaryDirectory(prefix='pumplab-self-test-') as d:
  rt=Runtime(d)
  for action in ['primary','oem_viscosity']:
   ident=rt.start(action)
   while rt.proc.poll() is None:time.sleep(.1)
   while rt.snapshot()['phase']=='running':time.sleep(.05)
   s=rt.snapshot()
   if s['phase']!='complete':raise RuntimeError(s.get('lastError')+'\n'+s.get('log',''))
  print('PASS: primary hydraulics and OEM/HI export in standalone runtime; '+str(len(rt.state['outputFiles']))+' output files')

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--worker');parser.add_argument('--self-test',action='store_true');parser.add_argument('--no-browser',action='store_true');parser.add_argument('--data-dir');args=parser.parse_args()
 if args.worker:return worker(args.worker)
 if args.self_test:self_test();return 0
 base=Path(sys.executable).parent if getattr(sys,'frozen',False) else APP/'desktop'
 root=Path(args.data_dir) if args.data_dir else base/'PumpLab-data'
 with single_instance(root):
  rt=Runtime(root);server=http.server.ThreadingHTTPServer(('127.0.0.1',0),Handler);server.runtime=rt;rt.server=server
  url=f'http://127.0.0.1:{server.server_port}/#token={rt.token}';atomic(rt.root/'local-session.json',dict(url=url,pid=os.getpid(),offline=True));print('PumpLab Portable — локальная автономная версия\n'+url+'\nРабочие файлы: '+str(rt.root),flush=True)
  if not args.no_browser:webbrowser.open(url)
  try:server.serve_forever(poll_interval=.2)
  except KeyboardInterrupt:pass
  finally:
   if rt.proc and rt.proc.poll() is None:rt.proc.terminate();rt.proc.wait(timeout=15)
   server.server_close();(rt.root/'local-session.json').unlink(missing_ok=True)
 return 0

if __name__=='__main__':
 try:sys.exit(main())
 except Exception as exc:print('PumpLab: '+str(exc),file=sys.stderr);sys.exit(1)
