"""Bounded official search APIs, independent failover, and private configuration."""
import asyncio
import ipaddress
import json
from pathlib import Path
from runtime_paths import STATE
import re
import socket
import sqlite3
import time
from urllib.parse import parse_qsl, urlsplit, urlunsplit

import httpx
import html

ENDPOINT = 'https://mcp.exa.ai/mcp?tools=web_search_exa,web_fetch_exa'
DATABASE = (STATE / 'webui/search-provider.sqlite3')
MAX_RESPONSE = 3 * 1024 * 1024
NAMES = {'exa': 'Exa', 'tavily': 'Tavily', 'brave': 'Brave'}
KEY_FIELDS = {'exa': 'api_key', 'tavily': 'tavily_key', 'brave': 'brave_key'}
MESSAGES = {
    'disabled': 'Exa is disabled.',
    'limit': 'The local daily request limit for managed search providers has been reached.',
    'rate_limit': 'Exa is rate limiting requests; automatic retry is paused briefly.',
    'auth': 'Exa rejected access. Free access may be restricted, or the configured key needs replacing.',
    'network': 'Exa could not be reached.',
    'response': 'Exa returned an unreadable response.',
    'content': 'Exa did not return usable content for this request.',
}


class Unavailable(Exception):
    def __init__(self, code, name='exa', retry=0):
        self.code = code
        self.provider = name
        self.retry = retry
        super().__init__(MESSAGES[code].replace('Exa', NAMES.get(name, name)))


