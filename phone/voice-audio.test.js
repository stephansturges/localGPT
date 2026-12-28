import test from 'node:test'
import assert from 'node:assert/strict'
import {speakable,utterances,speak} from './voice-audio.js'
import {visibleText} from './render.js'

test('speak only the public text of the assistant answer',()=>{
 const turn={role:'assistant',content:'private flattened material',output:[
  {type:'reasoning',content:'private notes'},
  {type:'function_call_output',output:'raw results'},
  {type:'message',role:'assistant',content:[{type:'output_text',text:'<think>internal</think> **Rome**. [Map](https://example.org) [1]\n| Data | Result |\n```sh\nls\n```'}]}
 ]}
 assert.equal(speakable(visibleText(turn)),'Rome. Map')
 turn.output.pop()
 assert.equal(speakable(visibleText(turn)),'')
})

test('batches keep the first sentence short, with no gaps or duplicate words',()=>{
 const answer='Here is a short introductory line. '+'And now for the rest of the answer. '.repeat(60)
 const pieces=utterances(answer)
 assert.ok(pieces.length>3)
 assert.ok(pieces[0].length<=220)
 assert.ok(pieces.every(s=>s.length<=540))
 assert.equal(pieces.join(' '),answer.trim())
 assert.deepEqual(utterances('https://example.org [5]'),[])
})

function fixture(state='running'){
 const context=Object.assign(new EventTarget(),{state,destination:{},
  decodeAudioData:async value=>value,
  createBufferSource:()=>({connect(){},disconnect(){},start(){sources.push(this)},stop(){this.stopped=true}}),
  createAnalyser:()=>({connect(){},disconnect(){},getFloatTimeDomainData(){}}),
  async resume(){this.state='running';this.dispatchEvent(new Event('statechange'))}
 })
 const captions=[],requests=[],sources=[]
 const control=new AbortController()
 const opts={context,signal:control.signal,text:'This answer has a few sentences. '.repeat(54),chat:'chat',
  onCaption:c=>captions.push(c),onSound(){},onPlayNeeded(){captions.push('paused')},
  api:async(url,opt)=>{
   assert.equal(url,'/api/localgpt/speech')
   const request=JSON.parse(opt.body)
   assert.equal(request.chat_id,'chat')
   assert.equal(opt.signal,control.signal)
   requests.push(request.input)
   return {test:true}
  }}
 return {opts,requests,captions,sources,control}
}
function frame(t){
 globalThis.requestAnimationFrame=()=>1
 globalThis.cancelAnimationFrame=()=>{}
 t.after(()=>{delete globalThis.requestAnimationFrame;delete globalThis.cancelAnimationFrame})
}
const flush=()=>new Promise(resolve=>setImmediate(resolve))
test('only one piece prefetches, and skip cancels the rest',async t=>{
 frame(t)
 const {opts,requests,captions,sources,control}=fixture()
 const {done}=speak(opts)
 await flush()
 assert.equal(requests.length,2)
 assert.deepEqual(captions,requests.slice(0,1))
 sources[0].onended()
 await flush()
 assert.equal(requests.length,3)
 assert.deepEqual(captions,requests.slice(0,2))
 control.abort()
 await done
 assert.equal(sources[1].stopped,true)
 assert.equal(sources.length,2)
})
test('resume starts playback once even if two resume events fire',async t=>{
 frame(t)
 const {opts,captions,sources}=fixture('suspended')
 const player=speak({...opts,text:'Hello.'})
 await flush()
 assert.deepEqual(captions,['paused'])
 await Promise.all([player.resume(),player.resume()])
 await flush()
 assert.equal(sources.length,1)
 sources[0].onended()
 await player.done
 assert.deepEqual(captions,['paused','Hello.'])
})
test('a late audio response after ending never starts a player',async t=>{
 frame(t)
 const {opts,control,sources}=fixture()
 let grant
 const {done}=speak({...opts,api:()=>new Promise(resolve=>{grant=resolve})})
 control.abort()
 grant({test:true})
 await done
 assert.deepEqual(sources,[])
})

test('starts a full sentence before the stream completes and reads each word once',async t=>{
 frame(t)
 const {opts,requests,captions,sources}=fixture()
 const player=speak({...opts,text:undefined})
 const first='The rain splits light into colors.'
 const rest='The light bends as it enters and leaves each drop.'
 player.update(first.slice(0,-2))
 await flush()
 assert.equal(requests.length,0)
 player.update(first+' The')
 await flush()
 assert.deepEqual(captions,[first])
 assert.equal(sources.length,1)
 player.update(first+' The light')
 player.update(first+' '+rest,true)
 await flush()
 assert.deepEqual(requests,[first,rest])
 sources[0].onended()
 await flush()
 assert.deepEqual(captions,[first,rest])
 sources[1].onended()
 await player.done
 assert.equal(captions.join(' '),first+' '+rest)
})

test('does not split decimals or personal titles, or send an incomplete word',async t=>{
 frame(t)
 const {opts,requests,control}=fixture()
 const player=speak({...opts,text:undefined})
 player.update('The new estimate from Dr. Chen is 1.25')
 await flush()
 assert.equal(requests.length,0)
 player.update('The new estimate from Dr. Chen is 1.25 meters. So far')
 await flush()
 assert.deepEqual(requests,['The new estimate from Dr. Chen is 1.25 meters.'])
 control.abort()
 await player.done
})
test('discard audio still decoding when a final snapshot replaces the stream',async t=>{
 frame(t)
 const {opts,captions,sources}=fixture()
 let grant
 let count=0
 const player=speak({...opts,text:undefined,api:()=>count++?Promise.resolve({}):new Promise(resolve=>{grant=resolve})})
 player.update('A temporary sentence appears here. The next')
 await flush()
 player.update('The corrected answer.',true)
 grant({})
 await flush()
 assert.deepEqual(captions,['The corrected answer.'])
 sources[0].onended()
 await player.done
})
test('a change to already spoken text stops playback without replay',async t=>{
 frame(t)
 const {opts,captions,sources}=fixture()
 const player=speak({...opts,text:undefined})
 player.update('This is the first example. Another')
 await flush()
 player.update('The answer has been revised.',true)
 await assert.rejects(player.done,/changed/)
 assert.ok(sources[0].stopped)
 assert.deepEqual(captions,['This is the first example.'])
})
test('skip while waiting for more words releases playback and refuses late updates',async t=>{
 frame(t)
 const {opts,requests,sources,control}=fixture()
 const player=speak({...opts,text:undefined})
 const partial='The spoken part is ready. Some'
 player.update(partial)
 await flush()
 sources[0].onended()
 await flush()
 control.abort()
 player.update(partial+' more words.',true)
 await player.done
 assert.equal(requests.length,1)
 assert.equal(sources.length,1)
})
