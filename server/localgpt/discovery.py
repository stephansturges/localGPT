"""Keep follow-up URLs grounded in actual search results and source hyperlinks."""
import json
from . import store,retry_policy

def select_links(links,query='',limit=20):
 """Rank the complete bounded inventory before limiting the visible leads."""
 from .passages import rank_results
 candidates=[]
 for link in links if isinstance(links,list) else []:
  if not isinstance(link,dict):continue
  candidates.append({**link,'excerpt':str(link.get('citation_context') or '')})
 selected=rank_results(candidates,query,limit)
 return [{k:v for k,v in link.items() if k!='excerpt'} for link in selected]

def source_links(rows,visited,unavailable,limit=30,*,query=''):
 from .passages import rank_results
 result=[];seen=set()
 for row in reversed(rows):
  try:links=json.loads(row.get('headers') or '{}').get('discovered_links',[])
  except (TypeError,ValueError):continue
  for link in links if isinstance(links,list) else []:
   if not isinstance(link,dict):continue
   try:url=store.canonical(link.get('url',''))
   except (ValueError,TypeError):continue
   if url in seen or url in visited or retry_policy.is_unavailable(url,unavailable):continue
   seen.add(url)
   context=str(link.get('citation_context') or '')[:600]
   result.append({'url':url,'title':str(link.get('title',''))[:240],
                  'excerpt':'Hyperlink found in '+row['title']+'. Link text and citation metadata are discovery leads, not verified linked content.'+(' Citation metadata: '+context if context else ''),
                  'found_on':row['url']})
 return rank_results(result,query,limit)

def followups(requested,selected,known,visited,offsets,reason,unavailable,stagnant):
 """Honor a planned source read without allowing invented URLs or endless revisits."""
 known={store.canonical(row['url']):row for row in known};preferred=[];revisit=[]
 for value in requested if isinstance(requested,list) else []:
  if not isinstance(value,str):continue
  try:url=store.canonical(value)
  except ValueError:continue
  if url not in known or retry_policy.is_unavailable(url,unavailable) or url in preferred or url in revisit:continue
  if url not in visited:preferred.append(url)
  elif not stagnant and reason in ('verify','current','deeper'):
   row=known[url]
   if reason!='deeper' or offsets.get(row.get('id'),0):revisit.append(url)
 # An explicit revisit gets at most one slot, leaving room for new evidence.
 result=revisit[:1]+preferred
 for value in selected:
  if value in known and value not in visited and not retry_policy.is_unavailable(value,unavailable) and value not in result:result.append(value)
 return result[:2]
