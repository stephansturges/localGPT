"""Use the resolved Qwen token budget for native tool-turn compaction decisions."""
import copy
import asyncio
from contextvars import ContextVar
from functools import wraps
import logging
from serving_limits import context_for, checkpoint_for

LOCAL_MODELS = {'muse-glimmer-1.5-30b-abliterated', 'qwen4-35b-a3b', 'localgpt-deep-research'}
CONTEXT = context_for()
MARGIN = 512
RENDER_FIELDS = ('model', 'tools', 'tool_choice', 'chat_template_kwargs', 'chat_template',
                 'continue_final_message', 'max_tokens', 'max_completion_tokens')
_MEASURED = ContextVar('localgpt_measured_compaction', default=None)
log = logging.getLogger(__name__)


def turn_key(model, metadata):
    if model not in LOCAL_MODELS or not metadata.get('chat_id') or not metadata.get('message_id') or metadata.get('task'):
        return None
    return model, metadata['chat_id'], metadata['message_id']


def remember(request, body):
    key = turn_key(body.get('model'), body.get('metadata') or {})
    if key is not None:
        # Do not retain messages twice, credentials or callable tool objects.
        # This is captured before fitting can reduce a requested output limit.
        request.state._localgpt_compaction_input = (key, copy.deepcopy(
            {field: body[field] for field in RENDER_FIELDS if field in body}))


def compatible_tools(cached, metadata):
    tools = cached.get('tools') or []
    if any(tool.get('type') != 'function' or not isinstance(tool.get('function'), dict) for tool in tools):
        return False
    schemas = {tool['function'].get('name'): tool['function'] for tool in tools}
    available = metadata.get('tools')
    if not isinstance(available, dict):
        return not tools
    # Deferred/new tools might become exposed after the previous call. Fall
    # back rather than undercount a schema absent from the captured request.
    return all(isinstance(tool, dict) and tool.get('spec') == schemas.get(name)
               and name in schemas for name, tool in available.items())


async def measure(request, user, messages, metadata, model_id):
    key = turn_key(model_id, metadata)
    saved = getattr(request.state, '_localgpt_compaction_input', None)
    if key is None or not saved or saved[0] != key or len(messages) <= 3:
        return None
    if not any(message.get('role') == 'tool' for message in messages):
        return None
    if any(not isinstance(message.get('content', ''), (str, type(None))) for message in messages):
        return None  # Retain native behavior for multimodal/unknown content.
    if not compatible_tools(saved[1], metadata):
        return None

    import httpx
    from context_budget_filter import Filter, KEY_FILE
    from open_webui.utils import context_compaction as native
    from open_webui.utils.middleware import process_messages_with_output
    from open_webui.utils.misc import merge_system_messages
    from .generation_budget import apply_profile

    body = copy.deepcopy(saved[1])
    body['metadata'] = metadata
    system = messages[:1] if messages[0].get('role') == 'system' else []
    active, summary = native._apply_latest_summary_checkpoint(messages[1:] if system else messages)
    body['messages'] = process_messages_with_output(copy.deepcopy([*system, *active]))
    if summary:
        body['messages'].insert(1 if system else 0,
                                {'role': 'system', 'content': '[CONVERSATION SUMMARY]\n' + summary})
    body = await apply_profile(request, body, None, user, True)
    body['messages'] = merge_system_messages(body['messages'])
    requested = body.get('max_completion_tokens')
    if requested is None:
        requested = body.get('max_tokens') or 4096
    output = min(8192, max(1, int(requested)))
    async with httpx.AsyncClient(headers={'Authorization': 'Bearer ' + KEY_FILE.read_text().strip()},
                                 timeout=30, trust_env=False) as client:
        count = await Filter()._tokens(client, body)
    return {'count': count, 'input_limit': context_for(model_id) - MARGIN - output,
            'output_reserve': output}


def wrap_threshold(original):
    @wraps(original)
    def exceeds(messages, system_prompt, summary, threshold):
        measured = _MEASURED.get()
        if measured is None or threshold <= 0:
            return original(messages, system_prompt, summary, threshold)
        # The normal native function still resolves global/per-chat thresholds.
        # Neither a large setting nor a prior reduced output allowance can
        # authorize overflowing the model's actual context.
        return measured['count'] > min(threshold, measured['input_limit'])
    return exceeds


def wrap_compaction(original):
    @wraps(original)
    async def compact(request, user, messages, metadata, model_id, models, system_prompt=''):
        if model_id in LOCAL_MODELS | {'cyber-frost-35b-nvfp4'}:
            metadata = dict(metadata or {})
            params = dict(metadata.get('params') or {})
            try:
                requested = int(params.get('compact_token_threshold') or checkpoint_for(model_id))
            except (TypeError, ValueError):
                requested = checkpoint_for(model_id)
            if requested <= 0:
                requested = checkpoint_for(model_id)
            params['compact_token_threshold'] = min(requested, checkpoint_for(model_id))
            metadata['params'] = params
        try:
            measured = await measure(request, user, messages, metadata, model_id)
        except Exception as exc:
            log.warning('Measured compaction check unavailable (%s); using native estimate', type(exc).__name__)
            measured = None
        if measured is not None:
            log.info('Native tool context measured chat=%s input_tokens=%d output_reserve=%d input_limit=%d',
                     metadata.get('chat_id'), measured['count'], measured['output_reserve'], measured['input_limit'])
        token = _MEASURED.set(measured)
        try:
            from .reference_ledger import summary_scope
            with summary_scope(user, metadata, model_id):
                try:
                    async with asyncio.timeout(240):
                        return await original(request, user, messages, metadata, model_id, models, system_prompt)
                except TimeoutError:
                    raise RuntimeError('Context compaction exceeded four minutes. Your original conversation remains saved; retry to continue.') from None
        finally:
            _MEASURED.reset(token)
    return compact


def install():
    import open_webui.utils.context_compaction as native
    import open_webui.utils.middleware as middleware
    if not getattr(native._exceeds_token_threshold, '_localgpt_measured_compaction', False):
        selected = wrap_threshold(native._exceeds_token_threshold)
        selected._localgpt_measured_compaction = True
        native._exceeds_token_threshold = selected
    for module in (native, middleware):
        current = module.compact_messages_for_request
        if not getattr(current, '_localgpt_measured_compaction', False):
            selected = wrap_compaction(current)
            selected._localgpt_measured_compaction = True
            module.compact_messages_for_request = selected
