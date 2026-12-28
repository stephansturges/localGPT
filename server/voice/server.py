"""Private offline speech: GPU0 Whisper/optional Phonon, bilingual CPU Pocket TTS."""
import asyncio
from contextlib import asynccontextmanager
import hmac
import io
import json
from pathlib import Path
from runtime_paths import STATE
import tempfile
import wave
import re
import subprocess
import time
import http.client
import socket
from typing import Literal

import av
import numpy as np
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from faster_whisper import WhisperModel
from lingua import Language, LanguageDetectorBuilder
from piper import PiperVoice, SynthesisConfig
from pydantic import BaseModel, Field
from voice_catalog import CATALOG, BY_ID, DEFAULTS, validate_choices

ROOT = (STATE / 'voice')
KEY = (ROOT / 'api_key.txt').read_text().strip()
VOICES = {
    'en': ROOT / 'models/piper/en_US-lessac-medium.onnx',
    'fr': ROOT / 'models/piper/fr_FR-siwis-medium.onnx',
}
speech_lock = asyncio.Lock()
transcription_lock = asyncio.Lock()
tts = {}
recognizer = None
identifier = None
engines = {}
voice_states = {}
workload = {'speech_pending': 0, 'speech_running': 0, 'transcription_pending': 0,
            'transcription_running': 0, 'speech_completed': 0, 'speech_errors': 0}


class PhononConnection(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(ROOT / 'data/phonon-gpu.sock'))


def phonon_status():
    connection = PhononConnection('localhost', timeout=2)
    try:
        connection.request('GET', '/health')
        response = connection.getresponse()
        if response.status == 200:
            return json.loads(response.read())
    except (OSError, ValueError, http.client.HTTPException):
        pass
    finally:
        connection.close()
    return {'ready': False, 'engine': 'phonon-31m-en-gpu', 'language': 'en'}


@asynccontextmanager
async def lifespan(app):
    global recognizer, identifier
    config = json.loads((ROOT / 'setup/runtime.json').read_text())
    recognizer = await asyncio.to_thread(WhisperModel, str(ROOT / 'models/whisper-small'),
        device=config['device'], device_index=0, compute_type=config['compute_type'],
        cpu_threads=2, num_workers=1, local_files_only=True)
    speech_config = json.loads((ROOT / 'data/tts-runtime.json').read_text())
    for language in ('en', 'fr'):
        model = speech_config['languages'][language]
        engines[language] = model['engine']
        if model['engine'].startswith('pocket'):
            import torch
            from pocket_tts import TTSModel
            torch.set_num_threads(2)
            tts[language] = await asyncio.to_thread(TTSModel.load_model,
                config=str(ROOT / model['path'] / 'config.yaml'), quantize=True)
            for preset in (v for v in CATALOG if v['language'] == language and v.get('engine') != 'phonon-31m-en-gpu'):
                voice_states[preset['id']] = await asyncio.to_thread(tts[language].get_state_for_audio_prompt,
                    str(ROOT / model['path'] / 'speakers' / (preset['speaker'] + '.safetensors')))
        elif model['engine'].startswith('phonon'):
            import ptts
            ptts.set_num_threads(2)
            tts[language] = await asyncio.to_thread(ptts.TTS, str(ROOT / model['path']),
                lang=language, quant='q8', device='cpu')
        else:
            tts[language] = await asyncio.to_thread(PiperVoice.load, VOICES[language])
    identifier = LanguageDetectorBuilder.from_languages(Language.ENGLISH, Language.FRENCH).build()
    # Initialize GPU kernels before the first real voice turn reaches the worker.
    def warm_transcription():
        segments, _ = recognizer.transcribe(np.zeros(16000, dtype=np.float32),
            language='en', beam_size=1, vad_filter=False)
        list(segments)
    await asyncio.to_thread(warm_transcription)
    print('Offline speech ready:', config['device'], config['compute_type'], engines, flush=True)
    yield


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


class LocalAuth:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope['type'] == 'http' and scope.get('method') == 'POST':
            supplied = dict(scope.get('headers', [])).get(b'authorization', b'')
            if not hmac.compare_digest(supplied, ('Bearer ' + KEY).encode()):
                from starlette.responses import JSONResponse
                return await JSONResponse({'detail': 'Invalid speech API key'}, status_code=401)(scope, receive, send)
        await self.app(scope, receive, send)


app.add_middleware(LocalAuth)


@app.get('/health')
async def health():
    return {'ready': recognizer is not None and len(tts) == 2, 'languages': engines,
            'multilingual_phonon': engines.get('fr', '').startswith('phonon'),
            'multilingual_pocket': all(v.startswith('pocket') for v in engines.values()),
            'synthesis_device': 'cpu', 'workload': dict(workload), 'defaults': DEFAULTS,
            'optional_synthesis': await asyncio.to_thread(phonon_status),
            'speakers': [{k: v for k, v in entry.items() if k != 'speaker'} for entry in CATALOG]}


