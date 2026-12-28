// Only immutable assets enter the persistent model cache.
const manifest=__ASR_ASSETS__
const decoder=new TextDecoder()
let x,model,language,session,turn=0,committed='',preview='',received=0,total=0
async function valid(buffer,asset){
 if(buffer.byteLength!==asset.bytes)return false
 const digest=await crypto.subtle.digest('SHA-256',buffer)
 return Array.from(new Uint8Array(digest),n=>n.toString(16).padStart(2,'0')).join('')===asset.hash
}
function progress(size){
 received+=size
 postMessage({type:'progress',percent:Math.min(99,Math.floor(100*received/total))})
}
// In some WebKit contexts CacheStorage in a dedicated worker disappears
// when the worker terminates. Store compressed packs in IndexedDB and
// wait for the transaction to commit before announcing readiness.
async function store(asset,value){
 let db
 try{
  db=await new Promise((resolve,reject)=>{
   const r=indexedDB.open('localgpt-speech-models-v1',1)
   r.onupgradeneeded=()=>r.result.createObjectStore('packs')
   r.onsuccess=()=>resolve(r.result)
   r.onerror=r.onblocked=reject
  })
  return await new Promise((resolve,reject)=>{
   const tx=db.transaction('packs',value?'readwrite':'readonly')
   const items=tx.objectStore('packs')
   const req=value?items.put(value,asset.hash):items.get(asset.hash)
   tx.oncomplete=()=>resolve(req.result)
   tx.onabort=tx.onerror=reject
  })
 }catch{}finally{db?.close()}
}
async function bytes(asset){
 const url=new URL(asset.name,self.location.href).href
 const data=await store(asset)
 if(data instanceof ArrayBuffer&&await valid(data,asset)){
  progress(data.byteLength)
  return data
 }
 const response=await fetch(url,{credentials:'omit',mode:'same-origin',redirect:'error',cache:'no-store'})
 if(!response.ok||!response.body)throw Error('Missing model')
 const input=response.body.getReader(),out=new Uint8Array(asset.bytes)
 let offset=0,reported=0
 for(;;){
  const {done,value}=await input.read()
  if(done)break
  out.set(value,offset)
  offset+=value.length
  if(offset-reported>=400000){progress(offset-reported);reported=offset}
 }
 progress(offset-reported)
 if(offset!==asset.bytes||!await valid(out.buffer,asset))throw Error('Invalid model')
 await store(asset,out.buffer)
 return out.buffer
}
function alloc(n){
 const ptr=x.tinyasr_alloc(n)
 if(!ptr)throw Error('Allocation failed')
 return ptr
}
// Decompress into the Wasm heap so a second full JS copy is unnecessary.
async function weights(asset){
 const packed=await bytes(asset)
 const size=new DataView(packed).getUint32(packed.byteLength-4,true)
 if(!size||size>64*1024*1024)throw Error('Invalid size')
 const ptr=alloc(size)
 const sink=new Uint8Array(x.memory.buffer,ptr,size)
 const reader=new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip')).getReader()
 let offset=0
 for(;;){
  const {done,value}=await reader.read()
  if(done)break
  sink.set(value,offset)
  offset+=value.length
 }
 if(offset!==size)throw Error('Short model')
 return [ptr,size]
}
async function initialize(code){
 if(!['en','fr'].includes(code)||!self.DecompressionStream||x)throw Error('Unsupported')
 language=code
 total=manifest.wasm.bytes+manifest.vad.bytes+manifest[code].bytes
 const {instance}=await WebAssembly.instantiate(await bytes(manifest.wasm),{env:{now:()=>performance.now()/1000}})
 x=instance.exports
 if(x.tinyasr_version()!==10)throw Error('Unsupported engine')
 const vad=await weights(manifest.vad)
 const pack=await weights(manifest[code])
 const err=alloc(512)
 model=x.tinyasr_load(...pack,...vad,err,512)
 x.tinyasr_dealloc(...pack)
 x.tinyasr_dealloc(...vad)
 x.tinyasr_dealloc(err,512)
 if(!model)throw Error('Recognition unavailable')
 postMessage({type:'ready'})
}
function drop(){
 if(session)x.tinyasr_session_free(session)
 session=0
 committed=preview=''
}
function start(id){
 drop()
 turn=id
 const lang=new TextEncoder().encode(language+'\0')
 const ptr=alloc(lang.length), err=alloc(512)
 new Uint8Array(x.memory.buffer,ptr,lang.length).set(lang)
 session=x.tinyasr_session_new(model,ptr,x.tinyasr_clock(),4,0,err,512)
 x.tinyasr_dealloc(ptr,lang.length)
 x.tinyasr_dealloc(err,512)
 if(!session)throw Error('No session')
}
function append(base,words){
 for(const w of words)base+=(base&&!w.join?' ':'')+w.text
 return base
}
function consume(ptr,final=false){
 if(!ptr)throw Error('Recognition error')
 const bytes=new Uint8Array(x.memory.buffer)
 const end=bytes.indexOf(0,ptr)
 if(end<0||end-ptr>1024*1024)throw Error('Invalid events')
 const events=JSON.parse(decoder.decode(bytes.subarray(ptr,end)))
 let decision
 for(const event of events){
  if(event.type==='commit'||event.type==='replace'){
   committed=append(event.type==='replace'?'':committed,event.words)
   preview=committed
  }else if(event.type==='partial'){
   preview=append(append(committed,event.open),event.tail)
  }else if(event.type==='eou')decision={at:event.at,p:event.p}
 }
 if(final){
  postMessage({type:'final',turn,text:committed.trim()})
  drop()
 }else if(events.length){
  postMessage({type:'partial',turn,text:preview.slice(-280),decision})
 }
}
function fault(){postMessage({type:'error'});self.close()}
self.onmessage=({data})=>{
 try{
  if(data.type==='init'){initialize(data.lang).catch(fault);return}
  if(data.type==='start'){start(data.turn);return}
  if(!session||data.turn!==turn)return
  if(data.type==='cancel'){drop();return}
  if(data.type==='finish'){consume(x.tinyasr_session_finish(session),true);return}
  if(data.type!=='samples')return
  const samples=data.samples
  const p=alloc(samples.byteLength)
  try{
   new Float32Array(x.memory.buffer,p,samples.length).set(samples)
   consume(x.tinyasr_session_push(session,p,samples.length))
  }finally{x.tinyasr_dealloc(p,samples.byteLength)}
 }catch{fault()}
}
