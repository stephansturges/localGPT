// Fresh worker per language selection. Only completed, current turns can be
// submitted. A null result requests the encoded backup, an empty string is
// the model's valid "no speech" result.
export function recognize(lang,{status,caption},WorkerClass=globalThis.Worker){
 let worker,timer,settle,decision,active=false,ready=false,turn=0,count=0,dead=false
 function close(){
  if(dead)return
  dead=true
  clearTimeout(timer)
  worker?.terminate()
  worker=null
  ready=active=false
  settle?.(null)
  settle=null
 }
 function fallback(){
  if(dead)return
  close()
  status('fallback')
 }
 function post(type,data={},transfer=[]){
  if(!worker)return
  try{worker.postMessage({type,turn,...data},transfer)}catch{fallback()}
 }
 function watchdog(ms){
  clearTimeout(timer)
  timer=setTimeout(fallback,ms)
 }
 function update({data}){
  if(dead)return
  if(data.type==='error')return fallback()
  if(data.type==='progress'&&!ready){
   watchdog(25000)
   status('loading',data.percent)
   return
  }
  if(data.type==='ready'&&!ready){
   clearTimeout(timer)
   ready=true
   status('ready')
   return
  }
  if(!ready||data.turn!==turn)return
  if(data.type==='final'&&settle){
   if(typeof data.text!=='string')return fallback()
   clearTimeout(timer)
   settle(data.text)
   settle=null
  }else if(active&&data.type==='partial'){
   if(data.decision)decision=data.decision
   caption(data.text)
  }
 }
 const pcm={
  start(){
   if(!ready||active||settle)return false
   turn++
   active=true
   decision=null
   count=0
   post('start')
   return active
  },
  push(samples){
   if(!active)return
   count+=samples.length
   post('samples',{samples},[samples.buffer])
  },
  finish,
  cancel(){
   if(active||settle){
    active=false
    clearTimeout(timer)
    settle?.(null)
    settle=null
    post('cancel')
    caption('')
   }
  },
  unavailable:fallback,
  endpoint({quiet,delay}){
   // The short and long presets stay fixed. Only adapt to a decision
   // belonging to the current uninterrupted pause.
   if(!decision||![800,1100].includes(delay)||!active)return delay
   const age=count/16-decision.at*1000
   if(quiet===0||age>quiet+100){decision=null;return delay}
   if(age < -100)return delay
   if(decision.p>=.82)return delay===800?500:700
   if(decision.p<=.3)return 1700
   return delay
  }
 }
 function finish(){
  if(!active)return Promise.resolve(null)
  active=false
  return new Promise(resolve=>{
   settle=resolve
   watchdog(3500)
   post('finish')
  })
 }
 // A failure callback may synchronously tear down the recognizer. Install
 // the owner first, then begin fetching after that assignment has completed.
 queueMicrotask(()=>{
  if(dead)return
  try{
   worker=new WorkerClass(__ASR_WORKER__)
   worker.onmessage=update
   worker.onerror=worker.onmessageerror=fallback
   watchdog(25000)
   post('init',{lang})
  }catch{fallback()}
 })
 return {pcm,finish,close,fallback}
}
