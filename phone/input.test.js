import assert from 'node:assert/strict';
import test from 'node:test';
import {setImmediate as settle} from 'node:timers/promises';
import {dictate} from './input.js';

class Recorder {
  start() { this.state = 'recording'; }
  stop() {
    this.state = 'inactive';
    queueMicrotask(() => {
      this.ondataavailable({data:new Blob(['mock'], {type:'audio/webm'})});
      this.onstop();
    });
  }
}

function begin(t, getUserMedia, {extra={},transcribe,posted=0,appended=0}={}) {
  for (const [key, value] of Object.entries({
    navigator:{mediaDevices:{getUserMedia}}, MediaRecorder:Recorder, ...extra
  })) {
    const saved = Object.getOwnPropertyDescriptor(globalThis, key);
    Object.defineProperty(globalThis, key, {configurable:true, value});
    t.after(() => saved ? Object.defineProperty(globalThis, key, saved) : delete globalThis[key]);
  }
  const states = [], errors = [], levels = [], api = t.mock.fn(transcribe), onText = t.mock.fn();
  const stop = dictate({api, onText, onState:v => states.push(v), onError:e => errors.push(e),
    onLevel:(n,hint) => levels.push([n,hint])});
  assert.equal(typeof stop, 'function');
  t.after(() => {
    stop(true);
    assert.equal(api.mock.callCount(), posted);
    assert.equal(onText.mock.callCount(), appended);
  });
  return {stop, states, errors, onText, levels};
}

test('unsupported microphone reports failure only after returning the stop handler', async t => {
  const {states, errors} = begin(t, undefined);
  assert.deepEqual(states, []);
  await settle();
  assert.deepEqual(states, ['requesting','idle']);
  assert.match(errors[0], /microphone|browser/i);
});

test('permission denial leaves recording off and explains how to allow access', async t => {
  const {states, errors} = begin(t, async () => { throw new DOMException('Denied', 'NotAllowedError'); });
  await settle();
  assert.deepEqual(states, ['requesting','idle']);
  assert.match(errors[0], /allow|permission/i);
});

for (const pending of [true, false]) {
  test('cancel ' + (pending ? 'while awaiting permission' : 'during recording') + ' releases every track once', async t => {
    const tracks = [{stop:t.mock.fn()}, {stop:t.mock.fn()}];
    let grant;
    const permission = new Promise(resolve => { grant = () => resolve({getTracks:() => tracks}); });
    const {stop, states, errors} = begin(t, () => permission);
    await settle();
    if (pending) stop(true);
    grant();
    await settle();
    stop(true);
    stop(true);
    await settle();
    assert.deepEqual(states, pending ? ['requesting','idle'] : ['requesting','recording','idle']);
    assert.deepEqual(errors, []);
    for (const track of tracks) assert.equal(track.stop.mock.callCount(), 1);
  });
}
function fakeMicrophone(t){
  const track=Object.assign(new EventTarget(),{stop:t.mock.fn(),muted:false,readyState:'live'});
  const stream={getAudioTracks:()=>[track],getTracks:()=>[track]};
  return {track,stream,request:t.mock.fn(async()=>stream)};
}

for (const cause of ['pause','native stop','ended','error','over limit']) {
  test('unexpected '+cause+' stops audio, shows error and skips transcription', async t=>{
    let recorder;
    const {track,request}=fakeMicrophone(t);
    const extra={MediaRecorder:class extends Recorder{start(){recorder=this;super.start()}}};
    const {states,errors}=begin(t,request,{extra});
    await settle();
    if(cause==='pause')recorder.onpause();
    if(cause==='native stop')recorder.stop();
    if(cause==='ended')track.dispatchEvent(new Event('ended'));
    if(cause==='error')recorder.onerror();
    if(cause==='over limit')recorder.ondataavailable({data:{size:13*1024*1024}});
    await settle();
    assert.deepEqual(states,['requesting','recording','idle']);
    assert.equal(errors.length,1);
    assert.equal(track.stop.mock.callCount(),1);
  });
}

