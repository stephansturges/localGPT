"""Choose a bounded one-off run and keep a native chat turn idempotent."""
import asyncio
import json
import re
import uuid
from . import store

DEFAULT_MINUTES = 3
# One WebUI event loop. Serialize only creation, never discovery or review.
# Jobs use stable identifiers as a durable second line of defense across retries.
_creation = asyncio.Lock()

def turn_id(owner, metadata):
    chat = metadata.get('chat_id')
    turn = metadata.get('user_message_id') or metadata.get('message_id')
    if not chat or not turn:
        return None
    return uuid.uuid5(uuid.NAMESPACE_URL, json.dumps(
        ['localgpt:research:turn:1', owner, chat, turn], separators=(',', ':'))).hex

def _text(content):
    if isinstance(content, str):
        return content
    return ' '.join(x.get('text','') for x in content or []
                    if isinstance(x,dict) and x.get('type') in ('text','input_text')
                    and isinstance(x.get('text'),str))

def chat_minutes(value, user_text):
    """Treat an invented tool duration as automatic. The API has its own typed field."""
    if value is None:
        return DEFAULT_MINUTES
    # A numeric limit must be grounded in the saved user turn. Permit ordinary
    # minute/hour units, decimal commas and clock abbreviations. No scraped text.
    for n, unit in re.findall(r'(?<![\d.,])(\d+(?:[.,]\d+)?)\s*[- ]?\s*(minutes?|min(?:s|uten)?|hours?|hrs?|h|heures?|stunden?|uur|horas?|seconds?|sec(?:onds?)?|s|secondes?)\b', user_text, re.I):
        scale = 60 if unit[0].lower() in 'hu' or unit.lower().startswith('stund') else 1/60 if unit[0].lower()=='s' else 1
        if abs(float(n.replace(',','.'))*scale - value)<1e-4:
            return value
    words = {'a':1,'an':1,'one':1,'two':2,'three':3,'four':4,'five':5,'six':6,'seven':7,'eight':8,'nine':9,'ten':10,
             'twelve':12,'fifteen':15,'twenty':20,'thirty':30,'forty':40,'forty-five':45,'sixty':60,'half an':.5}
    for word, count in words.items():
        for unit,scale in [('minutes?',1),('hours?',60)]:
            if value==scale*count and re.search(r'\b'+word+r'[- ]'+unit+r'\b',user_text,re.I):
                return value
    return DEFAULT_MINUTES

async def duration_for(user, metadata, value):
    if value is None:
        return DEFAULT_MINUTES
    from open_webui.models.chats import Chats
    chat, uid=metadata.get('chat_id'),metadata.get('user_message_id')
    if not chat or not uid:
        return min(float(value), DEFAULT_MINUTES)
    if not await Chats.get_chat_by_id_and_user_id(chat,user.id):
        return DEFAULT_MINUTES
    row=await Chats.get_message_by_id_and_message_id(chat,uid)
    if not row or row.get('role')!='user':
        return DEFAULT_MINUTES
    return chat_minutes(float(value), _text(row.get('content')))

async def submit(request, user, metadata, *, topic, duration_minutes=None, reader='auto',
                 library_name='', knowledge_id=None):
    """Apply the same account and destination checks as the HTTP endpoint."""
    from .api import JobForm, check_destination, queue_job
    from .research import public_job
    data=JobForm(topic=topic,reader=reader,knowledge_id=knowledge_id or None,
                 library_name=library_name,duration_minutes=DEFAULT_MINUTES if duration_minutes is None else duration_minutes)
    await check_destination(user,data)
    data.duration_minutes=await duration_for(user,metadata,duration_minutes)
    key=turn_id(user.id,metadata)
    async with _creation:
        existing=store.get_job(key,user.id) if key else None
        if not existing:
            # Fold identical active follow-up requests before creating another
            # private library. Distinct turns can always start a new finished topic.
            normalized=' '.join(data.topic.casefold().split())
            for job in store.active_jobs(user.id):
                if (' '.join(job['topic'].casefold().split())==normalized
                        and (data.knowledge_id==job['kb'] or (not data.knowledge_id and not data.library_name))
                        and json.loads(job['state']).get('reader','auto')==data.reader
                        and job['budget']==data.duration_minutes*60):
                    existing=job
                    break
        if existing:
            from .knowledge import owner_collection
            await owner_collection(existing['kb'],user)
            out=public_job(existing)
        else:
            out=await queue_job(request,data,user,job_id=key)
    return {**out,'reused':bool(existing),
            'notice':'Show the user a Markdown link using report_url and the actual status. The budget counts active work. A queued or running job is not a finished report. Do not poll, schedule or start again.'}
