"""Public web evidence with persistent, owner-scoped caching and citations."""
import asyncio,io,json,re,time
from . import store,extraction,source_status
from . import search_provider, discovery_rank
SEARCH_CACHE_VERSION=7  # Sanitized, deduplicated leads with measured request depth.
_blocked_origins={}


def retrieval_notice(source):
 metadata=json.loads(source.get('headers') or '{}')
 provider=metadata.get('retrieval_provider')
 if provider in ('exa','tavily'):
  source['retrieval_notice']='Retrieved through '+provider.capitalize()+'. Its content may be cached or partial; the original fetch time and completeness were not supplied. Cite only the returned text.'
 return source


async def fetch(owner,url,reason='read',fresh=False):
 import aiohttp
 url=store.canonical(url)
 config=await asyncio.to_thread(search_provider.settings().read)
 old=store.cached(owner,url)
 if old and not fresh and old['expires']>time.time() and json.loads(old['headers']).get('retrieval_provider') in ('exa','tavily'):
  return retrieval_notice({**store.read_revision(owner,old['id']),'cache':'hit'})
 enabled=config['mode']!='searxng'
 origin=source_status.origin(url)
 now=time.time()
 for key,expiry in list(_blocked_origins.items()):
  if expiry<=now:_blocked_origins.pop(key,None)
 if not enabled or origin not in _blocked_origins:
  try:return retrieval_notice(await _direct_fetch(owner,url,reason,fresh,managed=enabled))
  except (source_status.BrowserChallenge,aiohttp.ClientResponseError,aiohttp.ClientConnectionError,asyncio.TimeoutError) as error:
   if isinstance(error,aiohttp.ClientResponseError) and error.status not in (403,429,503):raise
   if not enabled:raise
   if len(_blocked_origins)>=128:_blocked_origins.pop(next(iter(_blocked_origins)))
   _blocked_origins[origin]=time.time()+300
 try:
  result=await search_provider.fetch(url)
 except search_provider.Unavailable as error:
  raise ValueError('Direct reading was blocked or unavailable. '+str(error)+' Try a different source or local Wikipedia; no source text was retrieved.') from None
 metadata={'content-type':'text/markdown','extractor_version':extraction.VERSION,'retrieval_provider':result['provider'],
           'provider_fetch_time':'not supplied','content_scope':'provider extraction; may be cached or partial',
           'direct_reader':'blocked or unavailable'}
 saved=store.save_source(owner,url,result['url'],result['title'],result['text'],metadata,3600,url)
 return retrieval_notice({**store.read_revision(owner,saved['id']),'cache':'managed fetch'})

