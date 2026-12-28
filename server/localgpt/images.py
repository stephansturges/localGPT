"""Owner-checked region editing and image lineage, behind existing WebUI auth."""
import base64,hashlib,io,json,time,uuid
from pathlib import Path
from runtime_paths import STATE
import httpx
from fastapi import APIRouter,Depends,HTTPException,Request
from pydantic import BaseModel,Field
from typing import Literal
from PIL import Image
from open_webui.utils.auth import get_verified_user
from . import store
from .permissions import require
router=APIRouter()
class EditForm(BaseModel):
 source_id:str
 chat_id:str
 mask:str=Field(max_length=5592450)
 source_hash:str
 prompt:str=Field(min_length=3,max_length=3000)
 mode:Literal['strict','contextual']='strict'
class SuggestForm(BaseModel):
 prompt:str=Field(min_length=3,max_length=3000)
async def owned_image(id,user):
 from image_context import read_image
 data=await read_image(id,user.model_dump())
 if not data:raise HTTPException(404,'Image unavailable.')
 raw=base64.b64decode(data.split(',',1)[1]);return raw
@router.get('/images/{id}/info')
async def info(id:str,user=Depends(get_verified_user)):
 raw=await owned_image(id,user)
 try:
  with Image.open(io.BytesIO(raw)) as im:
   size=im.size
   if im.width*im.height>16_777_216:raise ValueError()
 except Exception:raise HTTPException(400,'Image is invalid or exceeds the editor size limit.')
 return {'id':id,'width':size[0],'height':size[1],'sha256':hashlib.sha256(raw).hexdigest()}
@router.post('/images/suggest-mode')
async def suggest(data:SuggestForm,request:Request,user=Depends(get_verified_user)):
 await require(user,'features.image_generation')
 from .research import infer,parse_json
 text=await infer(request,user,data.prompt,'Choose an image edit mode. Return JSON only with mode strict or contextual and a short reason. Explicit instructions to preserve everything outside the selection require strict. Changes needing surrounding shadows, reflections, weather or global lighting suggest contextual. If ambiguous choose strict. Do not perform the edit.',180)
 try:r=parse_json(text)
 except ValueError:r={'mode':'strict','reason':'Preserve the surrounding image.'}
 if r.get('mode') not in ('strict','contextual'):r={'mode':'strict','reason':'Preserve the surrounding image.'}
 return r
@router.post('/images/edit')
async def edit(data:EditForm,request:Request,user=Depends(get_verified_user)):
 await require(user,'features.image_generation')
 from open_webui.models.chats import Chats
 from open_webui.routers.images import upload_image
 raw=await owned_image(data.source_id,user)
 if hashlib.sha256(raw).hexdigest()!=data.source_hash:raise HTTPException(409,'The source image changed. Open it again before editing.')
 chat=await Chats.get_chat_by_id(data.chat_id)
 if not chat or chat.user_id!=user.id:raise HTTPException(404,'Conversation not found.')
 messages=await Chats.get_messages_map_by_chat_id(data.chat_id)
 matches=[m for m in messages.values() if any(f.get('id')==data.source_id or f.get('url','').split('?')[0]==f'/api/v1/files/{data.source_id}/content' for f in m.get('files',[]) if isinstance(f,dict))]
 if not matches:raise HTTPException(403,'Select an image from this conversation.')
 message=max(matches,key=lambda m:m.get('timestamp',0))
 try:
  if not data.mask.startswith('data:image/png;base64,'):raise ValueError()
  mask=base64.b64decode(data.mask.split(',',1)[1],validate=True)
  with Image.open(io.BytesIO(mask)) as m,Image.open(io.BytesIO(raw)) as im:
   if m.size!=im.size or m.width*m.height>16_777_216:raise ValueError()
   if not m.convert('L').getbbox():raise ValueError()
 except Exception:raise HTTPException(400,'Draw a nonempty mask matching the original image.')
 key=(STATE / 'images/api_key.txt').read_text().strip()
 async with httpx.AsyncClient(timeout=1100,trust_env=False) as c:
  r=await c.post('http://127.0.0.1:18025/v1/images/edits',headers={'Authorization':'Bearer '+key},files={'image':('source.png',raw,'image/png'),'mask':('mask.png',mask,'image/png')},data={'prompt':data.prompt,'mode':data.mode,'size':'768x768'})
  if r.is_error:raise HTTPException(r.status_code,'The image editor could not complete this edit. Your original is unchanged.')
  result=base64.b64decode(r.json()['data'][0]['b64_json'])
 current=await Chats.get_chat_by_id(data.chat_id)
 if not current or current.user_id!=user.id:raise HTTPException(409,'The conversation was removed during generation.')
 uid=str(uuid.uuid4());aid=str(uuid.uuid4());head=current.current_message_id or (current.chat.get('history') or {}).get('currentId') or message['id']
 _,entry=await upload_image(request,result,'image/png',{'chat_id':data.chat_id,'message_id':aid,'source_id':data.source_id,'edit_mode':data.mode},user)
 turn={'id':uid,'role':'user','parentId':head,'childrenIds':[aid],'content':f'Region edit ({data.mode}) of image {data.source_id}: '+data.prompt,'timestamp':int(time.time())}
 await Chats.upsert_message_to_chat_by_id_and_message_id(data.chat_id,uid,turn)
 answer={'id':aid,'role':'assistant','parentId':uid,'childrenIds':[],'content':'Edited image. '+('Pixels outside the selected region were preserved.' if data.mode=='strict' else 'Related changes outside the selection were allowed.'),'files':[{'type':'image',**entry}],'model':'qwen4-35b-a3b','done':True,'timestamp':int(time.time())}
 saved=await Chats.upsert_message_to_chat_by_id_and_message_id(data.chat_id,aid,answer)
 if not saved:raise HTTPException(500,'The image was generated but could not be linked to the conversation.')
 with store.db() as c:c.execute('INSERT INTO edits VALUES(?,?,?,?,?,?,?,?)',(uuid.uuid4().hex,user.id,data.source_id,entry['id'],data.chat_id,data.mode,data.prompt,time.time()))
 return {'image':entry,'mode':data.mode,'chat_id':data.chat_id}
