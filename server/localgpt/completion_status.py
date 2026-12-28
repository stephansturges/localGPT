"""Keep native chat from silently presenting a length-limited response as complete."""
import copy
import json
import re

from starlette.responses import StreamingResponse

INCOMPLETE = '\n\n*This response is incomplete because it reached the output limit.*'
SEPARATOR = re.compile(br'\r\n\r\n|\n\n|\r\r')
MAX_FRAME_BYTES = 2_000_000


async def annotate_stream(iterator):
    """Pass SSE frames through unchanged, inserting one notice before length finish."""
    buffer = b''
    tool_calls = False
    notified = False
    try:
        async for chunk in iterator:
            buffer += chunk.encode('utf-8') if isinstance(chunk, str) else chunk
            while True:
                boundary = SEPARATOR.search(buffer)
                if not boundary:
                    break
                if boundary.end() > MAX_FRAME_BYTES:
                    raise ValueError('Provider stream frame exceeds the supported size')
                frame, buffer = buffer[:boundary.end()], buffer[boundary.end():]
                data = '\n'.join(line[5:].lstrip(' ') for line in frame.decode('utf-8').splitlines()
                                 if line.startswith('data:'))
                try:
                    event = json.loads(data) if data and data != '[DONE]' else None
                except (ValueError, TypeError):
                    event = None  # Let the native consumer handle malformed provider data.
                if isinstance(event, dict):
                    choices = event.get('choices') or []
                    primary = [c for c in choices if isinstance(c, dict) and c.get('index', 0) == 0]
                    for choice in primary:
                        delta = choice.get('delta') or {}
                        tool_calls = tool_calls or bool(delta.get('tool_calls') or delta.get('function_call'))
                    if not tool_calls and not notified and any(c.get('finish_reason') == 'length' for c in primary):
                        # Some providers put the last content delta in the same
                        # frame as finish_reason. Deliver that text first so the
                        # notice cannot appear in the middle of the last phrase.
                        ending = copy.deepcopy(event)
                        pending = [c for c in primary if c.get('finish_reason') == 'length' and c.get('delta')]
                        if pending:
                            fragment = {k: v for k, v in event.items() if k not in ('choices', 'usage')}
                            fragment['choices'] = [{**c, 'finish_reason': None} for c in pending]
                            yield ('data: ' + json.dumps(fragment) + '\n\n').encode('utf-8')
                            for choice in ending['choices']:
                                if choice.get('index', 0) == 0 and choice.get('finish_reason') == 'length':
                                    choice['delta'] = {}
                            frame = ('data: ' + json.dumps(ending) + '\n\n').encode('utf-8')
                        notice = {k: event[k] for k in ('id', 'object', 'created', 'model', 'system_fingerprint') if k in event}
                        notice['choices'] = [{'index': 0, 'delta': {'content': INCOMPLETE}, 'finish_reason': None}]
                        yield ('data: ' + json.dumps(notice) + '\n\n').encode('utf-8')
                        notified = True
                yield frame
            if len(buffer) > MAX_FRAME_BYTES:
                raise ValueError('Provider stream frame exceeds the supported size')
        if buffer:
            yield buffer
    finally:
        close = getattr(iterator, 'aclose', None)
        if close:
            await close()


def annotate_response(response, body):
    metadata = body.get('metadata') or {}
    # Internal structured replies and API callers retain their original finish
    # metadata. The notice belongs only to the native, user-facing chat stream.
    if metadata.get('task') or not metadata.get('chat_id') or body.get('response_format'):
        return response
    if not isinstance(response, StreamingResponse) or response.status_code >= 400:
        return response
    headers = {k: v for k, v in response.headers.items() if k.lower() not in ('content-length', 'content-encoding')}
    return StreamingResponse(annotate_stream(response.body_iterator), status_code=response.status_code,
                             headers=headers, background=response.background)
