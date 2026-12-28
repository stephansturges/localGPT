/* Shared by the admin panel and the personal voice settings page. */
(() => {
 const node=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e;};
 const headers=()=>({'Authorization':'Bearer '+(localStorage.getItem('token')||''),'Content-Type':'application/json'});
 async function request(path,options={}){const r=await fetch('/api/localgpt/'+path,{...options,headers:headers()});if(!r.ok){let d;try{d=await r.json();}catch{}throw Error(typeof d?.detail==='string'?d.detail:'Request failed ('+r.status+').');}return r;}
 async function mount(root){
  const status=node('p','Loading your voice preferences…');status.className='voice-message';status.setAttribute('role','status');root.append(status);
  let audioURL;
  try{
   const data=await(await request('voice-preferences')).json(),choices={},form=node('form'),audio=node('audio');audio.controls=true;audio.hidden=true;
   root.append(node('p','These preferences apply to your account’s read-aloud and voice chat. Other users keep their own choices.'));
   for(const [language,label] of [['en','English voice'],['fr','French voice']]){
    const select=node('select');select.id='voice-choice-'+language;select.name=language;select.setAttribute('aria-label',label);
    for(const v of data.voices.filter(v=>v.language===language)){const option=node('option',v.name);option.value=v.id;select.append(option);}
    select.value=data.choices[language];choices[language]=select;const caption=node('label',label);caption.htmlFor=select.id;
    const controls=node('div');controls.className='voice-actions';const preview=node('button','Preview '+(language==='en'?'English':'French'));preview.type='button';
    preview.onclick=async()=>{preview.disabled=true;status.textContent='Preparing voice preview…';try{
     const r=await request('speech',{method:'POST',body:JSON.stringify({input:language==='en'?'Hello! This is the voice you will hear in English.':'Bonjour ! Voici la voix que vous entendrez en français.',language,voice:select.value})});
     audio.pause();if(audioURL)URL.revokeObjectURL(audioURL);audioURL=URL.createObjectURL(await r.blob());audio.src=audioURL;audio.hidden=false;
     try{await audio.play();status.textContent='Playing '+select.selectedOptions[0].textContent+'.';}catch{status.textContent='Preview ready. Press Play to listen.';}
    }catch(e){status.textContent=e.message;}finally{preview.disabled=false;}};
    controls.append(select,preview);form.append(caption,controls);
   }
   const save=node('button','Save voices');save.type='submit';const reset=node('button','Use default voices');reset.type='button';reset.onclick=()=>{for(const lang of ['en','fr'])choices[lang].value=data.defaults[lang];status.textContent='Default voices selected. Save to apply.';};
   const actions=node('div');actions.className='voice-actions';actions.append(save,reset);form.append(actions);root.append(form,audio,status);
   form.onsubmit=async e=>{e.preventDefault();save.disabled=true;try{await request('voice-preferences',{method:'PUT',body:JSON.stringify({en:choices.en.value,fr:choices.fr.value})});status.textContent='Saved. Your next spoken reply will use these voices.';}catch(e){status.textContent=e.message;}finally{save.disabled=false;}};
   for(const select of Object.values(choices))select.onchange=()=>{status.textContent='Unsaved voice choices.';};
   status.textContent='Automatic language selection is on. Pocket voices run locally on the CPU; English Phonon stays warm on the GPU.';
   const attribution=node('details'),summary=node('summary','Voice credits');attribution.append(summary,node('p','Alba MacKenna and Anna (VCTK): CC BY 4.0. Marius and Estelle: CC0. Pocket presets provided by Kyutai. English Phonon model and default voice: Gradium, Apache 2.0.'));
   for(const [label,url] of [['Voice sources','https://huggingface.co/kyutai/tts-voices'],['CC BY 4.0 licence','https://creativecommons.org/licenses/by/4.0/']]){const a=node('a',label);a.href=url;a.target='_blank';a.rel='noopener noreferrer';attribution.append(a,node('span',' · '));}root.append(attribution);
  }catch(e){status.textContent=e.message;const signIn=node('a','Sign in');signIn.href='/auth';root.append(signIn);}
  window.addEventListener('pagehide',()=>{if(audioURL)URL.revokeObjectURL(audioURL);},{once:true});
 }
 for(const root of document.querySelectorAll('[data-voice-preferences]'))mount(root);
})();
