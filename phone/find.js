import {node,btn} from './view.js'
import {visibleText} from './render.js'

// Find in the selected branch. No queries or message contents leave the page.
export function finder({feed,header,timeline,reading}){
 const strip=node('div','findbar'),field=node('input'),status=node('span','findCount')
 const open=btn('Find in conversation','search',show)
 open.hidden=true
 strip.hidden=true;strip.setAttribute('role','search')
 field.type='search';field.placeholder='Find in chat';field.enterKeyHint='search'
 field.setAttribute('aria-label','Find in chat')
 status.setAttribute('role','status')
 const prev=btn('Previous match','up',()=>step(-1))
 const next=btn('Next match','bottom',()=>step(1))
 const exit=btn('Close search','close',()=>hide(true))
 strip.append(field,status,prev,next,exit)
 header.after(strip)
 let hits=[],idx=0,turn,query='',generation=0,timer,highlight
 function clearMark(){
  turn?.classList.remove('foundTurn')
  if(highlight?.parentNode){
   const parent=highlight.parentNode
   highlight.replaceWith(document.createTextNode(highlight.textContent))
   parent.normalize()
  }
  turn=highlight=null
 }
 function hide(focus=false){
  if(strip.hidden)return
  ++generation;clearTimeout(timer);clearMark()
  hits=[];query=field.value='';strip.hidden=true;header.hidden=false
  if(focus)open.focus({preventScroll:true})
 }
 function show(){
  if(!strip.hidden){field.select();return}
  header.hidden=true;strip.hidden=false
  prev.disabled=next.disabled=true;status.textContent=''
  field.focus({preventScroll:true})
 }
 function visit(){
  clearMark()
  prev.disabled=next.disabled=hits.length<2
  status.textContent=hits.length?(idx+1)+' / '+hits.length:query?'No hits':''
  if(!hits.length)return
  reading()
  turn=timeline.reveal(hits[idx])
  if(!turn)return
  turn.classList.add('foundTurn')
  const root=turn.querySelector('.prose')
  const walk=document.createTreeWalker(root,NodeFilter.SHOW_TEXT)
  for(let n; n=walk.nextNode();){
   if(n.parentElement.closest('button,.codeBar'))continue
   const pos=n.data.toLowerCase().indexOf(query)
   if(pos<0||pos+query.length>n.length)continue
   const range=document.createRange()
   range.setStart(n,pos);range.setEnd(n,pos+query.length)
   highlight=node('mark','findHit')
   range.surroundContents(highlight)
   break
  }
  const rect=(highlight||turn).getBoundingClientRect()
  feed.scrollTop+=rect.top-feed.getBoundingClientRect().top-feed.clientHeight*.24
  if(highlight)highlight.scrollIntoView({block:'nearest',inline:'nearest'})
 }
 function step(delta){
  if(!hits.length)return
  idx=(idx+hits.length+delta)%hits.length;visit()
 }
 function scan(){
  const rev=++generation
  clearTimeout(timer);clearMark();hits=[]
  query=field.value.trim().toLowerCase()
  if(!query){visit();return}
  status.textContent='…';prev.disabled=next.disabled=true
  let i=0
  function batch(){
   if(rev!==generation)return
   const start=performance.now(),rows=timeline.rows
   for(;i<rows.length;i++){
    if(visibleText(rows[i]).toLowerCase().includes(query))hits.push(i)
    if(i%16===15&&performance.now()-start>6){i++;timer=setTimeout(batch,0);return}
   }
   idx=hits.length-1
   visit()
  }
  timer=setTimeout(batch,110)
 }
 field.addEventListener('input',scan)
 strip.onkeydown=e=>{
  if(e.key==='Escape'){e.preventDefault();hide(true)}
  if(e.key==='Enter'&&!e.isComposing){e.preventDefault();step(e.shiftKey?1:-1)}
 }
 document.addEventListener('keydown',e=>{
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='f'&&!open.hidden&&!document.querySelector('dialog[open]')){
   e.preventDefault();show()
  }
 })
 return {open,hide}
}
