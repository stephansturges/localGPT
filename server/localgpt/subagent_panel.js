(() => {
 const root=document.getElementById('subagent-panel');if(!root)return;
 const $=id=>document.getElementById(id);
 async function request(path,method='GET',body){const r=await fetch('/api/localgpt/subagents/'+path,{method,headers:{Authorization:'Bearer '+(localStorage.getItem('token')||''),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});if(!r.ok)throw Error('Sub-agent settings could not be updated.');return r.json();}
 function show(s){$('subagent-enabled').checked=s.enabled;$('subagent-state').textContent=`${s.enabled?'Enabled':'Disabled'} · ${s.max_async} background children maximum · ${s.max_iterations} tool rounds · ${s.child_timeout_seconds/60}-minute child budget. Results return automatically; child chats survive context checkpoints.`;}
 $('subagent-form').onsubmit=async e=>{e.preventDefault();$('subagent-save').disabled=true;try{show(await request('enabled','PUT',{enabled:$('subagent-enabled').checked}));$('subagent-message').textContent='Saved. Start a new chat or reload the chat page to refresh available tools.';}catch(e){$('subagent-message').textContent=e.message;}finally{$('subagent-save').disabled=false;}};
 request('status').then(show).catch(e=>$('subagent-state').textContent=e.message);
})();