class Settings:
    def __init__(self, path=DATABASE):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS config(id INTEGER PRIMARY KEY, value TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS usage(day TEXT PRIMARY KEY, calls INTEGER, errors INTEGER)')
            db.execute('CREATE TABLE IF NOT EXISTS status(id INTEGER PRIMARY KEY, code TEXT, retry_after REAL, checked REAL)')
            db.execute('CREATE TABLE IF NOT EXISTS provider_usage(day TEXT, provider TEXT, calls INTEGER, errors INTEGER, PRIMARY KEY(day,provider))')
            db.execute('CREATE TABLE IF NOT EXISTS provider_status(provider TEXT PRIMARY KEY, code TEXT, retry_after REAL, checked REAL)')
            db.execute('INSERT OR IGNORE INTO config VALUES(1,?)', (json.dumps(
                {'mode': 'exa', 'api_key': '', 'daily_limit': 100, 'revision': 1}),))
            db.execute("INSERT OR IGNORE INTO status VALUES(1,'',0,0)")
            config = json.loads(db.execute('SELECT value FROM config WHERE id=1').fetchone()[0])
            for name in NAMES:
                db.execute("INSERT OR IGNORE INTO provider_status VALUES(?,'',0,0)", (name,))
            if config.get('schema', 1) < 2:
                db.execute("INSERT OR IGNORE INTO provider_usage SELECT day,'exa',calls,errors FROM usage")
                code,retry,checked = db.execute('SELECT code,retry_after,checked FROM status WHERE id=1').fetchone()
                db.execute("UPDATE provider_status SET code=?,retry_after=?,checked=? WHERE provider='exa'", (code,retry,checked))
                config['schema'] = 2
                db.execute('UPDATE config SET value=? WHERE id=1', (json.dumps(config),))
        self.path.chmod(0o600)

    def db(self):
        return sqlite3.connect(self.path, timeout=5)

    def read(self):
        with self.db() as db:
            return json.loads(db.execute('SELECT value FROM config WHERE id=1').fetchone()[0])

    def update(self, mode, daily_limit, api_key=None, clear_key=False, extra_keys=None, clear_provider=None):
        if mode not in (*NAMES, 'searxng') or not isinstance(daily_limit, int) or not 1 <= daily_limit <= 10000:
            raise ValueError('Choose a listed provider and a daily limit from 1 to 10,000.')
        if api_key is not None and (not isinstance(api_key, str) or not re.fullmatch(r'[A-Za-z0-9._-]{8,512}', api_key)):
            raise ValueError('The API key format is invalid.')
        if clear_key and api_key:
            raise ValueError('Choose either a replacement key or removal.')
        extra_keys = extra_keys or {}
        if any(name not in ('tavily', 'brave') or not isinstance(key, str) or not re.fullmatch(r'[A-Za-z0-9._-]{8,512}', key)
               for name, key in extra_keys.items()):
            raise ValueError('The API key format is invalid.')
        if clear_provider is not None and clear_provider not in NAMES:
            raise ValueError('Choose a listed provider.')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            config = json.loads(db.execute('SELECT value FROM config WHERE id=1').fetchone()[0])
            config.update(mode=mode, daily_limit=daily_limit, revision=config['revision'] + 1)
            if api_key is not None or clear_key:
                config['api_key'] = '' if clear_key else api_key
            for name, key in extra_keys.items():
                config[KEY_FIELDS[name]] = key
            if clear_provider:
                config[KEY_FIELDS[clear_provider]] = ''
            db.execute('UPDATE config SET value=? WHERE id=1', (json.dumps(config),))
            changed = list(extra_keys)
            if api_key is not None or clear_key: changed.append('exa')
            if clear_provider: changed.append(clear_provider)
            for name in changed:
                db.execute("UPDATE provider_status SET code='',retry_after=0 WHERE provider=?", (name,))
        return self.public()

    @staticmethod
    def day():
        return time.strftime('%Y-%m-%d', time.gmtime())

    def public(self):
        config = self.read()
        with self.db() as db:
            row = db.execute('SELECT calls,errors FROM usage WHERE day=?', (self.day(),)).fetchone()
            code, retry_after, checked = db.execute('SELECT code,retry_after,checked FROM status WHERE id=1').fetchone()
            providers = []
            for name, label in NAMES.items():
                counts = db.execute('SELECT calls,errors FROM provider_usage WHERE day=? AND provider=?', (self.day(),name)).fetchone()
                state = db.execute('SELECT code,retry_after,checked FROM provider_status WHERE provider=?', (name,)).fetchone()
                providers.append({'id': name, 'name': label, 'key_configured': bool(config.get(KEY_FIELDS[name])),
                    'available': name == 'exa' or bool(config.get(KEY_FIELDS[name])),
                    'calls_today': counts[0] if counts else 0, 'errors_today': counts[1] if counts else 0,
                    'last_error': MESSAGES.get(state[0], '').replace('Exa',label), 'retry_after':state[1], 'last_checked':state[2]})
        return {'mode': config['mode'], 'key_configured': bool(config['api_key']),
                'daily_limit': config['daily_limit'], 'calls_today': row[0] if row else 0,
                'errors_today': row[1] if row else 0, 'day_utc': self.day(), 'last_checked': checked,
                'last_error': MESSAGES.get(code, ''), 'retry_after': retry_after,
                'access': 'Personal API key' if config['api_key'] else 'Limited free access', 'providers':providers}

    def reserve(self, name='exa'):
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            config = json.loads(db.execute('SELECT value FROM config WHERE id=1').fetchone()[0])
            if config['mode'] == 'searxng' or name not in NAMES or (name != 'exa' and not config.get(KEY_FIELDS[name])):
                raise Unavailable('disabled',name)
            code, retry = db.execute('SELECT code,retry_after FROM provider_status WHERE provider=?', (name,)).fetchone()
            if retry > time.time():
                raise Unavailable(code,name)
            row = db.execute('SELECT calls FROM usage WHERE day=?', (self.day(),)).fetchone()
            if row and row[0] >= config['daily_limit']:
                raise Unavailable('limit',name)
            db.execute('INSERT INTO usage VALUES(?,1,0) ON CONFLICT(day) DO UPDATE SET calls=calls+1', (self.day(),))
            db.execute('INSERT INTO provider_usage VALUES(?,?,1,0) ON CONFLICT(day,provider) DO UPDATE SET calls=calls+1', (self.day(),name))
            db.execute('DELETE FROM usage WHERE day < ?',
                       (time.strftime('%Y-%m-%d', time.gmtime(time.time() - 90 * 86400)),))
            db.execute('DELETE FROM provider_usage WHERE day < ?',
                       (time.strftime('%Y-%m-%d', time.gmtime(time.time() - 90 * 86400)),))
        return config

    def record(self, code='', name='exa', retry_seconds=0):
        # Back off each provider independently. A blocked individual
        # page must not prevent unrelated searches or reads.
        delay = max({'rate_limit': 300, 'auth': 300, 'network': 30, 'response': 30}.get(code, 0), retry_seconds)
        with self.db() as db:
            db.execute('UPDATE status SET code=?,retry_after=?,checked=? WHERE id=1',
                       (code, time.time() + delay if delay else 0, time.time()))
            db.execute('UPDATE provider_status SET code=?,retry_after=?,checked=? WHERE provider=?',
                       (code, time.time() + delay if delay else 0, time.time(), name))
            if code:
                db.execute('UPDATE usage SET errors=errors+1 WHERE day=?', (self.day(),))
                db.execute('UPDATE provider_usage SET errors=errors+1 WHERE day=? AND provider=?', (self.day(),name))


_settings = None


def settings():
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings


def public_url(url):
    """Reject private addresses and credential-bearing URLs before any forwarding."""
    parts = urlsplit(url)
    if parts.scheme not in ('https', 'http') or not parts.hostname or parts.username or parts.password:
        raise ValueError('Managed reading accepts public HTTP(S) pages without credentials.')
    host = parts.hostname.lower().rstrip('.')
    if '.' not in host or host.endswith(('.local', '.localhost', '.internal', '.ts.net')) or host == 'localhost':
        raise ValueError('Private destinations cannot be sent to a web provider.')
    if parts.port not in (None, 80, 443):
        raise ValueError('Managed reading accepts standard public web ports only.')
    sensitive = {'token', 'access_token', 'api_key', 'apikey', 'key', 'auth', 'authorization',
                 'password', 'secret', 'signature', 'sig', 'x-amz-signature', 'x-goog-signature'}
    if any(key.lower() in sensitive for key, _ in parse_qsl(parts.query)):
        raise ValueError('Credential-bearing URLs cannot be sent to a web provider.')
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(host, parts.port or (443 if parts.scheme == 'https' else 80), type=socket.SOCK_STREAM)}
    except OSError:
        raise ValueError('The public page hostname could not be resolved.') from None
    if not addresses or any(not ipaddress.ip_address(addr).is_global for addr in addresses):
        raise ValueError('Private destinations cannot be sent to a web provider.')
    return urlunsplit((parts.scheme, parts.netloc, parts.path or '/', parts.query, ''))