@app.get('/v1/audio/voices')
async def voices():
    return {'voices': [
        {'id': 'auto', 'name': 'Auto — English / Français (local)'},
        {'id': 'en', 'name': 'English — ' + engines.get('en', 'starting') + ' (local)'},
        {'id': 'fr', 'name': 'Français — ' + engines.get('fr', 'starting') + ' (local)'},
    ] + [{k: v for k, v in entry.items() if k != 'speaker'} for entry in CATALOG], 'defaults': DEFAULTS}


@app.get('/v1/audio/models')
async def models():
    return {'models': [{'id': 'local-auto', 'name': 'Automatic local English/French', 'languages': engines},
                       {'id': 'pocket-tts', 'name': 'Kyutai Pocket TTS (CPU)',
                        'languages': [k for k, v in engines.items() if v.startswith('pocket')]},
                       {'id': 'phonon', 'name': 'Phonon 31M English (GPU Ti)', 'languages': ['en']}]}


class Speech(BaseModel):
    input: str = Field(min_length=1, max_length=6000)
    voice: str = Field(default='auto', max_length=128)
    voices: dict[str, str] | None = Field(default=None, max_length=2)
    model: str = 'local-auto'
    language: Literal['auto', 'en', 'fr'] = 'auto'
    context: str = Field(default='', max_length=12000)
    speed: float = Field(default=1, ge=.5, le=2)
    response_format: str = 'wav'


def choose_language(payload):
    if payload.voice in BY_ID:
        language = BY_ID[payload.voice]['language']
        if payload.language not in ('auto', language):
            raise HTTPException(400, 'The voice and language must agree.')
        return language
    if payload.language != 'auto':
        return payload.language
    voice = payload.voice
    if voice in {'auto', 'alloy', 'echo', 'fable', 'onyx', 'nova', 'shimmer'}:
        # A substantial reply determines its own language. Short ambiguous chunks
        # ("OK", names, numbers) inherit the recent conversation, not the UI locale.
        words = re.findall(r'[^\W\d_]+', payload.input, re.UNICODE)
        confidence = identifier.compute_language_confidence_values(payload.input)
        certain = len(words) >= 4 or (len(''.join(words)) >= 12 and confidence and confidence[0].value >= .85)
        sample = payload.input if certain or not payload.context.strip() else payload.context
        voice = 'fr' if identifier.detect_language_of(sample) == Language.FRENCH else 'en'
    elif voice == 'en_US-lessac-medium':
        voice = 'en'
    elif voice == 'fr_FR-siwis-medium':
        voice = 'fr'
    if voice not in tts:
        raise HTTPException(400, 'Choose the local Auto, English or French voice.')
    return voice


def synthesize(payload):
    voice = choose_language(payload)
    try:
        choices = validate_choices(payload.voices) if payload.voices is not None else DEFAULTS
    except ValueError as error:
        raise HTTPException(400, str(error)) from None
    speaker = payload.voice if payload.voice in BY_ID else choices[voice]
    if payload.response_format != 'wav':
        raise HTTPException(400, 'This local endpoint returns WAV; use response_format=wav.')
    if payload.model not in {'local-auto', 'pocket-tts', 'phonon', 'piper-local', 'tts-1', 'tts-1-hd'}:
        raise HTTPException(400, 'Choose model local-auto or pocket-tts.')
    if payload.model == 'phonon':
        if voice != 'en':
            raise HTTPException(503, 'French Phonon weights require approved model access. Use local-auto or pocket-tts.')
        speaker = 'en-phonon-gpu'
    if speaker == 'en-phonon-gpu':
        if payload.model == 'pocket-tts':
            raise HTTPException(400, 'This voice uses Phonon; choose model local-auto or phonon.')
        import ptts
        normalized = ptts.normalize(payload.input, lang='en')
        connection = PhononConnection('localhost', timeout=150)
        try:
            connection.request('POST', '/speech', body=json.dumps({'input': normalized, 'speed': payload.speed}),
                headers={'Authorization': 'Bearer ' + KEY, 'Content-Type': 'application/json'})
            response = connection.getresponse();data = response.read()
            if response.status != 200 or not data.startswith(b'RIFF'):
                raise HTTPException(503, 'Phonon is unavailable. Select a Pocket voice and retry.')
            return data, voice, 'phonon-31m-en-gpu', speaker
        except (OSError, http.client.HTTPException):
            raise HTTPException(503, 'Phonon is starting or unavailable. Select a Pocket voice and retry.') from None
        finally:
            connection.close()
    if payload.model == 'pocket-tts' and not engines[voice].startswith('pocket'):
        raise HTTPException(503, 'Pocket TTS is not active for this language.')
    buffer = io.BytesIO()
    with wave.open(buffer, 'wb') as wav:
        if engines[voice].startswith('pocket'):
            samples = tts[voice].generate_audio(voice_states[speaker], payload.input).detach().cpu().numpy().reshape(-1)
            pcm = (np.clip(samples, -1, 1) * 32767).astype('<i2').tobytes()
            rate = tts[voice].sample_rate
            if payload.speed != 1:
                # atempo changes speaking speed without changing the voice pitch.
                process = subprocess.run(['/usr/bin/ffmpeg', '-v', 'error', '-nostdin',
                    '-f', 's16le', '-ar', str(rate), '-ac', '1', '-i', 'pipe:0',
                    '-af', f'atempo={payload.speed}', '-f', 's16le', 'pipe:1'],
                    input=pcm, capture_output=True, timeout=30, check=True)
                pcm = process.stdout
            wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(rate); wav.writeframes(pcm)
        elif engines[voice].startswith('phonon'):
            tts[voice].set_conditions({'duration_delta': 1 / payload.speed - 1})
            samples = tts[voice].synth(payload.input)
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(tts[voice].sample_rate)
            wav.writeframes((np.clip(samples, -1, 1) * 32767).astype('<i2').tobytes())
        else:
            tts[voice].synthesize_wav(payload.input, wav,
                syn_config=SynthesisConfig(length_scale=1 / payload.speed))
    return buffer.getvalue(), voice, engines[voice], speaker


