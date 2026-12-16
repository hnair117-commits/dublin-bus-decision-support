"""Shared, fail-closed deployment guards backed by Upstash Redis REST."""
import json, os, re, urllib.request

def command(*args):
 url=os.environ.get('UPSTASH_REDIS_REST_URL','').rstrip('/')
 token=os.environ.get('UPSTASH_REDIS_REST_TOKEN','')
 if not re.fullmatch(r'https://[A-Za-z0-9.-]+\.upstash\.io',url) or not token:raise RuntimeError('Shared guard unavailable')
 req=urllib.request.Request(url,data=json.dumps(list(args)).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs):return None
 try:
  with urllib.request.build_opener(NoRedirect).open(req,timeout=5) as response:data=json.load(response)
  if 'error' in data or 'result' not in data:raise ValueError()
  return data['result']
 except Exception:raise RuntimeError('Shared guard unavailable') from None

def acquire_nta():
 result=command('SET','dublinbus:nta:lease','1','NX','EX',70)
 if result not in (None,'OK'):raise RuntimeError('Shared guard unavailable')
 return result=='OK'

def extend_nta(seconds):
 script="local t=redis.call('TTL',KEYS[1]); local n=tonumber(ARGV[1]); if t<0 then return redis.call('SET',KEYS[1],'1','EX',n) elseif t<n then return redis.call('EXPIRE',KEYS[1],n) else return 1 end"
 return command('EVAL',script,1,'dublinbus:nta:lease',max(70,int(seconds)))

def budget(kind,limit,seconds):
 if kind not in ('plan','ai_minute','ai_day'):raise ValueError('Unknown budget')
 script="local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n"
 value=command('EVAL',script,1,'dublinbus:budget:'+kind,seconds)
 if type(value) is not int or value<1:raise RuntimeError('Shared guard unavailable')
 return value<=limit
