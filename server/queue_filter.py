"""
title: Local AI shared queue
description: Show waiting status with web UI priority over API generation.
version: 1.2.0
"""
import asyncio
import anyio
from functools import cache
from pathlib import Path
from runtime_paths import STATE
import time
import httpx

@cache
def _gateway_ssl_context():
    # HTTPX loads the CA bundle even for loopback HTTP. Only share its TLS defaults.
    return httpx.create_ssl_context(trust_env=False)

class Filter:
    async def request(self, body: dict, __event_emitter__=None, __request__=None) -> dict:
        key = (STATE / 'gateway/api_key.txt').read_text().strip()
        headers = {'Authorization': 'Bearer ' + key}
        base = 'http://127.0.0.1:18022/internal/queue/tickets'
        identifier = None
        deadline = time.monotonic() + 1800
        try:
            async with httpx.AsyncClient(headers=headers, timeout=10, trust_env=False,
                                         verify=_gateway_ssl_context()) as client:
                full_notified = False
                while True:
                    response = await client.post(base + '?priority=ui')
                    if response.status_code != 429:
                        response.raise_for_status()
                        break
                    if not full_notified and __event_emitter__:
                        await __event_emitter__({'type': 'status', 'data': {
                            'description': 'The model queue is full. Your message is saved; waiting for a place.',
                            'done': False, 'hidden': False, 'action': 'local_ai_queue'}})
                        full_notified = True
                    if time.monotonic() >= deadline:
                        raise TimeoutError('The model queue stayed full. Your message is saved in chat; retry when ready.')
                    try:
                        delay = min(10, max(1, float(response.headers.get('Retry-After', '3'))))
                    except ValueError:
                        delay = 3
                    await asyncio.sleep(min(delay, max(0, deadline - time.monotonic())))
                status = response.json()
                identifier = status['id']
                previous = None
                waited = full_notified
                poll_interval = .1
                while status['state'] == 'waiting':
                    waited = True
                    if status['position'] != previous and __event_emitter__:
                        await __event_emitter__({'type': 'status', 'data': {
                            'description': f"Waiting for the model. Queue position: {status['position']}.",
                            'done': False, 'hidden': False, 'action': 'local_ai_queue'}})
                        previous = status['position']
                    if time.monotonic() > deadline:
                        raise TimeoutError('The model queue timed out. Please try again.')
                    # Saved chats run in WebUI background tasks after the initiating
                    # HTTP response completes. That HTTP disconnect is normal; Stop
                    # cancels the task, which our BaseException cleanup handles.
                    await asyncio.sleep(poll_interval)
                    poll_interval = min(.5, poll_interval * 2)
                    response = await client.get(base + '/' + identifier)
                    response.raise_for_status()
                    status = response.json()
                if status['state'] != 'reserved':
                    raise RuntimeError('Queue reservation is no longer available')
                if waited and __event_emitter__:
                    await __event_emitter__({'type': 'status', 'data': {
                        'description': 'Your turn — generating a response.',
                        'done': True, 'hidden': False, 'action': 'local_ai_queue'}})
                body['_local_ai_queue_ticket'] = identifier
                return body
        except BaseException:
            if identifier:
                with anyio.CancelScope(shield=True):
                    async with httpx.AsyncClient(headers=headers, timeout=5, trust_env=False,
                                                 verify=_gateway_ssl_context()) as cleanup:
                        try:
                            await cleanup.delete(base + '/' + identifier)
                        except httpx.HTTPError:
                            pass  # The bounded reservation also expires on the gateway.
            raise
