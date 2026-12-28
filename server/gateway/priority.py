"""Cancel inference cooperatively, then report a replayable UI-priority error."""
import asyncio
import hashlib
import json

import anyio


class Preempted(Exception):
    pass


def fingerprint(path, payload):
    clean = {k: v for k, v in payload.items() if not k.startswith('_local_ai_')}
    return hashlib.sha256((path + '\n' + json.dumps(clean, sort_keys=True,
                           separators=(',', ':'), ensure_ascii=False)).encode()).hexdigest()


async def interruptible(operation, signal):
    work = asyncio.ensure_future(operation)
    monitor = asyncio.create_task(signal.wait())
    try:
        done, _ = await asyncio.wait((work, monitor), return_when=asyncio.FIRST_COMPLETED)
        # An already completed answer need not be discarded.
        if work in done:
            return await work
        raise Preempted()
    finally:
        for task in (work, monitor):
            if not task.done():
                task.cancel()
        with anyio.CancelScope(shield=True):
            await asyncio.gather(work, monitor, return_exceptions=True)


def preempt_error(identifier):
    return {'error': {
        'type': 'server_busy', 'code': 'ui_priority_preempted',
        'message': 'Generation interrupted for a web UI request. Discard partial output. '
                   'Retry the same endpoint and JSON body with X-LocalGPT-Retry-Ticket '
                   'to retain your original order among waiting API requests.',
        'retry_ticket': identifier, 'retry_after': 2, 'retry_expires_in': 600}}


def retry_headers(identifier):
    return {'Retry-After': '2', 'X-LocalGPT-Retry-Ticket': identifier}
