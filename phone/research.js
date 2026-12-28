import {node, icon} from './view.js';
import {runId,sourceURL} from './research-links.js';
export {watchResearch} from './research-live.js';

const jobs = '/api/localgpt/research/jobs';
const active = j => ['queued','running'].includes(j.status);
const idOK = id => typeof id==='string' && /^[a-z0-9_-]+$/i.test(id);
const valid = n => n>0 && n<=10080;
const time = s => (Math.round(s/6)/10).toLocaleString();
const date = s => s>0 ? new Date(s*1000).toLocaleDateString(undefined,{month:'short',day:'numeric',year:'numeric'}) : '';
const stats = j => time(j.used)+' / '+time(j.budget)+' min · '+(j.source_count||0)+' published';
const disclosure = 'Search terms are sent to the configured web providers. Keep private details out of the topic.';
const hint = text => node('p','rsHint',text);
function button(title, action, cls='') {
  const b=node('button',cls,title);
  b.type='button';
  b.onclick=action;
  return b;
}
function field(name, control) {
  const label=node('label','rsField',name);
  label.append(control);
  return label;
}
function minutes(value='',max=10080) {
  return Object.assign(node('input'),{type:'number',inputMode:'decimal',min:'0',max:String(max),
    step:'any',placeholder:'Minutes',required:true,value});
}
function status(job) {
  const s=node('span','rsState',job.status);
  s.classList.toggle('live',active(job));
  return s;
}
function link(path, label) {
  const a=node('a','rsLink',label);
  a.href=path;
  a.target='_blank';
  a.rel='noopener noreferrer';
  a.referrerPolicy='no-referrer';
  a.append(icon('jump',16));
  return a;
}
function sourceLink(source) {
  const url=sourceURL(source);
  if (!url) return null;
  const a=link(url.href,'');
  const text=node('span','',source.title||url.hostname);
  text.append(node('small','rsHint',[url.hostname,date(source.checked)].filter(Boolean).join(' · ')));
  a.prepend(text);
  return a;
}

// The report, source titles and search queries are untrusted. Show text first,
// then permit links only to exact HTTP(S) addresses in the published evidence.
async function typeset(el,raw,sources) {
  try {
    const {format}=await import(__LOCALGPT_FORMATTER__);
    if (!el.isConnected) return;
    const content=format(raw.replaceAll('![','['));
    const urls=new Set(sources.map(a=>a.href));
    for (const img of content.querySelectorAll('img')) img.replaceWith(img.alt);
    for (const a of content.querySelectorAll('a')) {
      if (!urls.has(a.href)) {a.replaceWith(a.textContent);continue;}
      const domain=new URL(a.href).hostname;
      const text=a.textContent.trim();
      a.textContent=/^https?:\/\//i.test(text)||!text||text===domain?domain:text+' ('+domain+')';
      a.target='_blank';
      a.rel='noopener noreferrer';
      a.referrerPolicy='no-referrer';
    }
    el.replaceChildren(content);
    el.classList.add('formatted');
  } catch { /* An offline or failed formatter keeps the original text. */ }
}
function reportBody(data,section,choose) {
  const root=node('div','rsReport');
  const sources=(data.sources||[]).map(sourceLink).filter(Boolean);
  const tabs=node('div','rsTabs');
  const summary=button('Report',() => choose('report'));
  const links=button('Sources ('+sources.length+')',() => choose('sources'));
  summary.setAttribute('aria-pressed',String(section==='report'));
  links.setAttribute('aria-pressed',String(section==='sources'));
  tabs.append(summary,links);
  root.append(tabs);
  if (section==='sources') {
    root.append(...sources);
    if (!sources.length) root.append(hint('No sources available yet.'));
  } else {
    const heading={working:'Working notes',reviewed:'Reviewed overview',pending:'Report pending'}[data.report_status];
    if (heading) root.append(node('h3','',heading));
    if (data.summary) {
      const text=node('div','rsSummary',data.summary);
      root.append(text);
      typeset(text,data.summary,sources);
      const copy=button('Copy report',async () => {
        try {
          await navigator.clipboard.writeText(data.summary);
          copy.textContent='Copied';
          setTimeout(() => {copy.textContent='Copy report';},1800);
        } catch {copy.textContent='Select the report to copy it';}
      },'rsText');
      root.append(copy);
    } else root.append(hint('No report yet. Findings appear here as research progresses.'));
    for (const [title,values] of [['Open questions',data.gaps],['Search queries',data.queries]]) {
      if (!values?.length) continue;
      const more=node('details'), list=node('ul');
      for (const value of values) list.append(node('li','',value));
      more.append(node('summary','',title+' ('+values.length+')'),list);
      root.append(more);
    }
  }
  return root;
}

