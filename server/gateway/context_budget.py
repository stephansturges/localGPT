"""One bounded retry of rejected text-chat requests, without dropping context."""
import json
import httpx
from serving_stream import read_limit

async def budgeted_post(client, url, payload, headers, *, stream=False):
    async def send(body):
        timeout = httpx.Timeout(30, read=read_limit(payload.get('model'), stream))
        req = client.build_request('POST', url, json=body, headers=headers, timeout=timeout)
        return await client.send(req, stream=stream)

    response = await send(payload)
    if response.status_code != 400 or not url.endswith('/v1/chat/completions'):
        return response
    raw = await response.aread()
    try:
        error = json.loads(raw)['error']
        message = error.get('message', '')
    except (ValueError, KeyError, TypeError, AttributeError):
        return response
    if not isinstance(message, str) or "maximum context length" not in message or 'output tokens' not in message or error.get('param') not in ('input_tokens', 'input_text'):
        return response
    # Text-only recovery: multimodal tokenization needs separate validation.
    messages = payload.get('messages')
    def text_only(message):
        if not isinstance(message, dict):
            return False
        content = message.get('content')
        return isinstance(content, (str, type(None))) or (isinstance(content, list) and all(isinstance(p, dict) and p.get('type') == 'text' and isinstance(p.get('text'), str) for p in content))
    if not isinstance(messages, list) or not all(text_only(m) for m in messages):
        return response
    fields = [k for k in ('max_tokens', 'max_completion_tokens') if payload.get(k) is not None]
    if len(fields) != 1:
        return response
    field = fields[0]
    requested = payload[field]
    if type(requested) is not int or requested <= 0:
        return response
    # On this installed vLLM version, omitted output limits are resolved by
    # get_max_tokens() from the fully rendered generation prompt. A separate
    # /tokenize request is NOT authoritative for that generation path.
    # Only use this after an actual combined-context rejection, never to
    # increase the budget of an accepted request or truncate its input.
    if payload.get('truncate_prompt_tokens') is not None:
        return response
    adjusted = dict(payload)
    adjusted.pop('max_tokens', None)
    adjusted.pop('max_completion_tokens', None)
    await response.aclose()
    return await send(adjusted)
