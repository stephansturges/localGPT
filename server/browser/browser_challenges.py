"""Recognize verification interstitials without treating articles as challenges."""
from urllib.parse import urlsplit


def identify(text, url):
    flat = ' '.join(text[:6000].casefold().split()).lstrip('#> ')
    host = (urlsplit(url).hostname or '').lower()
    if (host == 'google.com' or host.endswith('.google.com')) and urlsplit(url).path.startswith('/sorry/'):
        return 'google_verification'
    if 'unusual traffic from your computer network' in flat and len(flat) < 3000:
        return 'google_verification'
    if 'unfortunately, bots use duckduckgo too' in flat:
        return 'image_captcha'
    if flat.startswith(('just a moment', 'checking your browser', 'pardon our interruption', 'robot or human')):
        return 'browser_verification'
    if flat.startswith(('verify you are human', 'verify you are a human')) and len(flat) < 2000:
        return 'browser_verification'
    if 'select all squares' in flat and 'captcha' in flat and len(flat) < 2000:
        return 'image_captcha'
    return None