def decode_rpc(raw, content_type, identifier):
    try:
        if 'text/event-stream' in content_type:
            candidates = []
            for event in raw.decode().replace('\r\n', '\n').split('\n\n'):
                lines = [line[5:].lstrip() for line in event.splitlines() if line.startswith('data:')]
                if lines:
                    candidates.append(json.loads('\n'.join(lines)))
        else:
            candidates = [json.loads(raw)]
        value = next(v for v in candidates if isinstance(v, dict) and v.get('id') == identifier)
    except (ValueError, StopIteration, UnicodeError):
        raise Unavailable('response') from None
    if value.get('error'):
        # Do not echo provider errors: they can contain request data or credentials.
        raise Unavailable('response')
    result = value.get('result')
    if not isinstance(result, dict):
        raise Unavailable('response')
    if result.get('isError'):
        texts = ' '.join(x.get('text', '') for x in result.get('content', []) if x.get('type') == 'text').lower()
        code = 'rate_limit' if any(s in texts for s in ('rate limit', 'quota', 'credits', '429')) else 'content'
        raise Unavailable(code)
    return result


async def rpc(client, identifier, method, params=None):
    payload = {'jsonrpc': '2.0', 'method': method}
    if identifier is not None:
        payload['id'] = identifier
    if params is not None:
        payload['params'] = params
    async with client.stream('POST', ENDPOINT, json=payload) as response:
        if response.status_code in (401, 403):
            raise Unavailable('auth')
        if response.status_code in (402, 429):
            raise Unavailable('rate_limit',retry=retry_seconds(response.headers.get('Retry-After')))
        if response.status_code >= 400:
            raise Unavailable('network')
        raw = bytearray()
        async for part in response.aiter_bytes():
            raw.extend(part)
            if len(raw) > MAX_RESPONSE:
                raise Unavailable('response')
        if identifier is None:
            return {}, response.headers
        return decode_rpc(bytes(raw), response.headers.get('content-type', ''), identifier), response.headers


async def call(name, arguments):
    if name not in ('web_search_exa', 'web_fetch_exa'):
        raise ValueError('Unsupported provider operation.')
    config = await asyncio.to_thread(settings().reserve)
    headers = {'Accept': 'application/json, text/event-stream'}
    if config['api_key']:
        headers['x-api-key'] = config['api_key']
    try:
        async with asyncio.timeout(35):
            async with httpx.AsyncClient(timeout=40, trust_env=False, follow_redirects=False,
                    transport=httpx.AsyncHTTPTransport(local_address='0.0.0.0'), headers=headers) as client:
                result, received = await rpc(client, 1, 'initialize', {'protocolVersion': '2025-03-26',
                    'capabilities': {}, 'clientInfo': {'name': 'localGPT', 'version': '1.0'}})
                if received.get('mcp-session-id'):
                    client.headers['Mcp-Session-Id'] = received['mcp-session-id']
                client.headers['MCP-Protocol-Version'] = result.get('protocolVersion', '2025-03-26')
                await rpc(client, None, 'notifications/initialized')
                result, _ = await rpc(client, 2, 'tools/call', {'name': name, 'arguments': arguments})
        text = '\n\n'.join(b['text'] for b in result.get('content', []) if b.get('type') == 'text' and isinstance(b.get('text'), str))
        if not text.strip():
            raise Unavailable('content')
        await asyncio.to_thread(settings().record)
        return text
    except (httpx.HTTPError, TimeoutError):
        await asyncio.to_thread(settings().record, 'network')
        raise Unavailable('network') from None
    except Unavailable as error:
        await asyncio.to_thread(settings().record, error.code, 'exa', error.retry)
        raise


