"""Discover attached source documents by their human-readable titles."""
import re,math,unicodedata,json

def source_filename(revision,title):
 label=unicodedata.normalize('NFKD',title).encode('ascii','ignore').decode()
 label=re.sub(r'[^A-Za-z0-9]+','-',label).strip('-')[:96] or 'document'
 return f'source-{revision}-{label}.md'

def describe(file,knowledge_id):
 from .source_bundles import parts
 snapshots=parts(file)
 header=((file.data or {}).get('content') or '')[:1500]
 first=header.splitlines()[0] if header else ''
 title=first.lstrip('# ').strip() if first.startswith('#') else file.filename
 url=re.search(r'^Original source: (https?://\S+)',header,re.M)
 kind='archived_source' if url else 'generated_overview' if file.filename.startswith(('research-overview-','findings-')) else 'user_document'
 if snapshots is not None:
  kind='archived_source' if snapshots else 'user_document'
 return {'source_urls':[s['url'] for s in snapshots] if snapshots else ([url[1]] if url else []),'id':file.id,'filename':file.filename,'title':title[:500],'source_url':url[1] if url else None,'knowledge_id':knowledge_id,'evidence_kind':kind}

def annotate_result(result,catalog):
 """Keep original URLs and document provenance beside every returned passage."""
 encoded=isinstance(result,str)
 try:data=json.loads(result) if encoded else result
 except (ValueError,TypeError):return result
 def visit(value):
  if isinstance(value,list):return [visit(v) for v in value]
  if not isinstance(value,dict):return value
  item={k:visit(v) for k,v in value.items()}
  identifier=item.get('id') or item.get('file_id')
  record=catalog.get(identifier) if isinstance(identifier,str) else None
  if record:
   item.update({k:record[k] for k in ('source_url','evidence_kind')})
   if len(record.get('source_urls',[]))>1:
    item['source_urls']=record['source_urls']
    item['evidence_notice']='Related source representations, not independent corroboration. Use the exact source URL for each snapshot.'
   if record['evidence_kind']=='generated_overview':
    item['evidence_notice']='Generated synthesis, not independent source evidence. Verify factual claims in the original archived passages, including identities, relationships, conditions, dates, quantities and uncertainty. A generated answer cannot establish facts absent from its sources.'
  return item
 data=visit(data)
 return json.dumps(data,ensure_ascii=False) if encoded else data

def source_body(file):
 content=(file.data or {}).get('content') or ''
 # These archive bookkeeping headers must not become source publication dates.
 header=re.match(r'\A#[^\n]*\n\nOriginal source: [^\n]*\nFetched: [^\n]*\nSource revision: [^\n]*\n\n',content)
 return content[header.end():] if header else content

def literal_sources(file,record):
 from .source_bundles import parts
 snapshots=parts(file)
 return snapshots if snapshots is not None else [{'id':'file:'+record['id'],'url':record['source_url'],'title':record['title'],'text':source_body(file)}]

def focused_evidence(file,record,question):
 from .passages import source_excerpt
 from .source_bundles import parts
 snapshots=parts(file)
 if snapshots is not None:
  return {**record,'source_snapshots':[source_excerpt(s,question,max(500,6000//max(1,len(snapshots)))) for s in snapshots],
          'evidence_notice':'Related representations, not independent corroboration. Cite each snapshot using its own URL. Retrieval dates are bookkeeping, not publication dates.'}
 content=source_body(file)
 return {**record,**source_excerpt({'text':content,'url':record['source_url'],'title':record['title']},question,6000),
         'evidence_notice':'Literal excerpts. Cite the original source_url. Missing information in these excerpts does not prove absence from the full document.'}

def search(catalog,query,count=5,skip=0):
 count=max(1,min(50,int(count)));skip=max(0,int(skip))
 terms=set(re.findall(r'\w+',str(query).casefold()))-{'the','a','an','and','of','in','for','source','document','md'}
 rows=list({r['id']:r for r in catalog}.values())
 tokens=[set(re.findall(r'\w+',(r['title']+' '+r['filename']+' '+(r.get('source_url') or '')).casefold())) for r in rows]
 weights={t:1+math.log((1+len(rows))/(1+sum(t in ts for ts in tokens))) for t in terms}
 scored=[(sum(weights[t] for t in terms&ts),r) for r,ts in zip(rows,tokens)]
 scored=[(n,r) for n,r in scored if n or not terms]
 scored.sort(key=lambda v:(-v[0],v[1]['title'].casefold(),v[1]['id']))
 return [r for _,r in scored[skip:skip+count]]
