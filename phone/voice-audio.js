// Play only text from the same user-visible assistant message as the chat.
export function speakable(text){
 return String(text??'')
 .replace(/^\s*\|.*\|\s*$/gm,' ')
 .replace(/\x60{3}[\s\S]*?(?:\x60{3}|$)/g,' ')
 .replace(/!\[[^\]]*\]\([^)]*\)/g,' ')
 .replace(/\[([^\]]+)\]\([^)]*\)/g,'$1')
 .replace(/https?:\/\/\S+|\[\d+(?:,\s*\d+)*\]/gi,' ')
 .replace(/<\/?[a-z][^>]*>/gi,' ')
 .replace(/^\s*[-#>]+\s*/gm,'')
 .replace(/[*\x60_~]/g,'').replace(/\s+/g,' ').trim()
}
// A following word establishes a sentence boundary while the rest streams.
// Avoid cutting a decimal, initial, abbreviation or incomplete word.
export function portion(rest,first,final){
 if(!rest)return ''
 const limit=first?142:310
 const target=first?18:90
 if(final&&rest.length<=(first?84:limit))return rest
 const prefix=rest.slice(0,limit+2)
 for(const end of prefix.matchAll(/[.?!…。！？][”"’»)]?(?=\s+\S)/gu)){
  const cut=end.index+end[0].length
  if(cut>limit||cut<target)continue
  if(end[0]==='.'&&/(?:\b(?:mr|mrs|ms|dr|prof|st|vs|e\.g|i\.e|etc|mme|mlle|p\.ex)|\b[A-Z]|\b\d{1,2})\.$/i.test(prefix.slice(0,cut)))continue
  return rest.slice(0,cut)
 }
 if(final&&rest.length<=limit)return rest
 if(rest.length<=limit)return ''
 const head=rest.slice(0,limit)
 const edge=Math.max(...Array.from(head.matchAll(/[,;:](?=\s)/g),m=>m.index+1),0)
 if(edge>=limit*.45)return rest.slice(0,edge)
 const space=head.lastIndexOf(' ')
 if(space<=0)return final?head:''
 return head.slice(0,space)
}
export function utterances(text){
 const result=[]
 let rest=speakable(text)
 while(rest){
  const piece=portion(rest,!result.length,true)
  result.push(piece)
  rest=rest.slice(piece.length).trimStart()
 }
 return result
}

// Skip only the near-silent leading pad of synthesized mono clips. Keep
// 45 ms before the first faint sound, never trim the user's microphone.
export function leadingPad(buffer){
 if(buffer.numberOfChannels!==1)return 0
 const data=buffer.getChannelData(0),rate=buffer.sampleRate
 const bound=Math.min(data.length,Math.floor(rate*.42))
 for(let i=0;i<bound;i++){
  if(Math.abs(data[i])>.001)return Math.max(0,i/rate-.045)
 }
 return 0
}

// The same player handles snapshots and final replies. Pull the next chunk
// only after the current buffer is decoded. One playing, one ahead at most.
export function speak({text,chat,context,api,signal,onCaption,onSound,onPlayNeeded,onWaiting}){
 let source,analyser,frame,finish,resume,playing='',wake,closed=false
 let words=speakable(text),final=text!=null,cursor=0,spoken='',changed=false
 function notify(){
  const resolve=wake
  wake=undefined
  resolve?.()
 }
 function cancel(){stop();notify()}
 function update(value,last=false){
  if(final||closed||signal.aborted)return
  words=speakable(value)
  final=last
  // Never replay a spoken prefix when the provider revises an answer.
  if(spoken&&!words.startsWith(spoken)){
   changed=true
   stop()
  }
  notify()
 }
 async function take(){
  while(!signal.aborted&&!changed){
   const rest=words.slice(cursor).trimStart()
   const piece=portion(rest,!cursor,final)
   if(piece){
    const from=cursor
    cursor=words.length-rest.length+piece.length
    const prefix=words.slice(0,cursor)
    const body=JSON.stringify({chat_id:chat,language:'auto',input:piece})
    let buffer
    try{
     const data=await api('/api/localgpt/speech',{method:'POST',body,signal,audio:true,timeout:95000})
     if(!signal.aborted&&!changed)buffer=await context.decodeAudioData(data)
    }catch{}
    if(signal.aborted||changed)return
    if(!words.startsWith(prefix)){cursor=from;continue}
    return {buffer,piece,prefix,from}
   }
   if(final)return
   await new Promise(resolve=>{wake=resolve})
  }
 }
 function stop(){
  cancelAnimationFrame(frame)
  if(source){
   source.onended=null
   try{source.stop()}catch{}
   source.disconnect()
   analyser?.disconnect()
   source=null
  }
  finish?.()
  resume?.()
  finish=resume=null
 }
 function play(buffer,piece){
  playing=piece
  const part=context.createBufferSource()
  source=part
  part.buffer=buffer
  analyser=context.createAnalyser()
  analyser.fftSize=1024
  const samples=new Float32Array(analyser.fftSize)
  part.connect(analyser)
  analyser.connect(context.destination)
  const ended=new Promise(resolve=>{
   finish=resolve
   source.onended=resolve
  })
  part.start(0,leadingPad(buffer))
  onCaption(piece)
  const tick=()=>{
   if(!source||signal.aborted)return
   analyser.getFloatTimeDomainData(samples)
   let sum=0
   for(const v of samples)sum+=v*v
   onSound(Math.sqrt(sum/samples.length))
   frame=requestAnimationFrame(tick)
  }
  tick()
  return ended
 }
 function resumed(){
  if(!signal.aborted&&context.state==='running')resume?.()
 }
 function state(){
  if(signal.aborted)return
  if(context.state==='running'){
   resumed()
   if(source)onCaption(playing)
  }else if(source)onPlayNeeded()
 }
 async function run(){
  if(signal.aborted)return
  signal.addEventListener('abort',cancel,{once:true})
  context.addEventListener('statechange',state)
  try{
   let next=take()
   for(;;){
    const item=await next
    if(signal.aborted)return
    if(changed)throw Error('The reply changed. See the updated answer in chat.')
    if(!item){
     if(!spoken)throw Error('See the full answer in chat.')
     return
    }
    const {buffer,piece,prefix,from}=item
    if(!buffer)throw Error('Audio unavailable. The answer is in chat.')
    if(context.state!=='running'){
     await new Promise(resolve=>{resume=resolve;onPlayNeeded()})
     resume=null
     if(signal.aborted)return
    }
    if(!words.startsWith(prefix)){cursor=from;next=take();continue}
    spoken=prefix
    const ended=play(buffer,piece)
    next=take()
    await ended
    stop()
    if(!signal.aborted&&!changed&&(!final||words.length>spoken.length))onWaiting?.()
   }
  }finally{
   closed=true
   signal.removeEventListener('abort',cancel)
   context.removeEventListener('statechange',state)
   stop()
  }
 }
 return {done:run(),update,resume:async()=>{await context.resume();resumed()}}
}
