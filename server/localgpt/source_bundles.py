"""Lossless grouping of explicitly advertised HTML/Markdown representations."""
import hashlib,json
from urllib.parse import urlsplit,urlunsplit


def groups(rows):
 # Scope is enforced by the caller's owner/library SQL. Never infer equivalence
 # from a title, excerpt or model judgement. A group preserves every full text.
 by_id={row['revision']:row for row in rows}
 rows=sorted(by_id.values(),key=lambda r:(r['url'],r['revision']))
 parents={r['revision']:r['revision'] for r in rows}
 def root(id):
  while parents[id]!=id:id=parents[id]
  return id
 for html in rows:
  u=urlsplit(html['url'])
  if u.path.endswith('.md'):continue
  alternate=urlunsplit((u.scheme,u.netloc,u.path+'.md',u.query,u.fragment))
  try:links=json.loads(html.get('headers') or '{}').get('discovered_links',[])
  except (ValueError,TypeError):links=[]
  if not any(isinstance(link,dict) and link.get('url')==alternate for link in links):continue
  for md in rows:
   if md['url']==alternate:parents[root(md['revision'])]=root(html['revision'])
 result={}
 for row in rows:result.setdefault(root(row['revision']),[]).append(row)
 return list(result.values())


def render(rows):
 rows=sorted(rows,key=lambda r:(r['url'],r['revision']))
 identity=hashlib.sha256(json.dumps([(r['revision'],r['url'],hashlib.sha256(r['text'].encode()).hexdigest()) for r in rows],separators=(',',':')).encode()).hexdigest()
 body='# '+rows[0]['title']+' — source representations\n\n'
 body+='Original source: '+rows[0]['url']+'\n\n'
 body+='These are related source representations, not independent corroboration. All snapshots are preserved; differences have not been discarded.\n\n'
 entries=[]
 for row in rows:
  body+='## Source snapshot\n\nOriginal source: '+row['url']+'\nFetched: '+str(row['fetched'])+'\nSource revision: '+row['revision']+'\n\n'
  start=len(body);body+=row['text'];end=len(body);body+='\n\n'
  entries.append({'revision':row['revision'],'url':row['url'],'title':row['title'],'start':start,'end':end,'sha256':hashlib.sha256(row['text'].encode()).hexdigest()})
 meta={'source_bundle_version':1,'source_snapshots':entries,'source_bundle_sha256':hashlib.sha256(body.encode()).hexdigest()}
 return 'source-bundle-'+identity+'.md',body,meta


def parts(file):
 """Read exact snapshots using checked offsets, never delimiter parsing."""
 meta=getattr(file,'meta',None) or {}
 data=meta.get('data',{}) if isinstance(meta,dict) else {}
 if not isinstance(data,dict):return None
 if data.get('source_bundle_version')!=1:return None
 body=(file.data or {}).get('content') or ''
 if hashlib.sha256(body.encode()).hexdigest()!=data.get('source_bundle_sha256'):return []
 result=[]
 for row in data.get('source_snapshots',[]):
  a,b=row.get('start'),row.get('end')
  if type(a)!=int or type(b)!=int or not 0<=a<=b<=len(body):return []
  text=body[a:b]
  if hashlib.sha256(text.encode()).hexdigest()!=row.get('sha256'):return []
  result.append({'id':'revision:'+row['revision'],'url':row['url'],'title':row['title'],'text':text})
 return result
