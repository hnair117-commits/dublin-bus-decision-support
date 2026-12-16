import contextlib, io, json, os, threading, time, unittest, urllib.error, urllib.request
from types import SimpleNamespace
from unittest.mock import Mock, patch
import deployment_guard as guard
import server

class Guard(unittest.TestCase):
 def test_nta_atomic_lease(self):
  with patch.object(guard,'command',return_value='OK') as c:
   self.assertTrue(guard.acquire_nta());c.assert_called_once_with('SET','dublinbus:nta:lease','1','NX','EX',70)
  with patch.object(guard,'command',return_value=None):self.assertFalse(guard.acquire_nta())
  with patch.object(guard,'command',return_value='bad'):
   with self.assertRaises(RuntimeError):guard.acquire_nta()
 def test_budgets_and_extension(self):
  with patch.object(guard,'command',return_value=6):self.assertFalse(guard.budget('ai_minute',5,60))
  with patch.object(guard,'command',return_value=1) as c:
   self.assertTrue(guard.budget('ai_minute',5,60));guard.extend_nta(300)
   self.assertEqual(c.call_args.args[-1],300)
  with self.assertRaises(ValueError):guard.budget('unknown',1,1)
 def test_secrets_and_fail_closed(self):
  env={'UPSTASH_REDIS_REST_URL':'https://example.upstash.io','UPSTASH_REDIS_REST_TOKEN':'fixture-token'}
  fake=Mock(return_value=io.BytesIO(b'{"result":"OK"}'))
  with patch.dict(os.environ,env,clear=True),patch.object(guard.urllib.request,'build_opener',return_value=SimpleNamespace(open=fake)):
   self.assertEqual(guard.command('SET','x','y'),'OK')
  request=fake.call_args.args[0];self.assertNotIn('fixture-token',request.full_url);self.assertEqual(request.get_header('Authorization'),'Bearer fixture-token')
  with patch.dict(os.environ,{},clear=True):
   with self.assertRaisesRegex(RuntimeError,'Shared guard unavailable'):guard.acquire_nta()
  with patch.dict(os.environ,env,clear=True),patch.object(guard.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(side_effect=OSError('fixture-token')))):
   with self.assertRaisesRegex(RuntimeError,'Shared guard unavailable'):guard.acquire_nta()
 def test_diagnostics_are_categorized_and_do_not_disclose_secrets(self):
  env={'UPSTASH_REDIS_REST_URL':'https://example.upstash.io','UPSTASH_REDIS_REST_TOKEN':'fixture-token'}
  cases=[
   (urllib.error.HTTPError('https://secret.example',401,'fixture-token',{},None),'authentication_failure'),
   (urllib.error.HTTPError('https://secret.example',403,'fixture-token',{},None),'authentication_failure'),
   (urllib.error.HTTPError('https://secret.example',400,'fixture-token',{},None),'redis_command_failure'),
   (urllib.error.URLError('fixture-token'),'connection_failure'),
   (io.BytesIO(b'{"error":"fixture-token"}'),'redis_command_failure'),
   (io.BytesIO(b'{"unexpected":"fixture-token"}'),'unexpected_response_format'),
   (io.BytesIO(b'["fixture-token"]'),'unexpected_response_format'),
   (io.BytesIO(b'not json fixture-token'),'unexpected_response_format'),
  ]
  for result,category in cases:
   with self.subTest(category=category),patch.dict(os.environ,env,clear=True):
    opener=Mock(side_effect=result) if isinstance(result,Exception) else Mock(return_value=result)
    log=io.StringIO()
    with patch.object(guard.urllib.request,'build_opener',return_value=SimpleNamespace(open=opener)),contextlib.redirect_stdout(log):
     with self.assertRaisesRegex(RuntimeError,'^Shared guard unavailable$'):guard.command('EVAL','fixture-token')
    self.assertEqual(log.getvalue().strip(),'Shared guard failure: '+category)
    self.assertNotIn('fixture-token',log.getvalue())
  for config in ({},{'UPSTASH_REDIS_REST_URL':'https://evil.example','UPSTASH_REDIS_REST_TOKEN':'fixture-token'}):
   log=io.StringIO()
   with patch.dict(os.environ,config,clear=True),contextlib.redirect_stdout(log):
    with self.assertRaises(RuntimeError):guard.command('PING')
   self.assertEqual(log.getvalue().strip(),'Shared guard failure: invalid_url_or_missing_credentials')
 def test_unavailable_shared_lease_never_calls_nta(self):
  with patch.object(server,'PUBLIC',True),patch.dict(os.environ,{'NTA_API_KEY':'fixture'},clear=True),patch.dict(server.cache,{'next':0,'feed':None,'error':None}),patch.object(guard,'acquire_nta',side_effect=RuntimeError('down')),patch.object(server.urllib.request,'build_opener') as opener:
   feed,error,_=server.realtime();self.assertIsNone(feed);self.assertIn('suspended',error);opener.assert_not_called()
 def test_existing_shared_lease_never_calls_nta(self):
  with patch.object(server,'PUBLIC',True),patch.dict(os.environ,{'NTA_API_KEY':'fixture'},clear=True),patch.dict(server.cache,{'next':0,'feed':None,'error':None}),patch.object(guard,'acquire_nta',return_value=False),patch.object(server.urllib.request,'build_opener') as opener:
   feed,error,_=server.realtime();self.assertIsNone(feed);self.assertIn('window',error);opener.assert_not_called()

class PublicHTTP(unittest.TestCase):
 def test_cors_budget_health_and_blocking(self):
  app=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);thread=threading.Thread(target=app.serve_forever,daemon=True);thread.start();base='http://127.0.0.1:'+str(app.server_address[1])
  try:
   with patch.object(server,'PUBLIC',True),patch.dict(os.environ,{'ALLOWED_ORIGIN':'https://example.github.io'},clear=True),patch.object(guard,'budget',return_value=False),patch.object(server,'build_plan') as build:
    self.assertEqual(urllib.request.urlopen(base+'/health').status,200)
    req=urllib.request.Request(base+'/api/plan',headers={'Origin':'https://example.github.io'})
    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
    self.assertEqual(error.exception.code,429);self.assertEqual(error.exception.headers['Access-Control-Allow-Origin'],'https://example.github.io');build.assert_not_called()
    req=urllib.request.Request(base+'/api/plan',headers={'Origin':'https://evil.example'})
    with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
    self.assertEqual(error.exception.code,403);self.assertIsNone(error.exception.headers.get('Access-Control-Allow-Origin'))
    req=urllib.request.Request(base+'/api/explain',data=b'{"question":"q","answer":"a"}',headers={'Origin':'https://example.github.io','Content-Type':'application/json'},method='POST')
    with patch.object(server,'explain') as explain:
     with self.assertRaises(urllib.error.HTTPError) as error:urllib.request.urlopen(req)
     self.assertEqual(error.exception.code,429);explain.assert_not_called()
  finally:app.shutdown();app.server_close();thread.join()

if __name__=='__main__':unittest.main()
