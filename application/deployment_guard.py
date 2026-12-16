"""Shared, fail-closed deployment guards backed by Upstash Redis REST."""
import json, os, re, urllib.error, urllib.request

def fail(category):
 # Fixed strings only: never print provider responses, URLs, credentials or exceptions.
 print('Shared guard failure: '+category, flush=True)
 raise RuntimeError('Shared guard unavailable') from None

def command(*args):
 url=os.environ.get('UPSTASH_REDIS_REST_URL','').rstrip('/')
 token=os.environ.get('UPSTASH_REDIS_REST_TOKEN','')
 if not re.fullmatch(r'https://[A-Za-z0-9.-]+\.upstash\.io',url) or not token:fail('invalid_url_or_missing_credentials')
 class NoRedirect(urllib.request.HTTPRedirectHandler):
  def redirect_request(self,*args,**kwargs):return None
 try:
  req=urllib.request.Request(url,data=json.dumps(list(args)).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='POST')
  with urllib.request.build_opener(NoRedirect).open(req,timeout=5) as response:data=json.load(response)
 except urllib.error.HTTPError as error:
  fail('authentication_failure' if error.code in (401,403) else 'redis_command_failure')
 except (urllib.error.URLError, OSError, TimeoutError):fail('connection_failure')
 except (ValueError, TypeError, UnicodeError):fail('unexpected_response_format')
 except Exception:fail('connection_failure')
 if not isinstance(data,dict):fail('unexpected_response_format')
 if 'error' in data:fail('redis_command_failure')
 if 'result' not in data:fail('unexpected_response_format')
 return data['result']

def acquire_nta():
 result=command('SET','dublinbus:nta:lease','1','NX','EX',70)
 if result not in (None,'OK'):fail('unexpected_response_format')
 return result=='OK'

def extend_nta(seconds):
 script="local t=redis.call('TTL',KEYS[1]); local n=tonumber(ARGV[1]); if t<0 then return redis.call('SET',KEYS[1],'1','EX',n) elseif t<n then return redis.call('EXPIRE',KEYS[1],n) else return 1 end"
 return command('EVAL',script,1,'dublinbus:nta:lease',max(70,int(seconds)))

def budget(kind,limit,seconds):
 if kind not in ('plan','ai_minute','ai_day'):raise ValueError('Unknown budget')
 script="local n=redis.call('INCR',KEYS[1]); if n==1 then redis.call('EXPIRE',KEYS[1],ARGV[1]) end; return n"
 value=command('EVAL',script,1,'dublinbus:budget:'+kind,seconds)
 if type(value) is not int or value<1:fail('unexpected_response_format')
 return value<=limit
