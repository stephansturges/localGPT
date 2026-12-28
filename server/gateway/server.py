"""Single-model, loopback-only Glimmer gateway with UI priority."""
import asyncio
import anyio
from contextlib import asynccontextmanager, aclosing
from serving_stream import relay, upstream_bytes, wait_admission
import hmac
import ipaddress
import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
import httpx
import uvicorn

from context_budget import budgeted_post
from serving_limits import context_for
from scheduler import Scheduler, QueueFull, RetryTicketError
from priority import interruptible, Preempted, fingerprint, preempt_error, retry_headers
from disconnect import await_connected, ClientDisconnected
from media_policy import validate_media

from runtime_paths import read_key
from serving_limits import DEFAULT_MODEL as DEFAULT

KEY = read_key("gateway")
UPSTREAM = 'http://127.0.0.1:18021'
queue = Scheduler(active=1)


def resolve(payload,path):
    if payload.get('model') not in (None, '', DEFAULT):
        raise HTTPException(404, 'Unknown model. Use GET /v1/models.')
    payload['model'] = DEFAULT
    return DEFAULT, path


@asynccontextmanager
async def lifespan(app):
    app.state.client = httpx.AsyncClient(timeout=httpx.Timeout(30, read=None), trust_env=False)
    app.state.models_catalog = {'object': 'list', 'data': [{'id': DEFAULT,
        'object': 'model', 'owned_by': 'llama.cpp', 'max_model_len': context_for(DEFAULT)}]}
    async def reaper():
        while True:
            await asyncio.sleep(5)
            await queue.expire()
    task = asyncio.create_task(reaper())
    try:
        yield
    finally:
        task.cancel()
        await app.state.client.aclose()

app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


def authenticate(request):
    if not request.client or not ipaddress.ip_address(request.client.host).is_loopback:
        raise HTTPException(404, 'Not found')
    header = request.headers.get('authorization', '')
    if not hmac.compare_digest(header.encode(), ('Bearer ' + KEY).encode()):
        raise HTTPException(401, 'Local service authentication required')


internal = authenticate


@app.get('/internal/queue')
async def summary(request: Request):
    internal(request)
    state = await queue.summary()
    state['active_model'] = DEFAULT
    return state


@app.post('/internal/queue/tickets')
async def reserve(request: Request, background: bool = False, priority: str = 'api'):
    internal(request)
    if priority not in ('ui', 'api'):
        raise HTTPException(400, 'Unknown priority')
    try:
        return await queue.create(background=background, priority=priority)
    except QueueFull:
        raise HTTPException(429, 'The model queue is full. Please try again shortly.', headers={'Retry-After': '3'})

@app.get('/internal/queue/tickets/{identifier}')
async def ticket_status(identifier: str, request: Request):
    internal(request)
    try:
        return await queue.status(identifier)
    except KeyError:
        raise HTTPException(410, 'Queue ticket expired or canceled')

@app.delete('/internal/queue/tickets/{identifier}')
async def cancel(identifier: str, request: Request):
    internal(request)
    await queue.release(identifier, cancel_only=True)
    return {'canceled': True}

@app.get('/health')
async def health(request: Request):
    try:
        response = await request.app.state.client.get(UPSTREAM + '/health', timeout=5)
        return Response(status_code=response.status_code)
    except httpx.HTTPError:
        return Response(status_code=503)

@app.get('/v1/models')
async def models(request: Request):
    authenticate(request)
    return request.app.state.models_catalog


async def admitted(identifier, request):
    while True:
        authenticate(request)
        status = await queue.status(identifier)
        if status['state'] == 'reserved':
            return
        if await request.is_disconnected():
            raise asyncio.CancelledError()
        await wait_admission(queue, identifier, .2)

