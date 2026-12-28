// One mic per call. The caller owns the unlocked context, playback and uploads.
// No samples are routed to speakers or retained once the turn has been handed off.
const types = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus', 'audio/webm']
const extensions = {'audio/webm':'webm', 'audio/mp4':'mp4', 'audio/ogg':'ogg', 'audio/wav':'wav'}
const failed = 'The recording was interrupted. Check your microphone and start a new call.'

// Optional mono capture. The audio thread owns the last 250 ms of listening
// samples. No PCM leaves it before a recording starts. There is no output.
const pcmModule = `
const rate = 16000, taps = 64, phases = 32
// Low-pass before decimating. Fractional phases avoid drift on 44.1 kHz input.
const filters = Array.from({length:phases+1}, (_, phase) => {
  const f = new Float32Array(taps), cutoff = .45*Math.min(1,rate/sampleRate)
  let sum = 0
  for (let i=0;i<taps;i++) {
    const x = Math.PI*(i-(taps/2-1)-phase/phases)
    sum += f[i] = (x ? Math.sin(2*cutoff*x)/x : 2*cutoff)*(.5+.5*Math.cos(x*2/taps))
  }
  for (let i=0;i<taps;i++) f[i] /= sum
  return f
})
registerProcessor('localgpt-mono16',class extends AudioWorkletProcessor {
  constructor(options) {
    super()
    this.from = options.processorOptions.from
    this.history = new Float32Array(taps)
    this.preroll = new Float32Array(4000)
    this.block = new Float32Array(400)
    this.phase = this.pos = this.past = this.used = 0
    this.port.onmessage = ({data}) => {
      if (data === 'start') {
        const n = Math.min(this.past, this.preroll.length)
        const prefix = new Float32Array(n)
        for (let i=0;i<n;i++) prefix[i] = this.preroll[(this.past-n+i)%this.preroll.length]
        if (n) this.port.postMessage(prefix,[prefix.buffer])
        this.preroll = null
      } else {
        this.done = true
        if (data === 'finish') {
          if (this.used) this.port.postMessage(this.block.slice(0,this.used))
          this.port.postMessage(null)
        }
      }
    }
  }
  process(inputs) {
    if (this.done) return false
    const input = inputs[0][0]
    if (!input || currentTime < this.from) return true
    for (let i=0;i<input.length;i++) {
      this.pos = (this.pos-1)&(taps-1)
      this.history[this.pos] = input[i]
      this.phase += rate
      while (this.phase >= sampleRate) {
        this.phase -= sampleRate
        const filter = filters[Math.round(this.phase*phases/rate)]
        let value = 0
        for (let j=0;j<taps;j++) value += this.history[(this.pos+j)&(taps-1)]*filter[j]
        if (this.preroll) this.preroll[this.past++%this.preroll.length] = value
        else {
          this.block[this.used++] = value
          if (this.used === this.block.length) {
            this.port.postMessage(this.block,[this.block.buffer])
            this.block = new Float32Array(400)
            this.used = 0
          }
        }
      }
    }
    return true
  }
})
`

const modules = new WeakMap()
export async function loadPCM(context) {
  if (!modules.has(context)) {
    const url = URL.createObjectURL(new Blob([pcmModule], {type:'text/javascript'}))
    try { modules.set(context, context.audioWorklet.addModule(url).finally(() => URL.revokeObjectURL(url))) }
    catch (error) { URL.revokeObjectURL(url); throw error }
  }
  await modules.get(context)
}

// Each reader gets a fresh processor so no pre-roll crosses mute or playback.
function capturePCM(reader, from, receive, failed) {
  let node, timer, drained, closed = false
  function close() {
    if (closed) return
    closed = true
    clearTimeout(timer)
    if (node) {
      node.port.onmessage = node.port.onmessageerror = node.onprocessorerror = null
      try { reader.disconnect(node) } catch {}
      try { node.port.postMessage('close') } catch {}
      node.port.close()
    }
    drained?.()
  }
  function fail() {
    if (closed) return
    close()
    failed()
  }
  loadPCM(reader.context).then(() => {
    if (closed) return
    node = new AudioWorkletNode(reader.context, 'localgpt-mono16', {
      numberOfOutputs:0, channelCount:1, channelCountMode:'explicit', processorOptions:{from}
    })
    node.onprocessorerror = node.port.onmessageerror = fail
    node.port.onmessage = ({data}) => {
      if (closed) return
      if (data === null) return close()
      try { receive(data) } catch { fail() }
    }
    reader.connect(node)
  }).catch(fail)
  return {
    close,
    start() {
      if (closed || !node) return false
      try { node.port.postMessage('start') } catch { fail(); return false }
      return true
    },
    finish() {
      if (closed) return
      return new Promise(resolve => {
        drained = resolve
        timer = setTimeout(fail,250)
        try { node.port.postMessage('finish') } catch { fail() }
      })
    }
  }
}

