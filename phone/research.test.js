import {createRequire} from 'node:module';
import {fileURLToPath} from 'node:url';
import {build} from 'esbuild';
import assert from 'node:assert/strict';
import test from 'node:test';
import {openResearch} from './research.js';
import {researchLink,researchRuns} from './research-links.js';

test('safe import before the DOM is ready',()=>assert.equal(typeof openResearch,'function'));
const origin='https://chat.test',id='1234'.repeat(8);
const report_url='/?full=1&research='+id;
test('only same-origin research links with a single valid id open the native panel',()=>{
  assert.equal(researchLink(report_url,origin),id);
  assert.equal(researchLink(origin+report_url,origin),id);
  for (const bad of ['https://other.test'+report_url,'https://chat.test:8080'+report_url,
    '//other.test'+report_url,'/other'+report_url,report_url+'&research='+id,
    report_url+'X',report_url.slice(0,-1),'/?research='+id,'javascript:alert(1)']) {
    assert.equal(researchLink(bad,origin),undefined);
  }
});
test('only completed start_research tool pairs yield report buttons, once per id',()=>{
  const call={type:'function_call',name:'start_research',call_id:'abc',status:'completed'};
  const result={type:'function_call_output',call_id:'abc',status:'completed'};
  const record={id,report_url};
  const runs=(output,changes={},start=call,role='assistant')=>
    researchRuns({role,content:JSON.stringify(record),output:[start,{...result,output,...changes}]},origin);
  for(const payload of [record, JSON.stringify(record),JSON.stringify(JSON.stringify(record)),
    [{type:'input_text',text:JSON.stringify(record)}]]) assert.deepEqual(runs(payload),[id]);
  assert.deepEqual(researchRuns({role:'assistant',output:[call,...Array(2).fill({...result,output:record})]},origin),[id]);
  for(const bad of [{...record,error:'denied'},{id:'invalid'},{id,report_url:'https://other.test'+report_url},
    {...record,id:'a'.repeat(32)},null,'<not-json>'])assert.deepEqual(runs(bad),[]);
  assert.deepEqual(runs(record,{call_id:'other'}),[]);
  assert.deepEqual(runs(record,{status:'failed'}),[]);
  assert.deepEqual(runs(record,{}, {...call,status:'in_progress'}),[]);
  assert.deepEqual(runs(record,{}, {...call,name:'search_web'}),[]);
  assert.deepEqual(runs(record,{},call,'user'),[]);
  assert.deepEqual(researchRuns({role:'assistant',content:JSON.stringify(record)},origin),[]);
});
let engines;
try {engines=createRequire(import.meta.url)('playwright-core');}
catch(e) {if(e.code!=='MODULE_NOT_FOUND')throw e;}
const bundle=async(name,options={})=>(await build({
  entryPoints:[fileURLToPath(new URL(name,import.meta.url))],bundle:true,write:false,...options
})).outputFiles[0].text;

