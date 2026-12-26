"""HTTP and filesystem boundary tests; no mocked cloud SDK."""
import base64,contextlib,http.client,json,socket,tempfile,threading,unittest
from pathlib import Path
import server

class RuntimeTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(prefix='pumplab-api-test-');self.rt=server.Runtime(self.tmp.name);self.http=server.http.server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);self.http.runtime=self.rt;self.thread=threading.Thread(target=self.http.serve_forever,daemon=True);self.thread.start()
 def tearDown(self):self.http.shutdown();self.http.server_close();self.thread.join();self.tmp.cleanup()
 def request(self,path='/api/state',method='GET',value=None,headers=None,raw=None):
  c=http.client.HTTPConnection('127.0.0.1',self.http.server_port);h={'X-PumpLab-Token':self.rt.token};h.update(headers or {});body=raw if raw is not None else json.dumps(value).encode() if value is not None else None;c.request(method,path,body=body,headers=h);r=c.getresponse();data=r.read();status=r.status;c.close();return status,data
 def test_token_required(self):self.assertEqual(self.request(headers={'X-PumpLab-Token':'wrong'})[0],403)
 def test_host_rebinding_rejected(self):self.assertEqual(self.request(headers={'Host':'evil.example'})[0],403)
 def test_cross_origin_rejected(self):self.assertEqual(self.request(headers={'Origin':'https://evil.example'})[0],403)
 def test_cross_site_rejected(self):self.assertEqual(self.request(headers={'Sec-Fetch-Site':'cross-site'})[0],403)
 def test_same_origin_accepted(self):self.assertEqual(self.request(headers={'Origin':f'http://127.0.0.1:{self.http.server_port}'})[0],200)
 def test_all_actions_discovered(self):
  status,data=self.request();v=json.loads(data);self.assertEqual(status,200);self.assertEqual(len(v['actions']),26);self.assertIn('primary',v['actions']);self.assertIn('oem_viscosity',v['actions']);self.assertTrue(v['offline'])
 def test_state_persists(self):
  self.assertEqual(self.request(method='POST',value={'params':{'model':'Локальный насос','n':1450}})[0],200);rt=server.Runtime(self.tmp.name);self.assertEqual(rt.state['params']['model'],'Локальный насос')
 def test_bad_params_rejected(self):self.assertEqual(self.request(method='POST',value={'params':[]})[0],400)
 def test_upload_download_clear(self):
  status,data=self.request('/api/upload?slot=curves','POST',raw=b'Q,H\n0,48\n',headers={'X-Filename':'..%2Fcurve.csv'});ref=json.loads(data);self.assertEqual(status,200);self.assertEqual(ref['name'],'curve.csv');status,data=self.request('/api/file?path='+ref['path']);self.assertEqual(status,200);self.assertEqual(data,b'Q,H\n0,48\n');self.request('/api/state','POST',{'clearInput':'curves'});self.assertNotIn('curves',self.rt.state['inputs'])
 def test_private_state_not_downloadable(self):self.assertEqual(self.request('/api/file?path=state.json')[0],403)
 def test_traversal_rejected(self):self.assertEqual(self.request('/api/file?path=../../etc/passwd')[0],400)
 def test_static_traversal_rejected(self):self.assertEqual(self.request('/%2e%2e/server.py')[0],404)
 def test_bad_slot_rejected(self):self.assertEqual(self.request('/api/upload?slot=../../bad','POST',raw=b'bad')[0],400)
 def test_unknown_action_rejected(self):self.assertEqual(self.request('/api/run','POST',{'actionId':'not_trusted'})[0],400)
 def test_simultaneous_run_rejected(self):
  self.rt.state['phase']='running';self.assertEqual(self.request('/api/run','POST',{'actionId':'primary'})[0],409)
 def test_interrupted_run_recovered(self):
  self.rt.state['phase']='running';self.rt.persist();self.assertEqual(server.Runtime(self.tmp.name).state['phase'],'error')
 def test_local_output_writer(self):
  status,data=self.request('/api/write','POST',{'slot':'project.json','name':'../project.json','base64':base64.b64encode(b'{"local":true}').decode()});ref=json.loads(data);self.assertEqual(status,200);self.assertEqual(ref['name'],'project.json');self.assertEqual(self.request('/api/file?path='+ref['path'])[1],b'{"local":true}')
 def test_single_instance_lock(self):
  with server.single_instance(Path(self.tmp.name)):
   with self.assertRaises(RuntimeError):
    with server.single_instance(Path(self.tmp.name)):pass
 def test_worker_external_dns_blocked(self):
  connect,lookup=socket.socket.connect,socket.getaddrinfo
  try:
   server.deny_external_network()
   with self.assertRaises(OSError):socket.getaddrinfo('example.com',443)
   with contextlib.closing(socket.socket()) as s:
    with self.assertRaises(OSError):s.connect(('203.0.113.1',443))
  finally:socket.socket.connect=connect;socket.getaddrinfo=lookup

if __name__=='__main__':unittest.main()
