"""One-use, read-only affordances for the public research browser.

The caller supplies a GET-only, public-egress page and serializes actions. A
private JSHandle owns the actual elements, never selectors supplied by a user.
"""
import contextlib
import ipaddress
import re
import secrets
import unicodedata
from urllib.parse import parse_qsl, unquote, urlsplit

from playwright.async_api import Error as BrowserError
from browser_challenges import identify


_STALE = 'This browser view is stale. Read the page again and choose a current control.'
_DENIED = 'Choose a visible reading control or a public site search from this view.'
_PRIVATE = 'Use a short public search phrase without credentials or personal information.'
_BLOCKED = 'This page needs verification or account access. Choose another public source.'
_FAILED = 'The page could not complete this action. Read it again or choose another source.'

_sensitive = re.compile(
    r'(?:password|passwd|passphrase|api[ _-]?key|access[ _-]?key|secret|bearer|auth(?:orization)?\s*[:=]|'
    r'token|session[ _-]?(?:id|key)|cookie|credential|private[ _-]?key|recovery[ _-]?(?:phrase|code)|'
    r'one[ _-]?time[ _-]?(?:code|password)|\b(?:otp|pin|ssn|cvv|cvc|iban|captcha|2fa|mfa)\b|'
    r'social security|credit card|verification code|(?:sk|ghp|github_pat|xox[baprs])[-_]|'
    r'\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|-----BEGIN|(?:^|\s)(?:pwd|pass|auth|key)\s*[:=]|'
    r'@|(?:\d[ ().+\-]*){9,}|[A-Za-z0-9_=-]{32,}|://\S*:\S+@)', re.I)


