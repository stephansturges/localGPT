"""Authenticated localGPT research UI and constrained local-worker bridge."""
import asyncio,hmac,ipaddress,json,time
from pathlib import Path
from runtime_paths import STATE
from fastapi import APIRouter,Depends,HTTPException,Request
from fastapi.responses import HTMLResponse,Response
from pydantic import BaseModel,Field
from open_webui.utils.auth import get_verified_user
from . import store,research,knowledge,research_log
from .permissions import require
from .auto_research import DEFAULT_MINUTES
router=APIRouter(prefix='/api/localgpt')
_last_cleanup=0.0
from typing import Literal
class JobForm(BaseModel):
 reader:Literal['auto','browser','standard']='auto'
 topic:str=Field(min_length=3,max_length=4000)
 duration_minutes:float=Field(default=DEFAULT_MINUTES,gt=0,le=10080,allow_inf_nan=False)
 library_name:str=Field(default='',max_length=200)
 knowledge_id:str|None=None
class ActionForm(BaseModel):
 action:str
 additional_minutes:float=Field(default=0,ge=0,le=10080)
@router.post('/research/jobs')
async def create_job(request:Request,data:JobForm,user=Depends(get_verified_user)):
 await check_destination(user,data)
 return await queue_job(request,data,user)

async def check_destination(user,data):
 await require(user,'features.web_search')
 await require(user,'workspace.knowledge')
 data.topic=data.topic.strip()
 if len(data.topic)<3:raise HTTPException(422,'Please specify a research topic.')
 if data.knowledge_id:
  await knowledge.owner_collection(data.knowledge_id,user)

async def queue_job(request,data,user,*,job_id=None):
 kb_id=data.knowledge_id
 if not kb_id:
  from open_webui.models.knowledge import KnowledgeForm
  from open_webui.routers.knowledge import create_new_knowledge
  kb=await create_new_knowledge(request,KnowledgeForm(name=data.library_name or data.topic[:100],description='Private research library. Attach explicitly to discuss its findings.',access_grants=[]),user=user)
  kb_id=kb.id
 return research.public_job(store.create(user.id,kb_id,data.topic,data.duration_minutes,reader=data.reader,job_id=job_id))
@router.get('/research/jobs')
async def list_jobs(user=Depends(get_verified_user)):
 return [research.public_job(j) for j in store.jobs(user.id)]
@router.get('/research/jobs/{id}')
async def get_job(id:str,user=Depends(get_verified_user)):
 j=store.get_job(id,user.id)
 if not j:raise HTTPException(404,'Research job not found.')
 with store.db() as c:
  counts=c.execute('SELECT count(*) FROM reads WHERE job=?',(id,)).fetchone()[0]
 return {**research.public_job(j),'sources':counts}
@router.post('/research/jobs/{id}')
async def action(id:str,data:ActionForm,user=Depends(get_verified_user)):
 if data.action=='resume':await owned_job(id,user)
 try:return research.public_job(store.transition(id,user.id,data.action,data.additional_minutes))
 except ValueError as e:raise HTTPException(400,str(e))
@router.get('/sources')
async def list_sources(q:str='',user=Depends(get_verified_user)):
 if q:return store.search_archive(user.id,q,30)
 with store.db() as c:return [dict(r) for r in c.execute('SELECT s.id AS source_id,r.id,s.url,s.title,r.fetched,r.checked FROM sources s JOIN revisions r ON r.source=s.id WHERE s.owner=? ORDER BY r.checked DESC LIMIT 100',(user.id,))]
@router.get('/sources/{id}')
async def source(id:str,offset:int=0,user=Depends(get_verified_user)):
 try:return store.read_revision(user.id,id,max(0,offset))
 except ValueError:raise HTTPException(404,'Source not found.')
@router.delete('/sources/{id}')
async def delete_source(id:str,user=Depends(get_verified_user)):
 try:store.forget(user.id,id);return {'deleted':True}
 except ValueError:raise HTTPException(404,'Source not found.')