export function openVoiceInput({context, onUpdate, onClip, onError, getPause, pcm}) {
  let stream, track, reader, analyser, bins, samples, frame, turn, mime
  let waiting
  let closed = false, muted = false, blocked = false, openingUntil = 0, first = true
  const pause = () => {
    const value = getPause()
    if (value === 0) return 0 // explicit send only
    const ms = Number(value)
    return Number.isFinite(ms) && ms > 0 ? ms : 1100
  }

  function report(phase, level = 0, now = performance.now(), deadline = pause()) {
    const recording = turn?.recorder.state === 'recording' && !turn.sending
    onUpdate({phase, level, recording, pause:pause(), deadline,
      elapsed:recording ? now - turn.start : 0,
      quiet:recording ? now - turn.sound : 0})
  }

  function resetReader() {
    waiting?.close()
    waiting = undefined
    cancelAnimationFrame(frame)
    frame = undefined
    reader?.disconnect()
    reader = analyser = bins = samples = undefined
  }

  function cancelTurn() {
    const old = turn
    if (!old) return
    turn = undefined
    old.tap?.close()
    // A failed caption worker must never prevent stopping the microphone.
    try { old.pcm?.cancel() } catch {}
    clearTimeout(old.timer)
    old.chunks.length = 0
    const recorder = old.recorder
    recorder.ondataavailable = recorder.onstop = recorder.onerror = recorder.onpause = null
    if (recorder.state !== 'inactive') try { recorder.stop() } catch {}
  }

  function close() {
    if (closed) return
    closed = true
    context?.removeEventListener('statechange', sync)
    track?.removeEventListener('ended', ended)
    track?.removeEventListener('mute', sync)
    track?.removeEventListener('unmute', sync)
    cancelTurn()
    resetReader()
    stream?.getTracks().forEach(t => t.stop())
    track = stream = undefined
  }

  function fail(message) {
    if (closed) return
    close()
    onError(message)
  }
  function ended() { fail('Microphone disconnected. Reconnect it and start a new call.') }

  function phase() {
    if (muted) return 'muted'
    if (blocked || turn?.sending) return 'blocked'
    if (!track) return 'opening'
    if (track.muted) return 'interrupted'
    if (context.state !== 'running') return 'suspended'
    return 'ready'
  }

  // Detach only the optional worklet. A failed worker must leave the
  // recorder, its deadline, and the user's send/discard choice intact.
  function detachPCM() {
    const old = pcm
    pcm = undefined
    waiting?.close()
    waiting = undefined
    if (turn?.pcm) {
      turn.tap.close()
      turn.pcm = undefined
      try { old?.cancel() } catch {}
    }
    return old
  }
  function unavailable() {
    const old = detachPCM()
    try { old?.unavailable() } catch {}
  }
  function setPCM(client) {
    if (closed || turn) return false
    waiting?.close()
    waiting = undefined
    pcm = client
    if (reader && pcm) {
      waiting = capturePCM(reader, openingUntil, data => {
        if (!turn?.pcm) return
        turn.samples += data.length
        turn.pcm.push(data)
      }, unavailable)
    }
    return true
  }

  function sync() {
    if (closed) return
    if (context.state === 'closed') return fail(failed)
    if (track?.readyState === 'ended') return ended()
    if (context.state !== 'running') cancelTurn()
    const state = phase()
    if (track) {
      // Device mute can clear only after the track has been enabled again.
      track.enabled = !muted && !blocked && !turn?.sending && context.state === 'running'
    }
    if (state !== 'ready') {
      if (!turn?.sending) cancelTurn()
      resetReader()
      report(state)
      return
    }
    if (reader) return
    // Reconnect both nodes after blocking. Otherwise the stream's buffered samples
    // or the analyser's smoothed spectrum can trigger a new turn in silence.
    try {
      reader = context.createMediaStreamSource(stream)
      analyser = context.createAnalyser()
      analyser.minDecibels = -55
      analyser.maxDecibels = -30
      bins = new Uint8Array(analyser.frequencyBinCount)
      samples = new Float32Array(analyser.fftSize)
      reader.connect(analyser)
      // Discard the device queue and a complete FFT window after playback.
      // Keep using the fresh reader while draining, with no frequency history.
      openingUntil = context.currentTime + (first ? 0 : .065 + analyser.fftSize / context.sampleRate)
      first = false
      setPCM(pcm)
    } catch { return fail('Could not read the microphone. Check your audio settings and try again.') }
    frame = requestAnimationFrame(sample)
    report(context.currentTime < openingUntil ? 'opening' : 'ready')
  }

  function start(now) {
    const recorder = new MediaRecorder(stream, mime ? {mimeType:mime} : {})
    const current = turn = {recorder, start:now, sound:now, chunks:[], bytes:0, sending:false}
    recorder.ondataavailable = ({data}) => {
      if (turn !== current || !data.size) return
      current.bytes += data.size
      if (current.bytes > 8 * 1024 * 1024) return fail('Recording too large. Try a shorter message.')
      current.chunks.push(data)
    }
    recorder.onerror = recorder.onpause = () => { if (turn === current) fail(failed) }
    recorder.onstop = async () => {
      if (current.drain) await current.drain
      if (turn !== current) return
      if (!current.sending || !current.bytes) return fail(failed)
      if (document.hidden || muted || context.state !== 'running') return discard()
      const type = (recorder.mimeType || current.chunks[0].type || mime || '').split(';')[0].toLowerCase()
      const ext = extensions[type]
      if (!ext) return fail('This audio format is unsupported. Try Safari or Chrome.')
      const file = new File(current.chunks, 'voice.' + ext, {type})
      if (current.pcm && !current.samples) unavailable()
      clearTimeout(current.timer)
      turn = undefined
      blocked = true
      onClip(file, {review:current.review, pcm:!!current.pcm, transcript:current.transcript})
    }
    recorder.start(1000)
    if (recorder.state !== 'recording') return fail(failed)
    if (waiting?.start()) {
      current.tap = waiting
      waiting = undefined
      current.pcm = pcm
      current.samples = 0
      try {
        if (pcm.start() === false) {
          current.tap.close()
          current.pcm = undefined
        }
      } catch { unavailable() }
    } else {
      // The first sound may precede worklet startup. Keep the whole encoded
      // turn for fallback instead of recognizing a partial recording.
      waiting?.close()
      waiting = undefined
    }
    // At the duration limit manual mode stops locally and waits for consent.
    current.timer = setTimeout(() => sendNow(true), 120000)
  }

  function sendNow(atLimit = false) {
    if (closed || !turn || turn.sending) return false
    if (phase() !== 'ready' || track.readyState !== 'live') { sync(); return false }
    if (turn.recorder.state !== 'recording') { fail(failed); return false }
    turn.review = atLimit && pause() === 0
    turn.sending = true
    // Let the recognizer finish from the drained samples while the browser
    // encodes its last packet. Delivery still requires a valid, uncancelled clip.
    const current = turn
    current.drain = current.tap?.finish()?.then(() => {
      if (turn !== current || !current.samples || !current.pcm?.finish) return
      try { current.transcript = current.pcm.finish() } catch { unavailable() }
    })
    clearTimeout(turn.timer)
    turn.timer = setTimeout(() => fail(failed), 12000)
    try { turn.recorder.stop() } catch { fail(failed); return false }
    sync()
    return true
  }

  function sample(now) {
    if (closed || !reader) return
    if (phase() !== 'ready' || track.readyState !== 'live') return sync()
    try {
      analyser.getFloatTimeDomainData(samples)
      if (context.currentTime < openingUntil) {
        frame = requestAnimationFrame(sample)
        return
      }
      analyser.getByteFrequencyData(bins)
      if (bins.some(value => value > 0)) {
        if (!turn) start(now)
        if (!turn) return
        turn.sound = now
      }
    } catch { return fail(failed) }
    let sum = 0
    for (const x of samples) sum += x*x
    const quiet = turn ? now - turn.sound : 0
    const delay = pause()
    let deadline = delay
    if (delay && turn?.pcm?.endpoint) {
      try {
        const value = turn.pcm.endpoint({quiet,delay,elapsed:now-turn.start})
        if (Number.isFinite(value) && value > 0) deadline = value
      } catch { unavailable() }
    }
    if (turn && delay && quiet >= deadline) return sendNow()
    frame = requestAnimationFrame(sample)
    report(!turn ? 'ready' : delay && quiet > 160 ? 'pause' : 'recording', Math.sqrt(sum / samples.length), now, deadline)
  }

  function discard() {
    if (closed) return
    cancelTurn()
    resetReader()
    sync()
  }
  function setMuted(value) {
    if (closed || muted === !!value) return
    muted = !!value
    if (muted) cancelTurn()
    sync()
  }
  function setBlocked(value) {
    if (closed || blocked === !!value) return
    blocked = !!value
    if (blocked) cancelTurn()
    sync()
  }

  // Request within the tap itself. All callbacks run after the caller has the
  // controls, including unsupported browsers and synchronous permission errors.
  async function open() {
    if (!context || !navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      return queueMicrotask(() => fail('Voice mode needs a secure connection and a browser with microphone recording.'))
    }
    try {
      mime = types.find(type => MediaRecorder.isTypeSupported?.(type))
      const pending = navigator.mediaDevices.getUserMedia({audio:{
        echoCancellation:true, noiseSuppression:true, autoGainControl:true
      }})
      // Parallelize module setup with the permission prompt. The reader
      // handles a shared module rejection once permission has been granted.
      if (pcm && context.audioWorklet) loadPCM(context).catch(() => {})
      context.addEventListener('statechange', sync)
      queueMicrotask(() => { if (!closed && !track) sync() })
      const input = await pending
      if (closed) { input.getTracks().forEach(t => t.stop()); return }
      stream = input
      track = stream.getAudioTracks()[0]
      if (!track || stream.getTracks().length !== 1) return fail(failed)
      track.addEventListener('ended', ended)
      track.addEventListener('mute', sync)
      track.addEventListener('unmute', sync)
      sync()
    } catch (error) {
      queueMicrotask(() => fail(error?.name === 'NotAllowedError' ?
        'Allow microphone access in browser settings and try again.' :
        'Could not open your microphone. Check your audio input and try again.'))
    }
  }

  open()
  return {setMuted, setBlocked, setPCM, detachPCM, sendNow, discard, close}
}
