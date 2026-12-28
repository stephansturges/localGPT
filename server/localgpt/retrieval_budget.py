"""Finish library-only lookup turns before repetitive reads exhaust the tool loop."""
import json
KB_TOOLS={'list_knowledge','list_knowledge_bases','search_knowledge_bases','query_knowledge_bases','search_knowledge_files','grep_knowledge_files','query_knowledge_files','view_knowledge_file','kb_exec'}
NOTICE='Library lookup budget reached. Answer now using the evidence already retrieved. Do not call more tools or announce more reading. Give the actual answer, explicitly mark unresolved gaps, and do not invent missing facts or say a source verifies something you have not seen in its text.'
def finish_lookups(body,history=None):
 if not body.get('tools'):return False
 messages=body.get('messages',[]);start=max((i for i,m in enumerate(messages) if m.get('role')=='user'),default=-1)
 calls=[c for m in messages[start+1:] if m.get('role')=='assistant' for c in m.get('tool_calls',[])]
 history={} if history is None else history
 manifest=history.setdefault('source_manifest',{})
 def collect(value):
  if isinstance(value,list):
   for item in value:collect(item)
  elif isinstance(value,dict):
   id=value.get('id') or value.get('file_id');url=value.get('source_url')
   if isinstance(id,str) and isinstance(url,str) and url.startswith(('https://','http://')) and len(manifest)<50:
    manifest[id]={'file_id':id,'source_url':url,'title':str(value.get('title') or value.get('filename') or '')[:160]}
   for item in value.values():
    if isinstance(item,(dict,list)):collect(item)
 for message in messages[start+1:]:
  if message.get('role')=='tool':
   try:collect(json.loads(message.get('content','')))
   except (TypeError,ValueError):pass
 seen=history.setdefault('calls',{})
 for c in calls:
  function=c.get('function',{});name=function.get('name')
  if name not in KB_TOOLS:history['mixed']=True
  identifier=c.get('id')
  if identifier:seen[identifier]=(name,str(function.get('arguments','')))
 if history.get('mixed'):return False
 signatures=list(seen.values()) if seen else [(c.get('function',{}).get('name'),str(c.get('function',{}).get('arguments',''))) for c in calls]
 if not signatures:return False
 if len(signatures)<12 and max(signatures.count(s) for s in set(signatures))<3:return False
 body.pop('tools',None);body.pop('tool_choice',None);body.pop('parallel_tool_calls',None)
 system=next((m for m in messages if m.get('role')=='system'),None)
 if system and isinstance(system.get('content'),str):system['content']+='\n\n'+NOTICE
 else:messages.insert(0,{'role':'system','content':NOTICE})
 directory='\n\nOriginal source URL directory (metadata only, not evidence of any factual claim):\n'+json.dumps(list(manifest.values()),ensure_ascii=False) if manifest else ''
 messages.append({'role':'user','content':'Finish the original request now using the retrieved evidence above. Provide the answer itself, with citations and explicit gaps; do not make further tool calls. Cite original source URLs as Markdown links, not local filenames. A generated overview or a compacted summary cannot establish facts absent from the original source passages. Preserve the question’s constraints and the evidence’s identities, relationships, conditions, versions, dates and uncertainty. A fact about one subject or condition does not transfer to another without evidence linking them. Matching names or abbreviations alone do not establish identity.'+directory})
 return True
