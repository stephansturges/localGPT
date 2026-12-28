"""Bounded literal context from this owner's already-published library sources."""
from . import store,passages

def source_packet(source,previously_published):
    # Retrieval dates are provenance. HTTP cache deadlines are not factual evidence.
    return {**{k:source[k] for k in ('id','url','original_url','title','fetched','checked','hash','text','excerpts','total_chars','excerpted') if k in source},
            'previously_published':previously_published,'new_evidence':not previously_published}

def prior_evidence(owner,kb,query,exclude=(),limit=3,characters=4000,*,focus=None):
    # Never use generated findings, another library, pending or quarantined sources.
    if limit<1 or characters<250:return []
    words=list(dict.fromkeys(passages.terms(query)))[:32]
    if not words:return []
    match=' OR '.join('"'+word+'"' for word in words)
    with store.db() as db:
        rows=db.execute('''SELECT r.id FROM source_fts
          JOIN revisions r ON r.id=source_fts.revision
          JOIN sources s ON s.id=r.source
          WHERE source_fts MATCH ? AND source_fts.owner=? AND s.owner=?
          AND EXISTS(SELECT 1 FROM publications p JOIN jobs j ON j.id=p.job
            WHERE p.revision=r.id AND p.status='published' AND j.owner=? AND j.kb=?)
          AND NOT EXISTS(SELECT 1 FROM source_reviews q WHERE q.kb=? AND q.revision=r.id AND q.keep=0)
          ORDER BY bm25(source_fts),r.checked DESC LIMIT 12''',
          (match,owner,owner,owner,kb,kb)).fetchall()
    result=[];seen=set(exclude)
    for row in rows:
        if row['id'] in seen:continue
        seen.add(row['id'])
        try:source=store.relevant_revision(owner,row['id'],query,limit=min(characters,4000),focus=focus)
        except ValueError:continue
        result.append(source_packet(source,True))
        if len(result)>=min(limit,3):break
    return result


def remember_passages(previous, sources):
    result={key:list(value) for key,value in previous.items()}
    for source in sources:
        spans=result.get(source['id'],[])+source.get('excerpts',[])
        merged=[]
        for span in sorted(spans,key=lambda s:s['start']):
            a,b=span['start'],span['end']
            if merged and a<=merged[-1]['end']:merged[-1]['end']=max(b,merged[-1]['end'])
            else:merged.append({'start':a,'end':b})
        result[source['id']]=merged
    return result


def unseen_passages(previous, sources, minimum=200):
    selected=[]
    for source in sources:
        unseen=0
        for span in source.get('excerpts',[]):
            pieces=[(span['start'],span['end'])]
            for old in previous.get(source['id'],[]):
                remaining=[]
                for a,b in pieces:
                    if old['end']<=a or old['start']>=b:remaining.append((a,b));continue
                    if a<old['start']:remaining.append((a,old['start']))
                    if old['end']<b:remaining.append((old['end'],b))
                pieces=remaining
            unseen+=sum(b-a for a,b in pieces)
        if unseen>=minimum:selected.append(source)
    return selected