function fixture() {
  const base='/api/localgpt/research/jobs';
  window.calls=[];window.posts=[];
  const job={id:'j1',status:'running',topic:'Running topic',budget:600,used:60,kb:'kb1',
    created:1700000000,source_count:2,activity:'Reading sources'};
  const rows=[job,{...job,id:'j2',topic:'Finished',used:820,status:'completed'}];
  const report={summary:'**A saved report** <script>bad()</script> [Source](https://example.test/one) [other](https://bogus.test) ![image](https://images.test/i.png)',gaps:['Unresolved'],queries:['mock query'],
    sources:[{title:'<img src=x>',url:'https://example.test/one'},{title:'HTTP link',url:'http://example.test/two'},
    {url:'javascript:alert(1)'},{url:'https://invalid.test:99999/'},{url:'//example.test/'}]};
  const api=async path=>{
    calls.push(path);
    if(path==='/api/v1/auths/')return {id:'self'};
    if(path==='/api/v1/knowledge/?page=1')return {items:[{user_id:'other',name:'Shared',id:'foreign'}],total:2};
    if(path==='/api/v1/knowledge/?page=2')return {items:[{user_id:'self',name:'Mine',id:'kb1'}],total:2};
    if(path===base)return rows;
    if(path===base+'/'+'a'.repeat(32))return {...job,id:'a'.repeat(32),topic:'From chat'};
    if(path.endsWith('/report'))return {...report,report_status:path.includes('/j2/')?'reviewed':'working'};
    return rows.find(r=>path===base+'/'+r.id);
  };
  const post=async(path,data)=>{
    posts.push({path,data});
    if(window.deny)throw Error('server error');
    if(path===base) {
      rows.unshift({...job,id:'new',topic:data.topic,kb:data.knowledge_id||'kb2',status:'queued',used:0,budget:(data.duration_minutes??3)*60});
      return rows[0];
    }
    if(path.endsWith('/watch')) {
      report.watch=data.runs?{...data,remaining:data.runs,latest_id:'j2'}:null;
      return {};
    }
    const current=rows.find(r=>path===base+'/'+r.id);
    current.status=({pause:'paused',resume:'queued',cancel:'cancelled'})[data.action];
    current.budget+=data.additional_minutes*60;
    return current;
  };
  const original=window.setTimeout;
  window.setTimeout=(fn,ms,...args)=>{
    if(ms===8000) {window.poll=fn;return 990099;}
    return original(fn,ms,...args);
  };
  function panel(label){
    const d=document.createElement('dialog');
    d.className='sheet';
    d.innerHTML='<div class="heading"><h2></h2></div><div class="options"></div>';
    d.querySelector('h2').textContent=label;
    document.querySelector('.phone').append(d);
    d.showModal();
    return d.lastElementChild;
  }
  window.launch=jobId=>research.openResearch({api,post,panel,jobId,initial:'A useful topic'});
  launch();
}
// Run with playwright-core available on NODE_PATH. All API traffic is mocked.
for(const name of process.env.RESEARCH_WEBKIT?['chromium','webkit']:['chromium']){
  test(name+' research panel',{skip:!engines && 'Install playwright-core and local Chromium'},async t=>{
    const browser=await engines[name].launch({headless:true});
    t.after(()=>browser.close());
    const page=await browser.newPage({offline:true,viewport:{width:320,height:640},hasTouch:true,isMobile:true});
    page.setDefaultTimeout(1800);
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    await page.setContent('<meta name="viewport" content="width=device-width,initial-scale=1"><main class="phone"></main>');
    await page.addStyleTag({content:await bundle('research.css')});
    await page.addStyleTag({content:await bundle('mobile.css')});
    await page.addScriptTag({content:await bundle('research.js',{globalName:'research',format:'iife',
      define:{__LOCALGPT_FORMATTER__:JSON.stringify('./formatter.js')}})});
    await page.evaluate(fixture);
    const b=name=>page.getByRole('button',{name});
    const label=name=>page.getByLabel(name);
    const last=()=>page.evaluate(()=>posts.at(-1));
    const fits=()=>page.locator('.research').evaluate(el=>el.scrollWidth<=el.clientWidth+1);
    assert.equal(await label('Research topic').inputValue(),'A useful topic');
    assert.equal(await b('Start research').isDisabled(),false);
    await label('Active minutes').fill('0');
    assert.equal(await b('Start research').isDisabled(),true);
    assert.deepEqual(await page.locator('option').allTextContents(),['New private library','Mine']);
    await label('Active minutes').fill('10081');
    assert.equal(await b('Start research').isDisabled(),true);
    await b('15 min').click();
    await label('Library name').fill('Private project');
    assert.ok(await fits());
    await page.evaluate(()=>{const form=document.querySelector('form');form.requestSubmit();form.requestSubmit();});
    assert.equal(await page.evaluate(()=>posts.length),1);
    assert.deepEqual(await last(),{path:'/api/localgpt/research/jobs',data:{
      topic:'A useful topic',duration_minutes:15,knowledge_id:null,library_name:'Private project'}});
    await b('Pause').click();
    assert.equal((await last()).data.action,'pause');
    await b('Resume').click();
    assert.equal((await last()).data.action,'resume');
    await b('Cancel run').click();
    assert.equal((await last()).data.action,'resume');
    await b('Confirm cancellation').click();
    assert.equal((await last()).data.action,'cancel');
    assert.equal(await page.locator('.rsWatch').count(),0);
    await b(/History/).click();
    await b(/Finished/).click();
    await page.getByText('Reviewed overview').waitFor();
    await page.locator('.rsSummary strong').waitFor();
    assert.equal(await page.locator('.rsSummary a').count(),1);
    assert.equal(await page.locator('.rsSummary a').getAttribute('href'),'https://example.test/one');
    assert.equal(await page.locator('.rsSummary a').getAttribute('referrerpolicy'),'no-referrer');
    assert.equal(await page.locator('.rsSummary img,.rsSummary script').count(),0);
    assert.ok(await b('Continue · 3 min').isEnabled());
    await b('Extend time').click();
    assert.equal(await label('Additional minutes').inputValue(),'3');
    await label('Additional minutes').fill('0');
    assert.ok(await b('Add time and resume').isDisabled());
    await label('Additional minutes').fill('3');
    await b('Add time and resume').click();
    assert.deepEqual(await last(),{path:'/api/localgpt/research/jobs/j2',data:{action:'resume',additional_minutes:3}});
    await b(/History/).click();
    await b(/Running topic/).click();
    await page.getByText('Working notes').waitFor();
    await b(/Sources/).click();
    assert.equal(await page.locator('.rsReport a').count(),2);
    assert.equal(await page.locator('.research script, .research img').count(),0);
    assert.ok(await page.locator('.rsReport a').evaluateAll(nodes=>nodes.every(a=>a.referrerPolicy==='no-referrer' && a.rel.includes('noopener'))));
    await page.getByText('Schedule follow-up checks').click();
    assert.equal((await last()).data.action,'resume');
    await label('Checks').fill('53');
    assert.ok(await b('Schedule checks').isDisabled());
    await label('Checks').fill('3');
    assert.ok(await fits());
    await b('Schedule checks').click();
    assert.deepEqual(await last(),{path:'/api/localgpt/research/jobs/j1/watch',data:{interval_hours:24,duration_minutes:10,runs:3}});
    await b('Latest run').click();
    await page.getByRole('heading',{name:'Finished'}).waitFor();
    await b('Stop future checks').click();
    assert.deepEqual((await last()).data,{runs:0});
    await b('Extend this library').click();
    await label('Research topic').fill('Check new sources');
    await b(/^5 min$/).click();
    await b('Extend library').click();
    assert.equal((await last()).data.knowledge_id,'kb1');
    await b('Pause').waitFor();
    assert.equal(await page.evaluate(async()=>{
      const d=document.querySelector('dialog'); d.close(); d.remove();
      const n=calls.length;
      await window.poll();
      return calls.length-n;
    }),0);
    await page.evaluate(()=>launch('a'.repeat(32)));
    await page.getByRole('heading',{name:'From chat'}).waitFor();
    await page.getByText('Working notes').waitFor();
    await page.getByText('Schedule follow-up checks').click();
    await label('Checks').fill('18');
    await page.evaluate(()=>window.poll());
    assert.equal(await label('Checks').inputValue(),'18');
    await b('New research').click();
    await b('Start research').click();
    assert.ok(!('duration_minutes' in (await last()).data));
    await page.evaluate(()=>{document.querySelector('dialog').close();document.querySelector('dialog').remove();window.deny=true;launch();});
    await b(/^5 min$/).click();
    await b('Start research').click();
    assert.equal(await b('Start research').isDisabled(),true);
    assert.match(await page.locator('.rsNotice').textContent(),/Check History/);
    assert.deepEqual(errors,[]);
  });
}
