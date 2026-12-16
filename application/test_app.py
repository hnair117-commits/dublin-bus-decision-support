import csv, io, json, tempfile, time, unittest, zipfile, urllib.error
from unittest.mock import patch, Mock
from types import SimpleNamespace
from pathlib import Path
import server

def pair(name,pred,scheduled=600,stop='S'):
 return {'pair':['20261215','0',name,'08:00:00',name+'b','08:10:00'],'stop':stop,'scheduled_seconds':scheduled,'predicted_seconds':pred,'reduction':(scheduled-pred)/scheduled}
def settings():
 return [{'route_id':k,'route_name':v['route_name'],'review_allowed':'1','review_slots':'3','notes':'','rehearsal_live_pairs':'','rehearsal_review_allowed':'','settings_origin':'fictional'} for k,v in server.HIST.items()]

class Policy(unittest.TestCase):
 def test_both_rehearsal_controls_preserve_actual(self):
  rows=settings();now=int(time.time());route=rows[0]['route_id'];obs={route:[pair('x',500)]}
  rows[0]['rehearsal_live_pairs']='5';rows[0]['rehearsal_review_allowed']='1'
  actual=server.plan(rows,obs,now,now,rehearsal=False)['routes'][0];simulation=server.plan(rows,obs,now,now,rehearsal=True)['routes'][0]
  self.assertEqual((actual['status'],actual['intervene_pairs'],actual['allocated']),('Normal',0,False))
  self.assertEqual((simulation['status'],simulation['intervene_pairs'],simulation['allocated']),('Intervene Now',5,True))
  rows[0]['rehearsal_review_allowed']='0';held=server.plan(rows,obs,now,now,rehearsal=True)['routes'][0]
  self.assertEqual((held['status'],held['intervene_pairs'],held['allocated']),('Intervene Now',5,False))
 def test_timetable_prepared_before_live_feed(self):
  calls=[];sheet=Path(__file__).with_name('sheet_template.csv').read_bytes()
  def prepared(*args):calls.append('timetable');return 'fixture.zip'
  def live():calls.append('live');return None,'unavailable',False
  with patch.object(server,'get',return_value=sheet),patch.object(server,'static_file',return_value='source.zip'),patch.object(server,'timetable_index',side_effect=prepared),patch.object(server,'realtime',side_effect=live):server.build_plan()
  self.assertEqual(calls,['timetable','live'])
 def test_levels_dedup_capacity_history_and_hold(self):
  rows=settings();now=int(time.time()); observations={}
  for row in rows[:5]:observations[row['route_id']]=[pair('a',180),pair('a',180,stop='T')]
  result=server.plan(rows,observations,now,now)
  severe=[x for x in result['routes'] if x['status']=='Intervene Now']
  self.assertEqual(len(severe),5);self.assertEqual(sum(r['allocated'] for r in severe),3)
  self.assertTrue(all(r['intervene_pairs']==1 for r in severe))
  ordered=[next(r for r in severe if r['route_id']==k) for k in result['ranked']]
  self.assertEqual([x['history']['intervene_rate'] for x in ordered],sorted([x['history']['intervene_rate'] for x in severe],reverse=True))
  rows[0]['notes']='[hold] due to review';r=server.plan(rows,observations,now,now)
  held=next(x for x in r['routes'] if x['route_id']==rows[0]['route_id']);self.assertEqual(held['status'],'Intervene Now');self.assertFalse(held['allocated'])
 def test_watch_normal_stale_invalid_and_rehearsal(self):
  rows=settings();now=int(time.time());r0,r1=rows[:2];obs={r0['route_id']:[pair('x',300)],r1['route_id']:[pair('y',500)]}
  p=server.plan(rows,obs,now,now);self.assertEqual(p['routes'][0]['status'],'Watch');self.assertEqual(p['routes'][1]['status'],'Normal')
  self.assertEqual(server.plan(rows,obs,now-131,now)['routes'][0]['status'],'Insufficient data')
  r1['rehearsal_live_pairs']='2';r1['rehearsal_review_allowed']='0';p=server.plan(rows,obs,now,now)
  self.assertEqual(p['routes'][1]['status'],'Intervene Now');self.assertFalse(p['routes'][1]['allocated']);self.assertIsNone(p['routes'][1]['min_gap_seconds'])
  self.assertEqual(server.plan(rows,obs,now,now,rehearsal=False)['routes'][1]['status'],'Normal')
  rows[2]['review_slots']='4';self.assertIsNone(server.plan(rows,obs,now,now)['capacity'])
 def test_sheet(self):
  sheet=Path(__file__).with_name('sheet_template.csv').read_bytes();self.assertEqual(len(server.sheet_rows(sheet)),13)
  with self.assertRaises(ValueError):server.sheet_rows(sheet.replace(b'1_43_c_a',b'wrong_id'))
 def test_times_and_ties(self):
  self.assertEqual(server.seconds('25:10:00'),90600);self.assertIsNone(server.seconds('24:60:00'))
  rows=settings();now=int(time.time());obs={rows[0]['route_id']:[pair('x',180)],rows[1]['route_id']:[pair('y',180)]}
  rows[0]['rehearsal_live_pairs']='bad';result=server.plan(rows,obs,now,now)
  self.assertEqual(result['routes'][0]['status'],'Invalid settings');self.assertFalse(result['routes'][0]['allocated'])
 def test_service_plan_with_sources_mocked(self):
  sheet=Path(__file__).with_name('sheet_template.csv').read_bytes();now=int(time.time())
  with patch.object(server,'get',return_value=sheet),patch.object(server,'realtime',return_value=({'header':{'timestamp':now}},None,False)),patch.object(server,'static_file',return_value='fixture.zip'),patch.object(server,'timetable_index',return_value='fixture.zip'),patch.object(server,'calculate',return_value=(now,{'1_43_c_a':[pair('t',180)]},{},['20261215'])):
   out=server.build_plan()
  self.assertEqual(len(out['actual']['routes']),13)
  route=next(x for x in out['actual']['routes'] if x['route_id']=='1_43_c_a')
  self.assertEqual(route['status'],'Intervene Now');self.assertTrue(route['allocated']);self.assertTrue(route['history']['small_sample'])

