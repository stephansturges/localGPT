// Same-origin Open WebUI attachments. Neither file bytes nor transcripts are persisted here.
const MiB = 1024 * 1024;
const imageTypes = new Map([
  ['jpg', 'image/jpeg'], ['jpeg', 'image/jpeg'], ['png', 'image/png'],
  ['webp', 'image/webp'], ['gif', 'image/gif'], ['avif', 'image/avif'],
  ['heic', 'image/heic'], ['heif', 'image/heif'], ['bmp', 'image/bmp'],
  ['tif', 'image/tiff'], ['tiff', 'image/tiff'], ['svg', 'image/svg+xml']
]);

function typeOf(file) {
  const ext = file.name.split('.').pop().toLowerCase();
  const type = file.type.split(';')[0].trim().toLowerCase();
  return !type || type === 'application/octet-stream' ? imageTypes.get(ext) || type : type;
}

// Keep common formats untouched. Convert phone-specific formats only if the
// browser can decode them, without sending the original to another service.
async function imageFile(file, type) {
  if (/^image\/(jpeg|png|gif|webp)$/.test(type)) {
    return file.type === type ? file : new File([file], file.name, {type});
  }
  let bitmap;
  try {
    bitmap = await createImageBitmap(file);
    const scale = Math.min(1, 2560 / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const ctx = canvas.getContext('2d', {alpha:false});
    ctx.fillStyle = '#fff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const jpeg = await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.93));
    if (!jpeg || jpeg.type !== 'image/jpeg') throw new Error();
    return new File([jpeg], file.name.replace(/\.[^.]+$/, '') + '.jpg', {type:jpeg.type});
  } catch {
    throw new Error('This browser could not convert the photo. Choose a JPEG, PNG or WebP image.');
  } finally {
    bitmap?.close();
  }
}

async function waitForDocument(api, id, status) {
  // File creation can succeed before extraction, including when extraction fails.
  const deadline = Date.now() + 120000;
  let delay = 300;
  while (status !== 'completed') {
    if (status === 'failed' || status === 'not_found') {
      throw new Error('The server could not read this attachment. Try a searchable PDF or plain text.');
    }
    if (Date.now() > deadline) {
      throw new Error('Document processing took over two minutes. Try a smaller document.');
    }
    await new Promise(resolve => setTimeout(resolve, delay));
    const result = await api('/api/v1/files/' + id + '/process/status', {method:'GET', cache:'no-store'});
    if (!result?.status) throw new Error('Could not verify document processing. Please retry.');
    status = result.status;
    delay = Math.min(2000, delay * 2);
  }
}

export async function prepareFiles(files, api) {
  if (files.length > 8) throw new Error('Choose up to eight attachments per message.');
  let total = 0;
  for (const file of files) {
    if (!file?.size) throw new Error('Remove the empty attachment before sending.');
    if (file.size > 20 * MiB) throw new Error('Choose files up to 20 MB each.');
    if (typeOf(file) === 'image/svg+xml') throw new Error('Export the SVG as a PNG or JPEG before attaching it.');
    total += file.size;
  }
  if (total > 40 * MiB) throw new Error('Choose up to 40 MB of attachments per message.');
  const result = [];
  for (const original of files) {
    const mime = typeOf(original);
    const image = mime.startsWith('image/');
    const file = image ? await imageFile(original, mime) : original;
    if (file.size > 20 * MiB) throw new Error('Choose a smaller photo.');
    const body = new FormData();
    const filename = file.name.replace(/[\x00-\x1f"<>\\/]/g, '_');
    body.append('file', file, filename);
    const uploaded = await api('/api/v1/files/?process=' + !image, {method:'POST', body});
    const id = uploaded?.id;
    if (typeof id !== 'string' || !/^[\w-]{1,128}$/.test(id) || uploaded.error || uploaded.status === false) {
      throw new Error('The attachment did not upload. Check the file format and retry.');
    }
    if (!image) await waitForDocument(api, id, uploaded.data?.status);
    // Saved chats use a file ID as the URL, including for raster images.
    // Avoid copying extracted document text, storage paths or user fields into messages.
    const content_type = uploaded.meta?.content_type || uploaded.content_type || file.type || 'application/octet-stream';
    const meta = {name:filename, size:file.size, content_type};
    const collection_name = uploaded.meta?.collection_name || uploaded.collection_name || (image ? '' : 'file-' + id);
    if (collection_name) meta.collection_name = collection_name;
    result.push({
      type:'file', id, url:id, name:filename, size:file.size, status:'uploaded', content_type,
      collection_name, file:{id, filename, meta}, itemId:id, error:''
    });
  }
  return result;
}

// Unlock Web Audio during the tap. The analyser taps the recording stream,
// never a second microphone, and has no speaker connection. A failed meter
// must never prevent audio capture or pretend the microphone is quiet.
function microphoneLevel(display) {
  let context, source, analyser, frame, remove;
  const Audio = globalThis.AudioContext || globalThis.webkitAudioContext;
  const resume = () => {
    if (context?.state === 'suspended') context.resume().catch(() => {});
  };
  try {
    if (Audio) {
      context = new Audio();
      resume();
    }
  } catch { /* Recording is independent of the level display. */ }
  return {
    connect(stream, track) {
      let level = 0, lastSample = -Infinity, heard = -Infinity;
      const muted = () => track?.muted || track?.enabled === false;
      const noMeter = () => display(0, muted() ? 'Mic muted' : 'Level unavailable');
      const reset = () => {
        level = 0;
        heard = -Infinity;
        if (muted() || !analyser) noMeter();
      };
      track?.addEventListener?.('mute', reset);
      track?.addEventListener?.('unmute', reset);
      remove = () => {
        track?.removeEventListener?.('mute', reset);
        track?.removeEventListener?.('unmute', reset);
      };
      if (!context) return noMeter();
      let samples;
      try {
        resume();
        source = context.createMediaStreamSource(stream);
        analyser = context.createAnalyser();
        analyser.fftSize = 2048;
        samples = new Float32Array(analyser.fftSize);
        source.connect(analyser);
      } catch {
        analyser = null;
        return noMeter();
      }
      const sample = now => {
        if (now - lastSample >= 48) {
          lastSample = now;
          if (muted() || context.state !== 'running') {
            level = 0;
            heard = -Infinity;
            noMeter();
          } else {
            try { analyser.getFloatTimeDomainData(samples); }
            catch { analyser = null; return noMeter(); }
            let sum = 0;
            for (const x of samples) sum += x * x;
            // dBFS from the RMS amplitude. The short hold bridges syllables.
            const db = 10 * Math.log10(sum / samples.length);
            if (db >= -50) heard = now;
            const sound = now - heard < 450;
            level = sound ? Math.max(level * .64, Math.min(100, (db + 54) * 2.25)) : 0;
            display(Math.round(level), sound ? 'Sound detected' : 'Quiet');
          }
        }
        frame = requestAnimationFrame(sample);
      };
      sample(performance.now());
    },
    close() {
      remove?.();
      if (frame !== undefined) cancelAnimationFrame(frame);
      try { source?.disconnect(); } catch {}
      try { context?.close().catch(() => {}); } catch {}
    }
  };
}

// stop(true) cancels permission, recording or transcription, including when
// a late result belongs to a previous chat. Only an intentional stop or the
// time limit can send recorded bytes for transcription.
export function dictate({api, onText, onState, onLevel, onError}) {
  const request = new AbortController();
  const chunks = [];
  let recorder, stream, timer, meter, track, bytes = 0, finished = false, stopping = false;

  function interrupted() {
    if (!stopping) finish('Recording interrupted. Check your microphone and try again.');
  }

  function release() {
    clearTimeout(timer);
    track?.removeEventListener?.('ended', interrupted);
    track = undefined;
    meter?.close();
    meter = undefined;
    stream?.getTracks().forEach(track => track.stop());
    stream = undefined;
  }
  function finish(error, text) {
    if (finished) return;
    finished = true;
    release();
    chunks.length = 0;
    onState('idle');
    if (error) onError(error);
    else if (text) onText(text);
  }
  function stop(cancel = false) {
    if (finished || (stopping && !cancel)) return;
    stopping = true;
    if (cancel) request.abort();
    try {
      if (recorder?.state === 'recording') recorder.stop();
    } catch {
      return finish(cancel ? '' : 'Recording stopped unexpectedly. Please try again.');
    } finally {
      release();
    }
    if (cancel || !recorder) finish();
    else if (!finished) onState('transcribing');
  }
  async function transcribe() {
    if (finished) return;
    if (!stopping) return interrupted();
    if (!bytes) return finish('No audio recorded. Tap the microphone and speak before stopping.');
    const mime = (recorder.mimeType || chunks[0].type).split(';')[0].toLowerCase();
    const ext = {'audio/webm':'webm','audio/mp4':'mp4','audio/ogg':'ogg','audio/wav':'wav'}[mime];
    if (!ext) return finish('This browser recorded an unsupported format. Try Safari or Chrome.');
    const body = new FormData();
    body.append('file', new Blob(chunks, {type:mime}), 'dictation.' + ext);
    let response;
    try {
      response = await api('/api/v1/audio/transcriptions', {method:'POST', body, signal:request.signal, timeout:120000});
    } catch (error) {
      return finish(error?.status === 403 ? 'Voice input is disabled for this account.' :
        'Could not transcribe the recording. Check your connection and try again.');
    }
    const text = typeof response?.text === 'string' && response.text.trim();
    if (!text) return finish('No speech detected. Move closer to the microphone and try again.');
    finish('', text);
  }
  async function start() {
    onState('requesting');
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      return finish('Voice input requires a secure connection and a browser with microphone recording.');
    }
    try {
      if (onLevel) meter = microphoneLevel(onLevel);
      stream = await navigator.mediaDevices.getUserMedia({audio:true});
      if (finished) return release();
      track = stream.getAudioTracks?.()[0];
      if (track?.readyState === 'ended') return interrupted();
      track?.addEventListener?.('ended', interrupted);
      const type = ['audio/webm;codecs=opus','audio/mp4','audio/ogg;codecs=opus','audio/webm']
        .find(mime => MediaRecorder.isTypeSupported?.(mime));
      recorder = new MediaRecorder(stream, type ? {mimeType:type} : {});
      recorder.ondataavailable = ({data}) => {
        if (finished || !data.size) return;
        bytes += data.size;
        if (bytes > 12 * MiB) {
          finish('The recording is too large. Try a shorter message.');
          return;
        }
        chunks.push(data);
      };
      recorder.onerror = () => finish('Recording failed. Check the microphone and try again.');
      recorder.onpause = interrupted;
      recorder.onstop = () => queueMicrotask(transcribe);
      recorder.start(1000);
      if (recorder.state !== 'recording') return interrupted();
      timer = setTimeout(stop, 120000);
      onState('recording');
      meter?.connect(stream, track);
    } catch (error) {
      finish(error?.name === 'NotAllowedError' ? 'Allow microphone access in browser settings and try again.' :
        'Could not start recording. Check that your microphone is connected and available.');
    }
  }
  // Publish the cancel handler before even a synchronous permission/API failure
  // can clear the caller's recording state. Stay inside the tap's task.
  queueMicrotask(() => { if (!finished) start(); });
  return stop;
}
