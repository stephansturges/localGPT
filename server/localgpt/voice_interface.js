/* localGPT voice. Uses the existing meter and never requests audio. */
(() => {
 if(window.__localgptVoiceInterface)return;window.__localgptVoiceInterface=true;
const meter={
   level:0,at:0,info:null,
   update(value,info){
     this.level=Number.isFinite(value)?Math.max(0,Math.min(1,value)):0;
     this.info=info;
     this.at=performance.now();
     if(value>.0035||info?.replying||info?.working)this.wake?.();
   }
 };
 window.__localgptVoiceMeter=meter;
 window.__localgptVoiceBuild='localgpt';
 function showInput(root,footer,pauseLabel){
   const make=(tag,cls,parent)=>{
     const n=document.createElement(tag); n.className=cls;parent.append(n);return n;
   };
   const update=(el,text)=>{if(el.textContent!==text)el.textContent=text};
   const native=footer.querySelector('[role=status]')?.closest('button');
   const controls=native?.nextElementSibling;
   controls?.classList.add('sg-call-buttons');
   native?.classList.add('sg-call-native');
   const panel=document.createElement('section');
   panel.className='sg-input';
   panel.setAttribute('aria-label','Microphone');
   footer.prepend(panel);
   const title=make('div','sg-input-title',panel);
   const heading=make('strong','sg-input-state',title);
   heading.setAttribute('role','status');
   heading.setAttribute('aria-atomic','true');
   const time=make('span','sg-input-time',title);
   time.setAttribute('role','timer');
   const readout=make('div','sg-input-line',panel);
   const signal=make('span','sg-input-signal',readout);
   const bars=make('div','sg-input-meter',readout);
   for(const [k,v] of Object.entries({role:'meter','aria-label':'Microphone level','aria-valuemin':'0','aria-valuemax':'100','aria-valuenow':'0'})){
     bars.setAttribute(k,v);
   }
   const segments=Array.from({length:24},()=>make('i','',bars));
   const hint=make('div','sg-input-hint',panel);
   const resume=make('button','sg-input-resume',panel);
   resume.type='button';resume.textContent='Resume microphone';
   resume.onclick=()=>meter.info?.resume?.();
   const started=performance.now();
   let peak=0,lastSound=-Infinity,lastValue=-1;
   function refresh(){
     if(document.hidden||!root.isConnected)return;
     const now=performance.now();
     const info=meter.info||{};
     const current=Boolean(meter.at&&now-meter.at<650);
     const realtime=info.mode==='realtime';
     const recovery=window.__localgptVoiceRecovery?.activity;
     const muted=!!controls?.querySelector('button.bg-red-500');
     let phase=info.phase;
     if(!current&&phase!=='error')phase=now-started<2200?'opening':'unknown';
     if(current&&!info.phase)phase='unknown';
     if(phase==='recording'&&info.quiet>160)phase='pause';
     if(muted)phase='muted';
     else if(!realtime&&!info.recording&&recovery)phase=recovery;
     const recording=current&&!!info.recording&&phase!=='muted';
     const hasInput=['recording','pause','ready','voice','streaming','approval'].includes(phase);
     const available=current&&(hasInput||phase==='unknown');
     const level=available?meter.level:0;
     const value=level<=.001?0:Math.min(100,(20*Math.log10(level)+60)*100/42);
     if(level>.0035)lastSound=now;
     if(!available)lastSound=-Infinity;
     peak=available?Math.max(value,peak-13):0;
     const reading=Math.round(peak);
     const heard=now-lastSound<275;
     const delay=info.pause||window.__localgptVoicePauseMs;
     const descriptions={
       opening:['Opening microphone','Waiting for audio input'],
       ready:['Listening','Speak to start recording'],
       recording:['Recording','Sends after '+(delay/1000).toFixed(1)+' s of silence'],
       pause:['Recording','Sending in '+(Math.max(1,Math.ceil((delay-info.quiet)/100))/10).toFixed(1)+' s · Speak to continue'],
       muted:['Muted','Tap Unmute to speak'],
       transcribing:['Transcribing','Recording stopped'],
       waiting:['Preparing reply','Recording stopped'],
       audio:['Preparing audio','Recording stopped'],
       held:['Recording held','Choose what to do below'],
       replying:['Replying','Tap the orb to interrupt'],
       streaming:['Mic streaming',info.replying?'Speak to interrupt':'Speak when you’re ready'],
       voice:['Voice detected','Streaming microphone audio'],
       approval:['Waiting for approval','Microphone streaming'],
       suspended:['Input paused',''],
       interrupted:['Mic interrupted','Check your audio input'],
       error:['Mic unavailable','Check permissions and rejoin the call'],
       unknown:['Checking microphone','Recording status unavailable']
     };
     const [label,detail]=descriptions[phase]||descriptions.unknown;
     const sec=Math.max(0,Math.floor((info.elapsed||0)/1000));
     const text=available?(heard?'Sound detected':'Quiet'):phase==='muted'?'Mic muted':
        phase==='opening'?'Connecting…':phase==='unknown'?'No reading':
        ['error','interrupted','suspended'].includes(phase)?'No input':'Mic paused';
     if(root.dataset.capture!==phase)root.dataset.capture=phase;
     if(root.dataset.recording!==String(recording))root.dataset.recording=String(recording);
     update(heading,recording?'Recording':label);
     update(time,recording?Math.floor(sec/60)+':'+String(sec%60).padStart(2,'0'):'');
     update(signal,text);
     update(hint,recording&&!hasInput?'Mic interrupted · Check the input':detail);
     resume.hidden=phase!=='suspended';
     pauseLabel.hidden=realtime;
     if(reading!==lastValue){
       lastValue=reading;
       bars.setAttribute('aria-valuenow',String(reading));
       for(let i=0;i<segments.length;i++)segments[i].classList.toggle('sg-lit',i<Math.round(reading*segments.length/100));
     }
   }
   const loop=setInterval(refresh,65);
   document.addEventListener('visibilitychange',refresh);
   refresh();
   return ()=>{
     clearInterval(loop);
     document.removeEventListener('visibilitychange',refresh);
     panel.remove();
     native?.classList.remove('sg-call-native');
     controls?.classList.remove('sg-call-buttons');
     delete root.dataset.capture;
     delete root.dataset.recording;
     meter.info=null;meter.level=0;meter.at=0;
   };
 }
 const key='localgpt-voice-pause-ms';
 try{window.__localgptVoicePauseMs=[700,1100,1800].includes(Number(localStorage.getItem(key)))?Number(localStorage.getItem(key)):1100;}catch{window.__localgptVoicePauseMs=1100;}
 const originalFetch=window.fetch.bind(window);
 window.fetch=(input,init={})=>{
  const url=new URL(input instanceof Request?input.url:input,location.href);
  if(document.querySelector('.sg-call-root')&&url.origin===location.origin&&url.pathname==='/api/v1/audio/transcriptions'&&(init.method||(input instanceof Request?input.method:'GET')).toUpperCase()==='POST'){
   // Request-as-RequestInit exposes .body as a ReadableStream. Chromium then
   // requires HTTP/2 for the upload, whereas this private HTTPS service uses
   // HTTP/1.1. Buffer the bounded recording, retaining its multipart boundary,
   // auth, credentials and the retry controller's combined abort signal.
   if(input instanceof Request){const request=new Request(input,init);return request.arrayBuffer().then(body=>originalFetch('/api/localgpt/transcribe',{
    method:request.method,headers:request.headers,body,signal:request.signal,
    credentials:request.credentials,mode:request.mode,cache:request.cache,
    redirect:request.redirect,referrer:request.referrer,referrerPolicy:request.referrerPolicy
   }));}
   return originalFetch('/api/localgpt/transcribe',init);
  }
  return originalFetch(input,init);
 };
 const style=document.createElement('style');style.textContent=`
 .sg-call-root{position:fixed!important;top:var(--sg-vtop,0px)!important;left:var(--sg-vleft,0px)!important;width:var(--sg-vwidth,100vw)!important;height:var(--sg-vheight,100dvh)!important;max-height:none!important;max-width:none!important;box-sizing:border-box;z-index:80;background:#fafbff;color:#182135;display:flex!important;flex-direction:column!important;align-items:center!important;justify-content:center!important;gap:clamp(12px,3dvh,28px)!important;padding:max(12px,env(safe-area-inset-top)) max(16px,env(safe-area-inset-right)) max(18px,env(safe-area-inset-bottom)) max(16px,env(safe-area-inset-left))!important;overflow:hidden!important}
 .dark .sg-call-root{background:#080d18;color:#e5ecff}.sg-call-stage{flex:0 1 auto!important;height:clamp(112px,34dvh,270px)!important;min-height:0!important;max-height:42%!important;width:min(100%,440px)!important}
 .sg-call-footer{flex:0 0 auto!important;gap:12px!important;padding-bottom:0!important;width:min(100%,440px)!important}.sg-call-footer [role=status]{max-width:90vw;white-space:normal;text-align:center}.sg-call-footer button{min-width:44px;min-height:44px;touch-action:manipulation}.sg-call-footer>div{gap:12px!important;flex-wrap:wrap}
 .sg-orb-button{position:relative;width:clamp(112px,32dvh,250px);height:clamp(112px,32dvh,250px);max-width:72vw;max-height:100%;aspect-ratio:1;display:grid;place-items:center;isolation:isolate;border-radius:50%;outline-offset:8px}.sg-orb-button>:not(.sg-voice-orb){visibility:hidden!important;position:absolute!important;pointer-events:none!important}.sg-voice-orb{display:block;width:100%;height:100%;pointer-events:none;border-radius:50%;background:radial-gradient(circle at 30% 25%,#e0f9ff,#60b6f3 35%,#5264d6 65%,#263462);filter:drop-shadow(0 10px 24px #4e8fe522)}
 .sg-voice-orb[data-rendered=true]{background:none}.sg-call-root[data-voice-state=muted] .sg-voice-orb{opacity:.55}.sg-pause-control{display:flex;align-items:center;justify-content:center;gap:8px;color:#526078;font:13px system-ui}.dark .sg-pause-control{color:#a7b5cf}.sg-pause-control select{font:16px system-ui;min-height:44px;max-width:185px;border-radius:10px;padding:8px;border:1px solid #8296b64d;background:transparent;color:inherit}.sg-pause-control option{background:#fff;color:#182135}
 .sg-call-root{gap:clamp(8px,calc(var(--sg-vheight,100dvh)*.025),20px)!important}
 .sg-call-stage{height:clamp(72px,calc(var(--sg-vheight,100dvh)*.33),250px)!important}
 .sg-orb-button{width:clamp(72px,calc(var(--sg-vheight,100dvh)*.31),240px);height:auto;max-height:100%}

 .sg-call-root .local-wordmark{display:block;position:absolute;top:max(env(safe-area-inset-top),26px);font:650 20px/1.2 system-ui;letter-spacing:-.055em;left:50%;transform:translateX(-50%);pointer-events:none}
 @media(max-height:700px){.sg-call-root .local-wordmark{display:none}}
 .sg-call-root .sg-voice-orb{filter:none;overflow:visible;border-radius:0}
 .sg-call-root .sg-orb-button{background:transparent!important;box-shadow:none!important;padding:0!important}
 .sg-call-root .sg-orb-button::before{content:'';position:absolute;inset:-9%;pointer-events:none;background:radial-gradient(closest-side,#408dff16 39%,transparent 100%);z-index:-1}
 .sg-call-root[data-voice-state=muted] .sg-voice-orb{opacity:.83}
 .sg-call-root .sg-pause-control select{height:44px}
 .sg-pause-control{flex-wrap:wrap;justify-content:center;row-gap:2px}.sg-call-footer{min-height:0!important;gap:8px!important}
 @media(max-height:440px) and (min-width:560px){.sg-call-root{display:grid!important;grid-template-columns:minmax(0,1fr) minmax(0,1.4fr);grid-template-rows:minmax(0,1fr);justify-items:center;gap:16px!important;padding:12px max(16px,env(safe-area-inset-right)) 12px max(16px,env(safe-area-inset-left))!important}.sg-call-stage{height:min(220px,calc(var(--sg-vheight,100dvh)*.7))!important;max-height:100%!important}.sg-orb-button{width:min(220px,calc(var(--sg-vheight,100dvh)*.65))}.sg-call-footer{gap:6px!important}.sg-call-footer>div{gap:6px!important}}
 @media(prefers-reduced-motion:reduce){.sg-voice-orb{transition:none!important}}

.sg-call-root{--quiet:#53627b;--stroke:#dbe2ef;--surface:#fff;--signal:#2857cb;--record:#cf2942;--base:#edf1f8;--segment:#dce4ef;overflow-y:auto!important;justify-content:safe center!important}
.dark .sg-call-root{--quiet:#b2bfd7;--stroke:#303c55;--surface:#111b2c;--signal:#82afff;--record:#ff7188;--base:#1a2539;--segment:#37445b}
.sg-call-root .sg-call-footer{gap:16px!important;flex-shrink:0!important}
.sg-call-footer .sg-call-native,.sg-call-root [hidden]{display:none!important}
.sg-call-root .sg-input{width:100%;max-width:358px;box-sizing:border-box;background:var(--surface);border:1px solid var(--stroke);border-radius:24px;padding:18px 20px;box-shadow:0 6px 24px #17244209;display:grid;gap:14px;font:15px/1.35 system-ui}
.sg-input-title,.sg-input-line,.sg-input-state,.sg-input-meter{display:flex;align-items:center}
.sg-input-title,.sg-input-line{justify-content:space-between;gap:14px}
.sg-input-state{font-size:21px;font-weight:650;letter-spacing:-.03em;gap:11px}
.sg-input-state::before{content:"";width:11px;height:11px;flex:none;border-radius:50%;background:var(--quiet)}
.sg-call-root[data-capture=ready] .sg-input-state::before{background:var(--signal);box-shadow:0 0 0 5px #3975fb1a}
.sg-call-root:is([data-capture=recording],[data-capture=pause],[data-capture=streaming],[data-capture=voice]) .sg-input-state::before{background:var(--record);box-shadow:0 0 0 5px #f62c431a}
.sg-input-time{font-size:19px;font-weight:600;letter-spacing:-.025em;font-variant-numeric:tabular-nums}
.sg-input-signal,.sg-input-hint{color:var(--quiet);font-size:14px;letter-spacing:-.01em}
.sg-input-signal{min-width:105px}
.sg-input-hint{border-top:1px solid var(--stroke);padding-top:12px;font-variant-numeric:tabular-nums}
.sg-input-meter{flex:1;gap:3px;height:22px}
.sg-input-meter i{background:var(--segment);min-width:0;border-radius:4px;height:17px;flex:1}
.sg-input-meter .sg-lit{background:var(--signal)}
.sg-call-footer .sg-input-resume{font-weight:600;color:var(--signal);background:var(--base);border-radius:12px}
.sg-call-footer .sg-call-buttons{justify-content:center;align-items:center;gap:clamp(12px,4vw,24px)!important;width:100%}
.sg-call-root .sg-call-buttons button[aria-label]{display:flex;align-items:center;justify-content:center;flex-direction:column;gap:4px;width:auto;min-width:78px;border:0;border-radius:20px;min-height:68px;padding:9px 13px;color:inherit;background:var(--base)}
.sg-call-root .sg-call-buttons button[aria-label]::after{content:attr(aria-label);font:550 12px/1.3 system-ui}
.sg-call-root .sg-call-buttons>button:last-of-type[aria-label]{background:#cf2942;color:white}
.sg-call-root .sg-call-buttons button.bg-red-500[aria-label]{background:var(--signal);color:var(--surface)}
.sg-call-root .sg-pause-control{color:var(--quiet)}
.sg-call-root[data-capture=transcribing] .sg-voice-recovery:not([data-mode=held]):not([data-mode=too-large]){display:none}
@media(max-height:610px),(max-width:360px){
 .sg-call-root .sg-call-footer{gap:8px!important}
 .sg-call-root .sg-input{gap:8px;padding:12px 15px;border-radius:19px}
 .sg-input-state{font-size:18px}.sg-input-hint{padding-top:8px;font-size:13px}
 .sg-input-meter{gap:2px}.sg-input-signal{min-width:94px;font-size:13px}
 .sg-call-root .sg-call-buttons button[aria-label]{min-height:52px;min-width:70px;padding:6px 10px;border-radius:16px}
 .sg-call-root .sg-call-buttons{gap:9px!important}
 .sg-call-root .sg-pause-control select{max-width:160px;padding:6px}
}
.sg-call-root[data-recording=true] .sg-input-state::before{background:var(--record);box-shadow:0 0 0 5px #f62c431a}
@media(any-pointer:coarse){
 body:has(.sg-call-root) [data-tippy-root],body:has(.sg-call-root) [role=tooltip]{display:none!important}
}
`;document.head.append(style);
// The same geometry draws the small app mark and the large live animation.
// Surface strips use polar coordinates. The two edges take different paths
// around the centre and the projected section turns over between lobes.
function paintOrbit(ctx,size,phase,gain,mode,compact=false){
  const pi=Math.PI,tau=2*pi,sin=Math.sin,cos=Math.cos;
  const muted=mode==='muted',reply=mode==='speaking',work=mode==='thinking';
  const dark=muted?['#6b7993','#a9b8cb','#dde6f1','#8591a9','#52617b']:
    reply?['#5837e2','#a261fa','#ffa8ec','#9061fa','#3133c2']:
    work?['#2338b6','#6075ff','#b7edff','#5975ff','#4939ca']:
    ['#1437cc','#1873ff','#56f2ed','#2994ff','#3923bd'];
  const light=muted?['#75849d','#c3cddc','#f0f3f6','#b0bfd5','#5f6e86']:
    reply?['#3853f4','#747fff','#bff8ff','#b38bfc','#5239d9']:
    ['#4334cc','#8362ff','#ceb6ff','#7892ff','#2c4cf5'];
  const offset=phase*.55-.49,scale=compact?1:.91+.085*gain;
  ctx.clearRect(0,0,size,size);
  ctx.save();
  ctx.translate(size*.5,size*.5);
  ctx.scale(size*.5*scale,size*.5*scale);
  const steps=80,paths=[];
  const spin=phase*1.65;
  // Three translucent folds. Each turns in depth as the voice changes.
  for(let i=0;i<3;i++){
    const a=offset+i*tau/3;
    const start=a-1.6,end=a+1.79;
    const g=ctx.createLinearGradient(.81*cos(start),.81*sin(start),.74*cos(end),.74*sin(end));
    const pal=i===2?light:dark;
    for(let k=0;k<5;k++)g.addColorStop([0,.27,.54,.79,1][k],pal[k]);
    const pts=[];
    for(let k=0;k<=steps;k++){
      const u=k/steps, theta=start+(end-start)*u;
      const t=theta-offset;
      const pulse=sin(3*t+spin)*.052+sin(5*theta-spin*1.6)*.024;
      const bend=sin(theta*2-phase)*.042+sin(t*3-.33)*.036+gain*pulse;
      const depth=cos(1.7*pi*u-.8+i*tau/3+phase);
      const width=(.262+.04*depth+gain*.038)*(compact?1.14:1)*sin(u*pi);
      const r=.644+bend;
      const edge=r+width;
      const rim=edge<=.87?edge:.87+.11*Math.tanh((edge-.87)/.11);
      const drift=.22*sin(pi*u)*sin(pi*u+.92+phase*.91+i*2.094);
      const outer=theta+drift,inner=theta-drift;
      pts.push([rim*cos(outer),rim*sin(outer),
                (r-width)*cos(inner),(r-width)*sin(inner)]);
    }
    paths.push({pts,g,a});
  }
  ctx.globalAlpha=compact?1:.86;
  for(const {pts,g} of paths){
    ctx.beginPath();
    for(const p of pts)ctx.lineTo(p[0],p[1]);
    for(let i=steps;i>=0;i--)ctx.lineTo(pts[i][2],pts[i][3]);
    ctx.closePath();
    ctx.fillStyle=g;
    ctx.fill();
  }
  // The highlights are attached to the curved surfaces, including in
  // reduced motion. No random sparkle or permanently running idle loop.
  if(!compact){
    ctx.globalAlpha=1;
    ctx.lineJoin='round';
    for(const {pts,a} of paths){
      const glint=ctx.createLinearGradient(.74*cos(a-1.55),.74*sin(a-1.55),.74*cos(a+1.6),.74*sin(a+1.6));
      glint.addColorStop(0,'rgba(244,254,255,0)');
      glint.addColorStop(.33,'rgba(230,255,255,.82)');
      glint.addColorStop(.68,'rgba(234,242,255,.38)');
      glint.addColorStop(1,'rgba(255,255,255,0)');
      ctx.strokeStyle=glint;
      const n=19;
      for(let j=0;j<=n;j++){
        const f=.5-.5*cos(j*pi/n);
        ctx.beginPath();
        for(const [x,y,z,w] of pts)ctx.lineTo(x+(z-x)*f,y+(w-y)*f);
        ctx.lineWidth=j===0||j===n?.012:.0048;
        ctx.globalAlpha=.33+.52*Math.pow(cos(f*pi),4);
        ctx.stroke();
      }
    }
  }
  ctx.restore();
}
 let current=null;
 function attach(root,end){
  const footer=end.parentElement.parentElement,stage=footer.previousElementSibling,button=stage?.querySelector(':scope > button');
  if(!button)return;
  root.classList.add('sg-call-root');footer.classList.add('sg-call-footer');stage.classList.add('sg-call-stage');button.classList.add('sg-orb-button');
  const canvas=document.createElement('canvas');canvas.className='sg-voice-orb';canvas.setAttribute('aria-hidden','true');button.append(canvas);
  const label=document.createElement('label');label.className='sg-pause-control';label.append('Pause before sending');const select=document.createElement('select');select.setAttribute('aria-label','Pause before sending');
  for(const [ms,title] of [[700,'Quick · 0.7 s'],[1100,'Balanced · 1.1 s'],[1800,'Relaxed · 1.8 s']]){const o=new Option(title,String(ms));select.add(o);}select.value=String(window.__localgptVoicePauseMs);select.onchange=()=>{window.__localgptVoicePauseMs=Number(select.value);try{localStorage.setItem(key,select.value);}catch{}};label.append(select);footer.append(label);
  const unmountMeter=showInput(root,footer,label);
const motion=matchMedia('(prefers-reduced-motion: reduce)');
  const ctx=canvas.getContext('2d',{alpha:true});
  const brand=document.createElement('span');
  brand.className='local-wordmark';
  brand.textContent='localGPT';
  root.prepend(brand);
  let frame=0,last=0,phase=0,gain=0,disposed=false,dirty=true;
  const refresh=()=>{if(!frame&&!disposed&&!document.hidden)frame=requestAnimationFrame(draw)};
  function viewport(){
    const v=window.visualViewport;
    for(const [name,value] of Object.entries({vtop:v?.offsetTop||0,vleft:v?.offsetLeft||0,vwidth:v?.width||innerWidth,vheight:v?.height||innerHeight})){
      root.style.setProperty('--sg-'+name,value+'px');
    }
    const size=Math.max(1,Math.min(560,Math.round(canvas.clientWidth*Math.min(devicePixelRatio,2.5))));
    if(size!==canvas.width||size!==canvas.height){canvas.width=canvas.height=size;dirty=true}
    refresh();
  }
  function draw(now){
    frame=0;
    if(disposed||document.hidden||!button.isConnected)return;
    const dt=Math.max(.001,Math.min(.08,(now-last)/1000));
    last=now;
    const state=root.dataset.capture;
    const info=meter.info||{};
    const fresh=meter.at>0&&now-meter.at<320;
    const muted=state==='muted'||info.phase==='muted'||!!footer.querySelector('button.bg-red-500');
    const speaking=state==='replying'||(fresh&&info.replying&&!info.recording);
    const working=['waiting','transcribing','audio'].includes(state)||info.working;
    const mode=muted?'muted':speaking?'speaking':working?'thinking':'listening';
    const changed=root.dataset.voiceState!==mode;
    const active=['recording','ready','voice','streaming'].includes(info.phase);
    const level=active&&fresh&&mode==='listening'?meter.level:0;
    const target=motion.matches||level<=.0035?0:Math.min(1,Math.log1p((level-.0035)*72)/2.15);
    const before=gain;
    gain=muted||motion.matches?0:gain+(target-gain)*(1-Math.exp(-dt/(target>gain?.052:.175)));
    if(gain<.002)gain=0;
    const rate=motion.matches||muted?0:mode==='speaking'?1.04:mode==='thinking'?.53:gain*1.72;
    phase+=dt*rate;
    if(changed)root.dataset.voiceState=mode;
    if(gain!==before||!root.dataset.voiceLevel)root.dataset.voiceLevel=String(Math.round(gain*1000)/1000);
    if(ctx&&(dirty||rate||before!==gain||changed)){
      paintOrbit(ctx,canvas.width,phase,gain,mode);
      if(dirty)canvas.dataset.rendered='true';
    }
    dirty=false;
    if(rate)refresh();
  }
  const visible=()=>{cancelAnimationFrame(frame);frame=0;last=performance.now();dirty=true;refresh()};
  const resize=new ResizeObserver(viewport);
  resize.observe(button);
  const stateObserver=new MutationObserver(refresh);
  stateObserver.observe(root,{attributes:true,attributeFilter:['data-capture']});
  meter.wake=refresh;
  window.visualViewport?.addEventListener('resize',viewport);
  window.visualViewport?.addEventListener('scroll',viewport);
  window.addEventListener('resize',viewport);
  document.addEventListener('visibilitychange',visible);
  motion.addEventListener('change',visible);
  viewport();
  return ()=>{
    disposed=true;delete meter.wake;
    cancelAnimationFrame(frame);resize.disconnect();stateObserver.disconnect();unmountMeter();
    window.visualViewport?.removeEventListener('resize',viewport);
    window.visualViewport?.removeEventListener('scroll',viewport);
    window.removeEventListener('resize',viewport);
    document.removeEventListener('visibilitychange',visible);
    motion.removeEventListener('change',visible);
    brand.remove();canvas.remove();label.remove();
    button.classList.remove('sg-orb-button');root.classList.remove('sg-call-root');
    delete root.dataset.voiceState;delete root.dataset.voiceLevel;
  };
 }
 function scan(){if(current&&(!current.root.isConnected||(!current.button.isConnected&&current.root.querySelector('.sg-call-stage > button')))){current.dispose();current=null;}if(current)return;
  // Structural match also works when the native button labels are translated.
  const path=document.querySelector('div.max-w-lg button svg path[d^="M6.28 5.22"]'),end=path?.closest('button'),root=end?.closest('div.max-w-lg');
  if(root&&end){const dispose=attach(root,end);if(dispose)current={root,dispose,button:root.querySelector('.sg-orb-button')};}
 }
 let queued=false;const observer=new MutationObserver(()=>{if(!queued){queued=true;requestAnimationFrame(()=>{queued=false;scan();});}});observer.observe(document.documentElement,{childList:true,subtree:true});scan();
})();