class Matching(unittest.TestCase):
 def test_route_index_reused(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);source=root/'source.zip'
   with zipfile.ZipFile(source,'w') as z:
    for name in ('feed_info.txt','calendar.txt','calendar_dates.txt'):z.writestr(name,'header\n')
    z.writestr('trips.txt','route_id,trip_id\n1_43_c_a,T1\nother,T2\n')
    z.writestr('stop_times.txt','trip_id,stop_sequence\nT1,1\nT2,1\n')
   with patch.object(server,'ROOT',root):
    first=server.timetable_index(source,{'1_43_c_a'})
    with patch.object(server.zipfile,'ZipFile',side_effect=AssertionError('unexpected rebuild')):second=server.timetable_index(source,{'1_43_c_a'})
    self.assertEqual(first,second)
    with zipfile.ZipFile(first) as z:self.assertNotIn(b'T2',z.read('stop_times.txt'))
 def test_static_download_streams_and_rejects_corruption(self):
  with tempfile.TemporaryDirectory() as d:
   data=io.BytesIO()
   with zipfile.ZipFile(data,'w') as z:z.writestr('feed_info.txt','feed_start_date,feed_end_date\n20261201,20261231\n')
   with patch.object(server,'ROOT',Path(d)),patch.dict(server.cache,{'static':None,'static_date':None}),patch.object(server.urllib.request,'urlopen',return_value=io.BytesIO(data.getvalue())):
    self.assertTrue(zipfile.is_zipfile(server.static_file()))
   with patch.object(server,'ROOT',Path(d)/'invalid'),patch.dict(server.cache,{'static':None,'static_date':None}),patch.object(server.urllib.request,'urlopen',return_value=io.BytesIO(b'bad')):
    (Path(d)/'invalid').mkdir()
    with self.assertRaises(zipfile.BadZipFile):server.static_file()
    self.assertFalse(list((Path(d)/'invalid'/'.cache').glob('*.tmp')))
 def test_no_bridging_and_future(self):
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/'static.zip'
   with zipfile.ZipFile(path,'w') as z:
    z.writestr('feed_info.txt','feed_start_date,feed_end_date\n20261201,20261231\n')
    z.writestr('calendar.txt','service_id,start_date,end_date,monday,tuesday,wednesday,thursday,friday,saturday,sunday\nA,20261201,20261231,1,1,1,1,1,1,1\n')
    z.writestr('calendar_dates.txt','service_id,date,exception_type\n')
    z.writestr('trips.txt','route_id,service_id,trip_id,direction_id\n1_43_c_a,A,T1,0\n1_43_c_a,A,T2,0\n1_43_c_a,A,T3,0\n')
    z.writestr('stop_times.txt','trip_id,stop_sequence,stop_id,arrival_time,departure_time\nT1,1,S,08:00:00,08:00:00\nT2,1,S,08:10:00,08:10:00\nT3,1,S,08:20:00,08:20:00\n')
   snap=server.origin('20261215')+7*3600
   def entity(t,start,delay):return {'trip_update':{'trip':{'route_id':'1_43_c_a','trip_id':t,'start_date':'20261215','start_time':start,'direction_id':0},'stop_time_update':[{'stop_id':'S','stop_sequence':1,'arrival':{'delay':delay}}]}}
   feed={'header':{'timestamp':snap},'entity':[entity('T1','08:00:00',0),entity('T3','08:20:00',-400)]}
   _,out,_,_=server.calculate(feed,path,{'1_43_c_a'});self.assertEqual(out['1_43_c_a'],[])
   feed['entity'].insert(1,entity('T2','08:10:00',-420));_,out,_,_=server.calculate(feed,path,{'1_43_c_a'})
   self.assertEqual(len(out['1_43_c_a']),2);self.assertEqual(out['1_43_c_a'][0]['predicted_seconds'],180)
   feed['entity'].append(feed['entity'][1]);_,out,_,_=server.calculate(feed,path,{'1_43_c_a'});self.assertEqual(out['1_43_c_a'],[])