async def _direct_fetch(owner,url,reason='read',fresh=False,*,managed=False):
 from open_webui.retrieval.web.utils import get_ssrf_safe_session
 from bs4 import BeautifulSoup
 import aiohttp
 original_url=url;url=store.canonical(url);old=store.cached(owner,url)
 compatible=bool(old and json.loads(old['headers']).get('extractor_version')==extraction.VERSION)
 if old and (reason=='deeper' or (compatible and old['expires']>time.time())) and not fresh:
  cached=store.read_revision(owner,old['id'])
  source_status.require_document(cached['text'],cached.get('final_url') or url)
  return {**cached, 'cache':'hit'}
 headers={'User-Agent':'localGPT Research/1.0','Accept':'text/html,text/plain,application/pdf','Accept-Encoding':'identity'}
 if compatible and 'no-store' not in json.loads(old['headers']).get('cache-control',''):
  if old['etag']:headers['If-None-Match']=old['etag']
  if old['modified']:headers['If-Modified-Since']=old['modified']
 async with get_ssrf_safe_session(trust_env=False,store_cookies=False) as session:
  async with session.get(url,headers=headers,timeout=aiohttp.ClientTimeout(total=20 if managed else 45),max_redirects=5,auto_decompress=False) as r:
   if r.headers.get('Content-Encoding','identity').lower() not in ('','identity'):raise ValueError('Compressed transfer not accepted.')
   if int(r.headers.get('Content-Length','0'))>10*1024*1024:raise ValueError('Source exceeds extraction size limit.')
   h={k.lower():v for k,v in r.headers.items() if k.lower() in ('etag','last-modified','cache-control','content-type','expires')}
   ttl=3600 if reason=='current' else 86400
   age=re.search(r'max-age=(\d+)',h.get('cache-control',''))
   if age:ttl=min(ttl,int(age[1]))
   if 'no-cache' in h.get('cache-control',''):ttl=0
   if r.status==304 and old and compatible:
    source_status.require_document(store.read_revision(owner,old['id'])['text'],url)
    with store.db() as c:c.execute('UPDATE revisions SET checked=?,expires=? WHERE id=?',(time.time(),time.time()+ttl,old['id']))
    return {**store.read_revision(owner,old['id']),'cache':'revalidated'}
   r.raise_for_status();raw=bytearray()
   async for part in r.content.iter_chunked(65536):
    raw.extend(part)
    if len(raw)>10*1024*1024:raise ValueError('Source exceeds the 10 MiB extraction limit.')
   final=str(r.url);ctype=h.get('content-type','');title=final
 if 'pdf' in ctype or bytes(raw[:4])==b'%PDF':
  from .extraction import pdf_text
  pdf_title,text=await asyncio.to_thread(pdf_text,raw)
  if pdf_title.strip():title=pdf_title.strip()
 elif (ctype.split(';',1)[0].strip().lower().startswith('text/') and 'html' not in ctype.lower()) or ctype.split(';',1)[0].strip().lower()=='application/json':
  # Plain text, source code, Markdown, CSV and JSON are already evidence text.
  # An HTML parser would discard literal <tags> and can change code/data layout.
  from email.message import Message
  media=Message();media['content-type']=ctype
  encoding=media.get_content_charset() or 'utf-8-sig'
  try:text=bytes(raw).decode(encoding)
  except (UnicodeError,LookupError) as exc:raise ValueError('Source text encoding could not be decoded without data loss.') from exc
 elif 'html' in ctype.lower() or not ctype:
  soup=BeautifulSoup(bytes(raw),'html.parser')
  if soup.title:title=soup.title.get_text(' ',strip=True)
  for field,keys in {'published_at':['article:published_time','datePublished','date'], 'updated_at':['article:modified_time','dateModified','last-modified']}.items():
   for key in keys:
    tag=soup.find('meta',attrs={'property':key}) or soup.find('meta',attrs={'name':key})
    if tag and tag.get('content'):h[field]=tag['content'][:200];break
  from .extraction import html_document
  extracted_title,text,links=html_document(bytes(raw),final)
  h['discovered_links']=links
  if extracted_title:title=extracted_title
 else:raise ValueError('Source type is not supported; use a public HTML, text or PDF document.')
 if not text.strip():raise ValueError('No readable source text was returned.')
 source_status.require_document(text,final,r.status)
 if len(text)>2_000_000:raise ValueError('Source text exceeds the extraction limit; no incomplete snapshot was saved.')
 # The user-requested extracted evidence archive is separate from HTTP response caching.
 # No-store pages are always fetched anew; their historical evidence remains explicitly readable.
 if 'no-store' in h.get('cache-control',''):ttl=0
 h['extractor_version']=extraction.VERSION
 saved=store.save_source(owner,url,final,title,text,h,ttl,original_url)
 return {**store.read_revision(owner,saved['id']),'cache':'updated' if old else 'miss'}

def _cached_pool(owner, key, profile, depth):
    with store.db() as db:
        row = db.execute('SELECT result,created FROM searches WHERE owner=? AND query=?', (owner, key)).fetchone()
    if not row:
        return None
    try:
        saved = json.loads(row['result'])
        if (not isinstance(saved, dict) or saved.get('version') != SEARCH_CACHE_VERSION
                or saved.get('profile') != profile or type(saved.get('depth')) is not int
                or saved['depth'] < depth):
            return None
        health = saved['health']
        if not isinstance(health, dict) or not isinstance(health.get('unresponsive_engines'), list):
            return None
        ttl = 120 if health['fallback'] or health['unresponsive_engines'] else 3600
        if not 0 <= time.time() - row['created'] < ttl:
            return None
        pool, invalid, duplicates = discovery_rank.normalize(saved['results'])
        if pool and not invalid and not duplicates and len(pool) == health['returned_results']:
            return pool, health
    except (ValueError, KeyError, TypeError, RecursionError, OverflowError):
        pass  # Corrupt or incomplete cache entries should not block live discovery.
    return None