test('same audio stream drives meter, falls quiet, reports mute, releases analyser and frames', async t=>{
  const {track,stream,request}=fakeMicrophone(t);
  let frame,amplitude=0,clock=performance.now()+100;
  const analyser={getFloatTimeDomainData:array=>array.fill(amplitude)};
  const connect=t.mock.fn(),disconnect=t.mock.fn(),close=t.mock.fn(async()=>{});
  const extra={
    AudioContext:class {
      state='running';
      close=close;
      createAnalyser(){return analyser;}
      createMediaStreamSource(audio){assert.equal(audio,stream);return {connect,disconnect};}
    },
    requestAnimationFrame:f=>{frame=f;return 101;},
    cancelAnimationFrame:n=>{assert.equal(n,101);frame=null;}
  };
  const {levels,stop}=begin(t,request,{extra});
  await settle();
  assert.equal(request.mock.callCount(),1);
  assert.equal(connect.mock.callCount(),1);
  assert.equal(connect.mock.calls[0].arguments[0],analyser);
  assert.deepEqual(levels.at(-1),[0,'Quiet']);
  amplitude=.02;frame(clock);
  const low=levels.at(-1)[0];
  assert.ok(low>0);
  assert.equal(levels.at(-1)[1],'Sound detected');
  amplitude=.25;frame(clock+=60);
  assert.ok(levels.at(-1)[0]>low);
  amplitude=0;frame(clock+=480);
  assert.deepEqual(levels.at(-1),[0,'Quiet']);
  track.muted=true;track.dispatchEvent(new Event('mute'));
  assert.deepEqual(levels.at(-1),[0,'Mic muted']);
  track.muted=false;track.dispatchEvent(new Event('unmute'));
  amplitude=.04;frame(clock+=60);
  assert.equal(levels.at(-1)[1],'Sound detected');
  stop(true);
  assert.equal(track.stop.mock.callCount(),1);
  assert.equal(disconnect.mock.callCount(),1);
  assert.equal(close.mock.callCount(),1);
  assert.equal(frame,null);
  const count=levels.length;
  track.muted=true;track.dispatchEvent(new Event('mute'));
  assert.equal(levels.length,count);
});

for (const cancel of [true,false]){
  test('track stops before transcription, '+(cancel?'cancellation ignores late response':'success appends once'),async t=>{
    const {request,track}=fakeMicrophone(t);
    let resolve,signal;
    const pending=new Promise(ok=>{resolve=ok;});
    const {states,stop,onText,levels,errors}=begin(t,request,{
      extra:{AudioContext:class {constructor(){throw Error('blocked');}}},
      transcribe:(path,opts)=>{
        assert.equal(path,'/api/v1/audio/transcriptions');
        assert.equal(track.stop.mock.callCount(),1);
        assert.equal(opts.body.get('file').type,'audio/webm');
        signal=opts.signal;
        return pending;
      },
      posted:1,appended:cancel?0:1
    });
    await settle();
    assert.deepEqual(levels.at(-1),[0,'Level unavailable']);
    stop();stop();
    await settle();
    assert.deepEqual(states,['requesting','recording','transcribing']);
    if(cancel)stop(true);
    assert.equal(signal.aborted,cancel);
    resolve({text:'  Ready.  '});
    await settle();
    assert.deepEqual(states,['requesting','recording','transcribing','idle']);
    assert.deepEqual(errors,[]);
    if(!cancel)assert.deepEqual(onText.mock.calls[0].arguments,['Ready.']);
  });
}

test('automatic finish at 120 seconds releases mic and transcribes once', async t=>{
  const {track,request}=fakeMicrophone(t);
  let finish;
  const {states,errors}=begin(t,request,{posted:1,appended:1,transcribe:async()=>({text:'time limit'}),
    extra:{setTimeout:(fn,delay)=>{assert.equal(delay,120000);finish=fn;}}});
  await settle();
  finish();
  await settle();
  assert.equal(track.stop.mock.callCount(),1);
  assert.deepEqual(states,['requesting','recording','transcribing','idle']);
  assert.deepEqual(errors,[]);
});
