"""Run on Windows x64 with the locked build environment, not on end-user PCs."""
import hashlib,importlib.metadata,json,os,platform,shutil,subprocess,sys,tempfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]

def main():
 if sys.platform!='win32' or platform.machine().lower() not in ['amd64','x86_64']:raise SystemExit('Build requires Windows x64; no Windows executable has been built on this machine.')
 import PyInstaller.__main__
 base=ROOT/'desktop';dist=base/'release';dist.mkdir(exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='pumplab-build-') as d:
  stage=Path(d);payload=stage/'payload';payload.mkdir();modules=[]
  for pattern in ['*.py','*.json','notebook.ipynb','src/*.json']:
   for source in ROOT.glob(pattern):
    if source.name.startswith(('test_','export_','prepare_','validate_')):continue
    target=payload/source.relative_to(ROOT);target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
    if source.suffix=='.py':modules.append(source.stem)
  args=[str(base/'server.py'),'--name','PumpLab','--onedir','--console','--noconfirm','--clean','--noupx','--distpath',str(dist),'--workpath',str(stage/'build'),'--specpath',str(stage),'--paths',str(ROOT),'--add-data',str(payload)+os.pathsep+'payload','--add-data',str(base/'web-dist')+os.pathsep+'web']
  for module in modules:args+=['--hidden-import',module]
  for package in ['numpy','scipy','pandas','matplotlib','PIL','openpyxl','fluids']:args+=['--collect-all',package]
  PyInstaller.__main__.run(args)
  executable=dist/'PumpLab/PumpLab.exe';subprocess.run([str(executable),'--self-test'],check=True,timeout=600)
  shutil.copyfile(base/'README.md',dist/'PumpLab/README.md')
  shutil.copyfile(base/'NOTICE.md',dist/'PumpLab/NOTICE.md')
  notices=dist/'PumpLab/third-party-notices';notices.mkdir(exist_ok=True)
  python_license=Path(sys.base_prefix)/'LICENSE.txt'
  if python_license.is_file():shutil.copyfile(python_license,notices/'Python-LICENSE.txt')
  for distribution in importlib.metadata.distributions():
   for i,relative in enumerate(distribution.files or []):
    if not any(x.lower().startswith(('license','copying','notice')) for x in relative.parts):continue
    source=Path(distribution.locate_file(relative))
    if source.is_file():
     target=notices/'python'/distribution.metadata['Name']/f'{i:04d}-{source.name}';target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
  for source in (base/'node_modules').rglob('*'):
   if source.is_file() and source.name.lower().startswith(('license','copying','notice')):
    target=notices/'javascript'/source.relative_to(base/'node_modules');target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(source,target)
  archive=shutil.make_archive(str(dist/'PumpLab-Portable-Windows-x64'),'zip',dist,'PumpLab')
  digest=hashlib.sha256(Path(archive).read_bytes()).hexdigest();Path(str(archive)+'.sha256').write_text(digest+'  '+Path(archive).name+'\n',encoding='ascii');print('Windows build and frozen self-test succeeded:',archive)

if __name__=='__main__':main()