def _query(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise ValueError(_PRIVATE)
    text = unicodedata.normalize('NFKC', value)
    for _ in range(2):
        text = unquote(text)
    if (_sensitive.search(text) or re.search(r'%[0-9a-f]{2}', text, re.I) or
            any(unicodedata.category(c).startswith('C') for c in text)):
        raise ValueError(_PRIVATE)
    return value.strip()


def _public_location(url):
    # DNS resolution, redirect checks, and actual egress stay with the browser proxy.
    try:
        parts = urlsplit(url)
        host = (parts.hostname or '').rstrip('.')
        if (parts.scheme not in ('http', 'https') or parts.port not in (None, 80, 443)
                or parts.username is not None or parts.password is not None or not host
                or host.endswith(('.internal', '.local', '.localhost', '.ts.net'))):
            return False
        if any(_sensitive.search(k) or k.lower() in {'auth', 'authorization', 'signature', 'key', 'pwd'}
               for k, _ in parse_qsl(parts.query, keep_blank_values=True)):
            return False
        if re.search(r'/(?:login|logout|sign[-_]?in|auth|account|checkout|captcha|challenge|verify|consent)(?:[/.]|$)',
                     unquote(parts.path), re.I):
            return False
        try:
            return ipaddress.ip_address(host).is_global
        except ValueError:
            return '.' in host
    except ValueError:
        return False


# No page URL, label, selector, or user text is interpolated into this program.
# All action-time checks and activation run together in one browser task.
_OBSERVE = r"""
() => {
  const url = location.href, doc = document;
  const clean = s => (s || '').normalize('NFKC').replace(/\s+/g,' ').trim();
  const danger = /captcha|turnstile|challenge|verif(?:y|ication)|not a robot|human check|consent|cookies?|privacy choices|onetrust|sign[ _-]?(?:in|up|out)|log[ _-]?(?:in|out)|register|authentication|passw|credentials?|session|account|security check|download|checkout|basket|cart\b|subscribe|newsletter|payment|purchase|accept|reject|agree|delete|remove|approve|confirm|upload|submit|publish|share\b|post comment|send\b|save\b|buy\b|order now|edit\b|update\b|unsubscribe|reset\b|report abuse|notifications?|permissions?|unlock/i;
  const blocked = () => {
    const start = clean((document.body?.innerText || '').slice(0,6000));
    return /^(just a moment|checking your browser|pardon our interruption|robot or human|sign in to continue|log in to continue)/i.test(start) ||
      /verify (?:that )?you(?: are|'re) (?:a )?human|i am not a robot|i'm not a robot|please (?:solve|complete) (?:the )?captcha|unusual traffic from your computer network|unfortunately, bots use duckduckgo too|select all squares.*captcha/i.test(start) ||
      [...document.querySelectorAll('iframe[src*="captcha" i],iframe[src*="challenge" i],.g-recaptcha,.h-captcha,.cf-turnstile,input[type=password]')].some(onScreen);
  };
  function onScreen(el) {
    const r=el.getBoundingClientRect();
    return r.width>0 && r.height>0 && r.top<innerHeight && r.left<innerWidth && r.right>0 && r.bottom>0 &&
      getComputedStyle(el).visibility==='visible';
  }
  function visible(el) {
    if (!el.isConnected || el.ownerDocument!==doc || !onScreen(el) ||
        el.closest('[hidden],[inert],[aria-hidden=true],[aria-disabled=true],:disabled')) return false;
    for(let n=el;n;n=n.parentElement) {
      if (+getComputedStyle(n).opacity===0) return false;
    }
    const r=el.getBoundingClientRect();
    const x=(Math.max(r.left,0)+Math.min(r.right,innerWidth))/2;
    const y=(Math.max(r.top,0)+Math.min(r.bottom,innerHeight))/2;
    return el.contains(document.elementFromPoint(x,y));
  }
  function attrs(el) {
    return [...el.attributes].filter(a=>/^(id|class|name|title|href|action|placeholder|aria-.*|data-.*|on.*)$/.test(a.name))
      .map(a=>a.value).join(' ');
  }
  function classify(el) {
    if (!visible(el) || el.closest('a,dialog,[role=dialog],[role=alertdialog],[role=banner][aria-modal=true],[download],[contenteditable],iframe') ||
        el.matches('[formaction],[formmethod],[formtarget],[popovertarget],[commandfor],[target]') ||
        el.querySelector('a,button,input,textarea,select,[download],[contenteditable]')) return;
    let meta='';
    for(let n=el;n && n!==document.body;n=n.parentElement) {
      meta+=' '+attrs(n);
      if (n!==el && /^(SECTION|ASIDE|FORM|DIV|NAV|DETAILS)$/.test(n.tagName)) {
        const context=clean(n.innerText);
        if (context.length<=220 && /cookie|consent|captcha|verification|sign in|log in|checkout|accept all|agree to/i.test(context)) return;
      }
    }
    if (danger.test(clean(meta)) || /\b(?:fetch|location|XMLHttpRequest|sendBeacon|open|postMessage|eval)\s*[(.=]/i.test(meta)) return;
    const name=clean(el.getAttribute('aria-label') || el.getAttribute('title'));
    const text=clean(el.innerText);
    let kind, label=text||name;
    if (el.matches('input,textarea')) {
      const f=el.form;
      if (!f || !f.contains(el) || el.readOnly || !el.matches('textarea,input[type=search],input[type=text],input:not([type])') ||
          !/^(q|query|search|s|term|keyword|keywords|searchterm|search_query)$/i.test(el.name) ||
          !/^(?:get)?$/i.test(f.getAttribute('method')||'') || f.method!=='get' ||
          !/^(?:_self)?$/i.test(f.target) || document.querySelector('base[target]') ||
          f.querySelector('[formaction],[formmethod],[formtarget],[download],a[href]') ||
          !/^(?:on|off)?$/i.test(el.autocomplete || '')) return;
      let dest;
      try {dest=new URL(f.action || url, url);} catch {return;}
      if (dest.origin!==location.origin || dest.username || dest.password || dest.search || dest.hash ||
          !/^\/(?:[a-z0-9_-]+\/)*(?:search|results|find|search-results)(?:\.php|\.html?)?\/?$/i.test(dest.pathname) &&
          !(dest.pathname==='/' && (el.type==='search'||f.getAttribute('role')==='search'||el.name==='s'))) return;
      if (danger.test(dest.pathname) || danger.test(clean(f.innerText)) ||
          danger.test(clean(attrs(f))) || el.hasAttribute('dirname')) return;
      // The query must be the only successful named control. Reject even hidden fields.
      for (const other of f.elements) {
        if (other===el) continue;
        if (other.name || !f.contains(other) || other.type!=='submit' ||
            !other.matches('button,input') || danger.test(attrs(other)) ||
            !/^(search|go|find|search site)?$/i.test(clean(other.innerText||other.value||other.getAttribute('aria-label')))) return;
      }
      kind='search';
      label=name||clean(el.placeholder)||clean(el.labels?.[0]?.innerText)||'Search this site';
    } else {
      if (el.form || el.closest('form') || el.hasAttribute('form') ||
          el.matches('[type]:not([type=button])') || el.parentElement?.closest('button')) return;
      if (el.matches('details > summary') && el.parentElement.querySelector(':scope > summary')===el) kind='disclosure';
      else if (el.tagName==='BUTTON') {
        const role=el.getAttribute('role');
        const target=document.getElementById(el.getAttribute('aria-controls')||'');
        if (target && (target.closest('form,dialog') || target.querySelector('form,input[type=password]') ||
            danger.test(attrs(target)))) return;
        if (role==='tab' && (el.closest('[role=tablist]') || target?.matches('[role=tabpanel]'))) kind='tab';
        else if (role && role!=='button') return;
        else if (target && /^(true|false)$/.test(el.getAttribute('aria-expanded'))) kind='disclosure';
        else if (/^(show|read|load|view|see) more( (results|articles|posts|items|stories|details|content|text|news|comments))?[ ….\u203a\u00bb]*$/i.test(label)) kind='more';
        else if (/^next( (page|article|slide|results|item|story|post))?[ \u2192\u203a\u00bb]*$/i.test(label)) kind='next';
      }
    }
    if (!kind || !label || label.length>160 || danger.test(label) || /@|\d{9,}/.test(label)) return;
    return {kind,label};
  }
  function excerpt() {
    const walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);
    const lines=[], range=new Range();
    let node,n=0,size=0;
    while ((node=walk.nextNode()) && ++n<=10000 && size<6000) {
      const parent=node.parentElement;
      if (!parent || !node.data.trim() || parent.closest('script,style,noscript,textarea,select,option,[contenteditable],[hidden],[aria-hidden=true]') ||
          !onScreen(parent)) continue;
      range.selectNodeContents(node);
      const rect=range.getBoundingClientRect();
      if (rect.height<=0 || rect.bottom<=0 || rect.top>=innerHeight || rect.right<=0 || rect.left>=innerWidth) continue;
      const x=(Math.max(rect.left,0)+Math.min(rect.right,innerWidth))/2;
      const y=(Math.max(rect.top,0)+Math.min(rect.bottom,innerHeight))/2;
      if (!parent.contains(document.elementFromPoint(x,y))) continue;
      let hidden=false;
      for(let p=parent;p;p=p.parentElement) if (+getComputedStyle(p).opacity===0) {hidden=true;break;}
      if (hidden) continue;
      const line=clean(node.data).slice(0,6000-size);
      if (line) {lines.push(line);size+=line.length+1;}
    }
    return lines.join('\n');
  }
  const entries=[],controls=[], observers=[];
  const denied=blocked();
  if (!denied && document.body) {
    for(const el of [...document.querySelectorAll('summary,button,input,textarea')].slice(0,1500)) {
      if (controls.length>=80) break;
      const desc=classify(el);
      if (!desc) continue;
      const root=el.form||el;
      const target=document.getElementById(el.getAttribute('aria-controls')||'');
      const record={el,root,parent:el.parentNode,target,desc,dirty:false};
      const observer=new MutationObserver(()=>{record.dirty=true;});
      observer.observe(root,{attributes:true,childList:true,characterData:true,subtree:true});
      if (root!==el) {
        record.value=el.value;
        record.action=root.action;
      }
      record.observer=observer;
      observers.push(observer);
      entries.push(record);
      controls.push({id:entries.length,...desc});
    }
  }
  return {
    info:{controls,viewport:denied?'':excerpt(),denied,url,guard:document.body?.innerText.slice(0,6000)||''},
    dispose(){for(const observer of observers) observer.disconnect();},
    act({index,query}){
      if (url!==location.href || document!==doc || blocked()) return false;
      const r=entries[index], el=r.el;
      if (r.dirty || r.observer.takeRecords().length || el.parentNode!==r.parent ||
          document.getElementById(el.getAttribute('aria-controls')||'')!==r.target ||
          (el.form||el)!==r.root) return false;
      const current=classify(el);
      if (!current || current.kind!==r.desc.kind || current.label!==r.desc.label) return false;
      if (current.kind==='search') {
        if (el.value!==r.value || el.form.action!==r.action ||
            (el.maxLength>=0 && query.length>el.maxLength)) return false;
        // Submit only this validated GET form, without invoking an alternate
        // submit button or dispatching keystrokes to a movable focus target.
        el.value=query;
        if (el.value!==query || !el.validity.valid) return false;
        HTMLFormElement.prototype.submit.call(el.form);
      } else HTMLElement.prototype.click.call(el);
      return true;
    }
  };
}
"""


async def _dispose(snapshot):
    if snapshot:
        handle = snapshot['handle']
        with contextlib.suppress(BrowserError):
            await handle.evaluate('s => s.dispose()')
        with contextlib.suppress(BrowserError):
            await handle.dispose()


async def discard_view(state):
    """Invalidate the last observation on a blocked read or external navigation."""
    await _dispose(state.pop('_control_view', None))


async def inspect_page(page, state):
    await discard_view(state)
    if state.get('virtual_block') or page.is_closed() or not _public_location(page.url):
        raise ValueError(_BLOCKED)
    current = None
    try:
        handle = await page.evaluate_handle(_OBSERVE)
        current = {'handle': handle}
        data = await handle.evaluate('s => s.info')
        if data['denied'] or identify(data['guard'], data['url']):
            raise ValueError(_BLOCKED)
        if data['url'] != page.url or not _public_location(data['url']):
            raise ValueError(_STALE)
        token = secrets.token_urlsafe(12)
        current.update(token=token, page=page, url=data['url'],
                       kinds=tuple(item['kind'] for item in data['controls']))
        state['_control_view'] = current
        current = None
        return {'controls': data['controls'], 'viewport': data['viewport'], 'view': token}
    except BrowserError:
        raise ValueError(_STALE) from None
    finally:
        await _dispose(current)


async def interact(page, state, action, control, view, query=''):
    """Act on a one-use observation. The caller takes a fresh snapshot afterwards."""
    current = state.get('_control_view')
    if not current or view != current['token'] or page is not current['page']:
        raise ValueError(_STALE)
    state.pop('_control_view')
    try:
        if (page.is_closed() or state.get('virtual_block') or page.url != current['url'] or
                not _public_location(page.url)):
            raise ValueError(_STALE)
        if type(control) is not int or control < 1 or control > len(current['kinds']):
            raise ValueError(_DENIED)
        search = current['kinds'][control-1] == 'search'
        if search:
            if action != 'type_search':
                raise ValueError(_DENIED)
            query = _query(query)
        elif action != 'click' or query:
            raise ValueError(_DENIED)

        async def activate():
            accepted = await current['handle'].evaluate(
                '(s,d) => s.act(d)', {'index': control-1, 'query': query})
            if not accepted:
                raise ValueError(_STALE)

        if search:
            async with page.expect_navigation(wait_until='domcontentloaded', timeout=12000):
                await activate()
        else:
            await activate()
    except BrowserError:
        raise ValueError(_FAILED) from None
    finally:
        await _dispose(current)
