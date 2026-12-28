"""Bounded request bodies and independently reversible feature switches."""
from starlette.responses import JSONResponse
from . import store

def body_limit(path):
 # Match the speech worker's 8 MiB file limit, with room for multipart headers.
 # The endpoint still checks the decoded upload size independently.
 if path == '/api/localgpt/transcribe':return 9*1024*1024
 if path == '/api/localgpt/file-tasks/files':return 68*1024*1024
 if path.startswith('/api/localgpt/file-tasks/'):return 100*1024
 if path == '/api/localgpt/coding/jobs':return 23*1024*1024
 if path.endswith('/images/edit'):return 8*1024*1024
 return 32768

class FeatureMiddleware:
 def __init__(self,app):self.app=app
 async def __call__(self,scope,receive,send):
  if scope['type']!='http' or not scope.get('path','').startswith('/api/localgpt/'):
   return await self.app(scope,receive,send)
  path=scope['path'];feature='research' if '/research/' in path or '/internal/' in path or path.endswith('/curate') else 'regions' if '/images/' in path else 'archive' if '/sources' in path else None
  if feature and not store.enabled(feature):return await JSONResponse({'detail':'This feature is temporarily disabled.'},status_code=503)(scope,receive,send)
  if scope['method'] in ('POST','PUT','PATCH'):
   limit=body_limit(path)
   body=bytearray()
   while True:
    message=await receive()
    if message['type']=='http.disconnect':return
    body.extend(message.get('body',b''))
    if len(body)>limit:
     detail='Voice uploads are limited to 8 MiB plus form fields. Please use a shorter recording.' if path=='/api/localgpt/transcribe' else 'Request too large.'
     return await JSONResponse({'detail':detail},status_code=413)(scope,receive,send)
    if not message.get('more_body'):break
   delivered=False;original=receive
   async def replay():
    nonlocal delivered
    if not delivered:delivered=True;return {'type':'http.request','body':bytes(body),'more_body':False}
    return await original()
   receive=replay
  await self.app(scope,receive,send)
