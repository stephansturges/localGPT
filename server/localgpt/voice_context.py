"""Owner-checked recent conversation context for automatic local speech."""
import asyncio
import json
import sqlite3
from pathlib import Path
from runtime_paths import STATE
from typing import Literal
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import Response
from pydantic import BaseModel, Field
from open_webui.utils.auth import get_verified_user
from open_webui.models.chats import Chats
from .permissions import require
from .voice_catalog import CATALOG, DEFAULTS, validate_choices
from fastapi.responses import HTMLResponse

router = APIRouter()
active = 0
speech_slots = asyncio.Semaphore(2)
transcription_slots = asyncio.Semaphore(2)
transcription_active = 0
PREFERENCES = (STATE / 'webui/voice-preferences.sqlite3')


def preferences(owner, choices=None):
    with sqlite3.connect(PREFERENCES, timeout=5) as db:
        db.execute('CREATE TABLE IF NOT EXISTS voices(owner TEXT PRIMARY KEY, choices TEXT NOT NULL)')
        if choices is not None:
            db.execute('INSERT INTO voices VALUES(?,?) ON CONFLICT(owner) DO UPDATE SET choices=excluded.choices',
                       (owner, json.dumps(validate_choices(choices))))
        row = db.execute('SELECT choices FROM voices WHERE owner=?', (owner,)).fetchone()
    PREFERENCES.chmod(0o600)
    return validate_choices(json.loads(row[0])) if row else dict(DEFAULTS)


class PreferencesForm(BaseModel):
    en: str = Field(max_length=64)
    fr: str = Field(max_length=64)


@router.get('/voices', response_class=HTMLResponse)
async def preferences_page():
    return HTMLResponse(Path(__file__).with_name('voice_preferences.html').read_text(), headers={
        'Cache-Control': 'no-store', 'X-Frame-Options': 'DENY',
        'Content-Security-Policy': "default-src 'self'; script-src 'self'; style-src 'unsafe-inline'; media-src 'self' blob:; frame-ancestors 'none'"})


@router.get('/api/localgpt/voice-preferences.js')
async def preferences_script():
    return Response(Path(__file__).with_name('voice_preferences.js').read_text(),
                    media_type='application/javascript', headers={'Cache-Control': 'no-cache'})


@router.get('/api/localgpt/voice-preferences')
async def get_preferences(user=Depends(get_verified_user)):
    return {'choices': await asyncio.to_thread(preferences, user.id), 'defaults': DEFAULTS,
            'voices': [{k: v for k, v in entry.items() if k != 'speaker'} for entry in CATALOG]}


@router.put('/api/localgpt/voice-preferences')
async def put_preferences(data: PreferencesForm, request: Request, user=Depends(get_verified_user)):
    origin = request.headers.get('origin')
    if origin and origin != str(request.base_url).rstrip('/'):
        raise HTTPException(403, 'Use this site to change your voices.')
    try:
        choices = validate_choices(data.model_dump())
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    return {'choices': await asyncio.to_thread(preferences, user.id, choices)}


@router.get('/api/localgpt/voice-status')
async def status(user=Depends(get_verified_user)):
    async with httpx.AsyncClient(timeout=10, trust_env=False) as client:
        try:
            result = await client.get('http://127.0.0.1:18024/health')
            result.raise_for_status()
            return result.json()
        except httpx.HTTPError:
            raise HTTPException(503, 'Local speech is starting or unavailable.') from None


class SpeechForm(BaseModel):
    input: str = Field(min_length=1, max_length=6000)
    voice: str = Field(default='auto', max_length=128)
    language: Literal['auto', 'en', 'fr'] = 'auto'
    speed: float = Field(default=1, ge=.5, le=2)
    chat_id: str | None = Field(default=None, max_length=128)


@router.get('/api/localgpt/voice-interface.js')
async def interface_script():
    return Response(Path(__file__).with_name('voice_interface.js').read_text(),
                    media_type='application/javascript', headers={'Cache-Control': 'no-cache'})


