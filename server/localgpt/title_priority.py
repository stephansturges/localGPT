"""Defer the initial auto-title while the first answer owns the chat."""
import asyncio
from functools import wraps

MODEL = 'muse-glimmer-1.5-30b-abliterated'


def wrap_initial_title(original, active, read_title, *, grace=1.5, max_wait=180):
    @wraps(original)
    async def scheduled(ctx):
        metadata = ctx.get('metadata') or {}
        chat = metadata.get('chat_id')
        request = ctx.get('request')
        if (ctx.get('tasks') != {'title_generation': True}
                or (ctx.get('form_data') or {}).get('model') != MODEL
                or not chat or not metadata.get('session_id')
                or getattr(request.state, 'internal', False) is True):
            return await original(ctx)
        # WebUI launches the title task just before registering the reply.
        # Let that registration finish. Then require an idle interval so an
        # immediate follow-up or a tool continuation can keep the GPU.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + max_wait
        try:
            was_idle = False
            while True:
                await asyncio.sleep(grace)
                idle = not await active(request.app.state.redis, chat)
                if loop.time() >= deadline or (idle and was_idle):
                    break
                was_idle = idle
            # Never revive a deleted chat or replace a title edited while queued.
            if await read_title(chat) != 'New Chat':
                return
        except Exception:
            # Keep the native behavior if task-state lookup is unavailable.
            pass
        return await original(ctx)
    scheduled._localgpt_title_priority = True
    return scheduled


def install():
    from open_webui import main
    from open_webui.models.chats import Chats
    from open_webui.tasks import has_active_tasks
    original = main.background_tasks_handler
    if not getattr(original, '_localgpt_title_priority', False):
        # Only the initial title worker imports this symbol from main.
        # Other background tasks in middleware keep their existing behavior.
        main.background_tasks_handler = wrap_initial_title(
            original, has_active_tasks, Chats.get_chat_title_by_id)
