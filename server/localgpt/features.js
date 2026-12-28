/* Reviewed, fixed same-origin UI. No model-generated JavaScript is executed. */
(() => {
 const api='/api/localgpt';
 const voiceInterface=document.createElement('script');voiceInterface.src=api+'/voice-interface.js?v=localgpt';voiceInterface.defer=true;document.head.append(voiceInterface);
 const upstreamFetch=window.fetch.bind(window);
 window.fetch=async(input,init={})=>{
  const url=new URL(input instanceof Request?input.url:input,location.href);
  const method=(init.method||(input instanceof Request?input.method:'GET')).toUpperCase();
  if(method==='POST'&&url.origin===location.origin&&url.pathname==='/api/v1/audio/speech'){
   let payload;try{payload=JSON.parse(init.body||(input instanceof Request?await input.clone().text():'{}'));}catch(e){return upstreamFetch(input,init);}
   const chat=location.pathname.match(/^\/c\/([^/]+)/);
   if(chat)payload.chat_id=decodeURIComponent(chat[1]);
   const headers=new Headers(init.headers||(input instanceof Request?input.headers:{}));headers.set('Content-Type','application/json');headers.set('Authorization','Bearer '+(localStorage.getItem('token')||''));
   return upstreamFetch(api+'/speech',{...init,method:'POST',headers,body:JSON.stringify(payload)});
  }
  const match=url.origin===location.origin&&url.pathname.match(/^\/api\/v1\/knowledge\/([^/]+)\/delete$/);
  if(method==='DELETE'&&match){
   const forget=confirm('Also remove this library’s source pages from your reusable web archive? OK removes archived copies; Cancel keeps them. Published copies in other libraries are unchanged.');
   return upstreamFetch(api+'/libraries/'+match[1]+'?forget_sources='+forget,{...init,method:'DELETE',headers:{...init.headers,Authorization:'Bearer '+(localStorage.getItem('token')||'')}});
  }
  return upstreamFetch(input,init);
 };
 async function call(path,options={}) {
  const r=await fetch(path.startsWith('/api/')?path:api+path,{...options,headers:{'Content-Type':'application/json',Authorization:'Bearer '+(localStorage.getItem('token')||''),...options.headers}});
  let d;try{d=await r.json();}catch(e){throw Error('Request failed ('+r.status+'). Please retry.');}if(!r.ok)throw Error(typeof d.detail==='string'?d.detail:'Request failed ('+r.status+')');return d;
 }
 const el=(tag,text,props={})=>{const n=document.createElement(tag);if(text)n.textContent=text;Object.assign(n,props);return n;};
 const btn=(text,fn)=>{const b=el('button',text,{type:'button'});b.onclick=fn;return b;};
 const style=el('style');style.textContent=`
 .sg-dialog{--sg-bg:#fff;--sg-panel:#f5f5f5;--sg-text:#202020;--sg-muted:#595959;--sg-border:#d4d4d4;--sg-accent:#1d4ed8;--sg-error:#b42318;color-scheme:light;color:var(--sg-text);background:var(--sg-bg);box-sizing:border-box;width:min(760px,calc(100vw - 32px));max-height:calc(100dvh - 32px);margin:auto;border:1px solid var(--sg-border);border-radius:20px;padding:24px;overflow:auto;box-shadow:0 24px 80px #0004;font:14px/1.5 system-ui,sans-serif}
 .dark .sg-dialog{--sg-bg:#171717;--sg-panel:#262626;--sg-text:#f5f5f5;--sg-muted:#b8b8b8;--sg-border:#525252;--sg-accent:#93c5fd;--sg-error:#fca5a5;color-scheme:dark}
 .sg-dialog::backdrop{background:#0008;backdrop-filter:blur(3px)}
 .sg-research-live{--sg-live-ink:#174ca0;--sg-live-bg:#ecf3ff;--sg-live-muted:#596578;--sg-live-stroke:#dfe3eb;font:14px/1.5 system-ui,sans-serif;overflow-wrap:anywhere;box-sizing:border-box;display:grid;gap:8px;max-width:100%;margin:12px 0;padding:14px 16px;border:1px solid var(--sg-live-stroke);border-radius:14px;letter-spacing:normal}
 .dark .sg-research-live{--sg-live-ink:#a8c9ff;--sg-live-bg:#1e3350;--sg-live-muted:#b2bdd2;--sg-live-stroke:#404654}
 .sg-research-live[hidden],.sg-research-live [hidden],.sg-research-live :empty,[data-sg-replaced]{display:none!important}
 .sg-research-live .sg-live-line{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:6px 12px}
 .sg-research-live .sg-live-status{font-weight:620;letter-spacing:-.01em}
 .sg-research-live .sg-original{font-size:13px;color:var(--sg-live-muted)}
 .sg-research-live .sg-original summary{cursor:pointer}
 .sg-research-live .sg-original p{margin:4px 0}
 .sg-live-status::before{content:'';display:inline-block;height:8px;width:8px;background:var(--sg-live-muted);border-radius:50%;margin:0 8px 1px 0}
 .sg-research-live:is([data-status=queued],[data-status=running]) .sg-live-status::before{background:#3877dd}
 .sg-research-live[data-status=completed][data-review=reviewed] .sg-live-status::before{background:#13a676}
 .sg-research-live[data-status=failed] .sg-live-status::before{background:#dc5941}
 .sg-research-live .sg-live-meta,.sg-research-live .sg-live-note{color:var(--sg-live-muted);font-size:13px;font-variant-numeric:tabular-nums}
 .sg-research-live .sg-live-actions,.sg-research-live .sg-live-sources{display:flex;align-items:center;flex-wrap:wrap;gap:6px 12px;min-width:0}
 .sg-research-live .sg-live-view{min-height:36px;border-radius:9px;border:none;padding:7px 12px;background:var(--sg-live-bg);color:var(--sg-live-ink);font:600 13px/1.4 system-ui,sans-serif;cursor:pointer}
 .sg-research-live .sg-live-sources a{color:var(--sg-live-ink);font-size:13px;text-decoration:underline;text-underline-offset:3px}
 .sg-research-live :is(a,button):focus-visible{outline:2px solid var(--sg-live-ink);outline-offset:3px}
 .sg-research-live .sg-live-view:hover{filter:brightness(.95)}
 .sg-dialog *{box-sizing:border-box}.sg-dialog [hidden]{display:none!important}
 .sg-dialog h2{font-size:20px;font-weight:650;line-height:1.3;margin:0}.sg-dialog h3{font-size:15px;font-weight:650;margin:0}
 .sg-header{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:10px}
 .sg-dialog pre{white-space:pre-wrap;overflow-wrap:anywhere}.sg-dialog p{margin:8px 0}.sg-muted{color:var(--sg-muted)}
 .sg-dialog button,.sg-dialog input,.sg-dialog select,.sg-dialog textarea{font:inherit;border:1px solid var(--sg-border);border-radius:9px;padding:9px 12px;background:var(--sg-bg);color:var(--sg-text);margin:0}
 .sg-dialog button{cursor:pointer;min-height:38px;font-weight:550}.sg-dialog button:hover{background:var(--sg-panel)}.sg-dialog button:disabled{opacity:.5;cursor:not-allowed}
 .sg-dialog :is(button,input,select,textarea,a):focus-visible{outline:2px solid var(--sg-accent);outline-offset:3px}
 .sg-dialog textarea{resize:vertical;min-height:100px}.sg-dialog input:not([type=range]),.sg-dialog textarea,.sg-dialog select{width:100%;min-width:0;background:var(--sg-panel)}
 .sg-dialog input::placeholder,.sg-dialog textarea::placeholder{color:var(--sg-muted);opacity:1}.sg-dialog option{color:var(--sg-text);background:var(--sg-bg)}
 .sg-dialog label{display:grid;gap:6px;font-weight:550}.sg-dialog label small{font-weight:400;color:var(--sg-muted)}
 .sg-form{display:grid;gap:18px;margin:22px 0}.sg-grid{display:grid;grid-template-columns:minmax(0,1fr) 160px;gap:16px}.sg-segments{display:flex;gap:4px;background:var(--sg-panel);border-radius:11px;padding:4px}
 .sg-segments button{flex:1;border-color:transparent;background:transparent}.sg-segments button[aria-pressed=true]{background:var(--sg-bg);border-color:var(--sg-border);box-shadow:0 1px 3px #0001}
 .sg-dialog .sg-primary{background:var(--sg-text);border-color:var(--sg-text);color:var(--sg-bg)}.sg-dialog .sg-primary:hover{opacity:.85;background:var(--sg-text)}
 .sg-actions{display:flex;gap:8px;flex-wrap:wrap;align-items:center}.sg-form-footer{display:flex;align-items:center;justify-content:space-between;gap:16px}.sg-form-footer p{max-width:420px;font-size:12px}
 .sg-section{border-top:1px solid var(--sg-border);padding-top:18px;margin-top:18px}.sg-row{padding:16px 0;border-bottom:1px solid var(--sg-border);overflow-wrap:anywhere}.sg-row:last-child{border:0}.sg-row strong{font-weight:600}.sg-row p{color:var(--sg-muted);font-size:13px}.sg-dialog a{color:var(--sg-accent);text-decoration:underline;text-underline-offset:3px}.sg-error,.sg-row p.sg-error{color:var(--sg-error);white-space:pre-wrap}.sg-status{color:var(--sg-accent)}
 .sg-canvas{position:relative;overflow:auto;max-height:55vh;touch-action:none;margin:12px 0;background:var(--sg-panel);border:1px solid var(--sg-border);border-radius:8px}.sg-canvas canvas{display:block;max-width:none}.sg-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.sg-tools select{width:auto}.sg-tools input[type=range]{max-width:120px;padding:0}.sg-dialog>textarea,.sg-dialog>select{margin:8px 0}
 .sg-launch{display:flex;align-items:center;justify-content:center;width:30px;height:30px;flex-shrink:0;border:0;border-radius:999px;background:transparent;color:#4b5563;cursor:pointer}.sg-launch:hover{background:#f3f4f6}.dark .sg-launch{color:#e5e7eb}.dark .sg-launch:hover{background:#262626}.sg-launch:focus-visible{outline:2px solid #3b82f6;outline-offset:2px}.sg-edit{display:block;border-radius:6px;padding:3px 9px;background:#748cff22;font-size:12px}
 .sg-more{width:auto;min-width:44px;padding:0 8px;font-size:12px;white-space:nowrap}.sg-access-links{display:grid;gap:10px;margin-top:18px}.sg-access-links :is(button,a){display:block;text-align:left;min-height:44px;padding:11px 14px;border:1px solid var(--sg-border);border-radius:10px;text-decoration:none}.sg-dialog{padding-bottom:max(24px,env(safe-area-inset-bottom))}
 @media(max-width:640px){.sg-launch:not(.sg-more){display:none!important}.sg-more{width:auto!important;height:44px;min-width:44px;padding:0 8px;font-size:12px}.sg-composer-tools{flex-wrap:wrap!important}.sg-composer-actions{flex-wrap:wrap!important}.sg-dialog :is(input,textarea,select){font-size:16px}.sg-dialog button{min-height:44px}}
 @media(max-width:540px){.sg-dialog{width:calc(100vw - 16px);max-height:calc(100dvh - 16px);padding:18px;border-radius:16px}.sg-grid{grid-template-columns:1fr}.sg-form-footer{align-items:stretch;flex-direction:column;gap:8px}.sg-form-footer .sg-primary{width:100%}.sg-dialog h2{font-size:18px}}
 `;document.head.append(style);
 function modal(title){const d=el('dialog',null,{className:'sg-dialog'});const head=el('div',null,{className:'sg-header'});const heading=el('h2',title,{id:'sg-title-'+Math.random().toString(36).slice(2)});d.setAttribute('aria-labelledby',heading.id);head.append(heading,btn('Close',()=>d.close()));d.append(head);document.body.append(d);d.addEventListener('close',()=>d.remove());d.showModal();return d;}
 function microphoneHelp(error){
  if(document.querySelector('[data-sg-microphone-help]'))return;
  const d=modal('Microphone access');d.dataset.sgMicrophoneHelp='1';
  const name=error?.name||'';
  if(['NotFoundError','DevicesNotFoundError'].includes(name))d.append(el('p','No microphone was found. Connect a microphone or enable the built-in microphone, then try again.'));
  else if(['NotReadableError','TrackStartError'].includes(name))d.append(el('p','The microphone is busy or unavailable. Close other recording or calling apps, check your system microphone settings, then try again.'));
  else d.append(el('p','Allow microphone access for this site in your browser’s site permissions, then reload and tap the microphone again.'),el('p','On iPhone, check Settings → Apps → Safari → Microphone. Choose Ask or Allow, reopen localGPT in Safari, and accept the microphone prompt.'));
  d.append(el('p','Use a secure connection. Recording is transcribed on your local server. You can keep typing while microphone access is unavailable.',{className:'sg-muted'}));
 }
 if(navigator.mediaDevices?.getUserMedia&&!navigator.mediaDevices.__sgAudioHelp){
  const originalMedia=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia=async constraints=>{try{return await originalMedia(constraints);}catch(error){if(constraints?.audio)microphoneHelp(error);throw error;}};
  navigator.mediaDevices.__sgAudioHelp=true;
 }
 function researchId(url){
  if(url.origin!==location.origin||url.username||url.password||url.pathname!=='/'||
     url.searchParams.get('full')!=='1'||url.searchParams.getAll('research').length!==1)return;
  const id=url.searchParams.get('research');
  if(/^[a-f0-9]{32}$/i.test(id))return id;
 }
 // One owner-scoped reader per visible job. Its dialog and any saved turns
 // share responses. A hidden tab, a changed account or an unmounted message
 // must never render a late response from an earlier request.
 const researchReaders=new Map();
 const activeRun=job=>['queued','running'].includes(job?.status);
 function watchResearch(id,node,receive){
  const account=localStorage.getItem('token');
  if(!account||!/^[a-f0-9]{32}$/i.test(id))return ()=>{};
  let reader=researchReaders.get(id);
  if(reader&&reader.account!==account){reader.stop();reader=null;}
  if(!reader){
   const route='/research/jobs/'+id;
   const listeners=new Map();
   let flight,timer,last,failed=false;
   function suspend(){
    clearTimeout(timer);timer=null;
    flight?.abort();flight=null;
   }
   function stop(){
    suspend();
    listeners.clear();
    if(researchReaders.get(id)===reader)researchReaders.delete(id);
   }
   function prune(){
    for(const element of listeners.keys())if(!element.isConnected||element.matches('dialog:not([open])'))listeners.delete(element);
    if(!listeners.size||localStorage.getItem('token')!==account||!flags.research){
     stop();return false;
    }
    if(document.hidden){suspend();return false;}
    return true;
   }
   function check(){
    if(prune()&&!timer&&!flight&&!failed&&(!last||activeRun(last.job)))poll();
   }
   function refresh(){
    if(flight)return;
    failed=false;last=null;
    clearTimeout(timer);timer=null;
    check();
   }
   async function poll(){
    timer=null;
    if(flight||failed||last&&!activeRun(last.job)||!prune())return;
    const request=flight=new AbortController(),{signal}=request;
    const current=()=>request===flight&&!signal.aborted&&prune();
    try{
     const job=await call(route,{signal});
     if(!current())return;
     if(job?.id!==id)throw Error();
     // New status text alone does not require downloading every saved source
     // and the full step history again. Always fetch a final snapshot.
     const reuse=activeRun(job)&&last&&Number.isInteger(job.cycle)&&
      ['cycle','source_count','status','kb'].every(k=>last.job[k]===job[k]);
     let report=last?.report;
     if(!reuse){
      const data=await call(route+'/report',{signal});
      if(!current())return;
      report=data.report||data;
     }
     if(!report||(report.id&&report.id!==id)||(report.kb&&report.kb!==job.kb))throw Error();
     if((report.status&&report.status!==job.status)||
        (typeof report.cycle==='number'&&typeof job.cycle==='number'&&report.cycle!==job.cycle)){
      // Do not display a final status with the previous cycle's draft.
      timer=setTimeout(poll,1200);return;
     }
     last={job,report};
     for(const update of listeners.values())update(last,refresh);
     if(activeRun(job))timer=setTimeout(poll,8000);
    }catch{
     if(!current())return;
     failed=true;last=null;
     for(const update of listeners.values())update(null,refresh);
    }finally{
     if(flight===request)flight=null;
    }
   }
   function subscribe(element,update){
    listeners.set(element,update);
    if(last||failed)update(last,refresh);
    check();
    return ()=>{listeners.delete(element);prune();};
   }
   reader={account,check,refresh,subscribe,stop,suspend};
   researchReaders.set(id,reader);
  }
  return reader.subscribe(node,receive);
 }
 // A link in prose is only a candidate. Verify the signed-in chat owner
 // and the paired, completed native tool result in the saved assistant turn.
 function savedRuns(history){
  const found=new Map(),seen=new Set();
  for(let key=history?.currentId;key&&!seen.has(key);){
   seen.add(key);
   const message=history.messages?.[key];
   if(!message)break;
   if(message.role==='assistant'&&Array.isArray(message.output)){
    const calls=new Set();
    for(const step of message.output){
     if(!step||step.status&&step.status!=='completed')continue;
     if(step.type==='function_call'&&step.name==='start_research'){
      const id=step.call_id||step.id;
      if(typeof id==='string'&&id)calls.add(id);
     }else if(step.type==='function_call_output'&&calls.has(step.call_id)){
      try{
       let result=step.output;
       if(Array.isArray(result))result=result.map(x=>typeof x?.text==='string'?x.text:'').join('');
       for(let i=0;i<2&&typeof result==='string';i++)result=JSON.parse(result);
       if(result?.error||!result?.report_url||!result?.id||
          researchId(new URL(result.report_url,location.origin))!==result.id)continue;
       if(!found.has(result.id))found.set(result.id,new Set());
       found.get(result.id).add(key);
      }catch{}
     }
    }
   }
   key=message.parentId;
  }
  return found;
 }
 function previewText(summary){
  // Only plain text here. The published sources below supply the links.
  const text=String(summary||'').slice(0,6000)
    .replace(/!\[[^\]\n]*\]\([^)\n]*\)/g,'')
    .replace(/\[([^\]\n]+)\]\([^)\n]*\)/g,'$1')
    .replace(/^#{1,6}\s+.+$/gm,'').replace(/https?:\/\/\S+/gi,'')
    .replace(/[*_\x60]+/g,'').replace(/\s+/g,' ').trim();
  if(text.length<=450)return text;
  const cut=text.lastIndexOf('. ',450);
  return cut>180?text.slice(0,cut+1):text.slice(0,450).replace(/\s+\S*$/,'')+'…';
 }
 function liveCard(reply,id,chat){
  const card=el('section',null,{className:'sg-research-live',hidden:true});
  card.setAttribute('aria-label','Research updates');
  const line=el('div',null,{className:'sg-live-line'});
  const status=el('span',null,{className:'sg-live-status',role:'status'});
  const meta=el('span',null,{className:'sg-live-meta'});
  const summary=el('div',null,{className:'sg-live-summary'});
  const note=el('div',null,{className:'sg-live-note'});
  const actions=el('div',null,{className:'sg-live-actions'});
  const links=el('div',null,{className:'sg-live-sources'});
  const view=btn('View research',()=>researchReport({id}));
  view.className='sg-live-view';
  view.setAttribute('aria-haspopup','dialog');
  line.append(status,meta);
  actions.append(view,links);
  card.append(line,summary,note,actions);
  // WebUI may insert the link after the native result or never render it.
  // Keep the saved reply intact and fold only short status paragraphs, never
  // answers with rich content. Reconcile replacements without restarting I/O.
  const original=el('details',null,{className:'sg-original',hidden:true});
  card.append(original);
  reply.append(card);
  let folded=[],copy='';
  function restore(){
   for(const p of folded)p.removeAttribute('data-sg-replaced');
   folded=[];
  }
  function sync(){
   if(card.hidden)return;
   const originals=[],replaced=[];
   const lines=[...reply.querySelectorAll('p')].filter(p=>
    !p.closest('details,pre,code,.sg-research-live,[id*="detail-group-"]'));
   for(const p of lines.reverse()){
    const text=p.textContent.trim();
    const link=p.querySelector('a');
    if(link&&candidateId(link)===id&&link.textContent.trim()===text&&
       p.querySelectorAll('a').length===1&&!p.querySelector('img')){
     replaced.push(p);continue;
    }
    if(!text||text.length>280||p.querySelector('a,img,code,button,svg')||
       !/\b(?:queued|research (?:has )?(?:started|begun|is (?:in progress|running))|active[- ](?:minutes?|work|research|time)|time budget)\b/i.test(text))break;
    originals.unshift(p);
    if(originals.length===2)break;
   }
   const next=[...originals,...replaced];
   for(const p of folded)if(!next.includes(p))p.removeAttribute('data-sg-replaced');
   for(const p of next)if(!p.hasAttribute('data-sg-replaced'))p.dataset.sgReplaced='';
   folded=next;
   const text=originals.map(p=>p.textContent).join('\n');
   if(text!==copy){
    copy=text;
    original.hidden=!text;
    original.replaceChildren(el('summary','Original reply'),...originals.map(p=>el('p',p.textContent)));
   }
  }
  let previous;
  const unsubscribe=watchResearch(id,card,snapshot=>{
   if(!reply.isConnected||!card.isConnected||chat!==chatPath())return;
   if(!snapshot){
    card.hidden=true;restore();previous=null;
    return;
   }
   const {job,report}=snapshot;
   const review=report.report_status||'pending';
   const stats=[job.status,job.activity,job.source_count,job.error,job.stop_reason,review,report.summary,report.gaps,report.sources];
   const signature=JSON.stringify(stats);
   if(previous===signature)return;
   previous=signature;
   const active=activeRun(job);
   const sources=Array.isArray(report.sources)?report.sources:[];
   const gaps=Array.isArray(report.gaps)?report.gaps:[];
   const count=Number(job.source_count)||sources.length;
   card.dataset.status=job.status;card.dataset.review=review;
   status.textContent=({running:'Research in progress',queued:'Research queued',completed:'Research complete',
    failed:'Research stopped',paused:'Research paused',cancelled:'Research cancelled',stalled:'Research stalled'})[job.status]||'Research';
   meta.textContent=[active&&job.budget>0&&(Math.round(job.budget/6)/10)+' min target',count+' source'+(count===1?'':'s'),!active&&gaps.length&&
    (gaps.length+' open question'+(gaps.length===1?'':'s'))].filter(Boolean).join(' · ');
   const readable=sources.length&&['working','reviewed'].includes(review)&&previewText(report.summary);
   summary.textContent=readable||'';
   note.textContent=[job.error||job.stop_reason||(active&&job.activity),
    readable?(review==='reviewed'?'Reviewed overview':'Working notes · Review pending'):
    (!active&&job.status==='completed'?'No reviewed findings are available.':'')].filter(Boolean).join(' · ');
   const domains=new Set();
   links.replaceChildren();
   for(const source of [...sources].sort((a,b)=>Number(!!b?.cited)-Number(!!a?.cited))){
    try{
     const url=new URL(source.url);
     if(!['http:','https:'].includes(url.protocol)||url.username||url.password||domains.has(url.hostname))continue;
     domains.add(url.hostname);
     links.append(el('a',url.hostname.replace(/^www\./,''),{href:url.href,title:source.title||url.hostname,
      rel:'noopener noreferrer',target:'_blank',referrerPolicy:'no-referrer'}));
     if(domains.size===3)break;
    }catch{}
   }
   card.hidden=false;sync();
  });
  return {id,card,sync,dispose(){unsubscribe();card.remove();restore();}};
 }
 const chatPath=()=>location.pathname.match(/^\/c\/([a-f0-9-]{36})\/?$/i)?.[1];
 function candidateId(anchor){
  if(!(anchor instanceof HTMLAnchorElement)||anchor.closest('.sg-dialog,.sg-research-live,pre,code'))return;
  if(!anchor.closest('#response-content-container,.chat-assistant,.assistant-message,[id^="response-content-"]'))return;
  try{return researchId(new URL(anchor.href));}catch{}
 }
 const answerScope='#response-content-container,.chat-assistant,.assistant-message,[id^="response-content-"]';
 function messageKey(reply){
  for(let n=reply;n;n=n.parentElement){
   if(/^message-[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i.test(n.id))return n.id.slice(8);
  }
 }
 function lookup(proof,key){
  if(key.startsWith('turn:')){
   const mid=key.slice(5);
   for(const [id,messages] of proof)if(messages.has(mid))return id;
  }else if(proof.has(key))return key;
 }
 // Only WebUI's native assistant tool group is a hint, never a user
 // mention or ordinary assistant prose. The saved tool pair is authoritative.
 function candidates(){
  const hints=new Map();
  for(const a of document.querySelectorAll('a[href*="research="]')){
   const id=candidateId(a);
   if(id)hints.set(a.closest(answerScope),id);
  }
  for(const group of document.querySelectorAll('.chat-assistant #response-content-container [id*="detail-group-"]')){
   if(group.closest('pre,code,.sg-research-live,.sg-dialog'))continue;
   const reply=group.closest('#response-content-container');
   const mid=messageKey(reply);
   if(!mid)continue;
   for(const name of group.querySelectorAll('span')){
    if(!name.closest('pre,code')&&/\bstart_research\b/.test(name.textContent)){
     hints.set(reply,'turn:'+mid);break;
    }
   }
  }
  return hints;
 }
 let researchUser,chatScope;
 function mountInChat(account){
  const chat=account&&researchUser&&flags.research&&chatPath();
  if(chatScope&&(chatScope.chat!==chat||chatScope.account!==account)){
   clearTimeout(chatScope.timer);
   chatScope.request?.abort();
   for(const entry of chatScope.cards.values())entry.dispose();
   chatScope=null;
  }
  for(const reader of researchReaders.values())reader.check();
  if(!chat)return;
  const scope=chatScope??={chat,account,cards:new Map(),proof:new Map(),checked:new Set(),tries:0};
  if(document.hidden){scope.request?.abort();return;}
  const wanted=new Map(),unknown=new Set();
  for(const [reply,key] of candidates()){
   const id=lookup(scope.proof,key);
   if(id){
    const mid=messageKey(reply);
    if(!mid||scope.proof.get(id).has(mid))wanted.set(reply,id);
   }else if(!scope.checked.has(key))unknown.add(key);
  }
  for(const [reply,entry] of scope.cards){
   if(!entry.card.isConnected||wanted.get(reply)!==entry.id){
    entry.dispose();scope.cards.delete(reply);
   }else entry.sync();
  }
  for(const [reply,id] of wanted){
   if(!scope.cards.has(reply))scope.cards.set(reply,liveCard(reply,id,chat));
  }
  if(!unknown.size||scope.request||scope.timer)return;
  const request=scope.request=new AbortController();
  call('/api/v1/chats/'+chat,{signal:request.signal}).then(saved=>{
   if(chatScope!==scope||request.signal.aborted||account!==localStorage.getItem('token')||chatPath()!==chat)return;
   scope.request=null;
   if(saved?.user_id!==researchUser||(saved.id&&saved.id!==chat)){
    for(const id of unknown)scope.checked.add(id);
    return;
   }
   const history=saved.chat?.history;
   scope.proof=savedRuns(history);
   const stillSaving=history?.messages?.[history.currentId]?.done===false;
   if(stillSaving&&[...unknown].some(key=>!lookup(scope.proof,key))&&scope.tries<7){
    scope.timer=setTimeout(()=>{scope.timer=null;mount();},1000*Math.min(5,++scope.tries));
   }else{
    for(const id of unknown)scope.checked.add(id);
    scope.tries=0;
   }
   mount();
  }).catch(()=>{
   if(!request.signal.aborted)for(const id of unknown)scope.checked.add(id);
  }).finally(()=>{if(scope.request===request)scope.request=null;});
 }
 document.addEventListener('visibilitychange',mount);
 window.addEventListener('pagehide',()=>{
  chatScope?.request?.abort();
  for(const reader of researchReaders.values())reader.suspend();
 });
 for(const event of ['storage','pageshow','popstate'])window.addEventListener(event,mount);
 let pendingResearch=researchId(new URL(location.href));
 function researchReport(job){
  const d=modal('Research report');
  d.dataset.sgReport=job.id;
  const route='/research/jobs/'+encodeURIComponent(job.id);
  const account=localStorage.getItem('token'),ctrl=new AbortController(),{signal}=ctrl;
  const live=()=>d.open&&d.isConnected&&!signal.aborted&&localStorage.getItem('token')===account;
  const progress=el('p','Opening report…',{className:'sg-run-progress',role:'status'});
  const body=el('div'), follow=el('div');
  d.append(progress,body,follow);
  let previous;
  const unsubscribe=watchResearch(job.id,d,(snapshot,retry)=>{
   if(!live())return;
   if(!snapshot){
    body.replaceChildren();follow.replaceChildren();previous=null;
    progress.replaceChildren('Could not update this report. Check your connection and library access. ',
      btn('Retry',e=>{e.currentTarget.disabled=true;retry();}));
    return;
   }
   job=snapshot.job;
   const minutes=n=>Math.round(n/6)/10;
   progress.textContent=[job.status,minutes(job.used)+' / '+minutes(job.budget)+' min',
    (job.source_count||0)+' sources',job.error||job.stop_reason||(activeRun(job)&&job.activity)].filter(Boolean).join(' · ');
   const key=JSON.stringify([job.status,snapshot.report]);
   if(key!==previous){render(snapshot.report);previous=key;}
  });
  d.addEventListener('close',()=>{unsubscribe();ctrl.abort();},{once:true});
  function render(report){
   const section=el('section',null,{className:'sg-section'});
   section.style.overflowWrap='anywhere';
   section.append(el('strong',job.topic),el('p',({working:'Working notes · review pending',reviewed:'Reviewed overview',pending:'Report pending'})[report.report_status]||'Report pending',{className:'sg-muted'}));
   if(report.summary){
    const summary=el('div',report.summary);summary.style.whiteSpace='pre-wrap';section.append(summary);
   }
   for(const [label,items] of [['Source pages',report.sources],['Open questions',report.gaps],['Search queries',report.queries]]){
    if(!items?.length)continue;
    const details=el('details');details.dataset.section=label;
    details.open=!!body.querySelector('details[open][data-section="'+label+'"]');
    details.append(el('summary',label+' ('+items.length+')'));
    const list=el('ol');
    for(const entry of items){
     if(typeof entry==='string'){list.append(el('li',entry));continue;}
     try{
      const url=new URL(entry.url);
      if(!['http:','https:'].includes(url.protocol)||url.username||url.password)continue;
      const li=el('li');
      li.append(el('a',entry.title||url.hostname,{href:url.href,target:'_blank',referrerPolicy:'no-referrer',rel:'noopener noreferrer'}),el('small',' · '+url.hostname));
      list.append(li);
     }catch{}
    }
    details.append(list);section.append(details);
   }
   body.replaceChildren(section);
   // Keep in-progress schedule edits intact while the report updates.
   if(follow.querySelector('details[open]'))return;
   const w=report.watch, latest=w?.latest_id&&w.latest_id!==job.id;
   const opts=el('details');opts.append(el('summary',w?.remaining?'Follow-up checks · '+w.remaining+' left':'Schedule follow-up checks'));
   const status=el('p',null,{className:'sg-muted'});
   async function change(body,control){
    control.disabled=true;
    try{await call(route+'/watch',{method:'POST',body:JSON.stringify(body)});if(live()){d.close();researchReaders.get(job.id)?.refresh();researchReport(job);}}
    catch{status.textContent='Could not confirm the change. Reopen this report to check.';}
   }
   if(latest){
    opts.append(btn('Latest check',async()=>{try{const next=await call('/research/jobs/'+encodeURIComponent(w.latest_id),{signal});if(live()){d.close();researchReport(next);}}catch{status.textContent='Unable to open the latest check.';}}));
   }
   if(w?.remaining){
    opts.append(el('p',w.duration_minutes+' minutes every '+w.interval_hours+' hours. '+(w.next_at?'Next check after '+new Date(w.next_at*1000).toLocaleString():'Waiting for the latest run.')),
      btn('Stop future checks',e=>change({runs:0},e.currentTarget)));
   }else if(!latest&&job.status!=='cancelled'){
    const form=el('form',null,{className:'sg-form'});
    for(const [name,label,max] of [['interval_hours','Hours between checks',8760],['duration_minutes','Minutes per check',10080],['runs','Number of checks',52]]){
      const field=el('label',label);
      field.append(el('input',null,{name,type:'number',required:true,min:'1',max:String(max),step:'1'}));form.append(field);
    }
    const save=el('button','Schedule checks',{type:'submit'});
    form.append(el('p','Each check sends search terms to the configured providers and adds to this library.'),save);
    form.onsubmit=e=>{e.preventDefault();change(Object.fromEntries([...new FormData(form)].map(([k,v])=>[k,Number(v)])),save);};
    opts.append(form);
   }
   opts.append(status);follow.replaceChildren(opts);
  }
 }
 async function jobs(){
  if(document.querySelector('[data-sg-research]'))return;
  const d=modal('Research libraries');d.dataset.sgResearch='1';d.append(el('p','Research continues after you close this tab. Search terms go to configured providers. Keep private details out of the topic.',{className:'sg-muted'}));
  const form=el('form',null,{className:'sg-form'});
  let mode='new',libraries=[];
  const segments=el('div',null,{className:'sg-segments'});segments.setAttribute('aria-label','Research destination');
  const newButton=btn('New library',()=>choose('new'));const extendButton=btn('Extend existing',()=>choose('extend'));segments.append(newButton,extendButton);
  const field=(label,control,hint)=>{const l=el('label',label);l.append(control);if(hint)l.append(el('small',hint));return l;};
  const topic=el('textarea',null,{required:true,rows:3,minLength:3,maxLength:4000,placeholder:'What would you like to investigate?'});
  const duration=el('input',null,{type:'number',min:'1',max:'10080',placeholder:'Auto · 3 min'});
  const name=el('input',null,{placeholder:'Optional — uses your topic if blank',maxLength:200});const kb=el('select',null,{disabled:true});kb.append(el('option','Loading your libraries…',{value:''}));
  const nameField=field('Library name',name);const libraryField=field('Library to extend',kb,'Adds new sources and findings to this library. Existing documents are kept.');
  const grid=el('div',null,{className:'sg-grid'});const destination=el('div');destination.append(nameField,libraryField);grid.append(destination,field('Active minutes',duration,'Time waiting for the model does not count.'));
  const submit=el('button','Start research',{type:'submit',className:'sg-primary'});const footer=el('div',null,{className:'sg-form-footer'});footer.append(el('p','Runs continue with this window closed. Use Attach Knowledge when you want the library in your chat.',{className:'sg-muted'}),submit);
  const notice=el('p',null,{className:'sg-status'});notice.setAttribute('role','status');notice.hidden=true;
  form.append(segments,grid,field('Research topic',topic),footer,notice);d.append(form);
  function tell(message,error=false){notice.hidden=false;notice.className=error?'sg-error':'sg-status';notice.textContent=message;}
  function choose(next){mode=next;newButton.setAttribute('aria-pressed',String(mode==='new'));extendButton.setAttribute('aria-pressed',String(mode==='extend'));nameField.hidden=mode!=='new';libraryField.hidden=mode!=='extend';kb.required=mode==='extend';submit.textContent=mode==='extend'?'Extend library':'Start research';submit.disabled=mode==='extend'&&!libraries.length;topic.placeholder=mode==='extend'?'What should it explore next, verify, or update?':'What would you like to investigate?';}
  async function loadLibraries(selected){
   const user=await call('/api/v1/auths/');let page=1,seen=0;libraries=[];
   while(true){const r=await call('/api/v1/knowledge/?page='+page);const items=r.items||[];libraries.push(...items.filter(k=>k.user_id===user.id));seen+=items.length;if(!items.length||seen>=r.total)break;page++;}
   libraries.sort((a,b)=>a.name.localeCompare(b.name));kb.replaceChildren(el('option',libraries.length?'Choose one of your libraries':'No libraries yet — create one first',{value:''}));for(const k of libraries)kb.append(el('option',k.name,{value:k.id}));kb.disabled=!libraries.length;if(selected)kb.value=selected;choose(mode);
  }
  choose('new');try{await loadLibraries();}catch(e){tell('Could not load your libraries: '+e.message,true);}
  const section=el('section',null,{className:'sg-section'});section.append(el('h3','Research runs'));const list=el('div');section.append(list);d.append(section);
  const sources=el('div',null,{className:'sg-section'});sources.append(btn('Browse saved web sources',archive));d.append(sources);
  form.onsubmit=async e=>{e.preventDefault();if(mode==='extend'&&!kb.value){kb.reportValidity();return;}submit.disabled=true;try{const job=await call('/research/jobs',{method:'POST',body:JSON.stringify({topic:topic.value,...(duration.value?{duration_minutes:Number(duration.value)}:{}),library_name:mode==='new'?name.value:'',knowledge_id:mode==='extend'?kb.value:null})});tell('Research queued. You can close this window or browser.');await loadLibraries(job.kb);choose('extend');await refresh();}catch(e){tell(e.message,true);}finally{submit.disabled=mode==='extend'&&!libraries.length;}};
  async function refresh(){if(!d.isConnected)return;try{const rows=await call('/research/jobs');list.replaceChildren();if(!rows.length)list.append(el('p','No research runs yet. Start one above.',{className:'sg-muted'}));for(const j of rows){
   const r=el('div',null,{className:'sg-row'});const library=libraries.find(k=>k.id===j.kb);r.append(el('strong',j.topic),el('p',`${j.status.charAt(0).toUpperCase()+j.status.slice(1)} · ${Math.round(j.used/60)} / ${Math.round(j.budget/60)} min · ${j.source_count||0} sources${library?' · '+library.name:''}`));
   if(j.status==='running'){r.append(el('p',j.activity||'Researching…'));r.append(el('p','Time updates after each research step. Final source review and indexing may finish beyond the requested budget.'));}if(j.error)r.append(el('p',j.error,{className:'sg-error'}));if(j.stop_reason)r.append(el('p',j.stop_reason));
   const actions=el('div',null,{className:'sg-actions'});actions.append(btn('View report',()=>researchReport(j)),el('a','Open library',{href:'/workspace/knowledge/'+encodeURIComponent(j.kb)}));
   if(library)actions.append(btn('Extend this library',()=>{choose('extend');kb.value=j.kb;topic.value='';duration.value='';form.scrollIntoView({block:'start',behavior:'smooth'});topic.focus({preventScroll:true});}));
   if(library&&!['queued','running'].includes(j.status))actions.append(btn('Review & tidy library',async()=>{tell('localGPT is reviewing sources and consolidating findings. Originals will be preserved.');try{const result=await call('/libraries/'+encodeURIComponent(j.kb)+'/curate',{method:'POST'});tell(`Library reviewed: ${result.accepted_sources} useful sources, ${result.documents_detached} older or irrelevant documents moved out of retrieval. Originals preserved.`);await refresh();}catch(e){tell(e.message,true);}}));
   const active=['queued','running'].includes(j.status);
   const actionsForRun=active?['pause','cancel']:['paused','failed','stalled'].includes(j.status)?['resume','cancel']:j.status==='completed'?['resume']:[];
   for(const action of actionsForRun){
    const exhausted=action==='resume'&&j.used>=j.budget;
    const label=exhausted?'Continue · 3 min':action.charAt(0).toUpperCase()+action.slice(1);
    const update=async(button,minutes)=>{
     button.disabled=true;
     try{
      await call('/research/jobs/'+j.id,{method:'POST',body:JSON.stringify({action,additional_minutes:minutes})});
      researchReaders.get(j.id)?.refresh();
      await refresh();
     }catch(e){button.disabled=false;tell(e.message,true);}
    };
    actions.append(btn(label,e=>update(e.currentTarget,0)));
    if(exhausted)actions.append(btn('Extend time',e=>{
     const answer=prompt('Additional research minutes','3');
     if(answer===null)return;
     const minutes=Number(answer);
     if(!(minutes>0&&minutes<=10080))return tell('Enter a positive duration up to 10,080 minutes.',true);
     update(e.currentTarget,minutes);
    }));
   }
   r.append(actions);list.append(r);
  }}catch(e){tell(e.message,true);}}
  await refresh();const timer=setInterval(refresh,5000);d.addEventListener('close',()=>clearInterval(timer));
 }
 async function archive(){const d=modal('Saved public sources');d.append(el('p','Search uses your public-source archive. Generated topic findings still require attaching their library. Removing a source here does not delete a document already published into a library.'));
  const q=el('input',null,{placeholder:'Search saved sources'});const list=el('div');d.append(q,btn('Search',load),list);
  async function load(){try{const rows=await call('/sources?q='+encodeURIComponent(q.value));list.replaceChildren();for(const s of rows){const row=el('div',null,{className:'sg-row'});row.append(el('a',s.title||s.url,{href:s.url,target:'_blank',rel:'noopener noreferrer'}),el('p','Fetched '+new Date(s.fetched*1000).toLocaleString()),btn('Read saved text',async()=>{const r=await call('/sources/'+s.id);const p=el('pre',r.text);p.style.whiteSpace='pre-wrap';row.append(p);}));if(s.source_id)row.append(btn('Forget archive copy',async()=>{if(confirm('Remove all archived revisions of this URL? Published library documents are retained.')){await call('/sources/'+s.source_id,{method:'DELETE'});await load();}}));list.append(row);}}catch(e){list.textContent=e.message;}}
  await load();
 }
 async function editor(id,chat,preset={}) {
  const d=modal('Edit image region');const status=el('p','Loading original image…');d.append(status);
  try{
   const info=await call('/images/'+encodeURIComponent(id)+'/info');
   const img=new Image();img.src='/api/v1/files/'+encodeURIComponent(id)+'/content';await img.decode();
   const mask=el('canvas',null,{width:info.width,height:info.height});const mc=mask.getContext('2d');mc.fillStyle='black';mc.fillRect(0,0,mask.width,mask.height);
   const view=el('canvas',null,{width:info.width,height:info.height});const vc=view.getContext('2d');
   const wrap=el('div',null,{className:'sg-canvas'});wrap.append(view);const controls=el('div',null,{className:'sg-tools'});
   const tool=el('select');for(const s of ['Brush','Lasso','Erase'])tool.append(el('option',s,{value:s}));const brush=el('input',null,{type:'range',min:'2',max:String(Math.max(info.width,info.height)/3),value:String(Math.max(info.width,info.height)/20)});
   const zoom=el('input',null,{type:'range',min:'10',max:'200',value:String(Math.min(100,750/info.width*100))});
   let history=[],future=[],points=[],drawing=false;
   function snapshot(){history.push(mc.getImageData(0,0,mask.width,mask.height));if(history.length>20)history.shift();future=[];}
   function draw(){vc.drawImage(img,0,0,view.width,view.height);const pixels=mc.getImageData(0,0,mask.width,mask.height);for(let i=0;i<pixels.data.length;i+=4){const a=pixels.data[i];pixels.data[i]=80;pixels.data[i+1]=140;pixels.data[i+2]=255;pixels.data[i+3]=a*.45;}const overlay=el('canvas',null,{width:mask.width,height:mask.height});overlay.getContext('2d').putImageData(pixels,0,0);vc.drawImage(overlay,0,0);view.style.width=view.width*zoom.value/100+'px';view.style.height=view.height*zoom.value/100+'px';}
   const pos=e=>{const r=view.getBoundingClientRect();return [(e.clientX-r.left)*view.width/r.width,(e.clientY-r.top)*view.height/r.height];};
   function stroke(p){mc.strokeStyle=tool.value==='Erase'?'black':'white';mc.lineWidth=Number(brush.value);mc.lineCap='round';mc.lineJoin='round';const last=points[points.length-1]||p;mc.beginPath();mc.moveTo(...last);mc.lineTo(p[0]+.01,p[1]+.01);mc.stroke();points.push(p);draw();}
   view.onpointerdown=e=>{e.preventDefault();snapshot();drawing=true;points=[];view.setPointerCapture(e.pointerId);if(tool.value==='Lasso')points.push(pos(e));else stroke(pos(e));};
   view.onpointermove=e=>{if(!drawing)return;if(tool.value==='Lasso'){points.push(pos(e));draw();vc.beginPath();vc.strokeStyle='#58f';vc.lineWidth=3;points.forEach((p,i)=>i?vc.lineTo(...p):vc.moveTo(...p));vc.stroke();}else stroke(pos(e));};
   view.onpointerup=e=>{if(!drawing)return;drawing=false;if(tool.value==='Lasso'&&points.length>2){mc.fillStyle='white';mc.beginPath();points.forEach((p,i)=>i?mc.lineTo(...p):mc.moveTo(...p));mc.closePath();mc.fill();}draw();};
   controls.append(tool,el('span','Brush size'),brush,btn('Undo',()=>{if(history.length){future.push(mc.getImageData(0,0,mask.width,mask.height));mc.putImageData(history.pop(),0,0);draw();}}),btn('Redo',()=>{if(future.length){history.push(mc.getImageData(0,0,mask.width,mask.height));mc.putImageData(future.pop(),0,0);draw();}}),btn('Clear',()=>{snapshot();mc.fillStyle='black';mc.fillRect(0,0,mask.width,mask.height);draw();}),el('span','Zoom'),zoom);zoom.oninput=draw;
   const promptBox=el('textarea',null,{placeholder:'Describe the change…',rows:3,value:preset.prompt||''});promptBox.style.width='95%';
   const mode=el('select');mode.append(el('option','Selected region only — preserve outside exactly',{value:'strict'}),el('option','Allow related changes — surrounding pixels may change',{value:'contextual'}));mode.value=preset.mode||'strict';
   let manualMode=false;mode.onchange=()=>{manualMode=true;};
   const suggest=btn('Ask Qwen to choose mode',async()=>{const requestedPrompt=promptBox.value;suggest.disabled=true;run.disabled=true;status.textContent='Qwen is choosing an editing mode…';try{const r=await call('/images/suggest-mode',{method:'POST',body:JSON.stringify({prompt:requestedPrompt})});if(promptBox.value===requestedPrompt){if(!manualMode)mode.value=r.mode;status.textContent='Qwen proposes '+r.mode+': '+r.reason;}}catch(e){status.textContent=e.message;}finally{suggest.disabled=false;run.disabled=false;if(!manualMode&&promptBox.value!==requestedPrompt&&promptBox.value.trim().length>=3&&d.open){run.disabled=true;clearTimeout(modeTimer);modeTimer=setTimeout(()=>suggest.click(),300);}}});
   const run=btn('Apply edit',async()=>{run.disabled=true;status.textContent='Editing locally. This may take a few minutes while Qwen and the image model share the GPU.';try{const r=await call('/images/edit',{method:'POST',body:JSON.stringify({source_id:id,chat_id:chat,mask:mask.toDataURL('image/png'),source_hash:info.sha256,prompt:promptBox.value,mode:mode.value})});status.textContent='Saved to this conversation. Qwen can see the result.';const preview=el('img',null,{src:r.image.url});preview.style.maxWidth='90%';d.append(preview,btn('Return to updated conversation',()=>location.assign('/c/'+encodeURIComponent(chat))));}catch(e){status.textContent=e.message;}finally{run.disabled=false;}});
   let modeTimer;promptBox.addEventListener('input',()=>{clearTimeout(modeTimer);if(!manualMode&&promptBox.value.trim().length>=3){run.disabled=true;modeTimer=setTimeout(()=>suggest.click(),800);}});
   d.addEventListener('close',()=>clearTimeout(modeTimer));
   d.append(controls,wrap,promptBox,mode,suggest,run);status.textContent='Paint or outline the area to edit. Blue shows the selected region.';draw();
  }catch(e){status.textContent=e.message;}
 }
 let installPrompt;
 window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;});
 function installHelp(){
  const d=modal('Use localGPT on your iPhone');
  const address=location.origin;
  d.append(el('a',address,{href:address}));
  d.append(el('p','In Safari, open the Page Menu and tap Share (or tap Share directly). Choose Add to Home Screen, leave Open as Web App enabled, and tap Add. After this one-time setup, tap the localGPT icon to open it.'));
  const actions=el('div',null,{className:'sg-access-links'});
  actions.append(btn('Copy connection link',async()=>{try{await navigator.clipboard.writeText(address);status.textContent='Connection link copied.';}catch{status.textContent='Copy the address shown above.';}}));
  if(installPrompt)actions.append(btn('Install app',async()=>{await installPrompt.prompt();await installPrompt.userChoice;installPrompt=null;}));
  actions.append(el('a','Apple’s Home Screen instructions',{href:'https://support.apple.com/guide/iphone/bookmark-a-website-iph42ab2f3a7/ios',target:'_blank',rel:'noopener noreferrer'}));
  const status=el('p','',{role:'status'});d.append(actions,status);
 }
 function accessMenu(){
  const d=modal('Tools and access'),links=el('div',null,{className:'sg-access-links'});
  const action=(label,fn)=>btn(label,()=>{d.close();fn();});
  links.append(el('a','Phone layout',{href:'/phone/'}));
  links.append(el('a','Your voices — English / Français',{href:'/voices'}));
  if(flags.research)links.append(action('Research libraries',jobs));
  links.append(action('Install app and travel access',installHelp));
  d.append(links);
 }
 let moreLauncher,authToken=null;
 let launcher;let flags={research:true,archive:true,regions:true};
 call("/features").then(v=>{flags=v;mount();}).catch(()=>{});
 function mount(){
  const token=localStorage.getItem('token');
  if(token!==authToken){for(const dialog of document.querySelectorAll('[data-sg-annotations],[data-sg-annotation-review],[data-sg-report]'))dialog.close();authToken=token;researchUser=null;if(token)call('/api/v1/auths/').then(user=>{if(authToken===token){researchUser=user.id;mount();}}).catch(()=>{});}
  mountInChat(token);
  if(!token||location.pathname.startsWith('/auth')){
   launcher?.remove();moreLauncher?.remove();launcher=moreLauncher=null;return;
  }
  if(!flags.research){launcher?.remove();launcher=null;}
  if(document.body&&flags.research&&pendingResearch){const id=pendingResearch;pendingResearch=null;researchReport({id});}
  const anchor=document.querySelector('#integration-menu-button');
  const toolbar=anchor?.closest('span[aria-haspopup]')?.parentElement;
  toolbar?.classList.add('sg-composer-tools');
  toolbar?.parentElement?.classList.add('sg-composer-actions');
  document.querySelector('#voice-input-button')?.parentElement?.parentElement?.classList.add('sg-composer-send');
  if(moreLauncher&&!moreLauncher.isConnected)moreLauncher=null;
  if(toolbar&&!moreLauncher){moreLauncher=btn('Jobs & tools',accessMenu);moreLauncher.className='sg-launch sg-more';moreLauncher.title='Tools and access';moreLauncher.setAttribute('aria-label','Tools and access');moreLauncher.setAttribute('aria-haspopup','dialog');toolbar.append(moreLauncher);}
  if(launcher&&!launcher.isConnected)launcher=null;
  if(!toolbar){launcher?.remove();launcher=null;}
  if(!launcher&&flags.research&&toolbar){
   launcher=btn('',jobs);launcher.className='sg-launch';launcher.title='Research libraries';launcher.setAttribute('aria-label','Research libraries');launcher.setAttribute('aria-haspopup','dialog');
   const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','18');svg.setAttribute('height','18');svg.setAttribute('fill','none');svg.setAttribute('stroke','currentColor');svg.setAttribute('stroke-width','1.6');svg.setAttribute('aria-hidden','true');
   const path=document.createElementNS(svg.namespaceURI,'path');path.setAttribute('d','M4 3h12a2 2 0 0 1 2 2v7M4 3v16a2 2 0 0 0 2 2h7M4 3a2 2 0 0 0-2 2v12a2 2 0 0 1 2-2h8M7 7h7M7 10h5m8 9 3 3');const circle=document.createElementNS(svg.namespaceURI,'circle');circle.setAttribute('cx','17');circle.setAttribute('cy','16');circle.setAttribute('r','4');svg.append(path,circle);launcher.append(svg);toolbar.append(launcher);
  }
  if(!flags.regions)return;
  const chat=location.pathname.match(/^\/c\/([^/]+)/)?.[1];if(!chat)return;
  for(const image of document.querySelectorAll('img')){if(image.closest('.sg-dialog')||image.dataset.sgEditor)continue;const url=new URL(image.src,location.href);const id=url.origin===location.origin&&url.pathname.match(/^\/api\/v1\/files\/([^/]+)\/content$/)?.[1];if(!id)continue;image.dataset.sgEditor='1';const b=btn('Edit region',e=>{e.preventDefault();e.stopPropagation();editor(id,chat);});b.className='sg-edit';image.insertAdjacentElement('afterend',b);}
 }
 document.addEventListener('click',e=>{
  const a=e.target.closest('a[href]');if(!a)return;
  let u;try{u=new URL(a.href,location.href);}catch{return;}
  const id=researchId(u);
  if(id&&flags.research&&localStorage.getItem('token')&&!e.defaultPrevented&&e.button===0&&!e.metaKey&&!e.ctrlKey&&!e.shiftKey&&!e.altKey){
   e.preventDefault();researchReport({id});return;
  }
  if(u.origin===location.origin&&u.pathname==='/localgpt/edit'){e.preventDefault();editor(u.searchParams.get('file'),u.searchParams.get('chat'),{mode:u.searchParams.get('mode'),prompt:u.searchParams.get('prompt')});}
 });
 let scheduled=false;new MutationObserver(()=>{if(!scheduled){scheduled=true;setTimeout(()=>{scheduled=false;mount();},150);}}).observe(document.documentElement,{childList:true,subtree:true});
 if(document.body)mount();else document.addEventListener('DOMContentLoaded',mount);
})();