async def begin(request, payload):
    background = bool(payload.pop('_local_ai_background',False))
    priority = payload.pop('_local_ai_priority', 'api')
    if priority not in ('ui', 'api'):
        raise HTTPException(400, 'Unknown priority')
    owner = payload.pop('_local_ai_owner', '')
    identifier = payload.pop('_local_ai_queue_ticket', None)
    retry = request.headers.get('x-localgpt-retry-ticket')
    if retry:
        if identifier or not owner:
            raise RetryTicketError('retry_ticket_unavailable')
        return (await queue.retry(retry, owner, request.state.fingerprint))['id']
    if identifier:
        try:
            if (await queue.status(identifier))['state'] != 'reserved':
                raise KeyError(identifier)
        except KeyError:
            raise HTTPException(410, 'Queue ticket expired or canceled')
    else:
        try:
            identifier = (await queue.create(background=background, priority=priority,
                          owner=owner, fingerprint=request.state.fingerprint))['id']
        except QueueFull:
            raise HTTPException(429, 'The model queue is full. Please try again shortly.', headers={'Retry-After': '3'})
    return identifier

def glimmer_options(payload):
    options = payload.get('chat_template_kwargs') or {}
    if isinstance(options, dict) and options.get('enable_thinking') is False:
        payload.setdefault('reasoning_effort', 'low')
    if payload.get('reasoning_effort') in ('off','none','minimal'):
        payload['reasoning_effort'] = 'low'
    budget = payload.pop('thinking_token_budget', None)
    if type(budget) is int and budget >= 0:
        payload.setdefault('reasoning_budget', budget)

@app.post('/internal/tokenizer/{operation}')
async def tokenizer(operation: str, request: Request):
    internal(request)
    if operation not in ('tokenize', 'detokenize'):
        raise HTTPException(404)
    payload = await request.json()
    reserved = payload.pop('_local_ai_queue_ticket', None)
    target, _ = resolve(payload, '/v1/chat/completions')
    client = request.app.state.client
    headers = {'Authorization': 'Bearer ' + KEY}
    async def measure():
        path = operation
        data = payload
        if target == DEFAULT:
            if operation == 'detokenize':
                data = {'tokens': payload['tokens']}
            elif 'messages' in payload:
                path = 'v1/chat/completions/input_tokens'
                validate_media(payload)
                glimmer_options(data)
            else:
                data = {'content': payload['prompt'], 'add_special': False, 'parse_special': False}
        r = await client.post(UPSTREAM + '/' + path, headers=headers, json=data, timeout=90)
        if r.is_error or target != DEFAULT:
            return Response(r.content, status_code=r.status_code, media_type='application/json')
        result = r.json()
        if path == 'detokenize':
            return {'prompt':result['content']}
        if path == 'tokenize':
            return {'tokens':result['tokens'], 'count':len(result['tokens'])}
        return {'count':result['input_tokens']}
    # A model switch requires an admitted slot. Reuse an existing WebUI
    # reservation when present, and never reserve a second slot inside it.
    temporary = None
    try:
        if reserved:
            if (await queue.status(reserved))['state'] != 'reserved':
                raise HTTPException(410, 'Expired queue reservation')
        else:
            temporary = (await queue.create(priority='api'))['id']
            await admitted(temporary, request)
            await queue.start(temporary)
        return await measure()
    except QueueFull:
        raise HTTPException(429, 'Queue full')
    except KeyError:
        raise HTTPException(410, 'Invalid tokenizer request or expired reservation')
    except httpx.HTTPError:
        raise HTTPException(503, 'Tokenizer is unavailable')
    except ValueError as e:
        raise HTTPException(400, str(e))
    finally:
        if temporary:
            with anyio.CancelScope(shield=True):
                await queue.release(temporary)


