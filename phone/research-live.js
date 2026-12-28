import {node,icon} from './view.js';
import {sourceURL} from './research-links.js';

const route='/api/localgpt/research/jobs/';
const labels={
  queued:'Research queued',running:'Research in progress',paused:'Research paused',
  stalled:'Research stalled',cancelled:'Research cancelled',failed:'Research stopped',
  completed:'Research finished'
};
const active=j=>j.status==='queued'||j.status==='running';
const trim=(text,limit)=>text.length>limit?text.slice(0,limit-1).replace(/\s+\S*$/,'')+'…':text;

// Only an excerpt. Never turn markup, tool text or a URL in prose into an action.
// Use the first substantive paragraph and leave tables and code to the full view.
export function excerpt(raw) {
  const clean=raw.slice(0,10000).replace(/^\s*#+\s+.*$/gm,'').replace(/^\s*\|.*$/gm,'')
    .replace(/^\s*[-+*]\s+/gm,'').replace(/!\[.*?\]\([^\n)]*\)/g,'')
    .replace(/\[(?:source|reference|citation|\d+)\]\([^\n)]*\)/gi,'')
    .replace(/\[([^\]\n]{1,260})\]\([^\n)]*\)/g,'$1').replace(/https?:\/\/\S+|\[\d+\]|\*\*|__|\x60/g,'')
    .split(/\n+/).map(line=>line.trim()).filter(Boolean);
  return trim(clean.find(line=>line.length>35)||clean[0]||'',300);
}

function sourceLinks(sources) {
  const links=node('div','rlSources');
  const seen=new Set();
  for (const s of [...sources].sort((a,b)=>Number(!!b?.cited)-Number(!!a?.cited))) {
    const url=sourceURL(s);
    if (!url||seen.has(url.hostname)) continue;
    seen.add(url.hostname);
    const anchor=node('a');
    anchor.append(node('span','',url.hostname.replace(/^www\./,'')),icon('jump',14));
    anchor.href=url.href;
    anchor.target='_blank';
    anchor.rel='noopener noreferrer';
    anchor.referrerPolicy='no-referrer';
    if (s.title) anchor.title=String(s.title).slice(0,250);
    links.append(anchor);
    if (seen.size===3) break;
  }
  return links;
}

function result(report,card) {
  const block=node('div','rlBody');
  const sources=Array.isArray(report?.sources)?report.sources:[];
  const links=sourceLinks(sources);
  const review=report?.report_status;
  const text=typeof report?.summary==='string'?excerpt(report.summary):'';
  const kind=links.children.length&&text&&['working','reviewed'].includes(review)?review:'pending';
  card.dataset.review=kind;
  if (kind!=='pending') {
    block.append(node('div','rlKind',kind==='working'?'Working notes · provisional':'Reviewed findings'),
      node('div','rlSummary',text));
  }
  if (links.children.length) block.append(links);
  const gaps=Array.isArray(report?.gaps)?report.gaps.filter(g=>typeof g==='string'&&g.trim()):[];
  if (gaps.length) {
    const more=node('details','rlGaps');
    more.open=!!card.querySelector('.rlGaps[open]');
    more.append(node('summary','',gaps.length===1?'1 open question':gaps.length+' open questions'));
    for (const gap of gaps.slice(0,3)) more.append(node('div','',trim(gap,220)));
    if (gaps.length>3) more.append(node('div','','See the full report for the rest.'));
    block.append(more);
  }
  return block;
}

function render(card,job,report,error) {
  const phase=job?.status||'loading';
  const status=error||labels[phase]||'Checking research';
  if (card.report!==report) {
    card.querySelector('.rlBody').replaceWith(result(report,card));
    card.report=report;
  }
  const done=phase==='completed';
  const hasNotes=card.dataset.review!=='pending';
  const title=done&&card.dataset.review==='reviewed'?'Report ready':status;
  const target=job?.budget>0?(Math.round(job.budget/6)/10).toLocaleString()+' min target':'';
  const info={
    loading:'Opening run…',queued:'Waiting for the research worker',
    running:job?.activity||'Checking sources',completed:hasNotes?'':'No published findings for this run.',
    cancelled:hasNotes?'Saved findings are still available.':'This run was cancelled.',
    paused:'Open the report to resume.',stalled:'No new evidence was found in the last few steps.',
    failed:'Open the report to review the last step.'
  };
  const detail=error?'Open the report to check access or try again.':info[phase];
  const badge=card.querySelector('.rlBadge');
  const symbol=done&&hasNotes?'tick':job&&active(job)?'deep':'book';
  if (badge.dataset.symbol!==symbol) {
    badge.replaceChildren(icon(symbol,18));
    badge.dataset.symbol=symbol;
  }
  card.dataset.status=error?'unavailable':phase;
  const count=job?.source_count;
  const note=Number.isInteger(count)?count+(count===1?' source':' sources'):'';
  const meta=error?'':job&&active(job)?[target,note].filter(Boolean).join(' · '):note;
  for (const [selector,text] of [['.rlStatus',title],['.rlDetail',detail],['.rlMeta',meta]]) {
    const el=card.querySelector(selector);
    if (el.textContent!==text) el.textContent=text;
    el.hidden=!text;
  }
}

