"""Warm English Phonon on the internal GPU, reachable only through a private Unix socket."""
import asyncio,hmac,io,json,subprocess,time
from contextlib import asynccontextmanager
from pathlib import Path
from runtime_paths import STATE
import torch,numpy as np,soundfile as sf
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import Response
from pydantic import BaseModel,Field
from huggingface_hub import hf_hub_download
from safetensors.torch import load_file
from transformers import AutoProcessor,GradiumPhononTTSForConditionalGeneration
ROOT=(STATE / 'voice');ID='gradium/phonon-31m-en';REV='8f7a37c94a4c58b04c8287300c53f11d2e208eae';KEY=(ROOT/'api_key.txt').read_text().strip()
processor=model=voice=None;lock=asyncio.Lock();workload={'pending':0,'running':0,'completed':0}

def load():
 global processor,model,voice
 assert torch.cuda.is_available()
 torch.set_num_threads(2)
 processor=AutoProcessor.from_pretrained(ID,revision=REV,device_map='cuda',dtype=torch.float32,local_files_only=True)
 model=GradiumPhononTTSForConditionalGeneration.from_pretrained(ID,revision=REV,device_map='cuda',dtype=torch.float32,attn_implementation='eager',local_files_only=True);model.eval()
 voice=load_file(hf_hub_download(ID,'default-voice.safetensors',revision=REV,local_files_only=True))['speaker_wavs'][0].T.float()
 synthesize('Ready.',1)

def synthesize(text,speed):
 pieces=[]
 with torch.inference_mode():
  for chunk in processor.split_text(text,max_tokens=50):
   conversation=[{'role':'user','content':[{'type':'audio'},{'type':'text','text':chunk}]}]
   inputs=processor.apply_chat_template(conversation,tokenize=True,return_dict=True,add_generation_prompt=True,processor_kwargs={'audio_prompt_latents':[voice]}).to('cuda')
   outputs=model.generate(**inputs,max_new_tokens=512)
   audio=processor.decode(outputs.audio_latents,outputs.audio_latents_mask)[0].detach().cpu().numpy().reshape(-1);pieces.append(audio)
 if not pieces:raise ValueError('No spoken text supplied.')
 pcm=(np.clip(np.concatenate(pieces),-1,1)*32767).astype('<i2').tobytes()
 if speed!=1:
  pcm=subprocess.run(['/usr/bin/ffmpeg','-v','error','-nostdin','-f','s16le','-ar','24000','-ac','1','-i','pipe:0','-af',f'atempo={speed}','-f','s16le','pipe:1'],input=pcm,capture_output=True,timeout=30,check=True).stdout
 result=io.BytesIO();sf.write(result,np.frombuffer(pcm,dtype='<i2'),24000,format='WAV',subtype='PCM_16');return result.getvalue()

@asynccontextmanager
async def lifespan(app):
 await asyncio.to_thread(load);yield
app=FastAPI(lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)
class Speech(BaseModel):
 input:str=Field(min_length=1,max_length=6000)
 speed:float=Field(default=1,ge=.5,le=2)
@app.get('/health')
async def health():return {'ready':model is not None,'engine':'phonon-31m-en-gpu','language':'en','device':'GPU Ti','warm':True,'workload':dict(workload)}
@app.post('/speech')
async def speech(data:Speech,request:Request):
 if not hmac.compare_digest(request.headers.get('authorization',''),'Bearer '+KEY):raise HTTPException(401,'Invalid speech credential.')
 if workload['pending']>=4:raise HTTPException(429,'Phonon speech queue is full.')
 workload['pending']+=1
 try:
  async with lock:
   workload['running']+=1
   try:
    task=asyncio.create_task(asyncio.to_thread(synthesize,data.input,data.speed))
    try:result=await asyncio.shield(task)
    except asyncio.CancelledError:await task;raise
    workload['completed']+=1
   finally:workload['running']-=1
 finally:workload['pending']-=1
 return Response(result,media_type='audio/wav',headers={'Cache-Control':'no-store'})
