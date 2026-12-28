"""Recognize short access challenges without mistaking them for source evidence."""
from urllib.parse import urlsplit


def origin(url):
    from .store import canonical
    parts = urlsplit(canonical(url))
    return parts.scheme + '://' + parts.netloc


class BrowserChallenge(ValueError):
    def __init__(self, url, status=200):
        super().__init__('The source returned a browser-verification page, not the requested document.')
        self.status = status
        self.blocked_origin = origin(url)


def require_document(text, url, status=200):
    # Require both the characteristic opening and its challenge context. A
    # normal article quoting these messages must remain readable.
    flat = ' '.join(text[:6000].casefold().split()).lstrip('#> ')
    challenge = (flat.startswith('verifying your browser before proceeding') and 'incident id:' in flat)
    challenge |= (flat.startswith('pardon our interruption') and 'made us think you were a bot' in flat
                  and 'cookies and javascript' in flat)
    challenge |= (flat.startswith(('just a moment', 'checking your browser'))
                  and ('enable javascript and cookies' in flat or 'verify you are human' in flat))
    challenge |= (flat.startswith(('access denied', 'attention required', 'robot or human', 'verify you are human'))
                  and any(marker in flat[:1500] for marker in ('captcha', 'cloudflare', 'security check', 'verify you are human')))
    if challenge: raise BrowserChallenge(url, status)
