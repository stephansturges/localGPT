"""Ground research answers before native streaming, history or notifications see them."""
import asyncio
import copy
import json
import logging
from functools import wraps

from starlette.responses import StreamingResponse

from . import grounding

MODELS = {'muse-glimmer-1.5-30b-abliterated', 'qwen4-35b-a3b', 'localgpt-deep-research'}
MAX_STREAM_BYTES = 4_000_000
FAILURE = ('I could not finish checking this answer against the source passages. '
           'The collected source documents have been preserved; please retry the question.')


def configure(request, owner, metadata, catalogs, documents, model, emitter=None):
    """Called only after native attachment access checks, never from client metadata."""
    from .documents import literal_sources
    identity = (owner, metadata.get('chat_id'), metadata.get('message_id'))
    state = getattr(request.state, 'localgpt_grounding', None)
    if state is None or state['identity'] != identity:
        state = {'identity': identity, 'sources': {}, 'emitter': emitter,
                 'research_model': (model or {}).get('id') == 'localgpt-deep-research'}
        request.state.localgpt_grounding = state
    for records in catalogs.values():
        for record in records:
            if record['evidence_kind'] != 'archived_source' or record['id'] not in documents:
                continue
            for source in literal_sources(documents[record['id']], record):
                if source['text']:
                    state['sources'][source['id']] = source


def remember_read(request, owner, revision_id):
    """Read only the revision actually fetched by this request's authenticated user."""
    from . import store
    state = getattr(request.state, 'localgpt_grounding', None)
    if not state or state['identity'][0] != owner or not (state['sources'] or state['research_model']):
        return
    source = store.read_revision(owner, revision_id, limit=2_000_000)
    state['sources'][source['id']] = {k: source[k] for k in ('id', 'url', 'title', 'text')}


async def status(state, description, done=False):
    emitter = state.get('emitter')
    if emitter:
        try:
            await emitter({'type': 'status', 'data': {'description': description, 'done': done,
                                                    'action': 'source_support_check'}})
        except Exception:
            logging.getLogger(__name__).debug('Research check status could not be delivered')


async def check_answer(request, user, state, content):
    await status(state, 'Checking claims against source passages')
    token = grounding.PROGRESS.set(lambda message: status(state, message))
    try:
        # Background research yields to the user; this is part of the user's
        # current answer and must not wait on the interactive queue it belongs to.
        body, report = await asyncio.wait_for(grounding.review_markdown(
            request, user, content, list(state['sources'].values()), background=False, topic=state.get('topic', '')), timeout=600)
        grounding.save_audit(user.id, None, None, 'chat', report,
                             chat_id=state['identity'][1], message_id=state['identity'][2])
        await status(state, 'Source checks complete', done=True)
        return body
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logging.getLogger(__name__).warning('Research answer withheld after check failure: %s', type(exc).__name__)
        await status(state, 'Source check incomplete', done=True)
        return FAILURE
    finally:
        grounding.PROGRESS.reset(token)


def decode_events(chunks):
    """SSE events can cross network chunks, UTF-8 boundaries and data lines."""
    raw = b''.join(c.encode() if isinstance(c, str) else c for c in chunks).decode('utf-8')
    events = []
    for frame in raw.replace('\r\n', '\n').replace('\r', '\n').split('\n\n'):
        data = '\n'.join(line[5:].lstrip(' ') for line in frame.splitlines() if line.startswith('data:'))
        if data and data != '[DONE]':
            events.append(json.loads(data))
    return events


def completion_parts(events):
    content = []; tool_calls = False; envelope = {}; usage = None
    for event in events:
        if not isinstance(event, dict):
            raise ValueError('Invalid provider event')
        if event.get('error'):
            raise ValueError('Provider reported a stream error')
        envelope.update({k: event[k] for k in ('id', 'model', 'created', 'system_fingerprint') if k in event})
        if event.get('usage'):
            usage = event['usage']
        for choice in event.get('choices', []):
            if choice.get('index', 0) != 0:
                raise ValueError('Multiple research completions are not supported')
            delta = choice.get('delta') or choice.get('message') or {}
            tool_calls = tool_calls or bool(delta.get('tool_calls') or delta.get('function_call'))
            value = delta.get('content')
            if value:
                if not isinstance(value, str):
                    raise ValueError('Unexpected research content type')
                content.append(value)
    return ''.join(content), tool_calls, envelope, usage


