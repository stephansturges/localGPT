import {paintOrbit} from './orbit.js'
import {installLightbox} from './lightbox.js'
import {appName,chatTitle} from './brand.js'
import {mountHistory} from './history.js'
import {createBranches} from './branches.js'
import {versionPicker,versionSheet} from './versions.js'
import {node,$,btn,icon,row,wave} from './view.js'
import {renderMessage,visibleText,prepareMarkup} from './render.js'
import {receiveSources} from './citations.js'
import {researchLink,researchRuns} from './research-links.js'
import {prepareFiles} from './input.js'
import {startDictation} from './dictation.js'
import {openCall} from './voice.js'
import {canNarrate,voiceParams} from './voice-turn.js'
import {renderTray} from './tray.js'
import {draftBook} from './drafts.js'
import {timeline} from './timeline.js'
import {finder} from './find.js'
const UUID=/^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i
const defaultModel='muse-glimmer-1.5-30b-abliterated'
const shortNames={[defaultModel]:'Glimmer 1.5','qwen4-35b-a3b':'Qwen 4','cyber-frost-35b-nvfp4':'Cyber-Frost'}
const token=localStorage.getItem('token')
if(!token)location.replace('/auth')
const modes={quick:['Quick','Low effort for short questions','bolt'],balanced:['Balanced','Everyday answers and analysis','mode'],deep:['Deep','More reasoning for complex tasks','deep']}
const modeKey='__Host-localgpt-effort'
const readMode=()=>{const v=document.cookie.split(/;\s*/).find(x=>x.startsWith(modeKey+'='))?.split('=')[1];return Object.hasOwn(modes,v)?v:'balanced'}
let mode=readMode(), model=defaultModel, models=[],user, socket, active, files=[],leaf,chat='',revision=0
let loading=false,recording,attachments=[],extraParams={},chatVars={},preferences={}
let menu, op, refreshTimer, busy=false, follow=true, frame=0
let branches, ownerId
const branchMemory=new Map()
async function api(path,opts={}){
 if(!token||!path.startsWith('/api/')||localStorage.getItem('token')!==token)throw Error('Session changed. Reload this page.')
 const h=new Headers(opts.headers||{});h.set('Authorization','Bearer '+token)
 if(opts.body && typeof opts.body==='string')h.set('Content-Type','application/json')
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),opts.timeout||30000)
 const abort=()=>controller.abort()
 if(opts.signal?.aborted)abort()
 else opts.signal?.addEventListener('abort',abort,{once:true})
 try{
  const r=await fetch(path,{...opts,headers:h,signal:controller.signal,cache:'no-store',credentials:'same-origin',redirect:'error'})
  if(!r.ok){
   const note=({401:'Session or chat unavailable. Open the full app to check access.',403:'This account does not have access.',404:'This item is unavailable.',409:'The conversation changed. Reload the latest messages.',413:'This file is too large.',422:'The server could not accept this request.',429:'The server is busy. Please try again in a moment.'})[r.status]
   throw Object.assign(Error(note||'Request failed ('+r.status+').'),{status:r.status})
  }
  if(opts.audio)return await r.arrayBuffer()
  return r.status===204?null:await r.json()
 }finally{clearTimeout(timer);opts.signal?.removeEventListener('abort',abort)}
}
const post=(path,data)=>api(path,{method:'POST',body:JSON.stringify(data)})
const full=()=>location.assign((chat?'/c/'+chat:'/')+'?full=1')
const fresh=()=>navigate('')
const app=node('main','phone');app.id='sg-mobile'
const header=node('header','top'),bar=btn('Open sidebar','menu',drawer),pick=btn('Choose model',null,modelPicker,'modelPick')
bar.id='sidebar-toggle-button';pick.id='model-selector-model-button'
header.append(bar,pick,btn('New chat','pen',fresh))
const feed=node('div','feed');feed.id='chat-pane'
const welcome=node('div','welcome')
const intro=node('div','intro'),brand=node('div','brand',appName)
const mark=node('canvas')
mark.setAttribute('aria-hidden','true')
mark.width=mark.height=96
paintOrbit(mark.getContext('2d'),96,0,0,'listening',true)
brand.prepend(mark)
const title=node('h1','','What are we');title.append(node('br'),'working on?')
intro.append(brand,title)
const starts=node('div','starts')
function starter(label,name,fn){starts.append(row(label,name,fn,null,'jump'))}
starter('Analyze a photo','photo',()=>photo.click())
starter('Build a 3D asset','cube',()=>promptDraft('Build a 3D asset of '))
starter('Deep research','book',event=>researchPanel(event.currentTarget))
welcome.append(intro,starts)
let artwork
function showWelcome(){
 welcome.hidden=false
 if(!artwork){
  artwork=wave()
  starts.before(artwork)
 }
}
const thread=node('div','thread');thread.id='messages-container'
thread.addEventListener('click',event=>{
 if(event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return
 // Never let an image viewer cover the microphone controls.
 if(recording&&event.target.closest('a.attachment')){
  event.preventDefault()
  notice('Finish dictation before opening the attachment.')
  return
 }
 const a=event.target.closest('.answer .prose a[href]')
 const id=a&&researchLink(a.href)
 if(!id)return
 event.preventDefault()
 researchPanel(a,id)
})
feed.append(welcome,thread)
const dock=node('footer','dock')
const note=node('div','notice');note.setAttribute('role','status');note.hidden=true
const jump=btn('Scroll to latest','bottom',()=>{find.hide();historyView.latest();follow=true;end()},'icon toEnd')
jump.hidden=true
const box=node('div','composer'),field=node('textarea'),trail=node('div','trail')
field.rows=1;field.placeholder='Message '+appName;field.id='chat-input';field.setAttribute('aria-label',field.placeholder)
const actions=node('div','actions')
const add=btn('Tools and attachments','add',tools),effort=btn('Reasoning effort',null,modePicker,'effort')
add.id='integration-menu-button';effort.id='localgpt-mode-button'
let call
const mic=btn('Dictate','mic',microphone),send=btn('Send message',null,()=>submit(),'icon send')
const voice=btn('Voice mode','sound',startCall,'voiceLaunch')
voice.id='voice-mode-button'
voice.setAttribute('aria-haspopup','dialog')
voice.append(node('span','','Voice'))
mic.id='voice-input-button';send.id='send-message-button'
const chooser=node('input'),photo=node('input')
for(const inp of [chooser,photo]){
 inp.hidden=true;inp.type='file';inp.multiple=true
 inp.onchange=()=>{attach([...inp.files]);inp.value=''}
}
photo.accept='image/*'
actions.append(add,effort,node('div','stretch'),mic,voice,send)
box.append(trail,field,actions)
dock.append(jump,note,box,photo,chooser)
app.append(header,feed,dock)
const closeLightbox=installLightbox(app,thread)
const historyView=timeline({feed,thread,message,button:btnText})
const find=finder({feed,header,timeline:historyView,reading(){follow=false;jump.hidden=false}})
const topActions=node('div','topActions')
topActions.append(find.open,header.lastElementChild)
header.append(topActions)
const drafts=draftBook()
let edited=false, delivery
function saveDraft(now=false){
 edited=true
 const pending=delivery?.seq===revision
 const value=pending?delivery.text+(field.value?'\n'+field.value:''):field.value
 drafts.save(chat,value,pending?[...delivery.files,...files]:files,pending,now)
}
function restoreDraft(d){
 field.value=d?.value||'';files=[...(d?.files||[])]
 resize();chips()
 if(d?.pending)notice('Delivery uncertain. Check history before resending.',drawer,'History')
 else if(d?.reattach)notice('Please select your attachments again.')
}
function signedOut(){
 call?.end()
 recording?.(true)
 liveResearch?.stop()
 closeLightbox()
 drafts.clear()
 socket?.disconnect();app.replaceChildren()
}
function theme(){
 const t=localStorage.theme||'system',dark=t==='dark'||t==='oled-dark'||(t==='system'&&matchMedia('(prefers-color-scheme:dark)').matches)
 app.classList.toggle('night',dark)
 document.querySelector('meta[name=theme-color]').content=dark?'#121416':'#fafbfc'
}
theme();matchMedia('(prefers-color-scheme:dark)').addEventListener('change',theme)
let keyboardFrame=0
function fit(){
 keyboardFrame=0
 const v=window.visualViewport
 if(!v||Math.abs(v.scale-1)>.02)return
 app.style.setProperty('--vh',Math.round(v.height)+'px')
 app.style.setProperty('--offset',Math.round(v.offsetTop)+'px')
 app.classList.toggle('short',v.height<520)
 if(follow&&welcome.hidden)end()
}
function adjust(){if(!keyboardFrame)keyboardFrame=requestAnimationFrame(fit)}
window.visualViewport?.addEventListener('resize',adjust)
window.visualViewport?.addEventListener('scroll',adjust)
window.addEventListener('resize',adjust);fit()
let noteTimer
function notice(text,fn,label='Retry'){
 clearTimeout(noteTimer)
 note.hidden=!text; note.replaceChildren()
 if(!text)return
 note.append(node('span','',text))
 if(fn)note.append(btnText(label,fn))
 note.append(btn('Dismiss','close',()=>notice()))
 if(!fn)noteTimer=setTimeout(()=>notice(),5000)
}
function btnText(label,fn){const b=btn(label,null,fn,'textBtn');b.textContent=label;return b}
function promptDraft(text){if(!field.value.trim()){field.value=text;resize();saveDraft()}field.focus();field.setSelectionRange(field.value.length,field.value.length)}
function chips(){
 renderTray(trail,files,i=>{files.splice(i,1);chips();saveDraft()})
 controls()
}
function attach(list){
 if(list.length+files.length>8)return notice('Attach up to eight files at once.')
 warmConnection()
 files.push(...list);chips();saveDraft()
}
field.addEventListener('paste',e=>{if(e.clipboardData.files.length){e.preventDefault();attach([...e.clipboardData.files])}})
// Completion can arrive on the socket before the POST is acknowledged.
// Playback requires server acknowledgement for this exact chat turn.
function sendSpoken(text,signal,progress){
 if(signal.aborted||document.hidden||active||busy||loading||!call||field.value||files.length)
   return Promise.reject(Error('Chat changed. Return to the conversation.'))
 return new Promise((resolve,reject)=>{
  const abort=()=>reject(Error('Voice mode closed.'))
  signal.addEventListener('abort',abort,{once:true})
  const spoken={text,signal,progress,accepted:false,
   fail(message){signal.removeEventListener('abort',abort);reject(Error(message))},
   complete(t){
    if(!spoken.accepted||signal.aborted||t.spoken!==spoken)return
    delete t.spoken
    signal.removeEventListener('abort',abort)
    if(t.m.error)return reject(Error('Reply stopped. Check the conversation.'))
    resolve({text:visibleText(t.m),chat})
   }
  }
  submit(spoken).then(()=>{
   if(!spoken.accepted)spoken.fail('Could not send this message. Check the conversation.')
  },()=>spoken.fail('Check the conversation before sending again.'))
 })
}
function startCall(){
 if(call||recording||voice.disabled||voice.hidden||document.hidden||!user||files.length||field.value||busy||loading||active)return
 if(!navigator.onLine){offline();return}
 if(localStorage.getItem('token')!==token)return signedOut()
 field.blur();find.hide();notice()
 call=openCall({api,sendSpoken,onEnd(){
   call=null
   controls()
   if(!document.hidden&&!voice.hidden)voice.focus({preventScroll:true})
 }})
 // Set up the chat channel during the first utterance.
 warmConnection()
 controls()
}
function microphone(){
 if(call||recording||busy||loading)return
 field.blur()
 recording=startDictation({box,mic,api,
  onText:text=>{field.value+=(field.value?' ':'')+text;resize();saveDraft();field.focus()},
  onError:notice,
  onClose:()=>{recording=null;controls()}
 })
 controls()
}
function resize(){
 if(!CSS.supports('field-sizing','content')){
   field.style.height='auto'
   if(field.value)field.style.height=field.scrollHeight+'px'
 }
 controls()
}
field.oninput=()=>{resize();saveDraft()}
field.addEventListener('focus',warmConnection)
field.onkeydown=e=>{if((e.metaKey||e.ctrlKey)&&e.key==='Enter'&&!e.isComposing&&!active){e.preventDefault();submit()}}
let priorOff
function controls(){
 const stopping=!!active
 const offerCall=!stopping&&!busy&&!field.value&&!files.length
 voice.hidden=!offerCall
 voice.disabled=!!call||!!recording||loading||!user
 send.hidden=offerCall
 mic.disabled=busy||loading
 app.toggleAttribute('data-in-flight',busy||stopping||loading)
 send.toggleAttribute('data-busy',busy)
 send.setAttribute('aria-busy',String(busy))
 const off=loading||busy||(!stopping&&(!!recording||(!field.value.trim()&&!files.length)))
 if(priorOff!==off){send.disabled=off;priorOff=off}
 if(send.dataset.state!==(stopping?'stop':'send')){
   send.dataset.state=stopping?'stop':'send'
   send.title=stopping?'Stop generating':'Send message';send.setAttribute('aria-label',send.title)
   send.replaceChildren(icon(stopping?'stop':'up',stopping?18:23))
 }
}
function modelLabel(id){return shortNames[id]||models.find(m=>m.id===id)?.name||id}
function controlsModel(){
 const label=modelLabel(model)
 if(pick.firstChild?.textContent!==label){
  pick.replaceChildren(node('span','',label),icon('down',16));pick.title='Choose model, '+label
  pick.setAttribute('aria-label',pick.title)
 }
 mode=readMode()
 effort.hidden=model!==defaultModel
 if(effort.dataset.effort===mode)return
 effort.dataset.effort=mode
 effort.title='Reasoning effort, '+modes[mode][0];effort.setAttribute('aria-label',effort.title)
 effort.replaceChildren(icon(modes[mode][2],18),node('span','',modes[mode][0]))
}

function close(){
 if(!menu)return
 const old=menu;menu=null
 old.close();old.remove()
 if(op?.isConnected){op.setAttribute('aria-expanded','false');op.focus({preventScroll:true})}
 op=null
}
function panel(label,anchor,side=false){
 recording?.(true)
 close()
 op=anchor;anchor?.setAttribute('aria-expanded','true')
 menu=node('dialog',side?'drawer':'sheet');menu.setAttribute('aria-label',label)
 menu.addEventListener('keydown',e=>{
   if(!['ArrowDown','ArrowUp','Home','End'].includes(e.key)||e.target.matches('input,textarea'))return
   const buttons=[...menu.querySelectorAll('.options button:not(:disabled)')]
   if(!buttons.length)return
   e.preventDefault()
   const i=buttons.indexOf(document.activeElement)
   const pos=e.key==='Home'?0:e.key==='End'?buttons.length-1:e.key==='ArrowDown'?i+1:i<0?buttons.length-1:i-1
   buttons[(pos+buttons.length)%buttons.length].focus()
 })
 menu.oncancel=e=>{e.preventDefault();close()}
 menu.onclick=e=>{if(e.target===menu){const b=menu.getBoundingClientRect();if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)close()}}
 const heading=node('div','heading');heading.append(node('h2','',label),btn('Close','close',close))
 menu.append(heading);app.append(menu)
 const body=node('div','options')
 menu.append(body)
 menu.showModal()
 return body
}
function modePicker(){
 const box=panel('Reasoning effort',effort);box.id='localgpt-effort-menu';box.setAttribute('role','menu')
 for(const [key,[label,hint,glyph]] of Object.entries(modes)){
  const b=row(label,glyph,()=>{
   document.cookie=modeKey+'='+key+'; Path=/; Max-Age=31536000; Secure; SameSite=Strict'
   close();controlsModel()
   if(mode!==key)notice('Your browser did not save this setting.')
  },hint,mode===key?'tick':null)
  b.dataset.mode=key;b.setAttribute('role','menuitemradio');b.setAttribute('aria-checked',String(mode===key))
  box.append(b)
 }
}
function meta(){return models.find(x=>x.id===model)?.info?.meta||{}}
function featureValues(){
 const m=meta(),d=m.defaultFeatureIds||[]
 const values={voice:false,code_interpreter:false}
 for(const k of ['web_search','image_generation','memory']){
   values[k]=m.capabilities?.[k]!==false && (preferences[k]??d.includes(k))
 }
 return values
}
let researchStyle,liveResearch
async function loadResearch(){
 if(!researchStyle)researchStyle=new Promise((resolve,reject)=>{
  const link=node('link')
  link.rel='stylesheet';link.href=__RESEARCH_CSS__
  link.onload=resolve
  link.onerror=()=>{link.remove();researchStyle=null;reject(Error())}
  document.head.append(link)
 })
 return (await Promise.all([import(__RESEARCH_JS__),researchStyle,ready]))[0]
}
async function reportPreview(turn,runs,reply){
 const {prose}=turn
 try{
  const {watchResearch}=await loadResearch()
  if(!user||localStorage.getItem('token')!==token||reply.parentNode!==prose)return
  liveResearch??=watchResearch({thread,feed,app,api,
   session:()=>localStorage.getItem('token')===token,
   changed:()=>{if(follow&&historyView.atLatest&&!welcome.hidden)end()}
  })
  liveResearch.show(prose,runs,reply)
 }catch{ /* Keep the original reply and full report action available. */ }
}
async function researchPanel(anchor,jobId){
 const loadingView=panel('Deep research',anchor)
 loadingView.append(node('p','muted','Opening research…'))
 try{
  const {openResearch}=await loadResearch()
  if(!loadingView.isConnected||!user)return
  loadingView.replaceChildren()
  openResearch({api,post,panel:()=>loadingView,anchor,full,jobId,initial:jobId?'':field.value.slice(0,4000)})
 }catch{
  if(loadingView.isConnected)loadingView.replaceChildren(btnText('Retry',()=>researchPanel(anchor,jobId)),btnText('Full WebUI',full))
 }
}
function tools(){
 const box=panel('Tools',add);box.setAttribute('role','menu')
 box.append(row('Photos','photo',()=>{close();photo.click()}),row('Attach files','file',()=>{close();chooser.click()}))
 const toggles=node('div','group');box.append(toggles)
 for(const [k,n,i] of [['web_search','Web search','world'],['image_generation','Image generation','spark'],['memory','Memory','memory']]){
   if(meta().capabilities?.[k]===false)continue
   const b=row(n,i,()=>{preferences[k]=!featureValues()[k];mark()})
   b.setAttribute('role','switch')
   const toggle=node('span','toggle');b.append(toggle);toggles.append(b)
   function mark(){b.setAttribute('aria-checked',String(featureValues()[k]))}mark()
 }
 box.append(row('Deep research','book',()=>researchPanel(add),'Background searches and reports','right'))
 box.append(row('Full WebUI','panel',full,null,'jump'))
}
function more(){
 const box=panel('Workspace',add)
 box.append(row('Libraries','book',()=>location.assign('/workspace/knowledge'),null,'jump'))
 box.append(row('Full WebUI','panel',full,'Voice chat, libraries, editing and settings','jump'))
}
function modelPicker(){
 const box=panel('Model',pick)
 for(const m of models){
  const b=row(modelLabel(m.id),'layers',()=>{model=m.id;preferences={};close();controlsModel()},m.name===modelLabel(m.id)?null:m.name,m.id===model?'tick':null)
  box.append(b)
 }
 if(!models.length)box.append(node('p','muted','Loading available models…'))
 box.append(row('Full WebUI','panel',full,null,'jump'))
}
function drawer(){
 const box=panel(appName,bar,true);menu.id='sidebar'
 const top=node('div','drawerTop')
 const find=node('input');find.type='search';find.placeholder='Search chats';find.setAttribute('aria-label','Search chats')
 const search=node('label','search');search.append(icon('search',18),find)
 const list=node('div','recent')
 top.append(row('New chat','pen',fresh),search)
 const foot=node('div','drawerFoot')
 foot.append(row('Workspace','tools',more,null,'right'),row('Full WebUI','panel',full,null,'jump'),row('Sign out','exit',async()=>{
   try{await post('/api/v1/auths/signout',{});localStorage.removeItem('token');signedOut();location.replace('/auth')}
   catch{close();notice('Could not sign out.',full,'Full WebUI')}
 }))
 box.append(top,list,foot)
 mountHistory({list,find,chat,api,post,navigate})
}

