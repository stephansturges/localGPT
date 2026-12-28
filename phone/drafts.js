// Tab-only recovery. File objects stay in RAM and credentials are never stored here.
const key = 'sg:phone:drafts:1'
const expiry = 2 * 60 * 60 * 1000
const maxText = 65536
const limit = 12

export function draftBook(){
 const memory = new Map()
 let owner, timer
 function persist(){
  clearTimeout(timer)
  if(!owner)return
  try{
   const rows=[]
   for(const [chat,d] of memory){
    if(Date.now()-d.at>=expiry || d.value.length>maxText)continue
    rows.push([chat,d.value,d.at,!!(d.files.length||d.reattach),!!d.pending])
   }
   if(!rows.length)sessionStorage.removeItem(key)
   else sessionStorage.setItem(key,JSON.stringify({owner,rows:rows.slice(-limit)}))
  }catch{
   try{sessionStorage.removeItem(key)}catch{}
  }
 }
 function authorize(id,current){
  if(typeof id!=='string'||!id||id===owner)return
  if(owner)clear()
  owner=id
  try{
   const stored=JSON.parse(sessionStorage.getItem(key))
   if(stored?.owner===owner && Array.isArray(stored.rows)){
    for(const [chat,value,at,reattach,pending] of stored.rows.slice(-limit)){
     if(typeof chat!=='string'||typeof value!=='string'||value.length>maxText||
        !Number.isFinite(at)||Date.now()-at>=expiry||at>Date.now()+60000||memory.has(chat))continue
     memory.set(chat,{value,at,reattach,files:[],pending})
    }
   }
  }catch{}
  persist()
  return memory.get(current)
 }
 function save(chat,value,files=[],pending=false,now=false){
  memory.delete(chat)
  if(value||files.length||pending)memory.set(chat,{value,files:[...files],at:Date.now(),pending})
  if(now||(!value&&!files.length))persist()
  else if(owner){clearTimeout(timer);timer=setTimeout(persist,250)}
 }
 function clear(){
  owner=null
  clearTimeout(timer);memory.clear()
  try{sessionStorage.removeItem(key)}catch{}
 }
 return {authorize,save,read:chat=>memory.get(chat),clear,persist}
}