@app.post('/v1/audio/speech')
async def speech(payload: Speech):
    workload['speech_pending'] += 1
    try:
        async with speech_lock:
            workload['speech_running'] += 1
            try:
                task = asyncio.create_task(asyncio.to_thread(synthesize, payload))
                try:
                    data, language, engine, speaker = await asyncio.shield(task)
                except asyncio.CancelledError:
                    await task  # Keep the model lock while its CPU thread finishes.
                    raise
                workload['speech_completed'] += 1
            finally:
                workload['speech_running'] -= 1
    except Exception:
        workload['speech_errors'] += 1
        raise
    finally:
        workload['speech_pending'] -= 1
    return Response(data, media_type='audio/wav', headers={'X-Local-Voice-Language': language,
                    'X-Local-Voice-Model': engine, 'X-Local-Voice-Speaker': speaker, 'Cache-Control': 'no-store'})


def transcribe(path, language, latency='balanced'):
    started = time.monotonic()
    # Decode at 16k mono and enforce the duration limit before allocating all samples.
    samples = []
    total = 0
    with av.open(path) as container:
        resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
        for frame in container.decode(audio=0):
            for converted in resampler.resample(frame):
                data = converted.to_ndarray().reshape(-1)
                total += len(data)
                if total > 16000 * 300:
                    raise HTTPException(413, 'Voice recordings are limited to five minutes.')
                samples.append(data)
    if not samples:
        raise HTTPException(400, 'No audio samples found.')
    audio = np.concatenate(samples).astype(np.float32) / 32768
    selected = language.split('-', 1)[0].lower() if language else None
    if selected not in (None, 'en', 'fr'):
        raise HTTPException(400, 'Choose English, French or automatic language detection.')
    segments, info = recognizer.transcribe(audio, language=selected,
        beam_size=1 if latency == 'fast' else 5, vad_filter=True)
    text = ' '.join(segment.text.strip() for segment in segments).strip()
    return {'text': text, 'language': info.language, 'duration': total / 16000,
            'processing_seconds': round(time.monotonic() - started, 3), 'latency': latency}


@app.post('/v1/audio/transcriptions')
async def transcription(file: UploadFile = File(...), model: str = Form('whisper-small-local'),
                        language: str | None = Form(None), latency: Literal['balanced', 'fast'] = Form('balanced')):
    with tempfile.TemporaryDirectory(prefix='localgpt-speech-') as temporary:
        path = Path(temporary) / 'recording.audio'
        total = 0
        with path.open('wb') as output:
            while chunk := await file.read(65536):
                total += len(chunk)
                if total > 8 * 1024 * 1024:
                    raise HTTPException(413, 'Voice upload exceeds 8 MiB.')
                output.write(chunk)
        workload['transcription_pending'] += 1
        try:
            async with transcription_lock:
                workload['transcription_running'] += 1
                try:
                    task = asyncio.create_task(asyncio.to_thread(transcribe, path, language, latency))
                    try:
                        return await asyncio.shield(task)
                    except asyncio.CancelledError:
                        await task
                        raise
                except HTTPException:
                    raise
                except Exception:
                    raise HTTPException(400, 'The audio could not be decoded or transcribed.') from None
                finally:
                    workload['transcription_running'] -= 1
        finally:
            workload['transcription_pending'] -= 1
