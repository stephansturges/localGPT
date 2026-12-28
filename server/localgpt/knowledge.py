"""Native collections with explicit attachment scope and durable publications."""
import io,json,asyncio
from fastapi import HTTPException,UploadFile
from starlette.datastructures import Headers
from . import retrieval_dates,store

async def owner_collection(kb,user):
 from open_webui.models.knowledge import Knowledges
 item=await Knowledges.get_knowledge_by_id(kb)
 if not item or item.user_id!=user.id:raise HTTPException(403,'Only the library owner can extend this collection.')
 return item
async def publish(request,user,kb,name,body,metadata):
 from open_webui.routers.files import upload_file_handler
 from open_webui.routers.knowledge import add_file_to_knowledge_by_id,KnowledgeFileIdForm
 from open_webui.internal.db import get_async_db
 await owner_collection(kb,user)
 from open_webui.models.files import File,FileModel
 from sqlalchemy import select
 async with get_async_db() as lookup:
  row=(await lookup.execute(select(File).where(File.user_id==user.id,File.filename==name).limit(1))).scalars().first()
  existing=FileModel.model_validate(row) if row else None
 f=UploadFile(io.BytesIO(body.encode()),filename=name,headers=Headers({'content-type':'text/markdown'}))
 if existing:
  id=existing.id
  if not (existing.data or {}).get('content'):
   from open_webui.routers.retrieval import process_file,ProcessFileForm
   await process_file(request,ProcessFileForm(file_id=id),user=user,db=None)
 else:
  item=await upload_file_handler(request,file=f,metadata=metadata,process=True,process_in_background=False,user=user,background_tasks=None,db=None)
  id=item['id'] if isinstance(item,dict) else item.id
 from .vectors import copy_file
 from open_webui.models.knowledge import Knowledges
 if await copy_file(id,kb):
  if not await Knowledges.has_file(knowledge_id=kb,file_id=id):
   async with get_async_db() as db:await Knowledges.add_file_to_knowledge_by_id(knowledge_id=kb,file_id=id,user_id=user.id,db=db)
   from open_webui.events import EVENTS,publish_event
   await publish_event(request,EVENTS.KNOWLEDGE_FILE_ADDED,actor=user,subject_id=id,data={'knowledge_id':kb,'directory_id':None})
 else:
  async with get_async_db() as db:await add_file_to_knowledge_by_id(request,kb,KnowledgeFileIdForm(file_id=id),user=user,db=db)
 return id
_source_locks={}
async def publish_sources(request,user,job):
 lock=_source_locks.setdefault((user.id,job['kb']),asyncio.Lock())
 async with lock:return await _publish_sources(request,user,job)

async def _publish_sources(request,user,job):
 from open_webui.models.knowledge import Knowledges
 from . import source_bundles
 from .documents import source_filename
 await owner_collection(job['kb'],user)
 # Only active reviewed publications in this owner's library can join a group.
 with store.db() as c:rows=[dict(r) for r in c.execute("""SELECT p.*,r.text,r.fetched,r.headers,s.url,s.title
  FROM publications p JOIN jobs j ON j.id=p.job JOIN revisions r ON p.revision=r.id
  JOIN sources s ON r.source=s.id WHERE j.kb=? AND j.owner=? AND s.owner=?
  AND p.status IN ('pending','published')""",(job['kb'],user.id,user.id))]
 with store.db() as c:c.execute('CREATE TABLE IF NOT EXISTS publication_detachments(owner TEXT,kb TEXT,file_id TEXT,PRIMARY KEY(owner,kb,file_id))')
 existing=await Knowledges.get_files_by_id(job['kb'])
 for group in source_bundles.groups(rows):
  revisions={row['revision'] for row in group}
  references=[row for row in rows if row['revision'] in revisions]
  if len(group)>1:
   marker,body,metadata=source_bundles.render(group)
   found=next((f for f in existing if f.filename==marker),None)
  else:
   row=group[0];marker=source_filename(row['revision'],row['title'])
   found=next((f for f in existing if f.filename in ('source-'+row['revision']+'.md',marker)),None)
   body=f"# {row['title']}\n\nOriginal source: {row['url']}\nRetrieved: {retrieval_dates.utc(row['fetched'])}\nSource revision: {row['revision']}\n\n{row['text']}"
   metadata={'source_url':row['url'],'source_revision':row['revision'],'research_job':job['id']}
  id=found.id if found else await publish(request,user,job['kb'],marker,body,metadata)
  # Attach replacement first. A crash before this commit recovers by filename.
  with store.db() as c:
   for row in references:
    if row['file_id'] and row['file_id']!=id:c.execute('INSERT OR IGNORE INTO publication_detachments VALUES(?,?,?)',(user.id,job['kb'],row['file_id']))
   for row in references:
    c.execute("UPDATE publications SET file_id=?,status='published' WHERE job=? AND revision=? AND status IN ('pending','published')",(id,row['job'],row['revision']))
 with store.db() as c:obsolete=[r[0] for r in c.execute('SELECT file_id FROM publication_detachments WHERE owner=? AND kb=?',(user.id,job['kb']))]
 for old in obsolete:
  if await detach_if_unused(request,user,job['kb'],old):
   with store.db() as c:c.execute('DELETE FROM publication_detachments WHERE owner=? AND kb=? AND file_id=?',(user.id,job['kb'],old))

async def detach_if_unused(request,user,kb,file_id):
 # One grouped file can be referenced by several revisions/jobs. Quarantining
 # one revision must not detach a still-active source for another publication.
 with store.db() as c:
  active=c.execute("""SELECT 1 FROM publications p JOIN jobs j ON j.id=p.job
   WHERE j.kb=? AND j.owner=? AND p.file_id=? AND p.status IN ('pending','published') LIMIT 1""",(kb,user.id,file_id)).fetchone()
 if not active:
  from .quality import detach
  await detach(request,user,kb,file_id)
  return True
 return False
async def publish_findings(request,user,job):
 # Per-cycle notes are deliberately not indexed as competing knowledge documents.
 return
