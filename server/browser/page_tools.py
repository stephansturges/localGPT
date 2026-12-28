"""Fixed browser operations. No CSS, code, regexps or key sequences from callers."""
import re
from urllib.parse import urlsplit

def passage(text,query,offset=0):
    q=query.strip()
    if not q:raise ValueError("Provide the literal words to find in query.")
    pattern=re.compile(re.escape(q),re.I)
    hits=[]
    for match in pattern.finditer(text,offset):
        pos=match.start()
        hits.append({'offset':pos,'snippet':text[max(0,pos-80):match.end()+140]})
        if len(hits)>=6:break
    return hits

async def reveal(page,text,query,offset):
    hits=passage(text,query,offset)
    if hits:
        # Locate a matching occurrence on screen even in a very long document.
        # Only the fixed function is evaluated, the query is a structured argument.
        index=sum(1 for _ in re.finditer(re.escape(query.strip()),text[:hits[0]['offset']],re.I))
        await page.evaluate("""({q,n})=>{
            window.getSelection()?.removeAllRanges();
            window.scrollTo({top:0,behavior:'instant'});
            for(let i=0;i<=Math.min(n,100);i++){
                if (!window.find(q,false,false,false,false,false,false))break;
            }
        }""",{'q':query.strip(),'n':index})
    return hits

async def link_list(page):
    # Prioritize the current viewport so scrolling also changes available links.
    return await page.evaluate("""() => {
      const current=[],other=[],seen=new Set();
      for(const a of document.querySelectorAll('a[href]')){
        if (seen.size>5000) break;
        if(!/^https?:/.test(a.href)||a.href.length>4000||a.hasAttribute('download')||seen.has(a.href))continue;
        const r=a.getBoundingClientRect();
        if (!r.width||!r.height||getComputedStyle(a).visibility!=='visible') continue;
        const title=(a.innerText||a.getAttribute('aria-label')||a.title||'').trim().slice(0,200);
        if(!title)continue;
        seen.add(a.href);
        const here=r.bottom>0&&r.top<innerHeight&&r.right>0&&r.left<innerWidth;
        if (here||other.length<120)(here?current:other).push({url:a.href,title,onscreen:here});
        if(current.length>=100)break;
      }
      return current.concat(other).slice(0,120)
    }""")

def filter_links(rows):
    links=[]
    for r in rows:
        try:
            u=urlsplit(r['url'])
            if u.username or u.password or not u.hostname or u.port not in (80,443,None):continue
            if re.search(r'(?:[?&])(?:token|access_token|api_key|apikey|password|secret|signature|authorization)=','?'+u.query,re.I):continue
        except ValueError:continue
        links.append({'id':len(links)+1,**r})
        if len(links)>=100:break
    return links
