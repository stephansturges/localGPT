"""Tie a non-streaming upstream request to its HTTP caller lifetime."""
import asyncio
class ClientDisconnected(Exception):pass
async def await_connected(request,operation):
 async def watch():
  # Starlette's is_disconnected() intentionally catches cancellation around
  # receive(). If our own cancellation arrives there, it can also be swallowed.
  # Honour the task's cancellation count before looping, or cleanup waits forever
  # after an otherwise completed upstream request and retains its FIFO slot.
  while True:
   if asyncio.current_task().cancelling():raise asyncio.CancelledError()
   gone=await request.is_disconnected()
   if asyncio.current_task().cancelling():raise asyncio.CancelledError()
   if gone:return
   await asyncio.sleep(.1)
 work=asyncio.ensure_future(operation);monitor=asyncio.create_task(watch())
 try:
  done,_=await asyncio.wait((work,monitor),return_when=asyncio.FIRST_COMPLETED)
  if work in done:return await work
  await monitor
  raise ClientDisconnected()
 finally:
  for task in (work,monitor):
   if not task.done():task.cancel()
  await asyncio.gather(work,monitor,return_exceptions=True)