;
(() => {
  'use strict';
  function mount() {
    if (document.getElementById('localgpt-modes')) return;
    const cookie = '__Host-localgpt-effort';
    const choices = [
      ['quick', 'Quick', 'A smaller budget for simple requests'],
      ['balanced', 'Balanced', 'Automatic effort for everyday tasks'],
      ['deep', 'Deep', 'Higher effort for multi-step reasoning'],
    ];
    function read() {
      try {
        const value = document.cookie.split('; ').find(s => s.startsWith(cookie + '='))?.slice(cookie.length + 1);
        const index = choices.findIndex(([mode]) => mode === value);
        if (index >= 0) return index;
      } catch { /* Cookies unavailable. */ }
      return 1;
    }
    const icon = (path, size) => `<svg width="${size}" height="${size}" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${path}</svg>`;
    const bars = n => icon([5, 10, 15].map((x, i) =>
      `<path opacity="${i <= n ? 1 : .22}" stroke-width="2.6" d="M${x} 16V${12 - i * 4}"/>`).join(''), 18);
    const check = icon('<path d="m4 10 4 4 8-8"/>', 17);
    const root = document.createElement('div');
    root.id = 'localgpt-modes';
    root.hidden = true;
    root.innerHTML = `
      <style>
        div:has(> #localgpt-modes[data-slot]:not([hidden])) > :has(#model-selector-model-button) {
          flex-shrink:1!important; min-width:0!important;
        }
        #localgpt-modes {
          --sm-panel:#fff; --sm-ink:#202124; --sm-hint:#616369; --sm-hover:#0000000c;
          --sm-line:#0000001a; --sm-ring:#386fc5;
          flex:none; display:inline-flex; align-items:center; font:inherit; line-height:1.35;
        }
        #localgpt-modes[data-dark] {
          --sm-panel:#262629; --sm-ink:#fafafa; --sm-hint:#bbbcc2; --sm-hover:#ffffff13;
          --sm-line:#ffffff20; --sm-ring:#97bffb;
        }
        #localgpt-modes [hidden], #localgpt-modes[hidden] {display:none!important}
        #localgpt-modes button {
          display:flex; align-items:center; gap:5px; border:0; border-radius:9px; color:inherit;
          font:inherit; font-size:14px; cursor:pointer; background:none; text-align:start;
          box-sizing:border-box; touch-action:manipulation; user-select:none;
        }
        #localgpt-modes button:hover, #localgpt-modes button[aria-expanded=true],
        #localgpt-modes button:focus-visible {background:var(--sm-hover)}
        #localgpt-modes button:focus-visible {outline:2px solid var(--sm-ring);outline-offset:-2px}
        #localgpt-modes #localgpt-mode-button {
          font-size:13px;font-weight:500; height:28px; padding:0 6px; white-space:nowrap; color:var(--sm-ink);
        }
        #localgpt-mode-button svg:last-child {opacity:.68}
        #localgpt-modes[data-compact] #localgpt-mode-button {width:34px;padding:0;justify-content:center;gap:0}
        #localgpt-modes[data-compact] #localgpt-mode-button :is(span,svg:last-child) {display:none}
        @media (max-width:640px) {
          .sg-composer-actions:has(.sg-composer-tools > #localgpt-modes:not([hidden])) > .sg-composer-tools {
            flex-wrap:wrap!important; min-width:0!important; height:auto!important;
          }
          #localgpt-modes #localgpt-mode-button {height:42px}
          #localgpt-modes[data-compact] #localgpt-mode-button {width:42px}
        }
        #localgpt-modes #localgpt-effort-menu {
          position:fixed; z-index:60; inset:auto; margin:0; box-sizing:border-box; overflow:auto;
          padding:5px; background:var(--sm-panel);
          color:var(--sm-ink); border:1px solid var(--sm-line); border-radius:15px;
          box-shadow:0 8px 26px #00000018, 0 2px 6px #00000008; text-align:start;
        }
        #localgpt-modes #localgpt-effort-menu::backdrop {background:none;pointer-events:none}
        #localgpt-effort-menu .sm-caption {padding:7px 10px 5px;color:var(--sm-hint);font-size:12px;font-weight:550}
        #localgpt-effort-menu button[data-mode] {width:100%;padding:10px;gap:10px;font-weight:550}
        #localgpt-effort-menu button[data-mode] span {flex:1}
        #localgpt-effort-menu button[data-mode] small {
          display:block; font-size:12px; line-height:1.4; font-weight:400; margin-top:1px; color:var(--sm-hint);
        }
        #localgpt-effort-menu button[aria-checked=false] svg:last-child {visibility:hidden}
        #localgpt-effort-menu .sm-note {
          border-top:1px solid var(--sm-line);margin:4px 5px 0;padding:9px 5px 6px;color:var(--sm-hint);font-size:12px;
        }
      </style>
      <button type="button" id="localgpt-mode-button" aria-haspopup="menu" aria-controls="localgpt-effort-menu" aria-expanded="false"></button>
      <div id="localgpt-effort-menu" popover="manual" hidden>
        <div class="sm-caption" id="localgpt-effort-title">Reasoning effort</div>
        <div role="menu" aria-labelledby="localgpt-effort-title">
          ${choices.map(([mode, label, hint], i) => `
            <button type="button" data-mode="${mode}" role="menuitemradio" tabindex="-1">
              ${bars(i)}<span>${label}<small>${hint}</small></span>${check}
            </button>`).join('')}
        </div>
        <div class="sm-note" role="status">For new messages in this browser</div>
      </div>`;
    const button = root.querySelector('#localgpt-mode-button');
    const menu = root.querySelector('#localgpt-effort-menu');
    const items = [...menu.querySelectorAll('[data-mode]')];
    const note = menu.querySelector('.sm-note');
    const description = note.textContent;
    let active;
    function reflect(index) {
      if (active === index) return;
      active = index;
      const label = choices[index][1];
      button.innerHTML = bars(index) + `<span>${label}</span>` + icon('<path d="m5 8 5 5 5-5"/>', 14);
      button.title = button.ariaLabel = 'Reasoning effort, ' + label;
      items.forEach((item, i) => item.setAttribute('aria-checked', String(index === i)));
    }
    function position() {
      if (menu.hidden) return;
      const box = button.getBoundingClientRect();
      const viewport = window.visualViewport;
      const width = viewport?.width ?? innerWidth;
      const height = viewport?.height ?? innerHeight;
      const x = viewport?.offsetLeft || 0;
      const y = viewport?.offsetTop || 0;
      const below = height + y - box.bottom - 16;
      const above = box.top - y - 16;
      const down = below >= 260 || below >= above;
      menu.style.width = Math.min(288, width - 20) + 'px';
      menu.style.maxHeight = Math.max(0, down ? below : above) + 'px';
      menu.style.left = Math.max(x + 10, Math.min(box.right - menu.offsetWidth, x + width - menu.offsetWidth - 10)) + 'px';
      menu.style.top = (down ? box.bottom + 6 : box.top - menu.offsetHeight - 6) + 'px';
    }
    function close(restore = false) {
      if (menu.hidden) return;
      menu.hidePopover?.();
      menu.hidden = true;
      button.setAttribute('aria-expanded', 'false');
      if (restore) button.focus({preventScroll: true});
    }
    function open(index = active) {
      note.textContent = description;
      menu.hidden = false;
      menu.showPopover?.();
      button.setAttribute('aria-expanded', 'true');
      position();
      items[index].focus({preventScroll: true});
    }
    button.addEventListener('click', () => menu.hidden ? open() : close());
    items.forEach((item, i) => item.addEventListener('click', () => {
      try {
        document.cookie = `${cookie}=${choices[i][0]}; Path=/; Max-Age=31536000; Secure; SameSite=Strict`;
      } catch { /* A privacy setting may prevent persistence. */ }
      if (read() !== i) {
        note.textContent = 'Could not save your choice. Check cookie permissions.';
        return;
      }
      reflect(i);
      close(true);
    }));
    root.addEventListener('keydown', event => {
      if (event.altKey || event.metaKey || event.ctrlKey) return;
      const i = items.indexOf(document.activeElement);
      const n = items.length;
      const key = event.key;
      if (key === 'Escape' && !menu.hidden) close(true);
      else if (i < 0 && (key === 'ArrowDown' || key === 'ArrowUp')) open(key === 'ArrowDown' ? 0 : n - 1);
      else if (i >= 0 && ['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(key)) {
        const j = key === 'Home' ? 0 : key === 'End' ? n - 1 : (i + (key === 'ArrowDown' ? 1 : -1) + n) % n;
        items[j].focus();
      } else return;
      event.stopPropagation();
      event.preventDefault();
    });
    function outside(event) {
      if (!menu.hidden && !root.contains(event.target)) close();
    }
    document.addEventListener('pointerdown', outside, {capture: true, passive: true});
    document.addEventListener('focusin', outside);

    // The WebUI model flex slot is shared by the desktop and mobile composer.
    // In a narrow ongoing chat it shrinks to one icon. Use the spare tools row there.
    const dark = matchMedia('(prefers-color-scheme: dark)');
    const size = new ResizeObserver(schedule);
    let anchor, frame;
    function hide() {
      close();
      root.hidden = true;
    }
    function sync() {
      frame = 0;
      const model = document.getElementById('model-selector-model-button');
      if (!model || !/^\/(?:c\/.*)?$/.test(location.pathname) ||
          model.closest('#sidebar, aside, [role=menu], [inert], [aria-hidden=true]') ||
          model.matches('[aria-expanded=true],[data-state=open]') ||
          !model.offsetWidth || !/glimmer/i.test(model.innerText)) return hide();
      const sidebar = document.getElementById('sidebar');
      if (sidebar && innerWidth < 768 && sidebar.getBoundingClientRect().right > 10 &&
          sidebar.offsetWidth && getComputedStyle(sidebar).visibility !== 'hidden') return hide();
      let slot = model;
      for (let n = 0; n < 6; n++) slot = slot?.parentElement;
      if (!slot || getComputedStyle(slot).display !== 'flex') return hide();
      if (anchor !== model) {
        size.disconnect();
        size.observe(slot);
        anchor = model;
      }
      // On phones the ongoing model slot expands when the editor loses focus.
      // Moving a just-opened popover between parents closes it on the first tap.
      const tools = (innerWidth <= 640 && location.pathname.startsWith('/c/')) ||
        slot.clientWidth < 160;
      const host = tools ? document.querySelector('.sg-composer-tools') : slot;
      if (!host || !host.offsetWidth) return hide();
      if (root.parentElement !== host) {
        close();
        host.append(root);
      }
      if (root.hidden || active === undefined) reflect(read());
      root.toggleAttribute('data-dark', document.documentElement.classList.contains('dark') ||
        (!document.documentElement.classList.contains('light') && dark.matches));
      // On a very narrow admin toolbar the picker wraps. Use that space for its label.
      const ownRow = tools && innerWidth < 360 && !!host.querySelector('.sg-codex');
      root.toggleAttribute('data-compact', !ownRow && (tools || slot.clientWidth < 190));
      root.toggleAttribute('data-slot', !tools);
      root.hidden = false;
      position();
    }
    function schedule() {
      if (!frame) frame = requestAnimationFrame(sync);
    }
    document.body.append(root);
    new MutationObserver(records => {
      if (records.some(r => !root.contains(r.target))) schedule();
    }).observe(document.body, {subtree:true, childList:true, characterData:true, attributes:true,
      attributeFilter:['aria-expanded','aria-hidden','inert','data-state']});
    new MutationObserver(schedule).observe(document.documentElement, {attributes:true, attributeFilter:['class']});
    window.addEventListener('resize', schedule);
    window.addEventListener('popstate', schedule);
    window.navigation?.addEventListener('navigatesuccess', schedule);
    dark.addEventListener('change', schedule);
    window.visualViewport?.addEventListener('resize', schedule);
    window.visualViewport?.addEventListener('scroll', position);
    document.addEventListener('scroll', position, {capture:true, passive:true});
    window.addEventListener('focus', () => { if (!root.hidden) reflect(read()); });
    schedule();
  }
  if (document.body) mount();
  else document.addEventListener('DOMContentLoaded', mount, {once:true});
})();
