"""Bounded recovery of browser challenges through configured public-source APIs.

The browser remains blocked. Recovered excerpts/text are separate evidence, never
proof that a CAPTCHA was solved or a page was read in the browser.
"""
import asyncio
import time

TTL = 300
FAILURE_TTL = 30
PROVIDER_TIMEOUT = 6
TOTAL_TIMEOUT = 13
MAX_CACHE = 128
_cache = {}
_locks = {}


def prune():
    now = time.monotonic()
    for key, (expires, _) in list(_cache.items()):
        if expires <= now:
            _cache.pop(key, None)
    while len(_cache) > MAX_CACHE:
        _cache.pop(next(iter(_cache)))


def view(value, offset, cached):
    result = {**value, 'cache_hit': cached}
    if value.get('status') == 'recovered' and value['kind'] == 'page':
        content = value['text']
        result.update(text=content[offset:offset + 16000], offset=offset,
                      total_chars=len(content),
                      next_offset=offset + 16000 if len(content) > offset + 16000 else None)
    return result


async def recover(blocked, data, owner, provider):
    """Use only the original query/URL captured by the browser service."""
    if not blocked.get('blocked'):
        return blocked
    result = dict(blocked)
    if not data.recover or not blocked.get('recovery_allowed', True):
        result['recovery'] = {'status': 'disabled', 'retryable': False,
                              'notice': 'Automatic provider recovery is disabled for this request or in browser settings.'}
        return result
    context = blocked.get('recovery_context') or {}
    kind = context.get('kind')
    target = context.get('query' if kind == 'search' else 'url', '')
    if kind not in ('search', 'page') or not isinstance(target, str) or not target.strip():
        result['recovery'] = {'status': 'unavailable', 'retryable': False,
                              'notice': 'No original public query or source URL is available. Use search_web or open an explicit source URL.'}
        return result
    config = await asyncio.to_thread(provider.settings().read)
    key = (owner, data.session, kind, target, config['revision'])
    prune()
    # Serialize identical recoveries without holding the browser's global lock.
    lock = _locks.setdefault(key, asyncio.Lock())
    try:
        async with lock:
            prune()
            cached = key in _cache
            if cached:
                value = _cache[key][1]
            else:
                value = await retrieve(kind, target, config, provider)
                _cache[key] = (time.monotonic() + (TTL if value['status'] == 'recovered' else FAILURE_TTL), value)
                prune()
            result['recovery'] = view(value, data.offset, cached)
    finally:
        # A waiter retains its lock reference; cached results avoid another call.
        if not lock.locked():
            _locks.pop(key, None)
    result['notice'] = ('The browser still requires verification. ' + result['recovery']['notice'])
    return result


async def retrieve(kind, target, config, provider):
    attempts = []
    unavailable = {'status': 'unavailable', 'kind': kind, 'retryable': False,
                   'attempts': attempts,
                   'notice': 'No usable replacement was retrieved. Use another source or complete verification in a normal browser; do not repeat this blocked request unchanged.'}
    choices = provider.order(config, reading=kind == 'page')[:2]
    if not choices:
        return {**unavailable, 'status': 'disabled',
                'notice': 'Managed search providers are disabled. Use another public source.'}
    try:
        async with asyncio.timeout(TOTAL_TIMEOUT):
            if kind == 'page':
                # Never send challenge redirect URLs, private URLs or credentials.
                target = await asyncio.to_thread(provider.public_url, target)
            for name in choices:
                try:
                    async with asyncio.timeout(PROVIDER_TIMEOUT):
                        payload = (await provider.search_one(name, target, 6) if kind == 'search'
                                   else await provider.fetch_one(name, target))
                    if kind == 'search':
                        if not payload:
                            raise provider.Unavailable('content', name)
                        value = {'status': 'recovered', 'kind': kind, 'provider': name,
                                 'query': target, 'results': payload,
                                 'notice': 'Search results recovered through ' + provider.NAMES[name] + '. These are discovery snippets, not verified page contents. Use open with a result URL or read_web; browser follow numbers do not refer to these results.'}
                    else:
                        from .browser_challenges import identify
                        if identify(payload['text'], payload['url']):
                            raise provider.Unavailable('content', name)
                        value = {'status': 'recovered', 'kind': kind, 'provider': name,
                                 'url': payload['url'], 'title': payload['title'], 'text': payload['text'],
                                 'notice': 'Page text recovered through ' + provider.NAMES[name] + '. It may be cached or incomplete; its original fetch time was not supplied. Cite only the returned text. Use read with next_offset for more; the browser itself remains on the challenge page.'}
                    attempts.append({'provider': name, 'status': 'recovered'})
                    return {**value, 'attempts': attempts, 'retryable': False}
                except provider.Unavailable as error:
                    attempts.append({'provider': name, 'status': error.code})
                    if error.code == 'limit':
                        break
                except TimeoutError:
                    attempts.append({'provider': name, 'status': 'timeout'})
                except Exception:
                    # Do not echo provider exceptions, which may contain secrets.
                    attempts.append({'provider': name, 'status': 'unavailable'})
    except TimeoutError:
        unavailable['deadline_reached'] = True
    except (ValueError, OSError):
        unavailable['notice'] = 'The original URL is not an allowed public destination; no provider request was sent.'
    return unavailable


def forget(owner, session):
    for key in list(_cache):
        if key[:2] == (owner, session):
            _cache.pop(key, None)
