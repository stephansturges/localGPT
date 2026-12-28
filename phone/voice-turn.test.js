import test from 'node:test'
import assert from 'node:assert/strict'
import {canNarrate,voiceParams} from './voice-turn.js'
import {visibleText} from './render.js'
import {leadingPad} from './voice-audio.js'

test('quick spoken answers preserve explicit chat settings and file tasks',()=>{
 const params={model_controls:{},max_tokens:7000}
 assert.equal(voiceParams(params,'balanced','Tell me about clouds in 12 short sentences.',[]).thinking_token_budget,96)
 assert.equal(voiceParams(params,'balanced','What is 83 squared in 1 short sentence?',[]),params)
 for(const prompt of ['In one short sentence, tell me the capital of Italy.','What about France?','En une phrase, quelle est la capitale de la France ?', 'Et pour la France ?', 'Tell me about rainbows.']){
  assert.deepEqual(voiceParams(params,'balanced',prompt,[]),{...params,reasoning_effort:'low',thinking_token_budget:96})
  assert.equal(voiceParams(params,'deep',prompt,[]),params)
  assert.equal(voiceParams(params,'balanced',prompt,[{}]),params)
  for(const custom of [{thinking_token_budget:512},{custom_params:{reasoning_effort:'high'}},{model_controls:{x:true}},{chat_template_kwargs:{enable_thinking:true}}]){
   assert.equal(voiceParams(custom,'balanced',prompt,[]),custom)
  }
 }
 for(const prompt of ['Build me a website.','What is the square root of 322?', 'Who won the election today?', 'Tell me about the latest news.', 'History of the Roman Empire', 'Compare these solutions.','Quelle est la dose pour un enfant ?', 'Explain in detail why it works.', 'Tell me '+('this '.repeat(60))]){
  assert.equal(voiceParams(params,'balanced',prompt,[]),params)
 }
})
test('streamed narration requires a public answer and no pending tools or markup',()=>{
 const msg={role:'assistant',content:'private',output:[{type:'reasoning',content:'hidden'}]}
 assert.ok(!canNarrate(msg,visibleText(msg)))
 msg.output.push({type:'message',role:'assistant',content:[{type:'output_text',text:'<think>private</think>This is public. Read it.'}]})
 assert.equal(visibleText(msg),'This is public. Read it.')
 assert.ok(canNarrate(msg,visibleText(msg)))
 for(const t of ['[a link','<tool','a | b','`unfinished code'])assert.equal(canNarrate(msg,t),false)
 msg.output.push({type:'function_call_output',output:'not for speech'})
 assert.equal(canNarrate(msg,visibleText(msg)),false)
 assert.equal(canNarrate({role:'assistant',content:'flat'},'flat'),false)
})
test('trim only quiet leading padding, retain an onset margin, never skip unknown audio',()=>{
 const samples=new Float32Array(16000)
 const buffer={numberOfChannels:1,sampleRate:16000,getChannelData:()=>samples}
 assert.equal(leadingPad(buffer),0)
 samples[4000]=.5
 assert.ok(Math.abs(leadingPad(buffer)-.205)<1e-6)
 samples[200]=.004
 assert.equal(leadingPad(buffer),0)
 assert.equal(leadingPad({...buffer,numberOfChannels:2}),0)
})