def worker_auth(request):
 key=(STATE / 'worker/worker_key.txt').read_text().strip()
 if not ipaddress.ip_address(request.client.host).is_loopback or not hmac.compare_digest(request.headers.get('authorization',''),'Bearer '+key):raise HTTPException(404,'Not found')
@router.post('/internal/next')
async def next_job(request:Request):
 worker_auth(request)
 global _last_cleanup
 if time.monotonic()-_last_cleanup>60:
  from open_webui.models.users import Users
  with store.db() as c:owners=[r[0] for r in c.execute('SELECT owner FROM jobs UNION SELECT owner FROM sources UNION SELECT owner FROM searches UNION SELECT owner FROM edits UNION SELECT owner FROM grounding_audits')]
  for owner in owners:
   if not await Users.get_user_by_id(owner):store.purge_owner(owner)
  _last_cleanup=time.monotonic()
 if await research.busy():return {'waiting':'interactive model work'}
 return store.claim() or {'waiting':'no runnable jobs'}
class Lease(BaseModel):lease:str
@router.post('/internal/step/{id}')
async def step_job(id:str,data:Lease,request:Request):
 from open_webui.models.users import Users
 worker_auth(request);job=store.get_job(id)
 if not job or not job['lease'] or not hmac.compare_digest(data.lease,job['lease']):raise HTTPException(409,'Expired research lease')
 user=await Users.get_user_by_id(job['owner'])
 if not user or user.role not in ('user','admin'):
  store.finish_step(id,job['lease'],0,{},False,'The owner account is unavailable.');raise HTTPException(403,'Account unavailable')
 if job['status'] in ('paused','cancelled'):
  store.finish_step(id,job['lease'],0,json.loads(job['state']),False);return research.public_job(store.get_job(id))
 try:
  await require(user,'features.web_search')
  await require(user,'workspace.knowledge')
  await knowledge.owner_collection(job['kb'],user)
 except HTTPException:
  store.finish_step(id,job['lease'],0,json.loads(job['state']),False,'Web research or library access is unavailable.');raise
 from . import background
 return await background.run_step(request,job,user,store=store,research=research)
@router.get('/features.js')
async def script():
 return Response((Path(__file__).parent/'features.js').read_text(),media_type='application/javascript',headers={'Cache-Control':'no-cache'})
def install(app):
 store.initialize()
 with store.db() as c:c.execute("UPDATE jobs SET status='queued',lease=NULL,lease_until=0 WHERE status='running'")
 from .limits import FeatureMiddleware
 app.add_middleware(FeatureMiddleware)
 from .hooks import install as install_hooks
 install_hooks()
 from .compaction import install as install_compaction
 install_compaction()
 from .generation_budget import install as install_generation_budget
 install_generation_budget()
 from .title_priority import install as install_title_priority
 install_title_priority()
 from .chat_grounding import install as install_grounding
 install_grounding()
 from .images import router as image_router
 router.include_router(image_router)
 from .agent_research import router as agent_research_router
 router.include_router(agent_research_router)
 # Register before the existing frontend SPA mount.
 before=len(app.router.routes);app.include_router(router)
 added=app.router.routes[before:];del app.router.routes[before:];app.router.routes[0:0]=added

class FetchForm(BaseModel):
 url:str=Field(max_length=4000)
 reason:str='read'
 fresh:bool=False
@router.post('/sources/fetch')
async def fetch_source(data:FetchForm,user=Depends(get_verified_user)):
 await require(user,'features.web_search')
 from . import sources
 if data.reason not in ('read','deeper','verify','current','incomplete'):raise HTTPException(400,'Unknown revisit reason.')
 try:return await sources.fetch(user.id,data.url,data.reason,data.fresh)
 except Exception as e:raise HTTPException(400,'The public source could not be fetched: '+type(e).__name__)
