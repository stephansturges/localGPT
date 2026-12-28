"""Per-run fetch cooldowns; rejected HTTP requests must not consume every cycle."""
import json,time
from . import store,source_status

def is_unavailable(url,blocked):
 try:
  url=store.canonical(url);site=source_status.origin(url)
 except (ValueError,TypeError,AttributeError):return True
 return url in blocked or any(row.get('origin')==site for row in blocked.values())

def unavailable(job_id,now=None):
 now=time.time() if now is None else now
 with store.db() as c:rows=c.execute('SELECT errors,created FROM research_steps WHERE job=? AND created>? ORDER BY created DESC',(job_id,now-3600)).fetchall()
 blocked={}
 for row in rows:
  try:errors=json.loads(row['errors'])
  except (ValueError,TypeError):continue
  if not isinstance(errors,list):continue
  for error in errors:
   if not isinstance(error,dict):continue
   try:url=store.canonical(error.get('url',''))
   except (ValueError,TypeError,AttributeError):continue
   status=error.get('status');site=None
   if error.get('error')=='BrowserChallenge' and error.get('blocked_origin'):
    try:site=source_status.origin(error['blocked_origin'])
    except (ValueError,TypeError,AttributeError):pass
   delay=600 if site else 3600 if status in (401,403,404,410) else 60
   until=row['created']+delay
   if until>now and (url not in blocked or blocked[url]['retry_after']<until):
    blocked[url]={'url':url,'status':status,'error':str(error.get('error','Fetch failed'))[:100],'retry_after':until}
    if site:blocked[url]['origin']=site
 return blocked
