import {node,btn,icon} from './view.js'

export function versionPicker(turn,ids,select){
 if(!ids||ids.length<2)return
 const {m,tail,el}=turn, index=ids.indexOf(m.id)
 if(index<0)return
 const mine=m.role==='user'
 const label=mine?'prompt':'reply'
 const picker=node('div','versionPicker')
 picker.setAttribute('role','group')
 picker.setAttribute('aria-label',(mine?'Prompt':'Reply')+' versions')
 const previous=btn('Previous '+label,'right',()=>select(m.id,ids[index-1],el))
 const next=btn('Next '+label,'right',()=>select(m.id,ids[index+1],el))
 previous.disabled=!index
 next.disabled=index===ids.length-1
 const count=node('span','versionCount',(index+1)+' / '+ids.length)
 count.setAttribute('aria-label','Version '+(index+1)+' of '+ids.length)
 picker.append(previous,count,next)
 if(mine){el.classList.add('multiple');el.append(picker)}
 else tail.append(picker)
}

// The edit field is independent of the composer. Cancelling leaves any
// half-written follow-up and unsubmitted attachments alone.
export function versionSheet({panel,close,anchor,prompt,retry,modelLabel,submit}){
 const content=panel(retry?'Try again':'Edit prompt',anchor)
 content.classList.add('revisionPanel')
 const input=node('textarea','revisionText')
 input.setAttribute('aria-label',retry?'Instructions for this reply':'Edited prompt')
 input.rows=retry?2:4
 input.placeholder=retry?'Optional instructions for this reply':'Message'
 input.value=retry?'':prompt.content
 const sub=node('div','revisionSub')
 sub.append(icon(retry?'again':'pen',16),node('span','',modelLabel))
 const info=node('p','revisionInfo',retry?'Your original reply stays available.':'This creates a new version and keeps the original conversation.')
 if(prompt.files?.length)info.append(' Attachments stay with the prompt.')
 const status=node('p','revisionProblem')
 status.setAttribute('role','alert');status.hidden=true
 const footer=node('div','revisionActions')
 const cancel=btn('Cancel',null,close,'cancelEdit');cancel.textContent='Cancel'
 const title=retry?'Generate reply':'Send edit'
 const run=btn(title,null,send,'confirmEdit')
 const caption=node('span','',title)
 run.append(caption,icon(retry?'again':'up',18))
 let checking=false
 function refresh(){
  run.disabled=checking||(!retry&&(!input.value.trim()||input.value.trim()===prompt.content.trim()))
  caption.textContent=checking?'Checking…':title
  run.setAttribute('aria-busy',String(checking))
 }
 async function send(){
  if(run.disabled)return
  checking=true;status.hidden=true;input.readOnly=true;refresh()
  try{
   await submit(input.value.trim(),()=>content.isConnected)
  }catch(e){
   if(content.isConnected){status.textContent=e.message||'Unable to prepare a new version.';status.hidden=false}
  }finally{
   checking=false;input.readOnly=false;refresh()
  }
 }
 footer.append(cancel,run)
 content.append(sub,input,info,status,footer)
 input.oninput=refresh
 input.onkeydown=e=>{
  if((e.metaKey||e.ctrlKey)&&e.key==='Enter'&&!e.isComposing){e.preventDefault();send()}
 }
 refresh()
 if(!retry){
  input.focus({preventScroll:true})
  input.setSelectionRange(input.value.length,input.value.length)
 }
}
