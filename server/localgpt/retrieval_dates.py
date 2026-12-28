"""Render archive retrieval metadata independently of generated prose."""
import math,re
from datetime import datetime,timezone
CLAIM=re.compile(r'\b(?:retrieved|fetched|accessed|retrieval\s+(?:date|records)|access\s+date|date\s+de\s+consultation|date\s+of\s+(?:retrieval|access)|consult[eé](?:e|s|es)?\s+le|r[eé]cup[eé]r[eé](?:e|s|es)?\s+le)\b',re.I)
DATE=re.compile(r'\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4}|(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?|janvier|f[eé]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[eé]cembre)\b|today|yesterday|aujourd.hui|hier|\d{10}(?:\.\d+)?)',re.I)
def utc(value):
 try:
  if isinstance(value,bool):raise ValueError()
  number=float(value)
  if not math.isfinite(number):raise ValueError()
  return datetime.fromtimestamp(number,timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
 except (ValueError,TypeError,OverflowError,OSError):return 'unknown (timestamp unavailable)'
def manifest(sources):
 seen=set();rows=[]
 for source in sources:
  key=(source.get('id'),source.get('url'))
  if key in seen:continue
  seen.add(key);rows.append(f"- {source['url']} — revision `{source['id']}`, retrieved {utc(source.get('fetched'))}")
 return '\n\n## Source retrieval records\n'+ '\n'.join(rows)+'\n'
def guard(body):
 """Omit generated access-date blocks; preserve raw sources and fenced code.

 Paragraphs/tables and retrieval-metadata sections are checked together so a
 header and its date cannot evade checking by appearing on separate lines.
 This is an English/French heuristic, not a general semantic date validator.
 """
 lines=[];block=[];omitted=0;fence=None;metadata_level=None
 def flush():
  nonlocal omitted
  value='\n'.join(block)
  direct=[i for i,line in enumerate(block) if DATE.search(line) and CLAIM.search(line)]
  if direct and metadata_level is None:
   lines.extend(line for i,line in enumerate(block) if i not in direct);omitted+=len(direct)
  elif DATE.search(value) and (metadata_level is not None or CLAIM.search(value)):
   omitted+=1
  else:lines.extend(block)
  block.clear()
 for line in body.splitlines():
  marker=re.match(r'^\s*(`{3,}|~{3,})',line)
  if fence is not None:
   lines.append(line)
   if marker and marker[1][0]==fence[0] and len(marker[1])>=fence[1]:fence=None
   continue
  if marker:
   flush();fence=(marker[1][0],len(marker[1]));lines.append(line);continue
  heading=re.match(r'^\s*(#{1,6})\s+(.+)$',line)
  if heading:
   flush();level=len(heading[1])
   if metadata_level is not None and level<=metadata_level:metadata_level=None
   if CLAIM.search(heading[2]):metadata_level=level;omitted+=1;continue
  if not line.strip():flush();lines.append(line)
  else:block.append(line)
 flush()
 if omitted:lines.append('\nRetrieval dates are listed in the source retrieval records below.')
 return '\n'.join(lines),omitted

def audited_guard(owner,kb,job,body):
 """Retain omitted generated material locally for inspection, never silently lose it."""
 import json,time
 from . import store
 result,count=guard(body)
 if count:
  record=[{'old':body,'replacement':result,'reason':'Generated retrieval date metadata replaced by stored source timestamps','stage':'retrieval_date_validation','omitted_blocks':count}]
  with store.db() as c:
   c.execute('CREATE TABLE IF NOT EXISTS evidence_checks(owner TEXT,kb TEXT,job TEXT,issues TEXT,applied TEXT,created REAL)')
   c.execute('INSERT INTO evidence_checks VALUES(?,?,?,?,?,?)',(owner,kb,job,json.dumps(record),json.dumps(record),time.time()))
 return result,count
