import {createElement,PhoneOff,MicOff,Play,SkipForward,Captions} from 'lucide'
import {appName} from './brand.js'
import {btn,icon,node} from './view.js'

const glyph=(item,size=22)=>typeof item==='string'?icon(item,size):
  createElement(item,{width:size,height:size,'stroke-width':1.8,'aria-hidden':true})
const phases={
 opening:['Opening microphone','Allow microphone access if asked.'],
 loading:['Loading captions','Microphone paused'],
 ready:['Listening','Speak to start recording'],
 recording:['Recording','', 'Send now','up'],
 pause:['Recording','', 'Send now','up'],
 transcribing:['Transcribing','Recording stopped'],
 review:['Recording stopped','2 minute limit reached. Nothing sent.','Send now','up'],
 thinking:['Preparing reply','Microphone paused'],
 preparing:['Preparing audio','Microphone paused','Skip reply',SkipForward],
 speaking:['Speaking','Microphone paused','Skip reply',SkipForward],
 muted:['Muted','Unmute to start listening'],
 interrupted:['Mic interrupted','Check your audio input'],
 suspended:['Input paused','Resume to keep talking','Resume microphone','mic'],
 error:['Voice paused','Return to chat to try again','Back to chat','chat'],
 retry:['Audio kept','Retry or end the call to discard it','Retry transcription','again'],
 play:['Reply ready','Tap play to hear the reply','Play reply',Play]
}
function text(el,value){
 if(el.textContent!==value)el.textContent=value
}
function buttonLabel(el,label,shape){
 if(el.getAttribute('aria-label')===label)return
 el.setAttribute('aria-label',label)
 el.title=label
 el.replaceChildren(glyph(shape,22),node('span','',label))
}
const seconds=ms=>(ms/1000).toFixed(1)+' s'