def parse_search(text, limit):
    marker = re.compile(r'^Title: ([^\n]+)\nURL: (https?://[^\s]+)\nPublished: ([^\n]*)\nAuthor: [^\n]*\nHighlights:\n', re.MULTILINE)
    matches = list(marker.finditer(text))
    rows = []
    seen = set()
    for index, match in enumerate(matches):
        url = match[2]
        parts = urlsplit(url)
        if not parts.hostname or parts.username or parts.password or url in seen:
            continue
        seen.add(url)
        excerpt = text[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(text)].strip()
        rows.append({'title': match[1][:500], 'url': url, 'excerpt': excerpt[:6000], 'engines': ['exa'],
                     'evidence_kind': 'provider excerpts', 'published_at': None if match[3] == 'N/A' else match[3]})
        if len(rows) >= limit:
            break
    if not rows:
        raise Unavailable('content')
    return rows


async def exa_search(query, count=12):
    text = await call('web_search_exa', {'query': query[:500], 'numResults': max(1, min(20, count)),
        'objective': 'Find relevant primary sources and official documentation where available. Return source URLs and literal excerpts; do not generate an answer.'})
    try:
        return parse_search(text, count)
    except Unavailable as error:
        await asyncio.to_thread(settings().record, error.code)
        raise


def parse_fetch(text, requested):
    header, separator, body = text.partition('\n\n')
    found = re.search(r'^URL: (https?://\S+)\s*$', header, re.MULTILINE)
    if not separator or not found or found[1].rstrip('/') != requested.rstrip('/') or len(body.strip()) < 50:
        raise Unavailable('content')
    title = header.splitlines()[0].lstrip('# ').strip()
    return {'url': found[1], 'title': title[:500], 'text': body[:200000]}


async def exa_fetch(target):
    text = await call('web_fetch_exa', {'urls': [target], 'maxCharacters': 200000})
    try:
        result = parse_fetch(text, target)
    except Unavailable as error:
        await asyncio.to_thread(settings().record, error.code)
        raise
    # Apply the same challenge-page rejection as the direct reader.
    from .source_status import require_document
    require_document(result['text'], target)
    result['provider'] = 'exa'
    return result


def retry_seconds(value):
    from email.utils import parsedate_to_datetime
    try:
        return max(0, float(value))
    except (ValueError, TypeError):
        try: return max(0, parsedate_to_datetime(value).timestamp() - time.time())
        except (ValueError, TypeError, OverflowError): return 0


async def rest(name, operation, payload):
    """Fixed official hosts; credentials stay in headers and errors are sanitized."""
    routes = {('tavily','search'): 'https://api.tavily.com/search',
              ('tavily','extract'): 'https://api.tavily.com/extract',
              ('brave','search'): 'https://api.search.brave.com/res/v1/web/search'}
    endpoint = routes[(name,operation)]
    config = await asyncio.to_thread(settings().reserve, name)
    key = config[KEY_FIELDS[name]]
    headers = {'Accept':'application/json'}
    headers.update({'Authorization':'Bearer '+key} if name == 'tavily' else {'X-Subscription-Token':key})
    retry = 0
    try:
        async with asyncio.timeout(25):
            async with httpx.AsyncClient(timeout=25,trust_env=False,follow_redirects=False,headers=headers) as client:
                async with client.stream('POST',endpoint,json=payload) as response:
                    retry = retry_seconds(response.headers.get('Retry-After'))
                    if response.status_code in (401,403): raise Unavailable('auth',name)
                    if response.status_code in (402,429,432,433): raise Unavailable('rate_limit',name)
                    if response.status_code >= 300: raise Unavailable('network',name)
                    raw = bytearray()
                    async for part in response.aiter_bytes():
                        raw.extend(part)
                        if len(raw) > MAX_RESPONSE: raise Unavailable('response',name)
                    try: data = json.loads(raw)
                    except (ValueError,UnicodeError): raise Unavailable('response',name) from None
                    if not isinstance(data,dict): raise Unavailable('response',name)
        await asyncio.to_thread(settings().record,'',name)
        return data
    except (httpx.HTTPError,TimeoutError):
        await asyncio.to_thread(settings().record,'network',name)
        raise Unavailable('network',name) from None
    except Unavailable as error:
        await asyncio.to_thread(settings().record,error.code,name,retry)
        raise


