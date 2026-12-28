import {btn,icon,node} from './view.js'
import {dictate} from './input.js'

export function startDictation({box,mic,api,onText,onError,onClose}) {
 const panel=node('section','composer dictation')
 panel.setAttribute('aria-label','Dictation')
 const head=node('div','dictHead')
 const status=node('strong','dictStatus')
 status.setAttribute('role','status')
 const timer=node('span','dictTimer')
 timer.setAttribute('role','timer')
 const limit=node('span','dictLimit',' / 2:00')
 head.append(status,timer,limit)
 const reading=node('div','dictReading')
 const signal=node('span','dictSignal')
 signal.id='dictation-signal'
 const meter=node('div','dictMeter')
 meter.setAttribute('role','meter')
 meter.setAttribute('aria-label','Microphone level')
 meter.setAttribute('aria-describedby',signal.id)
 meter.setAttribute('aria-valuemin','0')
 meter.setAttribute('aria-valuemax','100')
 const bars=Array.from({length:24},()=>node('i'))
 meter.append(...bars)
 reading.append(signal,meter)
 const actions=node('div','dictActions')
 const cancel=btn('Cancel',null,()=>stop(true),'dictCancel')
 cancel.textContent='Cancel'
 const done=btn('Done',null,()=>stop(),'dictDone')
 done.append(icon('stop',15),'Done')
 done.setAttribute('aria-description','Transcribe the recording into your draft.')
 actions.append(cancel,done)
 panel.append(head,reading,actions)
 box.hidden=true
 box.after(panel)
 let interval,lastLit=0,heard=false
 function level(value,text){
  if(signal.textContent!==text){
   // Announce the first pickup and faults, not every pause between words.
   const pickup=text==='Sound detected'
   signal.setAttribute('aria-live',!heard&&pickup||text==='Mic muted'||text==='Level unavailable'?'polite':'off')
   if(pickup)heard=true
   if(text==='Mic muted')heard=false
   signal.textContent=text
  }
  if(meter.getAttribute('aria-valuenow')===String(value))return
  meter.setAttribute('aria-valuenow',String(value))
  const lit=Math.ceil(bars.length*value/100)
  for(let i=Math.min(lastLit,lit);i<Math.max(lastLit,lit);i++)bars[i].classList.toggle('lit',i<lit)
  lastLit=lit
 }
 function phase(next){
  clearInterval(interval)
  if(next==='idle'){
   const restore=panel.contains(document.activeElement)
   panel.remove()
   box.hidden=false
   onClose()
   if(restore&&!document.hidden)mic.focus({preventScroll:true})
   return
  }
  panel.dataset.phase=next
  const live=next==='recording'
  done.hidden=meter.hidden=limit.hidden=timer.hidden=!live
  if(live){
   const start=performance.now()
   const tick=()=>{
    const seconds=Math.min(120,Math.floor((performance.now()-start)/1000))
    const text=Math.floor(seconds/60)+':'+String(seconds%60).padStart(2,'0')
    if(timer.textContent!==text)timer.textContent=text
   }
   tick()
   interval=setInterval(tick,250)
   status.textContent='Recording'
   level(0,'Checking level…')
  }else if(next==='requesting'){
   status.textContent='Opening microphone…'
   signal.textContent='Allow access if asked.'
   cancel.focus({preventScroll:true})
  }else{
   status.textContent='Transcribing…'
   signal.setAttribute('aria-live','polite')
   signal.textContent='Microphone off'
   if(!panel.contains(document.activeElement))cancel.focus({preventScroll:true})
  }
 }
 const stop=dictate({api,onText,onError,onState:phase,onLevel:level})
 panel.onkeydown=e=>{if(e.key==='Escape'){e.preventDefault();stop(true)}}
 return stop
}
