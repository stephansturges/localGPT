import test from 'node:test'
import assert from 'node:assert/strict'
import {recognize} from './recognizer.js'

async function open(t){
 let worker
 const log=[],statuses=[],captions=[]
 globalThis.__ASR_WORKER__='/synthetic'
 class TestWorker{
  constructor(){worker=this}
  postMessage(data){log.push(data.type)}
  emit(data){this.onmessage({data})}
  terminate(){this.stopped=true}
 }
 const local=recognize('en',{status:m=>statuses.push(m),caption:v=>captions.push(v)},TestWorker)
 t.after(()=>{local.close();delete globalThis.__ASR_WORKER__})
 await Promise.resolve()
 worker.emit({type:'ready'})
 return {worker,log,local,pcm:local.pcm,captions,statuses}
}
test('discard isolates late captions and a fresh final transcript',async t=>{
 const {local,worker,pcm,captions}=await open(t)
 pcm.start()
 worker.emit({type:'partial',turn:1,text:'discarded'})
 pcm.cancel()
 pcm.start()
 worker.emit({type:'partial',turn:1,text:'too late'})
 worker.emit({type:'partial',turn:2,text:'current'})
 assert.deepEqual(captions,['discarded','','current'])
 const result=local.finish()
 worker.emit({type:'final',turn:1,text:'discarded'})
 worker.emit({type:'final',turn:2,text:'confirmed'})
 assert.equal(await result,'confirmed')
})
test('model decisions affect the current pause only in balanced mode',async t=>{
 const {pcm,worker}=await open(t)
 pcm.start()
 pcm.push(new Float32Array(16000))
 const pause=(quiet,delay=1100)=>pcm.endpoint({quiet,delay})
 const update=p=>worker.emit({turn:1,type:'partial',text:'Hi',decision:{p,at:.9}})
 assert.equal(pause(310),1100)
 update(.9)
 assert.equal(pause(310,800),500)
 assert.equal(pause(310),700)
 assert.equal(pause(310,1800),1800)
 assert.equal(pause(310,0),0)
 assert.equal(pause(0),1100)
 assert.equal(pause(310),1100)
 update(.22)
 assert.equal(pause(490,800),1700)
 assert.equal(pause(490),1700)
 pcm.push(new Float32Array(16000))
 assert.equal(pause(80,800),800)
 assert.equal(pause(80),1100)
 pcm.cancel()
 pcm.start()
 assert.equal(pause(250),1100)
})
test('worker crash requests one encoded backup and rejects stale completion',async t=>{
 const {local,worker,pcm,statuses}=await open(t)
 pcm.start()
 const result=local.finish()
 worker.onerror()
 worker.emit({type:'final',turn:1,text:'late'})
 assert.equal(await result,null)
 assert.equal(pcm.start(),false)
 assert.ok(worker.stopped)
 assert.deepEqual(statuses,['ready','fallback'])
})
test('mute while the recorder drains cancels final recognition and isolates the next turn',async t=>{
 const {local,worker,pcm}=await open(t)
 assert.ok(pcm.start())
 const cancelled=pcm.finish()
 pcm.cancel()
 assert.equal(await cancelled,null)
 assert.ok(pcm.start())
 const final=local.finish()
 worker.emit({type:'final',turn:1,text:'discard me'})
 worker.emit({type:'final',turn:2,text:'next turn'})
 assert.equal(await final,'next turn')
})
test('empty result stays empty while hangup terminates pending inference',async t=>{
 const {local,worker,pcm,statuses}=await open(t)
 pcm.start()
 const result=local.finish()
 worker.emit({type:'final',turn:1,text:''})
 assert.equal(await result,'')
 pcm.start()
 const another=local.finish()
 local.close()
 assert.equal(await another,null)
 assert.ok(worker.stopped)
 assert.deepEqual(statuses,['ready'])
})