export function createVoiceView({onMute,onEnd,onAction,onDiscard,onPause,onRecognizer,pause}){
 const dialog=node('dialog','voiceView')
 dialog.setAttribute('aria-label','Voice mode')
 const surface=node('div','voiceLayout')
 const header=node('div','voiceHead')
 const speed=node('label','voiceSpeed')
 const speedLabel=node('span')
 const selector=node('select')
 selector.setAttribute('aria-label','Pause before sending')
 const adaptivePause=ms=>currentState==='ready'&&(ms===800||ms===1100)
 const minimumPause=ms=>ms===800?500:700
 const pauseTitle=(ms,title)=>adaptivePause(ms)?'Smart pause · '+seconds(minimumPause(ms)).replace(' s','')+'–1.7 s':title+' · '+seconds(ms)
 const presets=[[800,'Natural'],[700,'Quick'],[1100,'Balanced'],[1800,'Relaxed']]
 for(const [ms,title] of presets){
  selector.add(new Option(title+' · '+seconds(ms),String(ms)))
 }
 selector.add(new Option('Tap to send','0'))
 const setPause=ms=>{
  if(selector.value!==String(ms))selector.value=String(ms)
  text(speedLabel,adaptivePause(ms)?'Smart '+seconds(minimumPause(ms)):ms?'Pause '+seconds(ms):'Tap to send')
 }
 selector.onchange=()=>{
  const next=Number(selector.value)
  setPause(next)
  onPause(next)
 }
 speed.append(icon('clock',16),speedLabel,icon('down',15),selector)
 const brand=node('strong','',appName)
 brand.tabIndex=-1
 brand.autofocus=true
 const identity=node('div','voiceIdentity')
 const engine=node('span','voiceRecognizerStatus')
 engine.setAttribute('role','status')
 identity.append(brand,engine)
 header.append(identity,speed)

 // Use the free space above Mute until a turn starts. Keep the actual engine
 // visible by the call title even after the controls change to Discard/Send.
 const recognition=node('label','voiceRecognizer')
 const settings=node('span','voiceRecognizerTitle')
 const value=node('span','voiceRecognizerChoice')
 const language=node('span')
 const note=node('span','voiceRecognizerNote')
 const select=node('select')
 select.id='voice-recognizer'
 note.id='voice-recognizer-note'
 select.setAttribute('aria-label','Transcription')
 select.setAttribute('aria-describedby',note.id)
 select.add(new Option('Server · Whisper','server'))
 const packs=node('optgroup')
 packs.label='TinyASR · ~36 MB first use · Server fallback'
 const languages={en:'English',fr:'Français'}
 for(const [code,name] of Object.entries(languages)){
  packs.append(new Option('On device · '+name,code))
 }
 select.append(packs)
 value.append(language,icon('down',16))
 settings.append(glyph(Captions,20),node('span','','Live captions'),value)
 recognition.append(settings,note,select)
 let currentCode,currentState,progress
 select.onchange=()=>{
  if(select.disabled){select.value=currentCode;return}
  onRecognizer?.(select.value)
 }
 function recognizer(s){
  const code=s.recognizer||'server'
  const state=s.asrState||'server'
  if(code!==currentCode||state!==currentState){
   currentCode=select.value=code
   currentState=dialog.dataset.asr=state
   presets.forEach(([ms,title],i)=>{selector.options[i].text=pauseTitle(ms,title)})
   if(lastPause!==undefined)setPause(lastPause)
   text(language,languages[code]||'Off')
   text(note,state==='loading'?'Switch to Server to start now':
    state==='fallback'?'TinyASR unavailable · Using Whisper':
    state==='ready'?'On device · Falls back to server':
    '~36 MB download · Falls back to server')
   engine.setAttribute('aria-live',state==='loading'?'off':'polite')
   if(state!=='loading')text(engine,state==='ready'?'TinyASR · '+languages[code]:
    state==='fallback'?'Server fallback':'Whisper · Server')
   progress=undefined
  }
  if(state==='loading'){
   const next=Number.isFinite(s.asrProgress)?Math.max(0,Math.min(100,Math.round(s.asrProgress))):null
   if(progress===next)return
   progress=next
   text(engine,next==null?'Loading TinyASR…':'Loading '+next+'%')
   if(next==null)download.removeAttribute('value')
   else download.value=next
  }
 }

 const stage=node('div','voiceStage')
 const loop=node('div','voiceLoop')
 const canvas=node('canvas','voiceCanvas')
 stage.setAttribute('aria-hidden','true')
 const ns='http://www.w3.org/2000/svg'
 const ring=document.createElementNS(ns,'svg')
 ring.setAttribute('viewBox','0 0 100 100')
 const circle=document.createElementNS(ns,'circle')
 for(const [key,value] of Object.entries({cx:50,cy:50,r:48,pathLength:100}))circle.setAttribute(key,value)
 const arc=circle.cloneNode()
 ring.append(circle,arc)
 loop.append(canvas,ring)
 stage.append(loop)

 const feedback=node('div','voiceFeedback')
 const title=node('div','voiceTitle')
 const status=node('strong','voiceStatus')
 status.setAttribute('role','status')
 const timer=node('span','voiceTimer')
 timer.setAttribute('role','timer')
 title.append(status,timer)
 const message=node('p','voiceDetail')
 const download=node('progress','voiceDownload')
 download.setAttribute('aria-label','Loading TinyASR')
 download.max=100
 const signal=node('div','voiceLevel')
 const label=node('span','voiceSignal')
 const meter=node('div','voiceMeter')
 for(const [name,value] of Object.entries({role:'meter','aria-label':'Microphone level','aria-valuemin':'0','aria-valuemax':'100','aria-valuenow':'0'})){
  meter.setAttribute(name,value)
 }
 const bars=Array.from({length:24},(_,i)=>{
   const bar=node('i')
   bar.style.setProperty('--tone',String(Math.round(223-i*1.6)))
   return bar
 })
 meter.append(...bars)
 signal.append(label,meter)
 feedback.append(title,message,download,signal)

 const caption=node('div','voiceCaption')
 const speaker=node('strong')
 const quote=node('p')
 quote.dir='auto'
 caption.append(speaker,quote)
 const dock=node('div','voiceDock')
 const mute=btn('Mute','mic',()=>onMute(),'voiceMute')
 mute.append(node('span','','Mute'))
 const hangup=btn('End call',null,()=>onEnd(),'voiceEnd')
 hangup.append(glyph(PhoneOff),node('span','','End call'))
 const action=btn('',null,()=>onAction(),'voiceAction')
 const discard=btn('Discard','again',()=>onDiscard(),'voiceDiscard')
 discard.append(node('span','','Discard'))
 dock.append(recognition,discard,action,mute,hangup)
 surface.append(header,stage,feedback,caption,dock)
 dialog.append(surface)
 dialog.oncancel=event=>{event.preventDefault();onEnd()}
 let lastLevel=0,lastArc=-1,lastPhase='',lastMuted,lastPause,disposed=false
 function update(s){
  if(disposed)return
  const {phase,elapsed=0,quiet=0,muted=false,heard=false}=s
  const delay=s.pause??pause??800
  const [heading,hint,cta,shape]=phases[phase]||phases.error
  const live=phase==='recording'||phase==='pause'
  const listening=phase==='ready'||live
  const answering=phase==='thinking'&&s.speaker===appName&&!!s.caption
  const reply=s.speaker===appName
  recognizer(s)
  text(status,answering?'Answering':heading)
  const changing=phase!==lastPhase||lastMuted!==muted||lastPause!==delay
  if(changing){
   dialog.dataset.phase=lastPhase=phase
   dialog.toggleAttribute('data-muted',muted)
   lastMuted=muted
   if(delay!==lastPause)setPause(lastPause=delay)
   const selectable=__ASR_ENABLED__ && ['opening','ready','muted','loading'].includes(phase)
   if(!selectable&&document.activeElement===select)status.focus({preventScroll:true})
   recognition.hidden=select.disabled=!selectable
   download.hidden=phase!=='loading'
   timer.hidden=!live
   signal.hidden=!listening||muted
   ring.style.visibility=phase==='pause'&&delay?'visible':'hidden'
   discard.hidden=!(live||phase==='review'||phase==='retry')
   if(discard.hidden&&document.activeElement===discard)status.focus({preventScroll:true})
   mute.disabled=phase==='error'
   buttonLabel(mute,muted?'Unmute':'Mute',muted?MicOff:'mic')
   if(cta)buttonLabel(action,cta,shape)
   if(!cta&&document.activeElement===action)status.focus({preventScroll:true})
   action.hidden=!cta
  }
  if(live){
   const secs=Math.max(0,Math.floor(elapsed/1000))
   text(timer,Math.floor(secs/60)+':'+String(secs%60).padStart(2,'0'))
  }
  let detail=s.detail||hint
  const adaptive=adaptivePause(delay)
  if(phase==='ready'&&!s.detail)detail=adaptive?'Speak to record · Sends when you finish':delay?'Speak to record · Sends after '+seconds(delay):'Speak to record · Send when ready'
  if(live&&!delay)detail=elapsed>=110000?'Recording stops at 2:00 · Tap to send':'Take your time · Tap to send'
  else if(phase==='pause'){
   const target=s.deadline??delay
   const remaining=Math.max(0,target-quiet)
   const part=target>0?Math.round(100*remaining/target):0
   if(lastArc!==part)arc.style.strokeDashoffset=String(100-(lastArc=part))
   detail='Sending in '+seconds(Math.max(100,Math.ceil(remaining/100)*100))+' · Speak to continue'
  }else if(phase==='recording')detail=adaptive?'Listening for the end of your sentence':'Sends after '+seconds(delay)+' of silence'
  text(message,detail)
  text(label,heard&&listening&&!muted?'Sound detected':'Quiet')
  const level=listening&&!muted?Math.round(Math.max(0,Math.min(100,s.level||0))):0
  if(lastLevel!==level){
   meter.setAttribute('aria-valuenow',String(level))
   const a=Math.ceil(lastLevel*bars.length/100),b=Math.ceil(level*bars.length/100)
   for(let i=Math.min(a,b);i<Math.max(a,b);i++)bars[i].classList.toggle('lit',i<b)
   lastLevel=level
  }
  // Reserve a fixed number of lines before the first partial arrives. Adding
  // another word should never resize the canvas or push a control out of reach.
  const transcribing=live&&currentState==='ready'
  const stream=transcribing||answering
  const visible=stream||!!s.caption||phase==='thinking'||phase==='preparing'
  if(caption.hidden===visible)caption.hidden=!visible
  caption.toggleAttribute('data-stream',stream)
  caption.toggleAttribute('data-reply',reply)
  caption.toggleAttribute('data-empty',!s.caption)
  text(speaker,transcribing?'You · Live':s.speaker||'')
  const next=s.caption||''
  if(quote.textContent!==next||changing&&!stream){
   text(quote,next)
   // Let the browser clamp to the latest words without a synchronous
   // scrollHeight read after replacing the text.
   quote.scrollTop=stream?1e6:0
  }
 }
 update({phase:'opening',pause})
 status.tabIndex=-1
 document.getElementById('sg-mobile').append(dialog)
 dialog.showModal()
 brand.focus({preventScroll:true})
 return {canvas,update,destroy(){
  if(disposed)return
  disposed=true
  dialog.close()
  dialog.remove()
 }}
}