@router.post('/api/localgpt/transcribe')
async def fast_transcription(request: Request, file: UploadFile = File(...),
                             language: str | None = Form(None), user=Depends(get_verified_user)):
    global transcription_active
    await require(user, 'chat.stt')
    if request.headers.get('origin') and request.headers['origin'] != str(request.base_url).rstrip('/'):
        raise HTTPException(403, 'Use voice input on this site.')
    if transcription_active >= 8:
        raise HTTPException(429, 'Voice transcription is busy. Please retry shortly.', headers={'Retry-After': '3'})
    transcription_active += 1
    try:
        content = await file.read(8 * 1024 * 1024 + 1)
        if len(content) > 8 * 1024 * 1024:
            raise HTTPException(413, 'Voice upload exceeds 8 MiB.')
        data = {'model': 'whisper-small-local', 'latency': 'fast'}
        if language:
            data['language'] = language
        async with asyncio.timeout(90):
            async with transcription_slots:
                async with httpx.AsyncClient(timeout=75, trust_env=False) as client:
                    result = await client.post('http://127.0.0.1:18024/v1/audio/transcriptions',
                        headers={'Authorization': 'Bearer ' + (STATE / 'voice/api_key.txt').read_text().strip()},
                        files={'file': ('recording.audio', content, file.content_type or 'application/octet-stream')}, data=data)
        headers = {'Cache-Control': 'no-store'}
        if 'Retry-After' in result.headers:
            headers['Retry-After'] = result.headers['Retry-After']
        return Response(result.content, status_code=result.status_code, media_type='application/json', headers=headers)
    except (httpx.HTTPError, TimeoutError):
        raise HTTPException(503, 'Local transcription is unavailable. Please retry shortly.', headers={'Retry-After': '3'}) from None
    finally:
        transcription_active -= 1


@router.post('/api/localgpt/speech')
async def speech(data: SpeechForm, request: Request, user=Depends(get_verified_user)):
    global active
    await require(user, 'chat.tts')
    context = ''
    if data.chat_id:
        chat = await Chats.get_chat_by_id(data.chat_id)
        if not chat or chat.user_id != user.id:
            raise HTTPException(404, 'Conversation not found.')
        messages = await Chats.get_messages_map_by_chat_id(data.chat_id)
        # Follow the active branch and use its newest substantive utterance.
        # Do not include hidden reasoning, tool responses or uploaded documents.
        current = chat.current_message_id or (chat.chat.get('history') or {}).get('currentId')
        seen = set()
        while current and current not in seen and len(seen) < 30:
            seen.add(current)
            item = messages.get(current, {})
            text = item.get('content', '')
            if item.get('role') in {'user', 'assistant'} and isinstance(text, str) and len(text.strip()) > 20:
                context = text[-4000:]
                break
            current = item.get('parentId')
    # Native voice chat prefetches several sentence chunks in parallel. Rejecting
    # its fifth chunk fails the entire reply. Bound the backlog, then queue it.
    if active >= 64:
        raise HTTPException(429, 'The speech queue is full. Please retry shortly.', headers={'Retry-After': '5'})
    active += 1
    try:
        key = (STATE / 'voice/api_key.txt').read_text().strip()
        async with asyncio.timeout(240):
            async with speech_slots:
                async with httpx.AsyncClient(timeout=180, trust_env=False) as client:
                    result = await client.post('http://127.0.0.1:18024/v1/audio/speech',
                        headers={'Authorization': 'Bearer ' + key},
                        json={**data.model_dump(exclude={'chat_id'}), 'model': 'local-auto',
                              'context': context, 'response_format': 'wav',
                              'voices': await asyncio.to_thread(preferences, user.id)})
        headers = {'Cache-Control': 'no-store'}
        for header in ['X-Local-Voice-Language', 'X-Local-Voice-Model', 'X-Local-Voice-Speaker', 'Retry-After']:
            if header in result.headers:
                headers[header] = result.headers[header]
        return Response(result.content, status_code=result.status_code,
                        media_type=result.headers.get('content-type', 'application/json'), headers=headers)
    except (httpx.HTTPError, TimeoutError):
        raise HTTPException(503, 'Local speech is starting or unavailable. Please retry shortly.', headers={'Retry-After': '5'}) from None
    finally:
        active -= 1


def install(app):
    before = len(app.router.routes)
    app.include_router(router)
    added = app.router.routes[before:]
    del app.router.routes[before:]
    app.router.routes[0:0] = added