class Gemini(unittest.TestCase):
 def test_missing_key_and_invalid_model(self):
  with patch.dict(server.os.environ,{},clear=True):
   self.assertEqual(server.explain('question','answer')['code'],'key_missing')
  with patch.dict(server.os.environ,{'GEMINI_API_KEY':'fixture-secret','GEMINI_MODEL':'bad/model'},clear=True):
   self.assertEqual(server.explain('question','answer')['code'],'invalid_model')
 def test_success_and_key_stays_in_header(self):
  payload=json.dumps({'candidates':[{'content':{'parts':[{'text':'This is a forecast.'}]}}]}).encode()
  call=Mock(return_value=io.BytesIO(payload))
  with patch.dict(server.os.environ,{'GEMINI_API_KEY':'fixture-secret'},clear=True),patch.object(server.urllib.request,'build_opener',return_value=SimpleNamespace(open=call)):
   result=server.explain('Why route 43?','Normal')
  request=call.call_args.args[0]
  self.assertEqual(result['status'],'ok');self.assertEqual(result['explanation'],'This is a forecast.')
  self.assertEqual(result['model'],'gemini-3.1-flash-lite');self.assertNotIn('fixture-secret',request.full_url)
  self.assertNotIn('fixture-secret',json.dumps(result));self.assertEqual(request.get_header('X-goog-api-key'),'fixture-secret')
  sent=json.loads(request.data);instruction=sent['systemInstruction']['parts'][0]['text']
  for required in ['live feed and the historical GTFS observations are real data','Only operational settings explicitly labelled fictional','does not mean that no buses were operating','do not change a classification, ranking, allocation, or recommendation','Do not invent facts']:
   self.assertIn(required,instruction)
  self.assertIn('Normal',sent['contents'][0]['parts'][0]['text'])
 def test_errors_are_informative_and_do_not_leak_key(self):
  with patch.dict(server.os.environ,{'GEMINI_API_KEY':'fixture-secret'},clear=True):
   for code in (400,401,403,404,429,500,503):
    with self.subTest(code=code),patch.object(server.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(side_effect=urllib.error.HTTPError('https://example.test',code,'fixture-secret',{},None)))):
     result=server.explain('q','a');self.assertEqual(result['http_status'],code);self.assertTrue(result['message']);self.assertNotIn('fixture-secret',json.dumps(result))
   with patch.object(server.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(side_effect=urllib.error.URLError('fixture-secret')))):
    result=server.explain('q','a');self.assertEqual(result['code'],'network_error');self.assertNotIn('fixture-secret',json.dumps(result))
   with patch.object(server.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(return_value=io.BytesIO(b'{"candidates":[{"content":{"parts":[]}}]}')))):
    self.assertEqual(server.explain('q','a')['code'],'empty_response')
   with patch.object(server.urllib.request,'build_opener',return_value=SimpleNamespace(open=Mock(return_value=io.BytesIO(b'{"candidates":[{"content":{"parts":[{"text":"fixture-secret"}]}}]}')))):
    result=server.explain('q','a');self.assertEqual(result['code'],'response_rejected');self.assertNotIn('fixture-secret',json.dumps(result))

if __name__=='__main__':unittest.main()