def frame(value):
    return 'data: ' + json.dumps(value, ensure_ascii=False) + '\n\n'


async def checked_stream(iterator, request, user, state):
    chunks = []; size = 0; envelope = {}; usage = None
    try:
        async for chunk in iterator:
            size += len(chunk.encode() if isinstance(chunk, str) else chunk)
            if size > MAX_STREAM_BYTES:
                raise ValueError('Research stream exceeds bounded buffer')
            chunks.append(chunk)
        events = decode_events(chunks)
        content, tool_calls, envelope, usage = completion_parts(events)
        if tool_calls or not content:
            for chunk in chunks:
                yield chunk
            return
        content = await check_answer(request, user, state, content)
    except asyncio.CancelledError:
        raise
    except Exception as exc:
        logging.getLogger(__name__).warning('Research stream withheld: %s', type(exc).__name__)
        content = FAILURE
    finally:
        close = getattr(iterator, 'aclose', None)
        if close:
            await close()
    # Emit only the checked final content. Tool-call rounds retain their native
    # messages, IDs and ordering so the existing tool loop remains authoritative.
    envelope = {**envelope, 'object': 'chat.completion.chunk'}
    yield frame({**envelope, 'choices': [{'index': 0, 'delta': {'role': 'assistant', 'content': content}, 'finish_reason': None}]})
    yield frame({**envelope, 'choices': [{'index': 0, 'delta': {}, 'finish_reason': 'stop'}], **({'usage': usage} if usage else {})})
    yield 'data: [DONE]\n\n'


def wrap_provider(original):
    @wraps(original)
    async def guarded(request, form_data, user, **kwargs):
        from .compaction import _SUMMARY_CALL
        state = getattr(request.state, 'localgpt_grounding', None)
        metadata = form_data.get('metadata') or {}
        if state and state['identity'][0] == user.id and not state.get('topic') and not metadata.get('task') and not _SUMMARY_CALL.get():
            content = next((m.get('content') for m in reversed(form_data.get('messages', [])) if m.get('role') == 'user'), '')
            if isinstance(content, list):
                content = '\n'.join(p.get('text', '') for p in content if isinstance(p, dict) and p.get('type') == 'text')
            if isinstance(content, str):state['topic'] = content[:1500]
        scoped = (grounding.enabled(user.id) and state and state['identity'][0] == user.id and state['sources']
                  and form_data.get('model') in MODELS and not metadata.get('task') and not _SUMMARY_CALL.get())
        response = await original(request=request, form_data=form_data, user=user, **kwargs)
        if not scoped:
            return response
        if isinstance(response, StreamingResponse):
            if response.status_code >= 400:
                return response
            headers = {k: v for k, v in response.headers.items() if k.lower() not in ('content-length', 'content-encoding')}
            return StreamingResponse(checked_stream(response.body_iterator, request, user, state),
                                     status_code=response.status_code, headers=headers, background=response.background)
        if isinstance(response, dict) and response.get('choices') and not response.get('error'):
            content, tools, _, _ = completion_parts([response])
            if content and not tools:
                response = copy.deepcopy(response)
                response['choices'][0]['message']['content'] = await check_answer(request, user, state, content)
                for field in ('reasoning', 'reasoning_content'):
                    response['choices'][0]['message'].pop(field, None)
                response['choices'][0].pop('logprobs', None)
        return response
    return guarded


def install():
    import open_webui.utils.chat as chat
    if not getattr(chat.generate_openai_chat_completion, '_localgpt_grounding', False):
        wrapped = wrap_provider(chat.generate_openai_chat_completion)
        wrapped._localgpt_grounding = True
        chat.generate_openai_chat_completion = wrapped
