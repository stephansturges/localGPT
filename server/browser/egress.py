"""Local authenticated browser proxy: resolve once and connect only to public IPs."""
import asyncio,base64,contextlib,hmac,ipaddress,socket
from urllib.parse import urlsplit

async def public_addresses(host,port):
 if not host or '.' not in host or host.lower().rstrip('.').endswith(('.local','.internal','.localhost','.ts.net')) or port not in (80,443):
  raise ValueError('Only public web destinations are available.')
 infos=await asyncio.get_running_loop().getaddrinfo(host,port,type=socket.SOCK_STREAM)
 addresses=list(dict.fromkeys(row[4][0] for row in infos))
 if not addresses or any(not ipaddress.ip_address(ip).is_global for ip in addresses):raise ValueError('Private network destinations are unavailable.')
 return sorted(addresses,key=lambda ip:':' in ip)

class Proxy:
 def __init__(self,username,password):
  self.auth='Basic '+base64.b64encode((username+':'+password).encode()).decode();self.slots=asyncio.Semaphore(48)
 async def handle(self,reader,writer):
  upstream=None
  try:
   async with asyncio.timeout(60),self.slots:
    header=await asyncio.wait_for(reader.readuntil(b'\r\n\r\n'),10)
    if len(header)>16384:raise ValueError('Oversized headers')
    lines=header.decode('latin1').split('\r\n');method,target,_=lines[0].split(' ')
    headers={k.lower():v.strip() for line in lines[1:] if ':' in line for k,v in [line.split(':',1)]}
    if not hmac.compare_digest(headers.get('proxy-authorization',''),self.auth):
     writer.write(b'HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm="local-browser"\r\nContent-Length: 0\r\nConnection: close\r\n\r\n');await writer.drain();return
    if method=='CONNECT':
     parts=urlsplit('//'+target);port=parts.port or 443
     if port!=443:raise ValueError('HTTPS tunnel only')
    elif method in ('GET','HEAD'):
     parts=urlsplit(target);port=parts.port or 80
     if parts.scheme!='http' or port!=80:raise ValueError('Invalid HTTP proxy target')
    else:raise ValueError('Read-only proxy')
    if parts.username or parts.password:raise ValueError('Credentials in URL')
    addresses=await public_addresses(parts.hostname,port)
    for address in addresses:
     try:up_reader,upstream=await asyncio.wait_for(asyncio.open_connection(address,port),8);break
     except OSError:continue
    if upstream is None:raise ValueError('Public server unavailable')
    if method=='CONNECT':writer.write(b'HTTP/1.1 200 Connection Established\r\n\r\n');await writer.drain()
    else:
     path=(parts.path or '/')+('?' + parts.query if parts.query else '')
     filtered=[line for line in lines[1:] if line and line.split(':',1)[0].lower() not in ('proxy-authorization','proxy-connection','connection','host')]
     upstream.write((f'{method} {path} HTTP/1.1\r\nHost: {parts.hostname}\r\n'+'\r\n'.join(filtered)+'\r\nConnection: close\r\n\r\n').encode('latin1'));await upstream.drain()
    async def pump(source,destination):
     total=0
     while True:
      chunk=await source.read(65536)
      if not chunk:return
      total+=len(chunk)
      if total>24*1024*1024:return
      destination.write(chunk);await destination.drain()
    tasks=[asyncio.create_task(pump(reader,upstream)),asyncio.create_task(pump(up_reader,writer))]
    try:
     await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
    finally:
     for task in tasks:task.cancel()
     await asyncio.gather(*tasks,return_exceptions=True)
  except (Exception,asyncio.CancelledError):
   with contextlib.suppress(Exception):writer.write(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n');await writer.drain()
  finally:
   if upstream:upstream.close()
   writer.close()
