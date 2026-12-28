import {paintOrbit} from './orbit.js'
import {openVoiceInput,loadPCM} from './voice-input.js'
import {createVoiceView} from './voice-view.js'
import {speak,speakable} from './voice-audio.js'
import {appName} from './brand.js'
import {recognize} from './recognizer.js'

const pauseKey='localgpt-voice-pause-ms'
const manualKey='localgpt:voice:manual'
const asrKey='localgpt:voice:recognizer'
function savedPause(){
 try{
  if(localStorage.getItem(manualKey)==='1')return 0
  const v=Number(localStorage.getItem(pauseKey))
  if([700,800,1100,1800].includes(v))return v
 }catch{}
 return 800
}

// Voice uses the existing chat dispatcher. Only this call owns these buffers,
// permission callbacks and playback nodes, even after rapid close/re-open.
export function openCall({api,sendSpoken,onEnd}){
 const controller=new AbortController(),signal=controller.signal
 const state={phase:'opening',level:0,heard:false,elapsed:0,quiet:0,pause:savedPause(),
   muted:false,detail:'',caption:'',speaker:'',recognizer:'server',asrState:'server'}
 let local
 let context,mic,held,work,clipPlayer,playback,ended=false,failed=false,releaseTimer
 let lastSound=-Infinity,peak=0,updated=0,lastCaption=0,pendingHint=''
 const view=createVoiceView({onMute:mute,onEnd:end,onAction:action,onDiscard:discard,onPause:setPause,onRecognizer:choose,pause:state.pause})
 const visual=animate(view.canvas)
 function choose(code){
  if(signal.aborted||work||!['opening','loading','ready','muted'].includes(state.phase)||!['server','en','fr'].includes(code))return
  if(!mic.setPCM(null))return
  local?.close()
  local=null
  state.recognizer=code
  try{localStorage.setItem(asrKey,code)}catch{}
  if(code==='server'){
   state.asrState='server'
   mic.setBlocked(false)
   view.update(state)
   return
  }
  state.asrState='loading'
  state.asrProgress=0
  mic.setBlocked(true)
  show('loading')
  // Compile the audio worklet while weights load. Failure switches back
  // immediately instead of waiting for a full download on older browsers.
  const prepare=loadPCM(context)
  local=recognize(code,{
   async status(next,percent){
    if(next==='ready'){
     try{await prepare}catch{return}
     if(local!==owner||state.asrState!=='loading')return
    }
    if(signal.aborted)return
    const loading=state.asrState==='loading'
    state.asrState=next
    state.asrProgress=percent
    if(next!=='loading'){
     if(next==='ready')mic.setPCM(local.pcm)
     else{
      mic.detachPCM()
      if(state.speaker==='You'&&(!work||work==='stt'||work==='review'))state.caption=state.speaker=''
     }
     if(loading)mic.setBlocked(false)
    }
    view.update(state)
   },
   caption(text){
    if(signal.aborted||work)return
    state.speaker=text?'You':''
    state.caption=text
    view.update(state)
   }
  })
  const owner=local
  const timer=setTimeout(()=>owner.fallback(),12000)
  prepare.catch(()=>owner.fallback()).finally(()=>clearTimeout(timer))
 }
 function show(phase,extra={}){
  if(ended)return
  Object.assign(state,{phase,detail:'',level:0,heard:false,quiet:0,elapsed:0},extra)
  view.update(state)
  visual.set(phase,0)
 }
 function onInput(data){
  if(ended||failed||work||state.asrState==='loading')return
  const now=performance.now()
  const input=['ready','recording','pause'].includes(data.phase)
  if(!input){peak=0;lastSound=-Infinity}
  const rms=data.level
  if(rms>.0035)lastSound=now
  const level=rms<=.001?0:Math.min(100,(20*Math.log10(rms)+60)*100/42)
  if(state.phase!==data.phase||now-updated>=45){
   peak=Math.max(level,peak-(now-updated)*.23)
   updated=now
   const phase=data.phase==='blocked'?'transcribing':data.phase
   const detail=phase==='ready'&&pendingHint?pendingHint:state.phase===phase?state.detail:''
   if(phase==='ready'||phase==='recording')pendingHint=''
   if(data.phase==='recording'&&!['recording','pause'].includes(state.phase)){state.caption='';state.speaker=''}
   Object.assign(state,data,{phase,level:peak,heard:now-lastSound<275,detail})
   view.update(state)
  }
  visual.set(state.phase,rms)
 }
 function setPause(value){
  state.pause=value
  try{
   if(value===0)localStorage.setItem(manualKey,'1')
   else{
    localStorage.removeItem(manualKey)
    localStorage.setItem(pauseKey,String(value))
   }
  }catch{}
  view.update(state)
 }
 function discard(){
  if(ended||failed)return
  if(held){
   held=null
   state.caption=state.speaker=''
   listen('Recording discarded. Speak to try again.')
  }else if(state.phase==='recording'||state.phase==='pause'){
   pendingHint='Recording discarded. Speak to try again.'
   mic.discard()
  }
 }
 function mute(){
  if(ended||failed)return
  state.muted=!state.muted
  mic.setMuted(state.muted)
  view.update(state)
 }
 function end(){
  if(ended)return
  ended=true
  controller.abort()
  stop()
  visual.destroy()
  view.destroy()
  onEnd()
 }
 function stop(){
  clearTimeout(releaseTimer)
  playback?.abort()
  local?.close()
  mic?.close()
  if(context&&context.state!=='closed')context.close().catch(()=>{})
  held=work=clipPlayer=playback=null
 }
 function fail(detail){
  if(ended||failed)return
  failed=true
  controller.abort()
  stop()
  show('error',{detail})
 }
 function action(){
  switch(state.phase){
   case 'recording':case 'pause':mic.sendNow();break
   case 'error':end();break
   case 'review':case 'retry':if(held)transcribe(held);break
   case 'suspended':context.resume().catch(()=>fail('Microphone paused. Try a new call.'));break
   case 'play':clipPlayer?.resume().catch(()=>fail('Unable to play. The answer is in chat.'));break
   case 'preparing':case 'speaking':
    playback?.abort()
    if(work==='model')show('thinking',{detail:'Finishing the answer in chat',speaker:'',caption:''})
    break
  }
 }
 function listen(detail=''){
  if(signal.aborted)return
  work=null
  lastSound=-Infinity;peak=0
  pendingHint=detail
  mic.setBlocked(false)
 }
 function captured(file,{review,pcm,transcript}){
  if(signal.aborted||document.hidden)return
  // Keep the original encoded clip until local finalization succeeds. Never
  // submit a tentative caption, even if the worker dies while finalizing.
  if(!pcm&&state.asrState==='ready')local.fallback()
  const clip={file,final:pcm?(transcript??local.finish()):null}
  if(!review)return transcribe(clip)
  work='review'
  held=clip
  show('review')
 }
 async function transcribe(clip){
  if(signal.aborted||document.hidden)return
  work='stt'
  held=null
  show('transcribing')
  let result
  try{
   const final=await clip.final
   if(signal.aborted||document.hidden)return
   if(final!=null)result={text:final}
   else{
    const body=new FormData()
    body.append('file',clip.file)
    result=await api('/api/localgpt/transcribe',{method:'POST',body,signal,timeout:95000})
   }
  }catch(e){
   if(signal.aborted)return
   if(e.status===413)return fail('That recording was too long. Try a shorter message.')
   if([401,403].includes(e.status))return fail('Check voice permissions for your account.')
   held=clip
   work='retry'
   show('retry',{detail:'Could not transcribe. Retry or end to discard.'})
   return
  }
  if(signal.aborted||document.hidden)return
  const text=typeof result?.text==='string'?result.text.trim():''
  if(!text){
   state.caption=state.speaker=''
   return listen('No speech detected. Try again.')
  }
  clip=null
  work='model'
  show('thinking',{caption:text,speaker:'You'})
  const output=playback=new AbortController()
  let audioError,started=false,latest=''
  lastCaption=-Infinity
  function feed(value,chat,final){
   if(output.signal.aborted||audioError)return
   if(!clipPlayer){
    const player=clipPlayer=speak({chat,api,context,signal:output.signal,
     onCaption:caption=>{started=true;show('speaking',{caption,speaker:appName})},
     onSound:rms=>visual.set(state.phase,rms),
     onPlayNeeded:()=>show('play'),
     onWaiting:()=>show('preparing',{detail:'Preparing the next sentence'})
    })
    // Audio may finish or fail before the model has completed the message.
    player.done.catch(e=>{audioError=e})
   }
   clipPlayer.update(value,final)
  }
  function progress(value,phase,chat,early){
   if(work!=='model'||signal.aborted||output.signal.aborted)return
   if(early&&chat&&value&&value!==latest){feed(value,chat,false);latest=value}
   if(started||state.phase==='play')return
   const now=performance.now()
   const caption=value&&speakable(value).slice(-240)
   if(caption){
    if(now-lastCaption<55)return
    lastCaption=now
    show('thinking',{caption,speaker:appName})
   }else if(['Waiting for the model','Using a tool','Calculating','Reconnecting'].includes(phase))show('thinking',{detail:phase+'…'})
  }
  let reply
  try{reply=await sendSpoken(text,signal,progress)}catch(e){
   output.abort()
   if(!signal.aborted)fail(e.message)
   return
  }
  if(signal.aborted||document.hidden)return
  work='playback'
  if(!output.signal.aborted){
   if(!started&&state.phase!=='play')show('preparing',{speaker:appName,caption:speakable(reply.text).slice(0,200)})
   feed(reply.text,reply.chat,true)
   try{await clipPlayer.done}catch(e){audioError=e}
   if(audioError&&!signal.aborted&&!output.signal.aborted)return fail(audioError.message||'Voice unavailable. The answer is in chat.')
  }
  if(signal.aborted)return
  clipPlayer=playback=null
  // Leave the mic disabled briefly while the speaker tail drains.
  releaseTimer=setTimeout(()=>listen(),240)
 }
 try{
  context=new (window.AudioContext||window.webkitAudioContext)()
  context.resume().catch(()=>{})
  mic=openVoiceInput({context,onUpdate:onInput,onClip:captured,onError:fail,getPause:()=>state.pause})
  try{const saved=localStorage.getItem(asrKey);if(__ASR_ENABLED__&&(saved==='en'||saved==='fr'))choose(saved)}catch{}
 }catch{fail('This browser could not start voice. Try Safari or Chrome.')}
 return {end}
}
// Input and output samples affect the same mark, but the speaker signal
// never enters the microphone meter.
function animate(canvas){
 const ctx=canvas.getContext('2d')
 const motion=matchMedia('(prefers-reduced-motion: reduce)')
 let frame=0,mode='listening',phase=0,gain=0,target=0,last=0,dirty=true,disposed=false
 function schedule(){if(!frame&&!disposed&&ctx&&!document.hidden)frame=requestAnimationFrame(draw)}
 function resize(){
  const n=Math.max(1,Math.min(560,Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2.5))))
  if(canvas.width!==n||canvas.height!==n){canvas.width=n;canvas.height=n}
  dirty=true;schedule()
 }
 function draw(now){
  frame=0
  if(disposed||document.hidden)return
  const dt=Math.max(.001,Math.min(.065,(now-last)/1000))
  last=now
  const before=gain
  gain=motion.matches||mode==='muted'?0:gain+(target-gain)*(1-Math.exp(-dt/(target>gain?.05:.18)))
  if(gain<.002)gain=0
  const rate=motion.matches||mode==='muted'?0:mode==='thinking'?.53:gain*1.72
  phase+=rate*dt
  if(dirty||rate||before!==gain)paintOrbit(ctx,canvas.width,phase,gain,mode)
  dirty=false
  if(rate)schedule()
 }
 function set(state,rms){
  if(disposed)return
  const next=state==='speaking'?'speaking':['opening','loading','thinking','transcribing','preparing'].includes(state)?'thinking':
   ['recording','ready','pause'].includes(state)?'listening':'muted'
  if(mode!==next){mode=next;dirty=true}
  target=!motion.matches&&rms>.0035?Math.min(1,Math.log1p((rms-.0035)*72)/2.15):0
  if(dirty||target||gain)schedule()
 }
 const size=new ResizeObserver(resize)
 size.observe(canvas)
 motion.addEventListener('change',resize)
 resize()
 return {set,destroy(){disposed=true;size.disconnect();motion.removeEventListener('change',resize);cancelAnimationFrame(frame)}}
}