function makeCard() {
  const card=node('section','researchLive');
  card.dataset.review='pending';
  const head=node('div','rlHead');
  const title=node('div','rlTitle');
  title.append(node('strong','rlStatus'),node('div','rlMeta'));
  head.append(node('span','rlBadge'),title);
  head.setAttribute('role','status');
  card.append(head,node('div','rlDetail'),node('div','rlBody'));
  render(card);
  return card;
}
// One controller per visible job, even when two turns point at the same run.
// Top-level changes cover navigation, saved branches and virtualized history.
export function watchResearch({thread,feed,app,api,session,changed}) {
  const keys=new WeakMap(), tracked=new Set(), visible=new Set(), jobs=new Map();
  let suspended=false, stopped=false;
  const blocked=()=>stopped||suspended||document.hidden||!navigator.onLine||!session()
    ||!thread.isConnected||!!app.querySelector('dialog[open]');
  const relevant=entry=>!blocked()&&entry.views.some(card=>thread.contains(card)&&visible.has(card));
  function cancel(entry) {
    clearTimeout(entry.timer);
    entry.timer=null;
    entry.controller?.abort();
    entry.controller=null;
  }
  function draw(entry) {
    for (const card of entry.views) render(card,entry.job,entry.report,entry.error);
    changed();
  }
  async function poll(entry) {
    if (entry.done||!relevant(entry)||entry.controller) return;
    const controller=entry.controller=new AbortController();
    const {signal}=controller;
    const current=()=>!signal.aborted&&relevant(entry);
    let next=0;
    try {
      const job=await api(route+entry.id,{signal});
      if (!current()) return;
      if (job?.id!==entry.id||!Object.hasOwn(labels,job.status)) throw Error();
      const key=[job.cycle,job.source_count,active(job)?'active':job.status].join('/');
      let report=entry.report;
      if (!job.source_count&&active(job)) report=null;
      else if (key!==entry.key) {
        const response=await api(route+job.id+'/report',{signal});
        if (!current()) return;
        report=response?.report||response;
        if (report?.id!==job.id||report.kb!==job.kb) throw Error();
        // A step may finish between requests. Never mix revisions in one view.
        if (report.status!==job.status||report.cycle!==job.cycle) {next=1000;return;}
      }
      Object.assign(entry,{job,report,key,error:''});
      draw(entry);
      if (active(job)) next=8000;
    } catch (e) {
      if (!current()) return;
      const denied=[401,403,404].includes(e.status);
      Object.assign(entry,{job:null,report:null,key:null,error:denied?'Research unavailable':'Could not update research'});
      draw(entry);
      if (!denied) next=24000;
    } finally {
      if (controller===entry.controller) {
        entry.controller=null;
        if (next&&current()) entry.timer=setTimeout(()=>{entry.timer=null;poll(entry);},next);
        else entry.done=true;
      }
    }
  }
  function sync(force=false) {
    if (stopped) return;
    const cards=new Set(thread.querySelectorAll('.researchLive'));
    for (const card of tracked) {
      if (!cards.has(card)) {observer?.unobserve(card);visible.delete(card);tracked.delete(card);}
    }
    const ids=new Map();
    for (const card of cards) {
      const id=keys.get(card);
      if (!id) continue;
      if (!tracked.has(card)) {
        tracked.add(card);
        if (observer) observer.observe(card);
        else visible.add(card);
      }
      if (!ids.has(id)) ids.set(id,[]);
      ids.get(id).push(card);
    }
    for (const [id,entry] of jobs) {
      if (!ids.has(id)) {cancel(entry);jobs.delete(id);}
    }
    for (const [id,views] of ids) {
      if (!jobs.has(id)) jobs.set(id,{id,views:[]});
      const entry=jobs.get(id);
      for (const card of views) if (!entry.views.includes(card)) render(card,entry.job,entry.report,entry.error);
      entry.views=views;
      if (force) entry.done=false;
      if (!relevant(entry)) cancel(entry);
      else if (!entry.done&&!entry.timer&&!entry.controller) poll(entry);
    }
  }
  const observer=window.IntersectionObserver&&new IntersectionObserver(entries=>{
    for (const item of entries) {
      if (item.isIntersecting&&tracked.has(item.target)) visible.add(item.target);
      else visible.delete(item.target);
    }
    sync();
  },{root:feed,rootMargin:'120px'});
  const changes=new MutationObserver(records=>sync(records.some(r=>r.target===app)));
  changes.observe(thread,{childList:true});
  changes.observe(app,{childList:true});
  const events=new AbortController();
  const listen=(target,type,fn)=>target.addEventListener(type,fn,{signal:events.signal});
  listen(document,'visibilitychange',()=>sync(!document.hidden));
  listen(window,'pagehide',()=>{suspended=true;sync();});
  listen(window,'pageshow',()=>{suspended=false;sync(true);});
  listen(window,'offline',()=>sync());
  listen(window,'online',()=>sync(true));
  return {
    show(prose,runs,reply) {
      if (stopped) return;
      const cards=runs.map(id=>{
        const card=makeCard();
        keys.set(card,id);
        return card;
      });
      // Keep the exact acknowledgement available without presenting it as live state.
      if (reply.textContent.trim()) {
        const initial=node('details','rlOriginal');
        initial.append(node('summary','','Original reply'),reply);
        cards.push(initial);
      }
      prose.replaceChildren(...cards);
      sync();
      if (prose.isConnected) changed();
    },
    stop(){
      stopped=true;
      events.abort();
      observer?.disconnect();
      changes.disconnect();
      for (const entry of jobs.values()) cancel(entry);
      jobs.clear();tracked.clear();visible.clear();
    }
  };
}
