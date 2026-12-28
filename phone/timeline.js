// Windowed jumps keep old search hits inexpensive.
export function timeline({feed,thread,message,button}){
 const page=30
 let rows=[],lo=0,hi=0,older,later,last
 function insert(a,b,append){
  const next=document.createDocumentFragment()
  for(let i=a;i<b;i++){
   if(i===rows.length-1&&last?.m===rows[i])next.append(last.el)
   else{
    const t=message(rows[i],next)
    if(i===rows.length-1)last=t
   }
  }
  if(append){thread.append(next);hi=b}
  else{thread.prepend(next);lo=a}
 }
 function edges(){
  if(lo>0){
   older=button('Show earlier messages',()=>{
    const anchor=older.nextElementSibling
    const before=anchor.getBoundingClientRect().top
    removeButtons()
    insert(Math.max(0,lo-page),lo,false)
    edges()
    feed.scrollTop+=anchor.getBoundingClientRect().top-before
   })
   older.classList.add('pageButton')
   thread.prepend(older)
  }
  if(hi<rows.length){
   later=button('Show later messages',()=>{
    removeButtons()
    insert(hi,Math.min(rows.length,hi+page),true)
    edges()
   })
   later.classList.add('pageButton')
   thread.append(later)
  }
 }
 function removeButtons(){older?.remove();later?.remove();older=later=null}
 function windowAt(start){
  removeButtons()
  thread.replaceChildren()
  lo=start
  insert(start,Math.min(rows.length,start+page),true)
  edges()
 }
 function latest(){
  if(hi!==rows.length)windowAt(Math.max(0,rows.length-page))
 }
 function reveal(i){
  if(i<0||i>=rows.length)return
  if(i<lo||i>=hi)windowAt(Math.max(0,Math.min(rows.length-page,i-8)))
  return thread.children[i-lo+(older?1:0)]
 }
 function reset(list=[]){
  rows=list;last=null
  windowAt(Math.max(0,rows.length-page))
  return last
 }
 function add(m){
  latest()
  rows.push(m)
  hi=rows.length
  last=message(m)
  return last
 }
 function discard(own,reply){
  if(rows.at(-1)!==reply.m)return
  rows.splice(-2);last=null
  if(hi>rows.length){
   own.el.remove();reply.el.remove()
   hi=rows.length
  }
  if(hi<rows.length||later){removeButtons();edges()}
 }
 return {reset,reveal,latest,add,discard,get rows(){return rows},get atLatest(){return hi===rows.length}}
}
