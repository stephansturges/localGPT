"""Experimental agent research: paused native jobs, original source publications only."""
import json,time,asyncio
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,Field,ConfigDict
from open_webui.utils.auth import get_verified_user
from . import store,sources,knowledge,quality,research
from .permissions import require
router=APIRouter()
_publication_lock=asyncio.Lock()
class Create(BaseModel):
 model_config=ConfigDict(extra='forbid')
 topic:str=Field(min_length=3,max_length=4000)
 duration_minutes:float=Field(gt=0,le=60)
 library_name:str=Field(default='Experimental research library',max_length=200)
 knowledge_id:str|None=None
class Tool(BaseModel):
 model_config=ConfigDict(extra='forbid')
 action:str
 arguments:dict=Field(default_factory=dict)
@router.post('/research/agent-jobs')
async def create(request:Request,data:Create,user=Depends(get_verified_user)):
 await require(user,'features.web_search');await require(user,'workspace.knowledge')
 if data.knowledge_id:kb=await knowledge.owner_collection(data.knowledge_id,user)
 else:
  from open_webui.models.knowledge import KnowledgeForm
  from open_webui.routers.knowledge import create_new_knowledge
  kb=await create_new_knowledge(request,KnowledgeForm(name=data.library_name,description='Experimental agent research. Original source documents only; attach explicitly.',access_grants=[]),user=user)
 job=store.create(user.id,kb.id,data.topic,data.duration_minutes,initial_status='paused')
 with store.db() as db:db.execute("UPDATE jobs SET state=json_set(state,'$.executor','opencode','$.agent_deadline',?) WHERE id=?",(time.time()+max(60,data.duration_minutes*60),job['id']))
 return research.public_job(store.get_job(job['id']))

def checked_job(job_id,user):
 job=store.get_job(job_id,user.id)
 if not job:raise HTTPException(404,'Research job not found')
 state=json.loads(job['state'])
 if job['status']!='paused' or state.get('executor')!='opencode':raise HTTPException(409,'Agent job is not available')
 if time.time()>state.get('agent_deadline',0):raise HTTPException(410,'Agent job budget expired')
 return job

def arguments(data,allowed,required=()):
 if not isinstance(data,dict) or set(data)-set(allowed) or any(k not in data for k in required):raise HTTPException(400,'Invalid tool arguments')
 return data

def text(data,key,max_length):
 value=data.get(key)
 if not isinstance(value,str) or not 1<=len(value)<=max_length:raise HTTPException(400,'Invalid text argument')
 return value

def owned_read(job,user,revision):
 with store.db() as db:
  row=db.execute('SELECT 1 FROM reads WHERE job=? AND revision=?',(job['id'],revision)).fetchone()
 if not row:raise HTTPException(404,'Read this source through fetch first')
 try:return store.read_revision(user.id,revision,limit=2_000_000)
 except ValueError:raise HTTPException(404,'Source not found')

def tool_source(row):
 # Expose one identifier: storage hashes/source IDs are not tool handles.
 keys=('url','original_url','title','text','offset','next_offset','total_chars','discovered_links','discovered_link_count','discovered_links_limited')
 return {'revision':row['id'],**{key:row[key] for key in keys if key in row}}

async def dispatch(request,job_id,user,action,args):
 await require(user,'features.web_search');await require(user,'workspace.knowledge')
 job=checked_job(job_id,user);await knowledge.owner_collection(job['kb'],user)
 if action=='browser':
  from .browser_api import Action,perform
  arguments(args,['action','query','url','link','offset','direction','engine','recover','control','view'],['action'])
  result=await perform(user.id,Action(**args,session=job_id,compact=True))
  checked_job(job_id,user)
  return result
 if action=='search':
  arguments(args,['query'],['query']);return await sources.search(user.id,text(args,'query',1000),count=8)
 if action=='fetch':
  arguments(args,['url'],['url'])
  try:row=await sources.fetch(user.id,text(args,'url',4000))
  except Exception as e:raise HTTPException(400,'Source fetch failed: '+type(e).__name__)
  checked_job(job_id,user)
  with store.db() as db:db.execute('INSERT OR IGNORE INTO reads VALUES(?,?,?,?)',(job_id,row['id'],'agent-fetch',time.time()))
  return tool_source(store.read_revision(user.id,row['id']))
 if action=='read':
  arguments(args,['revision','offset'],['revision']);revision=text(args,'revision',100);owned_read(job,user,revision)
  offset=args.get('offset',0)
  if type(offset) is not int or not 0<=offset<=2_000_000:raise HTTPException(400,'Invalid offset')
  return tool_source(store.read_revision(user.id,revision,offset=offset))
 if action=='publish':
  arguments(args,['revisions'],['revisions']);ids=args['revisions']
  if not isinstance(ids,list) or not 1<=len(ids)<=6 or any(not isinstance(i,str) or len(i)>100 for i in ids):raise HTTPException(400,'Supply 1..6 revision IDs')
  async with _publication_lock:
   job=checked_job(job_id,user);await knowledge.owner_collection(job['kb'],user)
   rows=[owned_read(job,user,i) for i in dict.fromkeys(ids)]
   accepted=await quality.review(request,user,job,rows)
   checked_job(job_id,user)
   with store.db() as db:
    for row in accepted:db.execute('INSERT OR IGNORE INTO publications(job,revision) VALUES(?,?)',(job_id,row['id']))
   await knowledge.publish_sources(request,user,job)
   return {'published':[{'revision':row['id'],'source_url':row['url']} for row in accepted],'library_id':job['kb'],'generated_notes_published':False}
 raise HTTPException(400,'Unknown research tool')

@router.post('/internal/agent-research/{job_id}')
async def worker_tool(job_id:str,data:Tool,request:Request):
 from .api import worker_auth
 from open_webui.models.users import Users
 worker_auth(request)
 job=store.get_job(job_id)
 if not job:raise HTTPException(404,'Research job not found')
 user=await Users.get_user_by_id(job['owner'])
 if not user or user.role not in ('user','admin'):raise HTTPException(403,'Account unavailable')
 return await dispatch(request,job_id,user,data.action,data.arguments)
