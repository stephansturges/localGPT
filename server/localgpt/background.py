"""Hold background admission for the actual HTTP research execution lifetime."""
import asyncio,time
from background_admission import lease,Busy
_inflight=set()
async def run_step(request,job,user,*,store,research):
 key=(job['id'],job['lease'])
 if key in _inflight:return research.public_job(store.get_job(job['id']))
 _inflight.add(key)
 try:return await _run_step(request,job,user,store=store,research=research)
 finally:_inflight.discard(key)

async def _run_step(request,job,user,*,store,research):
 guard=lease()
 pending=asyncio.create_task(asyncio.to_thread(guard.__enter__))
 try:
  try:await asyncio.shield(pending)
  except asyncio.CancelledError:
   # Cleanup belongs to the acquisition task, not the cancelled caller.
   # A second cancellation must not cancel the thread's future and lose its fd.
   def release_when_acquired(task):
    try:task.result()
    except BaseException:pass
    else:guard.__exit__(None,None,None)
   pending.add_done_callback(release_when_acquired)
   raise
 except Busy:
  # No research work was started. Yield the claim without consuming budget,
  # advancing its cycle or marking a lack of new evidence.
  with store.db() as c:
   c.execute("UPDATE jobs SET status=CASE WHEN status='running' THEN 'queued' ELSE status END,lease=NULL,lease_until=0,updated=? WHERE id=? AND lease=?",(time.time(),job['id'],job['lease']))
  return research.public_job(store.get_job(job['id']))
 try:return await research.step(request,job,user)
 finally:guard.__exit__(None,None,None)