def _save_pool(owner, key, profile, depth, pool, health):
    data = json.dumps(dict(version=SEARCH_CACHE_VERSION, profile=profile, depth=depth, results=pool, health=health))
    with store.db() as db:
        db.execute('INSERT OR REPLACE INTO searches VALUES(?,?,?,?)', (owner, key, data, time.time()))


async def _searxng(query):
    import httpx
    # Keep the existing loopback-only fallback inside the gateway deadline.
    async with asyncio.timeout(20):
        async with httpx.AsyncClient(timeout=20, trust_env=False, follow_redirects=False) as client:
            async with client.stream('GET', 'http://127.0.0.1:18023/search', params={'q':query, 'format':'json'}) as r:
                r.raise_for_status()
                raw = bytearray()
                async for part in r.aiter_bytes(chunk_size=65536):
                    raw.extend(part)
                    if len(raw) > search_provider.MAX_RESPONSE:
                        raise ValueError('Search response too large.')
    return json.loads(raw)


def _failures(items):
    # Raw engine errors can contain private queries, endpoints or request headers.
    result = []
    for item in items[:32] if isinstance(items, list) else ():
        if not isinstance(item, list) or not item:
            continue
        name = discovery_rank.engine(item[0])
        if name:
            result.append([name, 'Engine unresponsive.'])
    return result


async def _discover(query, mode, depth, *, tolerate_outage):
    import httpx
    failures = []
    pool = []
    rejected = duplicates = 0
    faults = (httpx.HTTPError, TimeoutError, ValueError, TypeError, KeyError,
              AttributeError, IndexError, RecursionError, OverflowError)
    if mode != 'searxng':
        try:
            rows = await search_provider.search(query, depth)
            pool, rejected, duplicates = discovery_rank.normalize(rows)
            if not pool:
                failures.append([mode, 'No usable results.'])
        except search_provider.Unavailable as error:
            # Only the provider's fixed public message is propagated.
            name = error.provider if error.provider in search_provider.NAMES else mode
            failures.append([name, search_provider.MESSAGES[error.code].replace('Exa', search_provider.NAMES[name])])
        except faults:
            failures.append([mode, 'Provider response unavailable.'])
    fallback = mode != 'searxng' and not pool
    if not pool:
        try:
            data = await _searxng(query)
            if not isinstance(data, dict) or not isinstance(data.get('results'), list):
                raise ValueError('Malformed engine response.')
            pool, skipped, repeated = discovery_rank.normalize(data['results'])
            rejected += skipped
            duplicates += repeated
            failures.extend(_failures(data.get('unresponsive_engines')))
        except faults:
            failures.append(['searxng', 'Local search unavailable.'])
            if not tolerate_outage:
                # The public search bridge maps an outage to HTTP 502.
                raise ValueError('Search providers unavailable.') from None
        depth = 80
    names = sorted({e for row in pool for e in row['engines']})
    health = dict(returned_results=len(pool), unresponsive_engines=failures, providers=names,
                  fallback=fallback or (mode != 'searxng' and mode not in names),
                  rejected_results=rejected, duplicate_results=duplicates)
    return pool, health, depth


async def search(owner, query, fresh=False, count=12, *, research=False, exclude=()):
    """Cache sanitized public leads per owner, before private job-specific exclusions."""
    count = max(1, min(20, int(count)))
    depth = 20 if research else max(5, count)
    key = ' '.join(query.casefold().split())
    archived = await asyncio.to_thread(store.search_archive, owner, query)
    config = await asyncio.to_thread(search_provider.settings().read)
    profile = config['mode'] + ':' + str(config['revision'])
    saved = None if fresh else await asyncio.to_thread(_cached_pool, owner, key, profile, depth)
    if saved is not None:
        pool, health = saved
    else:
        pool, health, fetched = await _discover(query, config['mode'], depth, tolerate_outage=research)
        # A failed refresh must not replace a valid earlier snapshot with an empty list.
        if pool:
            await asyncio.to_thread(_save_pool, owner, key, profile, fetched, pool, health)
    live = await asyncio.to_thread(discovery_rank.rank, pool, query, count, exclude, compact=research)
    return {'archived_sources':archived, 'web_results':live, 'search_cache_hit':saved is not None,
            'search_health':health,
            'notice':'Search snippets are discovery leads, not verified evidence. Provider failures or empty results do not establish that no sources exist. Archived entries are public-source evidence, not findings from unattached libraries. Check fetched dates for freshness.'}
