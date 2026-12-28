"""Loopback-only bridge to the reviewed public-source reader; identity set by gateway."""
import hmac,ipaddress,re
from pathlib import Path
from runtime_paths import STATE
from fastapi import APIRouter,HTTPException,Request,Query
from . import sources,store
KEY=(STATE / 'gateway/api_key.txt').read_text().strip()
router=APIRouter()
def owner(request):
 if not ipaddress.ip_address(request.client.host).is_loopback or not hmac.compare_digest(request.headers.get('authorization','').encode(),('Bearer '+KEY).encode()):raise HTTPException(404,'Not found.')
 who=request.headers.get('x-localgpt-owner','')
 if not re.fullmatch(r'(?:key:[a-f0-9]{24}|user:[a-f0-9-]{36})',who):raise HTTPException(400,'Invalid owner.')
 return who
@router.get('/api/localgpt/internal/web/search')
async def search(request:Request,query:str=Query(min_length=1,max_length=500),limit:int=Query(default=5,ge=1,le=20)):
 who=owner(request)
 try:return await sources.search(who,query,count=limit)
 except Exception:raise HTTPException(502,'Search providers are temporarily unavailable. Try another query or local Wikipedia.') from None
@router.get('/api/localgpt/internal/web/read')
async def read(request:Request,url:str=Query(min_length=1,max_length=4000),query:str=Query(default='',max_length=2000)):
 who=owner(request)
 try:
  result=await sources.fetch(who,url)
  return {**result,**store.relevant_revision(who,result['id'],query)} if query else result
 except ValueError as e:raise HTTPException(400,str(e)) from None
 except Exception:raise HTTPException(502,'This public page could not be read. It may block automated readers; use another source. No source text was retrieved.') from None
def install(app):
 before=len(app.router.routes);app.include_router(router);added=app.router.routes[before:];del app.router.routes[before:];app.router.routes[0:0]=added
 from .browser_api import install as install_browser
 install_browser(app)