function end(){
 feed.scrollTop=feed.scrollHeight;jump.hidden=true
}
// A wrapping composer or a late image can shrink the feed without a window resize.
if(window.ResizeObserver){
 const resizeFeed=new ResizeObserver(()=>{if(follow&&!welcome.hidden&&historyView.atLatest)end()})
 resizeFeed.observe(feed)
}
feed.onscroll=()=>{
 follow=historyView.atLatest&&feed.scrollHeight-feed.scrollTop-feed.clientHeight<72
 jump.hidden=follow||!welcome.hidden
}
function filesView(container,list){
 for(const f of list||[]){
  const id=f.id||f.file?.id||f.url
  const path=UUID.test(id)?'/api/v1/files/'+id+'/content':f.url
  if(typeof path!=='string'||!/^\/api\/v1\/files\/[a-f0-9-]{36}\/content$/.test(path))continue
  const a=node('a','attachment');a.href=path;a.target='_blank';a.rel='noopener'
  if(f.type==='image'||(f.content_type||f.file?.meta?.content_type||'').startsWith('image/')){
   const img=node('img');img.alt=f.name||'Attachment';img.loading='lazy';img.dataset.mime=f.content_type||f.file?.meta?.content_type||'';img.src=path;img.onload=()=>{if(follow&&img.isConnected)end()};a.append(img)
  }else a.append(icon('file',16),f.name||'Open file')
  container.append(a)
 }
}
function message(m,parent=thread){
 const mine=m.role==='user'
 const el=node('article',mine?'mine':'answer')
 const prose=node('div','prose')
 const tail=node('div','messageTools')
 const status=node('div','thinking');status.hidden=mine;status.setAttribute('role','status')
 if(mine)filesView(el,m.files)
 el.append(prose,status,tail)
 parent.append(el)
 const turn={m,prose,tail,status,el,phase:'Thinking'}
 paint(turn)
 return turn
}
function paint(turn){
 const {m,prose,status,tail,phase}=turn
 const streaming=m.role==='assistant'&&m.done===false&&!m.error
 const runs=streaming?[]:researchRuns(m)
 if(runs.length){
  const reply=node('div','initialReply')
  prose.replaceChildren(reply)
  renderMessage(reply,m)
  reportPreview(turn,runs,reply)
 }else renderMessage(prose,m,streaming)
 if(m.role==='user'){
  if(typeof m.content==='string'&&(!m.user_id||!user||m.user_id===user.id)){
   const edit=btn('Edit prompt','pen',e=>showVariant(m,e.currentTarget),'editPrompt')
   turn.el.append(edit)
  }
  versionControls(turn)
  return
 }
 status.hidden=!streaming
 const hasText=!!prose.textContent.trim()
 if(streaming){
   if(turn.spoken?.accepted&&!turn.spoken.signal.aborted){
    const text=visibleText(m)
    turn.spoken.progress(text,phase,chat,canNarrate(m,text)&&!turn.holdSpeech)
   }
   const info=hasText?'':phase
   if(status.textContent!==info)status.textContent=info
   status.classList.toggle('writing',hasText)
   return
 }
 tail.replaceChildren()
 if(m.error){
   const problem=node('p','error','The response stopped with an error.')
   problem.append(' ',btnText('Details',full))
   tail.append(problem)
 }else if(!hasText&&!m.files?.length&&!runs.length)tail.append(btnText('View this response in the full app',full))
 for(const id of runs){
  const view=btn('View research','book',e=>researchPanel(e.currentTarget,id),'viewResearch')
  view.append('View research')
  tail.append(view)
 }
 if(m.files?.length){
   const gallery=node('div','media');filesView(gallery,m.files)
   tail.append(gallery)
 }
 if(hasText){
  const copy=btn('Copy reply','copy',async()=>{
   try{await navigator.clipboard.writeText(visibleText(m));copy.replaceChildren(icon('tick',18));setTimeout(()=>copy.replaceChildren(icon('copy',18)),1300)}
   catch{notice('Select the text to copy this reply.')}
  })
  tail.append(copy)
 }
 if(m.parentId)tail.append(btn('Retry reply','again',e=>showVariant(m,e.currentTarget),'retryReply'))
 if(hasText){
  tail.append(btn('Message options','more',e=>{
   const p=panel('Message',e.currentTarget)
   p.append(row('Quote reply','quote',()=>{
    close()
    field.value+=(field.value?'\n\n':'')+visibleText(m).trim().split('\n').map(l=>'> '+l).join('\n')+'\n\n'
    resize();saveDraft();field.focus();field.setSelectionRange(field.value.length,field.value.length)
   },'Add to your draft'),row('Open full conversation','panel',full,'Listen, rate or use more tools','jump'))
  }))
 }
 versionControls(turn)
}
function schedule(){
 if(frame)return
 frame=requestAnimationFrame(()=>{
   frame=0
   if(active)paint(active)
   if(follow)end()
 })
}
function stopTrack(){
 clearTimeout(refreshTimer);active=null
 if(frame)cancelAnimationFrame(frame);frame=0;controls()
}
function finish(turn){
 if(active!==turn)return
 turn.m.done=true
 stopTrack()
 paint(turn)
 turn.spoken?.complete(turn)
 if(follow)end()
}
function readPath(){
 const id=new URLSearchParams(location.search).get('chat')
 return id&&UUID.test(id)?id:''
}
function chatPath(id){return location.pathname+(id?'?chat='+encodeURIComponent(id):'')}
function navigate(id,push=true){
 if(busy&&push){close();notice('Please wait for the message to send.');return}
 if(id&&!UUID.test(id))return
 call?.end()
 closeLightbox();close();find.hide();recording?.(true);notice()
 if(edited)drafts.persist()
 if(push&&id!==chat)history.pushState(null,'',chatPath(id))
 revision++;stopTrack()
 chat=id;leaf=null;attachments=[];chatVars={};extraParams={};preferences={}
 branches=null;ownerId=null;branchMemory.clear()
 document.title=appName
 follow=true;jump.hidden=true
 edited=false;find.open.hidden=true
 loading=!!id;historyView.reset();welcome.hidden=!!id;thread.hidden=!id
 restoreDraft(drafts.read(id))
 if(id)openSaved(id,revision)
 else{showWelcome();if(app.isConnected)feed.scrollTop=0;controlsModel()}
}
window.onpopstate=()=>navigate(readPath(),false)
async function openSaved(id,seq){
 const view=node('p','muted','Loading conversation…');thread.replaceChildren(view)
 try{
   const [saved]=await Promise.all([api('/api/v1/chats/'+id),Promise.race([prepareMarkup(),new Promise(resolve=>setTimeout(resolve,900))])])
   if(revision!==seq)return
   showSaved(saved)
 }catch{
   if(revision!==seq)return
   view.textContent='This conversation could not be loaded.'
   notice('Check your connection or access.',()=>openSaved(id,seq))
   thread.append(btnText('Open full WebUI',full))
 }
}
function showSaved(saved,anchor=null){
 const c=saved.chat,h=c?.history
 if(!h?.currentId||!h.messages?.[h.currentId])throw Error('Missing conversation.')
 const index=createBranches(h.messages,h.currentId)
 const list=index.path().filter(m=>m.role==='assistant'||m.role==='user')
 if(!list.length)throw Error('No visible messages.')
 stopTrack()
 branches=index;ownerId=saved.user_id
 leaf=list.at(-1).id
 document.title=chatTitle(saved.title)
 model=list.at(-1).model||c.models?.[0]||model;controlsModel()
 attachments=c.files||[];extraParams=c.params||{}
 // A prior interrupted response is history once the user has replied.
 for(let i=0;i<list.length-1;i++)if(list[i].done===false)list[i]={...list[i],done:true}
 follow=true
 const last=historyView.reset(list)
 find.open.hidden=false
 if(last.m.role==='assistant'&&last.m.done===false&&!last.m.error){
  active=last
  warmConnection()
  watch(800)
 }
 loading=false;controls()
 if(anchor){
  const i=list.findIndex(m=>m.id===anchor.id)
  const el=historyView.reveal(i)
  if(el){
   follow=false
   feed.scrollTop+=el.getBoundingClientRect().top-anchor.top
   feed.onscroll()
   return
  }
 }
 end()
}
function completion(u,id,context,instruction=''){
 return {
  model,stream:true,params:{...extraParams,model_controls:extraParams.model_controls||{}},
  parent_id:u.parentId??null,id,user_message:u,message_ids:[{model_id:model,message_id:id,modelIdx:0}],
  ...(chat?{chat_id:chat}:{}),session_id:socket.id,features:featureValues(),
  variables:variables(),tool_ids:meta().toolIds||[],tool_servers:[],
  ...(context?.length?{files:context}:{}),background_tasks:chat?{}:{title_generation:true,tags_generation:true},
  ...(instruction?{regeneration_prompt:instruction}:{})
 }
}
function versionControls(turn){
 versionPicker(turn,branches?.alternatives(turn.m.id),selectVersion)
}
function available(){
 if(!navigator.onLine){offline();return false}
 if(active||busy||loading||recording){notice('Finish the current operation before changing versions.');return false}
 if(!chat||!user||ownerId!==user.id){notice('Open this chat in the full app.',full,'Full WebUI');return false}
 return true
}
async function checkVersions(){
 const [saved,tasks]=await Promise.all([api('/api/v1/chats/'+chat),api('/api/tasks/chat/'+chat)])
 if(saved.user_id!==user.id||saved.chat?.history?.currentId!==leaf)throw Error('This chat has changed. Reload before continuing.')
 if(!Array.isArray(tasks?.task_ids)||tasks.task_ids.length)throw Error('A reply is still running. Wait for it to finish.')
 return saved
}
async function selectVersion(from,to,element){
 if(!to||!available())return
 const seq=revision,top=Math.max(feed.getBoundingClientRect().top+8,element.getBoundingClientRect().top)
 busy=true;controls();find.hide();notice()
 try{
  const saved=await checkVersions()
  if(seq!==revision)return
  const h=saved.chat.history
  const index=createBranches(h.messages,h.currentId)
  if(!index.alternatives(from).includes(to))throw Error('This version has changed.')
  branchMemory.set(from,leaf)
  const remembered=branchMemory.get(to)
  const target=remembered&&index.latest(remembered)===remembered&&index.path(remembered).some(m=>m.id===to)?remembered:index.latest(to)
  if(!target)throw Error('Version no longer available.')
  // Only select a saved leaf. Never post a copy of the message graph.
  const updated=await post('/api/v1/chats/'+chat,{chat:{history:{currentId:target}}})
  if(seq!==revision)return
  if(updated?.chat?.history?.currentId!==target)throw Error('Could not confirm the selected version.')
  showSaved(updated,{id:to,top})
 }catch(e){
  if(seq===revision)notice(e.message||'Unable to switch versions.',()=>navigate(chat,false),'Reload')
 }finally{busy=false;controls()}
}
function showVariant(message,anchor){
 if(!available())return
 const retry=message.role==='assistant'
 const prompt=retry?historyView.rows.find(m=>m.id===message.parentId):message
 if(!prompt||prompt.role!=='user'||(prompt.user_id&&prompt.user_id!==user.id)||typeof prompt.content!=='string'){
  notice('This message needs the full app.',full,'Full WebUI');return
 }
 if(!models.some(m=>m.id===model)){notice('Choose an available model first.',modelPicker,'Models');return}
 find.hide();warmConnection()
 const seq=revision
 versionSheet({
  panel,close,anchor,prompt,retry,
  modelLabel:modelLabel(model)+(model===defaultModel?' · '+modes[mode][0]:''),
  submit:async(text,stillOpen)=>{
   if(busy||active||seq!==revision)return
   if(!navigator.onLine)throw Error('Reconnect before sending.')
   busy=true;controls()
   try{
    const [saved]=await Promise.all([checkVersions(),connect()])
    if(seq!==revision||!stillOpen())return
    const h=saved.chat.history
    const source=h.messages[prompt.id]
    if(!source || (source.user_id||saved.user_id)!==user.id || source.role!=='user' ||
       source.content!==prompt.content || (source.parentId??null)!==(prompt.parentId??null) ||
       (retry&&h.messages[message.id]?.parentId!==source.id))throw Error('This message changed. Close and reload the chat.')
    if(!socket?.connected)throw Error('Connection interrupted. Please try again.')
    const id=crypto.randomUUID(),mid=retry?source.id:crypto.randomUUID()
    const u={role:'user',id:mid,content:retry?source.content:text,models:[model],childrenIds:[id],
     parentId:source.parentId??null,timestamp:Math.floor(Date.now()/1000),...(source.files?.length?{files:source.files}:{})}
    const pending={id,parentId:mid,role:'assistant',content:'',done:false,model}
    const payload=completion(u,id,saved.chat.files,retry?text:'')
    const messages={...h.messages,[id]:pending}
    if(!retry)messages[mid]=u
    branchMemory.set(message.id,leaf)
    close();notice()
    showSaved({...saved,chat:{...saved.chat,history:{messages,currentId:id}}})
    clearTimeout(refreshTimer)
    try{
     const result=await post('/api/chat/completions',payload)
     if(seq!==revision)return
     if(!result?.status||result.chat_id!==chat)throw Error('Unconfirmed reply.')
     if(active?.m.id===id)watch()
    }catch{
     if(seq!==revision)return
     // Insertion can commit before the server acknowledges the request.
     // Check the exact ID before reporting failure and never replay the POST.
     try{
      const state=await api('/api/v1/chats/'+chat)
      if(seq!==revision)return
      showSaved(state)
      if(!state.chat.history.messages[id])notice('The new version was not saved. Your original is still available.')
     }catch{
      if(seq!==revision)return
      showSaved(saved)
      notice('Delivery uncertain. Reload before trying again.',()=>navigate(chat,false),'Reload')
     }
    }
   }finally{busy=false;controls()}
  }
 })
}
function watch(ms=5000){
 clearTimeout(refreshTimer)
 const turn=active,id=chat
 if(!turn||!id||document.hidden)return
 refreshTimer=setTimeout(async()=>{
  if(turn!==active||document.hidden)return
  // Don't download the entire conversation on a timer while text is flowing.
  const quiet=Date.now()-(turn.activity||0)
  if(ms>=5000&&socket?.connected&&quiet<5000){watch(5000);return}
  try{
   const s=await api('/api/v1/chats/'+id)
   if(turn!==active)return
   const saved=s.chat?.history?.messages?.[turn.m.id]
   if(saved?.done||saved?.error){Object.assign(turn.m,saved);finish(turn);return}
   if(saved?.output?.some(x=>x.type==='function_call'&&['pending','queued','requires_approval'].includes(x.status))){
    turn.spoken?.fail('A tool needs approval. Return to chat to review it.')
    notice('A tool needs your attention.',full,'Review')
   }
   if(!socket?.connected&&saved?.output){turn.m.output=saved.output;schedule()}
   if(!saved||!saved.done){
    const jobs=await api('/api/tasks/chat/'+id)
    if(turn!==active)return
    if(!jobs.task_ids?.length){
      if(!turn.inactive){turn.inactive=true;watch(1500);return}
      if(saved)Object.assign(turn.m,saved)
      turn.spoken?.fail('Reply interrupted. Check the conversation before trying again.')
      finish(turn);notice('This reply is incomplete.',full,'Review');return
    }turn.inactive=false
   }
  }catch{if(turn===active)notice('Reconnecting to your conversation…')}
  if(turn===active)watch(6000)
 },ms)
}
function event(packet){
 const t=active
 if(!t||packet?.internal||packet?.message_id!==t.m.id||chat&&packet.chat_id!==chat)return
 const {type,data:d}=packet.data||{},m=t.m
 if(t.spoken){
  if(packet.chat_id)t.packetChat=packet.chat_id
  if(d?.item?.type==='function_call'||d?.item?.type==='function_call_output'||type==='chat:message:files'||type==='files')t.holdSpeech=true
 }
 receiveSources(m,type,d)
 if(type==='chat:message:error'||d?.error){
  m.error=true;finish(t);return
 }
 if(type==='chat:tasks:cancel'){t.spoken?.fail('Reply cancelled.');finish(t);return}
 if(type==='chat:outlet'){
   const v=d?.messages?.find(x=>x.id===m.id)
   if(v)Object.assign(m,v)
   finish(t);return
 }
 if(type==='chat:message:files'||type==='files'){if(Array.isArray(d?.files))m.files=d.files;return}
 if(type==='status'){
  if(d?.action==='context_budget'&&d.response_mode)t.mode=d.response_mode
  if(d?.action==='queue'&&!d.done)t.phase='Waiting for the model'
  else if(d?.done)t.phase='Thinking'
  schedule();return
 }
 if(!['response:completion','chat:completion'].includes(type)||!d)return
 if(Array.isArray(d.output))m.output=d.output
 if(typeof d.content==='string')m.content=d.content
 const i=d.output_index??0
 if(d.type==='response.output_text.delta'&&typeof d.delta==='string'){
   t.activity=Date.now()
   m.output??=[]
   let item=m.output[i]
   if(!item||item.type!=='message')item=m.output[i]={type:'message',role:'assistant',content:[]}
   const part=(item.content[d.content_index??0]??={type:'output_text',text:''})
   part.text=(part.text||'')+d.delta
 }else if(d.type==='response.output_item.added'||d.type==='response.output_item.done'){
    if(['message','function_call','function_call_output'].includes(d.item?.type)){m.output??=[];m.output[i]=d.item}
    if(d.item?.type==='function_call')t.phase=d.item?.name==='calculate'?'Calculating':'Using a tool'
    if(d.item?.type==='reasoning')t.phase='Thinking'
 }else if(!d.type&&!d.output&&d.choices?.[0]?.delta?.content&&!m.output?.length){
   t.activity=Date.now()
   m.content+=d.choices[0].delta.content
 }
 if(d.done===true){finish(t);return}
 if(!d.type?.includes('reasoning_text'))schedule()
}
let connecting
function warmConnection(){
 if(navigator.onLine&&!socket?.connected)ready.then(connect).catch(()=>{})
}
function connect(){
 if(socket?.connected)return Promise.resolve()
 if(!connecting)connecting=startSocket().finally(()=>{connecting=null})
 return connecting
}
async function startSocket(){
 if(!socket){
  const {io}=await import(__LOCALGPT_SOCKET__)
  if(!user||localStorage.getItem('token')!==token)throw Error('Sign in to continue.')
  socket=io(location.origin,{path:'/ws/socket.io',auth:{token},transports:['websocket'],reconnection:true,timeout:8500})
  socket.on('events',event)
  socket.on('connect',()=>{if(active&&chat)watch(100)})
  socket.on('disconnect',()=>{if(active){active.phase='Reconnecting';schedule();watch(900)}})
 }
 socket.connect()
 return new Promise((ok,fail)=>{
   const done=()=>{clearTimeout(timer);socket.off('connect',done);ok()}
   const timer=setTimeout(()=>{socket.off('connect',done);fail(Error('Cannot connect to the chat service.'))},10000)
   socket.once('connect',done)
 })
}
function variables(){
 const now=new Date(),date=new Date(now-now.getTimezoneOffset()*60000).toISOString()
 return {'{{USER_NAME}}':user.name,'{{USER_LANGUAGE}}':navigator.language,'{{CURRENT_DATETIME}}':date.slice(0,19).replace('T',' '),
 '{{CURRENT_DATE}}':date.slice(0,10),'{{CURRENT_TIME}}':date.slice(11,19),'{{CURRENT_TIMEZONE}}':Intl.DateTimeFormat().resolvedOptions().timeZone,'{{CURRENT_WEEKDAY}}':now.toLocaleString('en',{weekday:'long'})}
}
async function submit(spoken=null){
 if((!spoken&&(call||send.disabled))||busy)return
 if(!navigator.onLine){offline();return}
 if(active){
  if(spoken)return
  const t=active
  if(!chat)return
  busy=true;controls()
  try{
    await post('/api/tasks/chat/'+chat+'/stop',{})
    if(t===active){t.phase='Stopping';schedule();watch(500)}
  }catch{notice('Could not confirm cancellation.',full,'Open chat')}
  finally{busy=false;controls()}
  return
 }
 const text=spoken?spoken.text:field.value.trim(),queued=spoken?[]:[...files],seq=revision,old=chat
 if(!text&&!queued.length)return
 find.hide();busy=true;controls()
 prepareMarkup()
 let exchange,sent=false,uploads
 try{
  notice()
  await ready
  if(seq!==revision||spoken?.signal.aborted)return
  if(!user||!models.some(m=>m.id===model))throw Error('Choose an available model before sending.')
  const [current]=await Promise.all([chat?api('/api/v1/chats/'+chat):null,connect()])
  if(seq!==revision)return
  if(chat&&current?.chat?.history?.currentId!==leaf)throw Error('A newer message arrived. Reload before sending.')
  if(queued.length){notice('Preparing attachments…');uploads=await prepareFiles(queued,api);notice()}
  if(seq!==revision)return
  if(queued.some(f=>!files.includes(f)))throw Error('Attachments changed. Check your message before sending.')
  if(spoken?.signal.aborted)return
  if(spoken?!!(field.value||files.length):field.value.trim()!==text)throw Error('Your draft changed. Review it before sending.')
  const id=crypto.randomUUID(),mid=crypto.randomUUID()
  const u={role:'user',id:mid,content:text,models:[model],childrenIds:[id],parentId:leaf??null,timestamp:Math.floor(Date.now()/1000),...(uploads?.length?{files:uploads}:{})}
  const attachFiles=[...(current?.chat?.files??attachments),...(uploads||[]).filter(f=>!f.content_type?.startsWith('image/'))]
  const payload=completion(u,id,attachFiles)
  if(spoken){
   payload.features.voice=true
   if(model===defaultModel)payload.params=voiceParams(payload.params,readMode(),text,attachFiles)
  }
  if(!socket.connected)throw Error('Connection interrupted. Please try again.')
  welcome.hidden=true;thread.hidden=false;follow=true
  if(field.value.trim()===text)field.value=''
  files=files.filter(f=>!queued.includes(f));chips();resize()
  const own=historyView.add(u)
  active=historyView.add({role:'assistant',id,parentId:mid,content:'',done:false,model})
  if(spoken)active.spoken=spoken
  exchange={own,t:active}
  delivery={seq,text,files:queued};saveDraft(true)
  end()
  sent=true
  const result=await post('/api/chat/completions',payload)
  if(spoken&&exchange.t.packetChat&&exchange.t.packetChat!==result?.chat_id)throw Error('Unexpected chat for this reply.')
  if(!UUID.test(result?.chat_id)||result.status!==true||(old&&old!==result.chat_id))throw Error('Message status unknown.')
  delivery=null
  if(seq!==revision){
   const d=drafts.read(old)
   if(d?.pending){
    const rest=d.value===text?'':d.value.slice(text.length+1)
    drafts.save(old,rest,d.files.filter(f=>!queued.includes(f)),false,true)
   }
   return
  }
  leaf=id;attachments=attachFiles
  chat=result.chat_id
  if(!old){ownerId=user.id;history.replaceState(null,'',chatPath(chat));drafts.save('','')}
  find.open.hidden=false;saveDraft(true)
  if(spoken){
   spoken.accepted=true
   if(exchange.t.m.done)spoken.complete(exchange.t)
   else schedule()
  }
  if(active===exchange.t)watch()
 }catch(e){
  delivery=null
  if(seq!==revision)return
  if(exchange){
   stopTrack();historyView.discard(exchange.own,exchange.t)
   if(!old){thread.hidden=true;welcome.hidden=false}
   field.value=text+(field.value?'\n'+field.value:'');files=[...queued,...files];resize();chips()
   saveDraft(true)
  }
  if(spoken&&!sent&&!spoken.signal.aborted&&!field.value){field.value=text;resize();saveDraft(true)}
  const uncertain=sent&&(!e.status||e.status>=500)
  spoken?.fail(uncertain?'Delivery uncertain. Check chat before sending again.':'Could not send this message. Review your draft in chat.')
  if(uncertain)notice('Delivery uncertain. Check history before resending.',drawer,'History')
  else notice(e.name==='AbortError'?'Connection timed out.':e.message||'Could not send.',old?()=>navigate(old,false):full,old?'Reload':'Full WebUI')
 }finally{busy=false;controls()}
}
async function init(){
 try{
  const [u,m]=await Promise.all([api('/api/v1/auths/'),api('/api/models')])
  if(!['user','admin'].includes(u.role))return full()
  user=u;models=m.data||[]
  const recovered=drafts.authorize(user.id,chat)
  if(!edited&&recovered)restoreDraft(recovered)
  if(!models.some(x=>x.id===model)&&!chat)model=models[0]?.id||model
  if(menu&&op===pick)modelPicker()
  if(menu&&op===add&&menu.querySelector('[role=menu]'))tools()
  controls()
  controlsModel()
 }catch(e){
  if(e.status===401){signedOut();location.replace('/auth');return}
  notice('Unable to connect to '+appName+'.',()=>location.reload())
 }
}
const connection=node('div','connection')
connection.hidden=true;connection.setAttribute('role','status')
dock.insertBefore(connection,note)
function offline(){
 call?.end()
 connection.textContent='Offline · You can keep typing'
 connection.hidden=false
 if(active){active.phase='Reconnecting';schedule()}
}
function resume(){
 if(navigator.onLine)connection.hidden=true
 if(localStorage.getItem('token')!==token){signedOut();location.reload();return}
 if(!user){if(navigator.onLine)ready=init();return}
 if(navigator.onLine&&active)warmConnection()
 if(active&&chat)watch(100)
 else if(loading&&chat&&thread.querySelector('.textBtn')){notice();openSaved(chat,revision)}
}
let ready=init()
navigate(readPath(),false)
if(chat)controlsModel()
// Commit a complete first frame. Avoid triggering style and layout while
// the composer, controls and welcome screen are still being assembled.
document.documentElement.classList.add('handset')
document.body.replaceChildren(app)
window.addEventListener('offline',offline)
window.addEventListener('online',resume)
window.addEventListener('focus',controlsModel)
window.addEventListener('storage',e=>{if((e.key==='token'||!e.key)&&localStorage.getItem('token')!==token){signedOut();location.reload()}})
document.addEventListener('visibilitychange',()=>{
 if(document.hidden){call?.end();recording?.(true);drafts.persist();return}
 resume()
})
window.addEventListener('pagehide',()=>{call?.end();drafts.persist();recording?.(true);socket?.disconnect()})
window.addEventListener('pageshow',e=>{if(e.persisted)resume()})
for(const button of [bar,pick,effort,add]){
 button.setAttribute('aria-haspopup','dialog')
 button.setAttribute('aria-expanded','false')
}