export function openResearch({api,post,panel,anchor,full,initial='',jobId}) {
  const box=panel('Deep research',anchor);
  const dialog=box.closest('dialog');
  box.classList.add('research');
  const nav=node('nav','rsTabs');
  const create=button('New research',() => show('new'));
  const history=button('History',() => show('history'));
  nav.append(create,history);
  const body=node('div','rsBody'), notice=node('p','rsNotice');
  notice.setAttribute('role','status');
  box.append(nav,notice,body);
  let view,timer,reads,busy=false,rows=[],pendingStart=false;
  const life=new AbortController();
  const live=() => box.isConnected && (!dialog||dialog.open) && !life.signal.aborted;
  dialog?.addEventListener('close',() => {
    clearTimeout(timer);
    life.abort();
    reads?.abort();
  },{once:true});
  // The host's menu uses arrows for button navigation. Keep native controls intact.
  box.addEventListener('keydown',e => {
    if (e.target.matches('select,input,textarea') && e.key!=='Escape') e.stopPropagation();
  });
  function tell(text='') {
    notice.textContent=text;
    if (text) box.scrollTop=0;
  }
  function show(next,job) {
    if (busy||!live()) return;
    clearTimeout(timer);
    reads?.abort();
    reads=new AbortController();
    view=next;
    tell();
    body.replaceChildren();
    box.scrollTop=0;
    create.setAttribute('aria-pressed',String(next==='new'));
    history.setAttribute('aria-pressed',String(next!=='new'));
    if (next==='new') body.append(form);
    else if (next==='history') {
      listRuns();
      refresh();
    } else if (next==='open') loadJob(job);
    else detail(job);
  }

  async function loadJob(id) {
    const {signal}=reads;
    body.append(hint('Opening research…'));
    try {
      const job=await api(jobs+'/'+id,{signal});
      if (!live()||signal.aborted) return;
      if (job?.id!==id) throw Error();
      remember(job);
      show('detail',job);
    } catch {
      if (live()&&!signal.aborted) body.replaceChildren(hint('This research run is unavailable.'),
        button('Retry',()=>show('open',id),'rsText'));
    }
  }

  const form=node('form','rsForm');
  const topic=Object.assign(node('textarea'),{value:initial,rows:3,maxLength:4000,required:true,
    placeholder:'What should I investigate?'});
  const duration=minutes(), presets=node('div','rsTimes');
  duration.required=false;
  duration.placeholder='Auto · 3 min';
  for (const value of [5,15,30]) {
    const b=button(value+' min',() => {
      duration.value=String(value);
      duration.dispatchEvent(new Event('input',{bubbles:true}));
    });
    presets.append(b);
  }
  const timeRow=node('div','rsClock');
  timeRow.append(field('Active minutes',duration),presets);
  const destination=node('select');
  destination.append(new Option('New private library',''));
  const name=Object.assign(node('input'),{maxLength:200,placeholder:'Use the research topic'});
  const nameField=field('Library name (optional)',name);
  const permissions=hint('People with access to this library can read the new findings.');
  const send=button('Start research',null,'rsPrimary');
  send.type='submit';
  const libraryError=hint('');
  function check() {
    permissions.hidden=!destination.value;
    nameField.hidden=!!destination.value;
    send.textContent=destination.value?'Extend library':'Start research';
    const length=topic.value.trim().length;
    send.disabled=busy||pendingStart||length<3||length>4000||duration.validity.badInput||
      (duration.value!==''&&!valid(duration.valueAsNumber));
    for (const preset of presets.children)
      preset.setAttribute('aria-pressed',String(parseInt(preset.textContent)===duration.valueAsNumber));
  }
  form.append(field('Research topic',topic),hint(disclosure),timeRow,
    hint('Runs in the background. Waiting for the model does not count toward your time.'),
    field('Save findings to',destination),permissions,nameField,libraryError,send);
  form.oninput=() => {pendingStart=false; check();};
  destination.onchange=check;
  form.onsubmit=e => {
    e.preventDefault();
    check();
    if (send.disabled) return;
    submit(null,{topic:topic.value.trim(),...(duration.value?{duration_minutes:duration.valueAsNumber}:{}),
      library_name:destination.value?'':name.value.trim(),knowledge_id:destination.value||null});
  };
  check();
  function addLibrary(id,label) {
    if (idOK(id) && ![...destination.options].some(o=>o.value===id)) destination.append(new Option(label,id));
  }
  async function libraries() {
    try {
      const me=await api('/api/v1/auths/',{signal:life.signal});
      const owned=[];
      let seen=0;
      for (let page=1; live(); page++) {
        const {items,total}=await api('/api/v1/knowledge/?page='+page,{signal:life.signal});
        owned.push(...items.filter(k=>me.id && k.user_id===me.id));
        seen+=items.length;
        if (!items.length || seen>=total || !Number.isFinite(total)) break;
      }
      if (!live()) return;
      for (const kb of owned.sort((a,b)=>a.name.localeCompare(b.name))) addLibrary(kb.id,kb.name);
    } catch {
      if (live()) libraryError.textContent='Existing libraries could not be loaded. You can still create a private one.';
    }
  }

  async function submit(job,data,watch=false) {
    if (busy||!live()) return;
    busy=true;
    reads.abort();
    clearTimeout(timer);
    tell(job?'Updating run…':'Starting research…');
    box.setAttribute('aria-busy','true');
    body.inert=true;
    create.disabled=history.disabled=true;
    check();
    let result;
    try {
      const response=await post(jobs+(job?'/'+job.id:'')+(watch?'/watch':''),data);
      result=watch?job:response;
      if (!idOK(result?.id)) throw Error();
    } catch (e) {
      if (!live()) return;
      const unknown=!e.status||e.status>=500;
      pendingStart=!job && unknown;
      tell(unknown?'Could not confirm the change. Check History before trying again.':
        e.status===403?'Research requires web search and knowledge access.':
        'Could not save this change. Check the run and try again.');
      if (job) body.replaceChildren(button('Check run history',() => show('history'),'rsText'));
      return;
    } finally {
      busy=false;
      box.removeAttribute('aria-busy');
      body.inert=false;
      create.disabled=history.disabled=false;
      check();
    }
    if (!live()) return;
    if (!job) {
      addLibrary(result.kb,data.library_name||data.topic.slice(0,100));
      topic.value=name.value=duration.value=destination.value='';
      check();
    }
    remember(result);
    show('detail',result);
  }
  function remember(job) {
    rows=[job,...rows.filter(j=>j.id!==job.id)];
    count();
  }
  function count() {
    const n=rows.filter(active).length;
    history.textContent=n?'History · '+n+' active':'History';
    return n;
  }
  function listRuns() {
    const list=node('div','rsList');
    if (!rows.length) list.append(hint('No research runs yet.'));
    for (const job of rows) {
      const b=button('',() => show('detail',job),'rsRun');
      const top=node('span','rsLine');
      top.append(status(job),node('small','rsHint',date(job.created)));
      b.append(top,node('strong','',job.topic),node('small','rsHint',stats(job)));
      list.append(b);
    }
    body.replaceChildren(list);
  }
  async function refresh() {
    const {signal}=reads;
    try {
      const records=await api(jobs,{signal});
      if (signal.aborted||!live()) return;
      rows=records.filter(j=>idOK(j.id));
      const n=count();
      if (view==='history') {
        pendingStart=false;
        check();
        listRuns();
        if (n) timer=setTimeout(() => {if(live()) refresh();},8000);
      }
    } catch {
      if (signal.aborted||!live()||view!=='history') return;
      tell('Could not load the latest research history.');
      body.prepend(button('Retry',() => show('history'),'rsText'));
    }
  }

  function detail(job) {
    const {signal}=reads;
    const run=node('div','rsRunInfo'), controls=node('div','rsActions');
    const report=node('section'), follow=node('section'), links=node('div','rsLinks');
    body.append(run,controls,report,follow,links);
    let section='report', saved, previous;
    if (idOK(job.kb)) {
      links.append(link('/workspace/knowledge/'+job.kb+'?full=1','Open library'));
      links.append(button('Extend this library',() => {
        addLibrary(job.kb,job.topic.slice(0,100));
        destination.value=job.kb;
        check();
        show('new');
        topic.focus({preventScroll:true});
      },'rsText'));
    } else if (full) links.append(button('Open full workspace',full,'rsText'));
    function actions() {
      controls.replaceChildren();
      const update=(action,additional_minutes=0)=>submit(job,{action,additional_minutes});
      const resumable=['paused','failed','stalled'].includes(job.status);
      if (active(job)) controls.append(button('Pause',()=>update('pause')));
      if (resumable && job.used<job.budget) controls.append(button('Resume',()=>update('resume')));
      if ((resumable || job.status==='completed') && job.used>=job.budget)
        controls.append(button('Continue · 3 min',()=>update('resume')));
      if (resumable || job.status==='completed') controls.append(button('Extend time',()=>{
        const extra=minutes('3'), confirm=button('Add time and resume',()=>update('resume',extra.valueAsNumber),'rsPrimary');
        extra.oninput=()=>{confirm.disabled=!valid(extra.valueAsNumber);};
        extra.oninput();
        controls.replaceChildren(field('Additional minutes',extra));
        controls.append(confirm,button('Back',actions));
        extra.focus();
      }));
      if (active(job)||resumable) controls.append(button('Cancel run',()=>{
        controls.replaceChildren(hint('Cancel this run? Saved findings will remain in the library.'),
          button('Keep run',actions),button('Confirm cancellation',()=>update('cancel')));
      },'rsText'));
    }
    function draw() {
      const line=node('div','rsLine'), bar=node('progress');
      bar.setAttribute('aria-label','Active research time');
      bar.max=job.budget;
      bar.value=job.used;
      line.append(status(job),node('span','rsHint',stats(job)));
      const title=node('h3','',job.topic);
      run.replaceChildren(title,line,bar);
      const note=job.error||job.stop_reason||(active(job)?job.activity:'');
      if (note) run.append(hint(note));
      if (active(job)) run.append(hint('You can close this panel. Time updates after each step.'));
      const key=[active(job)?'working':job.status,job.used>=job.budget].join('-');
      if (key!==previous) actions();
      previous=key;
    }
    function renderReport(next) {
      section=next;
      report.replaceChildren(reportBody(saved,section,renderReport));
    }
    function watchUI(watch) {
      const earlier=idOK(watch?.latest_id)&&watch.latest_id!==job.id;
      if (!watch?.remaining&&!earlier&&job.status==='cancelled') {
        follow.replaceChildren();
        return;
      }
      const details=node('details');
      details.append(node('summary','',watch?.remaining?'Follow-up checks · '+watch.remaining+' left':
        earlier?'Follow-up history':'Schedule follow-up checks'));
      const send=data=>submit(job,data,true);
      if (watch?.remaining) {
        details.open=true;
        details.append(hint(watch.duration_minutes+' active min every '+watch.interval_hours+' h. '+
          (watch.next_at?'Next check '+new Date(watch.next_at*1000).toLocaleString()+'.':'Waiting for the latest run to finish.')),
          button('Stop future checks',()=>send({runs:0}),'rsText'));
      } else if (earlier) {
        details.append(hint('Manage follow-up checks from the latest run.'));
      } else {
        const hours=minutes(24,8760), per=minutes(10), runs=minutes(3,52);
        for (const field of [hours,runs]) {field.step='1';field.min='1';field.inputMode='numeric';}
        const fields=node('div','rsWatch');
        fields.append(field('Every (h)',hours),field('Min / run',per),field('Checks',runs));
        const total=hint('');
        const save=button('Schedule checks',()=>send({interval_hours:hours.valueAsNumber,
          duration_minutes:per.valueAsNumber,runs:runs.valueAsNumber}),'rsPrimary');
        fields.oninput=()=>{
          save.disabled=!valid(per.valueAsNumber)||!hours.validity.valid||!runs.validity.valid;
          total.textContent=save.disabled?'Choose 1–8,760 hours, up to 10,080 minutes and 1–52 checks.':
            'Up to '+(per.valueAsNumber*runs.valueAsNumber).toLocaleString()+' additional active minutes. Provider charges may apply.';
        };
        fields.oninput();
        details.append(hint('After this run finishes, repeat the topic in this library. '+disclosure),fields,total,save);
      }
      if (earlier) {
        details.append(button('Latest run',async ()=>{
          try {
            const latest=await api(jobs+'/'+watch.latest_id,{signal});
            if (!signal.aborted && latest.id===watch.latest_id) show('detail',latest);
          } catch {if (!signal.aborted) tell('Could not load the latest run.');}
        },'rsText'));
      }
      follow.replaceChildren(details);
    }
    async function readReport() {
      try {
        const response=await api(jobs+'/'+job.id+'/report',{signal});
        if (!live()||signal.aborted) return;
        const data=response.report||response;
        const watch=data.watch||response.watch;
        if (!saved||!report.querySelector('.rsReport')||JSON.stringify(saved)!==JSON.stringify(data)) {
          saved=data;
          renderReport(section);
        }
        if (!follow.children.length || !follow.querySelector('details[open]')) watchUI(watch);
      } catch {
        if (live()&&!signal.aborted) report.replaceChildren(hint('Could not load this report.'),button('Retry report',readReport,'rsText'));
      }
    }
    async function poll() {
      if (!live()||signal.aborted) return;
      try {
        const next=await api(jobs+'/'+job.id,{signal});
        if (!live()||signal.aborted||next.id!==job.id) return;
        const changed=job.cycle!==next.cycle || job.source_count!==next.source_count || !active(next);
        job=next;
        remember(job);
        draw();
        if (changed) await readReport();
        if (active(job)&&live()&&!signal.aborted) timer=setTimeout(poll,8000);
      } catch {
        if (!live()||signal.aborted) return;
        run.append(button('Retry status update',()=>show('detail',job),'rsText'));
      }
    }
    draw();
    report.append(hint('Loading report…'));
    readReport().then(()=>{
      if (live()&&!signal.aborted&&active(job)) timer=setTimeout(poll,8000);
    });
  }
  if (runId(jobId)) show('open',jobId);
  else {
    show('new');
    refresh();
  }
  libraries();
}