@app.post('/v1/chat/completions')
@app.post('/v1/completions')
@app.post('/v1/responses')
async def completion(request: Request):
    authenticate(request)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 16 * 1024 * 1024:
            raise HTTPException(413, 'Request too large')
    try:
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError()
    except (ValueError, json.JSONDecodeError):
        raise HTTPException(400, 'Expected a JSON object')
    request.state.fingerprint = fingerprint(request.url.path, payload)
    target, upstream_path = resolve(payload, request.url.path)
    if target == DEFAULT:
        glimmer_options(payload)
    try:
        validate_media(payload)
    except ValueError as error:
        ticket = payload.get('_local_ai_queue_ticket')
        # authenticate() already requires loopback and the service key.
        if isinstance(ticket, str) and ticket:
            await queue.release(ticket, cancel_only=True)
        raise HTTPException(400, str(error)) from None
    try:
        identifier = await begin(request, payload)
    except RetryTicketError as error:
        return JSONResponse({'error': {'code': error.code, 'message':
            'Retry ticket unavailable, expired, already in use, or request body/endpoint changed. '
            'Use the same key workspace and original request. A new request without the header gets a new queue position.'}}, status_code=409)
    signal = queue.tickets[identifier].preempt
    url = UPSTREAM + upstream_path
    headers = {'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json'}
    client = request.app.state.client

    if not payload.get('stream'):
        try:
            await admitted(identifier, request)
            await queue.start(identifier)
            response = await await_connected(request, interruptible(budgeted_post(client, url, payload, headers), signal))
            return Response(response.content, status_code=response.status_code, media_type='application/json')
        except Preempted:
            await queue.park(identifier)
            return JSONResponse(preempt_error(identifier), status_code=503, headers=retry_headers(identifier))
        except ClientDisconnected:
            return Response(status_code=499)
        except KeyError:
            return JSONResponse({'error': {'code': 'queue_ticket_expired', 'message':
                'Queue wait exceeded its time limit. Submit a new request.'}}, status_code=410)
        except httpx.ReadTimeout:
            return JSONResponse({'error': {'message': 'The model stopped responding. No automatic replay was attempted.', 'code': 504}}, status_code=504)
        except httpx.HTTPError:
            return JSONResponse({'error': {'message': 'The model server is unavailable'}}, status_code=503)
        finally:
            with anyio.CancelScope(shield=True):
                await queue.release(identifier)

    async def stream():
        parked = False
        try:
            while True:
                authenticate(request)
                status = await queue.status(identifier)
                if status['state'] == 'reserved':
                    break
                # Standard SSE comments keep queued API streams alive without changing completions.
                yield f": queued position={status['position']}\n\n".encode()
                for _ in range(30):
                    authenticate(request)
                    if (await queue.status(identifier))['state'] == 'reserved':
                        break
                    if await request.is_disconnected():
                        return
                    await wait_admission(queue, identifier, .5)
            authenticate(request)
            await queue.start(identifier)
            # StreamingResponse already watches disconnects and cancels this
            # generator. A second receive consumer races its disconnect watcher.
            async with aclosing(relay(upstream_bytes(client, url, payload, headers), signal)) as chunks:
                async for chunk in chunks:
                    yield chunk
        except Preempted:
            await queue.park(identifier)
            parked = True
            yield ('data: ' + json.dumps(preempt_error(identifier)) + '\n\ndata: [DONE]\n\n').encode()
        except ClientDisconnected:
            return
        except HTTPException as error:
            yield ('data: ' + json.dumps({'error': {'message': error.detail, 'code': error.status_code}}) + '\n\ndata: [DONE]\n\n').encode()
        except httpx.ReadTimeout:
            yield b'data: {"error":{"message":"The model stopped responding. No automatic replay was attempted.","code":504}}\n\ndata: [DONE]\n\n'
        except (KeyError, httpx.HTTPError) as error:
            message = 'Queue ticket expired' if isinstance(error, KeyError) else 'The model server is unavailable'
            yield ('data: ' + json.dumps({'error': {'message': message}}) + '\n\ndata: [DONE]\n\n').encode()
        finally:
            # StreamingResponse cancels its task group on disconnect. Cleanup
            # must leave that cancellation scope or a running ticket leaks and
            # blocks the entire single-slot queue after the model has gone idle.
            with anyio.CancelScope(shield=True):
                if not parked:
                    await queue.release(identifier)
    return StreamingResponse(stream(), media_type='text/event-stream',
                             headers={'Cache-Control': 'no-cache', 'X-Accel-Buffering': 'no',
                                      **({'X-LocalGPT-Retry-Ticket': identifier} if queue.tickets[identifier].owner else {})})


if __name__ == '__main__':
    uvicorn.run(app,host='127.0.0.1',port=18022,proxy_headers=False,access_log=False)