def clean(value, size=6000):
    return html.unescape(re.sub(r'<[^>]+>', '', value))[:size] if isinstance(value,str) else ''


def rest_results(data, name, count):
    web = data.get('web') or {}
    if name == 'brave' and not isinstance(web,dict): raise Unavailable('response',name)
    candidates = data.get('results',[]) if name == 'tavily' else web.get('results',[])
    rows=[];seen=set()
    if not isinstance(candidates,list): raise Unavailable('response',name)
    for row in candidates:
        if not isinstance(row,dict) or not isinstance(row.get('url'),str): continue
        try: parts = urlsplit(row['url'])
        except ValueError: continue
        if parts.scheme not in ('http','https') or not parts.hostname or parts.username or parts.password or row['url'] in seen: continue
        seen.add(row['url'])
        snippet = clean(row.get('content') if name == 'tavily' else row.get('description'))
        extra = row.get('extra_snippets',[])
        if name == 'brave' and isinstance(extra,list): snippet = '\n'.join([snippet,*[clean(x) for x in extra[:5]]])[:6000]
        rows.append({'url':row['url'],'title':clean(row.get('title'),500),'excerpt':snippet,
                     'engines':[name],'evidence_kind':'provider excerpts'})
        if len(rows) >= count: break
    if not rows: raise Unavailable('content',name)
    return rows


async def search_one(name, query, count=12):
    if name == 'exa': return await exa_search(query,count)
    payload = ({'query':query[:500], 'max_results':max(1,min(20,count)), 'search_depth':'basic',
                'include_answer':False,'include_raw_content':False,'include_images':False,'auto_parameters':False}
               if name == 'tavily' else {'q':query[:400], 'count':max(1,min(20,count)), 'extra_snippets':True})
    data = await rest(name,'search',payload)
    try: return rest_results(data,name,count)
    except Unavailable as error:
        await asyncio.to_thread(settings().record,error.code,name)
        raise


async def fetch_one(name, target):
    if name == 'exa': return await exa_fetch(target)
    data = await rest('tavily','extract',{'urls':[target],'extract_depth':'basic','format':'markdown','include_images':False})
    from .source_status import require_document
    rows = data.get('results')
    for row in rows if isinstance(rows,list) else []:
        if isinstance(row,dict) and isinstance(row.get('url'),str) and row['url'].rstrip('/') == target.rstrip('/') and isinstance(row.get('raw_content'),str) and len(row['raw_content'].strip()) >= 50:
            require_document(row['raw_content'],target)
            return {'url':target,'title':clean(row.get('title'),500) or target,'text':row['raw_content'][:200000],'provider':'tavily'}
    await asyncio.to_thread(settings().record,'content','tavily')
    raise Unavailable('content','tavily')


def order(config, reading=False):
    if config['mode'] == 'searxng': return []
    choices = dict.fromkeys([config['mode'],'exa','tavily','brave'])
    return [name for name in choices if (name == 'exa' or config.get(KEY_FIELDS[name])) and (not reading or name != 'brave')]


async def search(query, count=12):
    config = await asyncio.to_thread(settings().read)
    error = Unavailable('disabled')
    # Leave time for the legacy engines within the gateway's 90-second deadline.
    try:
        async with asyncio.timeout(60):
            for name in order(config):
                try: return await search_one(name,query,count)
                except Unavailable as failure:
                    error = failure
                    if failure.code == 'limit': break
    except TimeoutError:
        await asyncio.to_thread(settings().record,'network',name)
        raise Unavailable('network',name) from None
    raise error


async def fetch(url):
    target = await asyncio.to_thread(public_url,url)
    config = await asyncio.to_thread(settings().read)
    from .source_status import BrowserChallenge
    error = Unavailable('disabled')
    try:
        async with asyncio.timeout(60):
            for name in order(config,reading=True):
                try: return await fetch_one(name,target)
                except BrowserChallenge:
                    await asyncio.to_thread(settings().record,'content',name)
                    error = Unavailable('content',name)
                except Unavailable as failure:
                    error = failure
                    if failure.code == 'limit': break
    except TimeoutError:
        await asyncio.to_thread(settings().record,'network',name)
        raise Unavailable('network',name) from None
    raise error
