"""Measure native Qwen input after resolving the model profile, before serving."""
import copy
from functools import wraps

MODELS = {'muse-glimmer-1.5-30b-abliterated', 'qwen4-35b-a3b', 'cyber-frost-35b-nvfp4', 'localgpt-deep-research'}


def web_status(body):
    """Describe the effective tool list, including per-user restrictions."""
    offered = {(t.get('function') or {}).get('name') for t in body.get('tools') or []
               if isinstance(t, dict) and isinstance(t.get('function'), dict)}
    web = sorted(offered & {'search_web', 'fetch_url', 'refresh_source', 'browse_web'})
    if not web:
        return 'Web access is off for this turn. Stay local. If verification needs live sources, state the limitation. Never work around this setting with another tool.'
    if 'start_research' in offered:
        web.append('start_research')
    return ('Public web tools available on this turn are ' + ', '.join(web)
            + '. Decide whether external evidence is needed. No web call is required for self-contained work.')


async def apply_profile(request, body, system, user, bypass):
    from open_webui.utils.payload import resolve_system_prompt
    from open_webui.utils.misc import add_or_update_system_message

    metadata = body.get('metadata') or {}
    native_turn = bool(metadata.get('chat_id') and metadata.get('message_id')
                       and not metadata.get('task'))
    key = (body.get('model'), metadata.get('chat_id'), metadata.get('message_id'))
    if not bypass:
        resolved = await resolve_system_prompt(system, metadata, user)
        if (native_turn and resolved and body.get('model') in MODELS - {'localgpt-deep-research'}
                and not getattr(request.state, 'internal', False)):
            resolved = resolved.rstrip() + '\n\n' + web_status(body)
        if resolved:
            body['messages'] = add_or_update_system_message(resolved, body.get('messages', []))
        if native_turn:
            # Keep the exact server-resolved profile for this response. Native
            # tool continuations bypass profile application, but before the first
            # citation rebuild their shared payload can still lack that profile.
            request.state._localgpt_turn_profile = (key, resolved)
    elif native_turn and any(message.get('role') == 'tool' for message in body.get('messages', [])):
        saved = getattr(request.state, '_localgpt_turn_profile', None)
        if saved and saved[0] == key and saved[1]:
            resolved = saved[1]
            present = any(message.get('role') == 'system'
                          and isinstance(message.get('content'), str)
                          and resolved in message['content'] for message in body.get('messages', []))
            if not present:
                body['messages'] = add_or_update_system_message(resolved, body.get('messages', []))
    return body


def wrap_reasoning_format(original):
    @wraps(original)
    def selected(model):
        # Native replay otherwise drops these blocks for OpenAI-compatible
        # providers. Qwen's template preserves them, including between tools.
        # The budget filter normalizes this legacy field for /tokenize too.
        if model.get('id') in MODELS:
            return 'reasoning_content'
        return original(model)
    return selected


def wrap_provider(original):
    @wraps(original)
    async def guarded(request, form_data, user, **kwargs):
        if form_data.get('model') not in MODELS:
            return await original(request=request, form_data=form_data, user=user, **kwargs)
        from context_budget_filter import Filter
        from open_webui.models.models import Models
        from open_webui.utils.payload import apply_model_params_to_body_openai
        from open_webui.utils.misc import merge_system_messages

        from . import chat_effort
        body = copy.deepcopy(form_data)
        effort_mode = chat_effort.apply(request, body)
        model = await Models.get_model_by_id(body['model'])
        bypass = getattr(request.state, 'bypass_system_prompt', False)
        if model:
            params = copy.deepcopy(model.params.model_dump())
            system = params.pop('system', None)
            body = apply_model_params_to_body_openai(params, body)
            body = await apply_profile(request, body, system, user, bypass)
        body['messages'] = merge_system_messages(body.get('messages', []))
        from .compaction_budget import remember
        remember(request, body)
        from .context_awareness import prepare, notify
        body = prepare(request, body)
        from .subagent_delivery import inject
        body = await inject(request, user, body)
        body['messages'] = merge_system_messages(body.get('messages', []))
        # The early request filter validates attachments and tool side effects.
        # This final check measures the actual provider prompt, including the
        # resolved profile on initial calls and tool continuations, including a
        # restored profile when native citation rebuilding has not run yet.
        # It does not run lookup hooks twice.
        # Never create an invisible checkpoint inside a provider copy: native
        # history/compaction is owned by the earlier request filter. If the
        # profile consumes additional space, reduce output room here instead.
        body = await Filter().fit(body, user.model_dump(), request,
                                  preserve_messages=True, reserve_answer=True)
        if effort_mode:
            status = getattr(request.state, '_localgpt_context_status', None)
            if isinstance(status, dict):
                status['response_mode'] = effort_mode
                status['reasoning_effort'] = body.get('reasoning_effort') or 'medium'
                status['thinking_limit'] = body.get('thinking_token_budget')
        await notify(request, body)
        request.state.bypass_system_prompt = True
        try:
            response = await original(request=request, form_data=body, user=user, **kwargs)
            if getattr(response, 'status_code', 200) < 400:
                chat_effort.record(effort_mode)
            from .completion_status import annotate_response
            return annotate_response(response, body)
        finally:
            request.state.bypass_system_prompt = bypass
    return guarded


def install():
    from .context_awareness import install as install_awareness
    install_awareness()
    import open_webui.utils.chat as chat
    import open_webui.utils.middleware as middleware
    if not getattr(middleware.get_reasoning_format, '_localgpt_reasoning_format', False):
        selected = wrap_reasoning_format(middleware.get_reasoning_format)
        selected._localgpt_reasoning_format = True
        middleware.get_reasoning_format = selected
    if not getattr(chat.generate_openai_chat_completion, '_localgpt_generation_budget', False):
        wrapped = wrap_provider(chat.generate_openai_chat_completion)
        wrapped._localgpt_generation_budget = True
        chat.generate_openai_chat_completion = wrapped