@router.delete('/libraries/{id}')
async def delete_library(id:str,request:Request,forget_sources:bool,user=Depends(get_verified_user)):
 from open_webui.routers.knowledge import delete_knowledge_by_id
 from open_webui.internal.db import get_async_db
 await knowledge.owner_collection(id,user)
 with store.db() as c:
  source_ids=[r[0] for r in c.execute('SELECT DISTINCT r.source FROM revisions r JOIN publications p ON p.revision=r.id JOIN jobs j ON j.id=p.job WHERE j.kb=? AND j.owner=?',(id,user.id))]
  c.execute("UPDATE jobs SET status='cancelled',updated=? WHERE kb=? AND owner=?",(time.time(),id,user.id))
  c.execute("UPDATE research_watches SET remaining=0 WHERE owner=? AND latest IN (SELECT id FROM jobs WHERE kb=? AND owner=?)",(user.id,id,user.id))
 async with get_async_db() as db:await delete_knowledge_by_id(request,id,user=user,db=db)
 if forget_sources:
  for source in source_ids:
   try:store.forget(user.id,source)
   except ValueError:pass
 return {'deleted':True,'archived_sources_removed':forget_sources}

@router.get('/features')
async def feature_flags(user=Depends(get_verified_user)):
 return {k:store.enabled(k) for k in ('research','archive','regions')}


@router.get('/internal/checkpoints')
async def checkpoint_jobs(request:Request):
 worker_auth(request)
 with store.db() as c:return {r[0]:r[1] for r in c.execute('SELECT id,cycle FROM jobs')}


@router.post('/libraries/{id}/curate')
async def curate_library(id:str,request:Request,user=Depends(get_verified_user)):
 from . import quality
 await knowledge.owner_collection(id,user)
 with store.db() as c:
  if c.execute("SELECT 1 FROM jobs WHERE kb=? AND owner=? AND status IN ('running','queued')",(id,user.id)).fetchone():raise HTTPException(409,'Pause research before starting a manual library review.')
  row=c.execute('SELECT * FROM jobs WHERE kb=? AND owner=? ORDER BY updated DESC LIMIT 1',(id,user.id)).fetchone()
 if not row:raise HTTPException(404,'No research runs belong to this library.')
 return await quality.curate(request,user,dict(row))

@router.post('/internal/curate/{job_id}')
async def worker_curate(job_id:str,request:Request):
 from open_webui.models.users import Users
 worker_auth(request)
 job=store.get_job(job_id)
 if not job:raise HTTPException(404,'Research job not found.')
 user=await Users.get_user_by_id(job['owner'])
 if not user or user.role not in ('user','admin'):raise HTTPException(403,'Account unavailable')
 return await curate_library(job['kb'],request,user)

class WatchForm(BaseModel):
 runs:int=Field(ge=0,le=52,strict=True)
 interval_hours:int|None=Field(default=None,ge=1,le=8760,strict=True)
 duration_minutes:float|None=Field(default=None,gt=0,le=10080,allow_inf_nan=False)

async def owned_job(id,user):
 job=store.get_job(id,user.id)
 if not job:raise HTTPException(404,'Research job not found.')
 await require(user,'features.web_search')
 await require(user,'workspace.knowledge')
 await knowledge.owner_collection(job['kb'],user)
 return job

@router.get('/research/jobs/{id}/report')
async def job_report(id:str,user=Depends(get_verified_user)):
 await owned_job(id,user)
 try:return await asyncio.to_thread(research_log.report,id,user.id)
 except LookupError:raise HTTPException(404,'Research job not found.')

@router.post('/research/jobs/{id}/watch')
async def schedule(id:str,data:WatchForm,user=Depends(get_verified_user)):
 if data.runs:await owned_job(id,user)
 elif not store.get_job(id,user.id):raise HTTPException(404,'Research job not found.')
 try:return {'watch':research_log.configure(id,user.id,data.interval_hours,data.duration_minutes,data.runs)}
 except ValueError as exc:raise HTTPException(422,str(exc))
