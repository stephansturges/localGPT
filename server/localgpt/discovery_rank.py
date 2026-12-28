"""Deterministic discovery leads. No DNS, network, model calls or evidence claims."""
from collections import Counter
import ipaddress
import math
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlsplit, urlunsplit

from . import store
from .passages import terms


# Keep content-bearing parameters (e.g. id, page, lang, ref, version). Strip
# advertising click IDs and newsletter trackers, not arbitrary query fields.
_TRACKING = frozenset('''fbclid gclid dclid msclkid msockid gbraid wbraid yclid
    twclid ttclid igshid mc_cid mc_eid _ga _gl _hsenc _hsmi vero_id
    srsltid li_fat_id'''.split())
_PRIVATE = frozenset('''token access_token refresh_token api_key apikey key auth
    authorization password secret signature sig x-amz-signature x-goog-signature
    x-amz-credential x-goog-credential x-amz-security-token'''.split())
_HOST = re.compile(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?')
_SITE = re.compile(r'(?<!\S)site:([a-z0-9.-]+)', re.I)


def clean_url(raw):
    """Apply cheap discovery checks. The reader still enforces network policy."""
    if not isinstance(raw, str) or not raw or len(raw) > 4000 or re.search(r'[\s\\\x00-\x1f\x7f]', raw):
        raise ValueError('Malformed search result URL.')
    raw.encode('utf-8')
    parts = urlsplit(raw)
    if '@' in parts.netloc or not parts.hostname or parts.port not in (None, 80, 443):
        raise ValueError('Invalid search destination.')
    host = parts.hostname.rstrip('.').encode('idna').decode('ascii').lower()
    if (not _HOST.fullmatch(host) or host.endswith(('.local', '.internal', '.localhost', '.ts.net'))
            or re.fullmatch(r'[0-9.]+', host) and not ipaddress.ip_address(host).is_global):
        raise ValueError('Invalid search host.')
    pairs = parse_qsl(parts.query, keep_blank_values=True, max_num_fields=128)
    if any(k.lower() in _PRIVATE for k, _ in pairs):
        raise ValueError('Private URL parameters.')
    query = urlencode([(k, v) for k, v in pairs if k.lower() not in _TRACKING])
    return store.canonical(urlunsplit((parts.scheme, parts.netloc, parts.path, query, '')))


def _key(url):
    p = urlsplit(url)
    # This is a comparison key only. Never fetch a reconstructed host, protocol
    # or path. Preserve the order of repeated keys such as sort=...&sort=....
    host = p.hostname.rstrip('.').encode('idna').decode('ascii').lower().removeprefix('www.')
    values = tuple(sorted(parse_qsl(p.query, keep_blank_values=True), key=lambda kv: kv[0]))
    return host, p.port, p.path.rstrip('/'), values


def identity(url):
    return _key(clean_url(url))


def _text(value, size):
    if not isinstance(value, str):
        return ''
    return value[:size].replace('\x00', '').encode('utf-8', 'replace').decode().strip()


def engine(value):
    name = _text(value, 64)
    return name if re.fullmatch(r'[\w .()+/-]{1,48}', name) else ''


def normalize(rows):
    """Validate before caching or ranking, keeping one literal row per URL."""
    unique = {}
    rejected = duplicates = 0
    for raw in rows[:80] if isinstance(rows, list) else ():
        if not isinstance(raw, dict):
            rejected += 1
            continue
        try:
            url = clean_url(raw.get('url'))
            key = _key(url)
        except (ValueError, TypeError, OverflowError):
            rejected += 1
            continue
        title = _text(raw.get('title'), 500)
        excerpt = _text(raw.get('excerpt'), 6000) or _text(raw.get('content'), 6000)
        if not title and not excerpt:
            rejected += 1
            continue
        engines = raw.get('engines') or raw.get('engine') or []
        if not isinstance(engines, list):
            engines = [engines]
        names = list(dict.fromkeys(name for value in engines[:16] if (name := engine(value))))
        row = dict(url=url, title=title, excerpt=excerpt, engines=names)
        if raw.get('evidence_kind') == 'provider excerpts':
            row['evidence_kind'] = 'provider excerpts'
        if 'published_at' in raw:
            row['published_at'] = _text(raw['published_at'], 100) or None
        if key in unique:
            duplicates += 1
            old = unique[key]
            names = list(dict.fromkeys(old['engines'] + names))[:16]
            # Do not splice a snippet, date or title from one result into another.
            if (old['url'].startswith('https:'), bool(old['excerpt']), bool(old['title'])) >= (
                    url.startswith('https:'), bool(excerpt), bool(title)):
                row = old
            row['engines'] = names
        unique[key] = row
    return list(unique.values()), rejected, duplicates


def _window(row, weights):
    """Keep long job prompts compact without stitching or inventing a snippet."""
    excerpt = row['excerpt']
    if len(excerpt) <= 1000:
        return row
    def score(start):
        hits = set(terms(excerpt[start:start + 1000]))
        return sum(weight for term, weight in weights.items() if term in hits)
    last = len(excerpt) - 1000
    start = max([*range(0, last, 500), last], key=score)
    return {**row, 'excerpt':excerpt[start:start + 1000], 'excerpt_offset':start, 'excerpt_truncated':True}


def rank(rows, query, limit, exclude=(), *, compact=False):
    """Fuse provider order with distinct query terms and a soft repeat penalty."""
    blocked = set()
    for url in exclude or ():
        try:
            blocked.add(identity(url))
        except (TypeError, ValueError, OverflowError):
            continue
    sites = [s.lower().removeprefix('www.') for s in _SITE.findall(query)]
    text = _SITE.sub('', query).casefold()
    phrases = re.findall(r'"([^"]{2,120})"', text)
    # Dotted versions and compound identifiers often dissolve into common
    # individual tokens. Preserve literal matches and respect word boundaries.
    phrases += re.findall(r'\b[^\W_]+(?:[./_-][^\W_]+)+\b', text)
    literals = [re.compile(r'(?<!\w)' + re.escape(p) + r'(?!\w)') for p in dict.fromkeys(phrases[:12])]
    wanted = set(terms(text))
    documents = []
    df = Counter()
    for i, row in enumerate(rows):
        key = _key(row['url'])
        if key in blocked:
            continue
        host = key[0]
        address = host + ' ' + unquote(key[2])
        title, snippet = row['title'], row['excerpt']
        heading = wanted.intersection(terms(title))
        body = wanted.intersection(terms(snippet))
        slug = wanted.intersection(terms(address))
        matched = heading | body | slug
        df.update(matched)
        literal = (title + '\n' + snippet + '\n' + address).casefold()
        exact = sum(bool(pattern.search(literal)) for pattern in literals)
        headline = ' '.join(title.casefold().split())
        documents.append((i, host, heading, body, matched, exact, headline))

    weights = {word: 1 + math.log((len(documents) + 1) / (df[word] + 1)) for word in sorted(wanted) if df[word]}
    total = sum(weights.values()) or 1
    scored = []
    for i, host, title, body, matched, exact, headline in documents:
        coverage = sum(w * (1 if term in title else .78 if term in body else .35)
                       for term, w in weights.items() if term in matched) / total
        # A rank prior keeps the semantic provider useful when the wording
        # differs. No provider gets guaranteed slots ahead of stronger leads.
        score = coverage + .32 / (1 + i * .24) + .36 * exact / max(1, len(literals))
        if sites and any(host == site or host.endswith('.' + site) for site in sites):
            score += .85
        scored.append((score, i, host, headline))

    hosts, headlines = Counter(), set()
    selected = []
    while scored and len(selected) < limit:
        def priority(item):
            score, i, host, headline = item
            # Repeats lose a fraction, never a fixed quota. A good second
            # paper from one host still beats an unrelated result elsewhere.
            diversity = 1 + min(3, hosts[host]) * (.10 if sites else .42)
            syndicated = 1.65 if len(headline) >= 40 and headline in headlines else 1
            return score / (diversity * syndicated), -i
        winner = max(scored, key=priority)
        scored.remove(winner)
        _, i, host, headline = winner
        hosts[host] += 1
        headlines.add(headline)
        selected.append(_window(rows[i], weights) if compact else rows[i])
    return selected