/* Voice-specific recovery. Recordings stay only in this page's memory. */
(() => {
 if (window.__localgptVoiceRecovery) return;
 const nativeFetch=window.fetch.bind(window), retryable=new Set([429,502,503,504]);
 const abortError=()=>new DOMException('Voice request cancelled','AbortError');
 function sleep(ms,signal){return new Promise((resolve,reject)=>{
  if(signal.aborted){reject(abortError());return;}
  const end=()=>{clearTimeout(timer);signal.removeEventListener('abort',cancel);resolve();};
  const cancel=()=>{clearTimeout(timer);signal.removeEventListener('abort',cancel);reject(abortError());};
  const timer=setTimeout(end,ms);signal.addEventListener('abort',cancel,{once:true});
 });}
 const state={active:false,id:null,target:null,handlers:null,root:null,panel:null,life:null,speech:null,
  generation:0,waiting:'',notice:'',audioBusy:0,transcribing:0,held:null,heldLimit:false,heldDetail:'',download:null,inflight:0,slots:[],listeners:[],inputBlocked:false};
 function render(){
  if(!state.active)return;
  const root=document.querySelector('.sg-call-root'),footer=root?.querySelector('.sg-call-footer');
  if(!footer)return;
  if(!state.panel?.isConnected){
   const panel=document.createElement('div');panel.className='sg-voice-recovery';panel.hidden=true;
   const status=document.createElement('p');status.setAttribute('role','status');status.setAttribute('aria-live','polite');
   const buttons=document.createElement('div');buttons.className='sg-voice-recovery-actions';panel.append(status,buttons);footer.prepend(panel);state.panel=panel;
  }
  state.root=root;state.inputBlocked=!!state.transcribing||!!state.held;
  const text=state.held?(state.heldLimit?state.heldDetail+' Recording kept here; save it or discard it, then record a shorter message.':'Recording kept. Retry transcription or discard it.'):state.notice||state.waiting||
    (state.audioBusy?'Voice service busy — waiting to speak.':state.transcribing?'Transcribing your recording…':'');
  const panel=state.panel;panel.hidden=!text;
  if(panel.firstChild.textContent!==text)panel.firstChild.textContent=text;
  const mode=state.held?(state.heldLimit?'too-large':'held'):state.waiting?'waiting':state.audioBusy?'audio':state.notice?'notice':'';
  if(panel.dataset.mode!==mode){
   panel.dataset.mode=mode;const buttons=panel.lastChild;buttons.replaceChildren();
   const button=(label,action)=>{const b=document.createElement('button');b.type='button';b.textContent=label;b.onclick=action;buttons.append(b);};
   if(mode==='held'||mode==='too-large'){if(mode==='held')button('Retry recording',()=>state.held?.('retry'));else button('Save recording',()=>state.download?.());button('Discard recording',()=>state.held?.('discard'));}
   if(mode==='waiting'||mode==='audio')button(mode==='waiting'?'Cancel reply':'Skip audio',()=>state.handlers?.cancel());
   if(mode==='notice')button('Dismiss',()=>{state.notice='';render();});
  }
  root.dataset.voiceWaiting=String(!!state.waiting||!!state.audioBusy||!!state.held);
 }
 function stopSpeech(){
  state.speech?.abort();state.speech=new AbortController();state.generation++;
  state.waiting='';state.audioBusy=0;state.id=null;render();
 }
 function close(){
  state.active=false;state.life?.abort();state.speech?.abort();
  for(const [type,fn] of state.listeners)state.target?.removeEventListener(type,fn);
  state.listeners=[];state.panel?.remove();state.panel=null;state.root=null;state.id=null;
  state.inputBlocked=false;state.waiting='';state.notice='';state.held=null;state.download=null;state.heldLimit=false;state.heldDetail='';state.handlers=null;
 }
 function bind(target,handlers){
  close();state.active=true;state.target=target;state.handlers=handlers;
  state.life=new AbortController();state.speech=new AbortController();state.generation++;
  state.transcribing=0;state.audioBusy=0;
  const on=(type,fn)=>{target.addEventListener(type,fn);state.listeners.push([type,fn]);};
  on('chat:start',e=>{stopSpeech();state.id=e.detail.id;state.notice='';state.waiting='Waiting for the model…';render();});
  on('chat:status',e=>{if(e.detail.id!==state.id)return;const d=e.detail.status;
   if(['local_ai_queue','context_budget','context_compaction'].includes(d?.action)){
    state.waiting=d.done?'Preparing your reply…':String(d.description||'Waiting for the model…').slice(0,220);render();
   }});
  on('chat',e=>{if(e.detail.id===state.id){state.waiting='';render();}});
  on('chat:finish',e=>{if(e.detail.id===state.id){state.waiting='';render();}});
  on('chat:error',e=>{if(e.detail.id!==state.id)return;const id=state.id;
   state.handlers?.fail(id);stopSpeech();state.notice='The reply could not finish. Your message is saved in chat. You can try again or keep talking.';render();});
  render();
 }
 async function slot(signal){
  while(state.inflight>=2){await new Promise((resolve,reject)=>{
   if(signal.aborted){reject(abortError());return;}
   const wake=()=>{signal.removeEventListener('abort',cancel);resolve();};
   const cancel=()=>{state.slots=state.slots.filter(x=>x!==wake);reject(abortError());};
   state.slots.push(wake);signal.addEventListener('abort',cancel,{once:true});
  });}
  if(signal.aborted)throw abortError();state.inflight++;
  return ()=>{state.inflight--;state.slots.shift()?.();};
 }
 async function heldRecording(signal,request,limit,detail){
  // Prepare the Blob before the click so Safari keeps the download's user gesture.
  let file=null;if(limit){try{file=(await request.clone().formData()).get('file');}catch{}}
  return new Promise((resolve,reject)=>{
  if(signal.aborted){reject(abortError());return;}
  state.heldLimit=limit;state.heldDetail=detail;
  state.download=()=>{try{if(!(file instanceof Blob)||signal.aborted)throw Error('Recording unavailable');
   const url=URL.createObjectURL(file),link=document.createElement('a');link.href=url;link.download=file.name||'recording.audio';document.body.append(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }catch{state.heldDetail='The recording could not be saved. You can discard it and try a shorter message.';render();}};
  const done=answer=>{signal.removeEventListener('abort',cancel);state.held=null;state.download=null;render();resolve(answer);};
  const cancel=()=>{state.held=null;state.download=null;signal.removeEventListener('abort',cancel);reject(abortError());};
  state.held=done;signal.addEventListener('abort',cancel,{once:true});render();
 });}
 const silent=()=>new Response(JSON.stringify({text:''}),{status:200,headers:{'Content-Type':'application/json'}});
 async function recover(request,kind){
  const life=state.life,voice=state.speech,generation=state.generation;
  const signal=AbortSignal.any([life.signal,request.signal,...(kind==='speech'?[voice.signal]:[])]);
  let release=null,busy=false,deadline=Date.now()+90000;
  if(kind==='transcription'){state.transcribing++;state.inputBlocked=true;render();}
  try{
   if(kind==='speech')release=await slot(signal);
   for(;;){
    if(signal.aborted)throw abortError();
    const attempt=new AbortController(),timer=setTimeout(()=>attempt.abort(),Math.min(45000,Math.max(1,deadline-Date.now())));
    let response,network=false;
    try{response=await nativeFetch(request.clone(),{signal:AbortSignal.any([signal,attempt.signal])});}
    catch(error){if(signal.aborted)throw abortError();network=true;}
    finally{clearTimeout(timer);}
    if(response?.ok)return response;
    const transient=network||retryable.has(response?.status);
    if(transient&&Date.now()<deadline){
     if(kind==='speech'&&!busy){busy=true;state.audioBusy++;}
     render();let delay=Number(response?.headers.get('Retry-After')||3);
     if(!Number.isFinite(delay))delay=3;
     await sleep(Math.min(15000,Math.max(1000,delay*1000),Math.max(1,deadline-Date.now())),signal);continue;
    }
    if(kind==='transcription'){
     let detail='This recording exceeds the voice upload limit.';
     if(response?.status===413){try{const body=await response.clone().json();if(typeof body.detail==='string')detail=body.detail.slice(0,240);}catch{}}
     if(await heldRecording(signal,request,response?.status===413,detail)==='discard')return silent();
     deadline=Date.now()+90000;continue;
    }
    if(generation===state.generation){state.notice='Audio is unavailable for this reply. The text is saved in chat; you can keep talking.';render();}
    return response||new Response(JSON.stringify({detail:'Audio unavailable; the reply remains in chat.'}),{status:503,headers:{'Content-Type':'application/json'}});
   }
  }catch(error){
   if(signal.aborted&&kind==='transcription')return silent();
   throw error;
  }finally{
   release?.();
   if(kind==='transcription'&&state.life===life)state.transcribing=Math.max(0,state.transcribing-1);
   if(busy&&generation===state.generation)state.audioBusy=Math.max(0,state.audioBusy-1);
   if(state.life===life){state.inputBlocked=!!state.transcribing||!!state.held;render();}
  }
 }
 window.fetch=(input,init={})=>{
  const url=new URL(input instanceof Request?input.url:input,location.href),method=(init.method||(input instanceof Request?input.method:'GET')).toUpperCase();
  if(state.active&&method==='POST'&&url.origin===location.origin){
   const kind=['/api/v1/audio/speech','/api/localgpt/speech'].includes(url.pathname)?'speech':
    ['/api/v1/audio/transcriptions','/api/localgpt/transcribe'].includes(url.pathname)?'transcription':null;
   if(kind)return recover(new Request(input instanceof Request?input:url.href,init),kind);
  }
  return nativeFetch(input,init);
 };
 const css=document.createElement('style');css.textContent='.sg-voice-recovery{width:min(90vw,440px);max-height:30dvh;overflow:auto;text-align:center;font:14px/1.35 system-ui}.sg-voice-recovery p{margin:4px 0 8px}.sg-voice-recovery-actions{display:flex;justify-content:center;gap:8px;flex-wrap:wrap}.sg-voice-recovery button{min-height:44px;padding:7px 12px;border:1px solid #8296b64d;border-radius:10px}.sg-voice-recovery[hidden]{display:none!important}.sg-call-root[data-voice-waiting=true] .sg-voice-orb{filter:drop-shadow(0 6px 16px #b58cff55)}';document.head.append(css);
 let scheduled=false;new MutationObserver(()=>{if(!scheduled){scheduled=true;requestAnimationFrame(()=>{scheduled=false;if(state.active)render();});}}).observe(document.documentElement,{childList:true,subtree:true});
 window.addEventListener('pagehide',close);
 window.__localgptVoiceRecovery={bind,close,stopSpeech,get inputBlocked(){return state.inputBlocked;},
    get activity(){return !state.active?'':state.held?'held':state.transcribing?'transcribing':state.waiting?'waiting':state.audioBusy?'audio':''}};
})();
