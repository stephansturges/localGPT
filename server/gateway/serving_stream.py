"""Model queue wakeups and streaming. No request or response content is retained."""
import asyncio
import json
import anyio
from priority import Preempted

# A stalled stream must eventually yield the single model slot. The read
# timeout is per upstream read, not a limit on the length of an active stream.
def read_limit(model, stream):
    if not stream:
        return 3600.
    return 600. if model == 'muse-glimmer-1.5-30b-abliterated' else 1800.

async def wait_admission(queue, identifier, interval):
    # The scheduler sets the event on admission, cancellation and expiry.
    # Retain timed wakeups for auth, client disconnect and status updates.
    ticket = queue.tickets.get(identifier)
    if ticket is None:
        raise KeyError(identifier)
    try:
        await asyncio.wait_for(ticket.event.wait(), interval)
    except asyncio.TimeoutError:
        pass

async def upstream_bytes(client, url, payload, headers):
    from context_budget import budgeted_post
    upstream = await budgeted_post(client, url, payload, headers, stream=True)
    try:
        if upstream.status_code != 200:
            error = (await upstream.aread()).decode(errors='replace')[:2000]
            yield ('data: ' + json.dumps({'error': {'message': error,
                'code': upstream.status_code}}) + '\n\ndata: [DONE]\n\n').encode()
        else:
            async for chunk in upstream.aiter_raw():
                yield chunk
    finally:
        with anyio.CancelScope(shield=True):
            await upstream.aclose()

async def relay(source, signal, heartbeat=10.):
    """Keep long prefills alive without inventing tokens or buffering output."""
    interrupted = asyncio.create_task(signal.wait())
    pending = None
    first_byte = True
    try:
        while True:
            pending = asyncio.create_task(anext(source))
            while True:
                ready, _ = await asyncio.wait((interrupted, pending), timeout=heartbeat,
                                              return_when=asyncio.FIRST_COMPLETED)
                if pending in ready:
                    try:
                        chunk = pending.result()
                    except StopAsyncIteration:
                        return
                    pending = None
                    first_byte = False
                    yield chunk
                    break
                if interrupted in ready:
                    raise Preempted()
                # The upstream may split an SSE frame or UTF-8 code point
                # across arbitrary HTTP chunks. Never splice in a comment.
                if first_byte:
                    yield b': waiting for model output\n\n'
    finally:
        # A downstream disconnect or UI preemption must close the response
        # before admitting the next client, including during header wait.
        with anyio.CancelScope(shield=True):
            tasks = [interrupted] + ([pending] if pending is not None else [])
            for task in tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            await source.aclose()
