"""Bounded, literal evidence excerpts from across a document, with source offsets."""
import math
import re
from collections import Counter

STOP = set('a an and are as at be by for from has have how i in into is it its of on or our that the their these this to using was we were what which who with would you your about all also can could do does everything find give know like list make more most new only please research source sources study topic useful'.split())


def terms(text):
    words = re.findall(r'[^\W_]+', str(text).casefold())
    return [w[:-1] if len(w) > 4 and w.endswith('s') and not w.endswith('ss') else w
            for w in words if (len(w) > 1 or w.isdigit()) and w not in STOP]


def rank_results(results, query, limit=12):
    """Rank the entire provider pool before truncation; snippets are still only leads."""
    from .store import canonical
    unique = {}
    for result in results:
        try:
            url = canonical(result['url'])
        except (KeyError, TypeError, ValueError):
            continue
        if url not in unique:
            unique[url] = {**result, 'url': url}
    rows = list(unique.values())
    wanted = set(terms(query))
    tokens = [Counter(terms(str(r.get('title') or '') + ' ' + str(r.get('excerpt', r.get('content')) or ''))) for r in rows]
    weights = {t: 1 + math.log((1 + len(rows)) / (1 + sum(t in ts for ts in tokens))) for t in wanted}
    def score(i):
        hits = wanted & tokens[i].keys()
        title = set(terms(rows[i].get('title', '')))
        return (sum(weights[t] for t in hits) * (1 + len(hits) / max(1, len(wanted)))
                + sum(weights[t] * .5 for t in hits & title))
    order = sorted(range(len(rows)), key=lambda i: (-score(i), i))
    return [rows[i] for i in order[:limit]]


def excerpt(text, query, limit=7000, base_offset=0):
    """Return exact passages, including an opening and query-relevant later sections.

    No generated summaries or ellipses are substituted for evidence. Offsets refer
    to the archived extracted text, not to a PDF's byte offsets or page numbers.
    """
    if len(text) <= limit:
        return {'text': text, 'excerpts': [{'start': base_offset, 'end': base_offset + len(text)}],
                'total_chars': len(text), 'excerpted': False}
    width = min(1400, max(250, limit // 4))
    spans = []
    start = 0
    while start < len(text):
        end = min(len(text), start + width)
        if end < len(text):
            # Keep sentence/paragraph boundaries where possible, without losing text.
            cut = max(text.rfind('\n', start + width // 2, end), text.rfind('. ', start + width // 2, end))
            if cut >= 0:
                end = cut + 1
        # Keep a short fenced example intact when the nominal boundary lands
        # inside it. Offsets still point to the original, unmodified source.
        if end < len(text) and text[:end].count('```') % 2:
            close = text.find('```', end)
            if close >= 0 and close + 3 - end <= 400:
                end = close + 3
        spans.append((start, end))
        start = end
    structured=set()
    # Numerical tables often contain few query words. Keep their headers with
    # their rows instead of selecting isolated numbers or only the abstract.
    quantitative=bool(re.search(r'accuracy|performance|compar|cost|price|rate|latency|measurement|result|error|statistic|benchmark|metric|quantity|amount|capacity|resolution|duration',query,re.I))
    if quantitative or '|' in text or 'physical layout for table context]' in text:
        anchors=[m.start() for m in re.finditer(r'(?m)^\s*\|[^\n]+\n\s*\|(?:\s*:?-{3,}:?\s*\|)+',text)]
        pages=[m.start() for m in re.finditer(r'(?m)^\[Page \d+\]',text)]
        for match in re.finditer(r'(?im)^[ \t]*Table\s+[0-9IVX]+\b[^\n]*',text):
            page=max((p for p in pages if p<match.start()),default=-1)
            if text.rfind(': physical layout for table context]',0,match.start())>page:
                anchors.append(match.start())
        for a in anchors:
            b=min(len(text),a+min(4500,limit//2))
            if b<len(text):b=text.rfind('\n',a,b)+1 or b
            if b>a and len(re.findall(r'\b\d+(?:\.\d+)?\b',text[a:b]))>=6:
                structured.add(len(spans));spans.append((a,b))
    wanted = set(terms(query))
    tokens = [Counter(terms(text[a:b])) for a, b in spans]
    weights = {t: 1 + math.log((1 + len(spans)) / (1 + sum(t in ts for ts in tokens))) for t in wanted}
    selected = [(0, min(600, spans[0][1]))]
    remaining = limit - selected[0][1] - 65
    covered = set(terms(text[:selected[0][1]])) & wanted
    candidates = set(range(len(spans)))
    while candidates and remaining > 200:
        def score(i):
            hits = wanted & tokens[i].keys()
            value = sum(weights[t] * (1 if t in covered else 2) * (1 + min(tokens[i][t], 3) * .1) for t in hits)
            # Large tables must compete on relevant evidence per context budget.
            # An unrelated query term must not grant the whole query's weight.
            if i in structured:
                value /= math.sqrt(max(1, (spans[i][1]-spans[i][0])/width))
                if quantitative:value += sum(weights.values()) * .8
            return value
        i = max(candidates, key=lambda i: (score(i), -i))
        candidates.remove(i)
        a, b = spans[i]
        if a == 0:
            a = selected[0][1]
        if any(max(a,x)<min(b,y) for x,y in selected):continue
        if b <= a or (score(i) == 0 and len(selected) > 1):
            continue
        # Reserve room for the range marker and separator.
        if b - a + 65 > remaining:
            if i not in structured or remaining<900:continue
            b=text.rfind('\n',a,a+remaining-65)+1
            if b-a<700:continue
        selected.append((a, b))
        remaining -= b - a + 65
        covered.update(wanted & tokens[i].keys())
    merged = []
    for a, b in sorted(selected):
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(b, merged[-1][1]))
        else:
            merged.append((a, b))
    return {'text': '\n\n'.join(f'[Source excerpt characters {a + base_offset}:{b + base_offset}]\n{text[a:b]}' for a, b in merged),
            'excerpts': [{'start': a + base_offset, 'end': b + base_offset} for a, b in merged],
            'total_chars': len(text), 'excerpted': True}


def source_excerpt(source, query, limit=7000):
    selected = excerpt(source['text'], query, limit, source.get('offset', 0))
    selected['total_chars'] = source.get('total_chars', selected['total_chars'])
    selected['excerpted'] = selected['excerpted'] or selected['total_chars'] > len(source['text'])
    # Archive access times are not publication dates or evidence of current status.
    return {**{k: source[k] for k in ('id', 'url', 'title') if k in source},
            **selected}


def referenced_passages(source, selected):
    """Follow numbered citations into the same document's reference list.

    Names and abbreviations are not entity identifiers. Keeping a cited record's
    authors, title and year lets readers distinguish homonymous works. A reference
    is metadata about another work, not evidence of that work's unseen contents.
    """
    text = source['text']
    heading = re.search(r'(?im)^[ \t]*R[ \t]*E[ \t]*F[ \t]*E[ \t]*R[ \t]*E[ \t]*N[ \t]*C[ \t]*E[ \t]*S[ \t]*$', text)
    if not heading:
        return []
    offset = source.get('offset', 0)
    # Only citations in the selected body count, never citations in a selected
    # bibliography: following those would recursively pull in every reference.
    body = ' '.join(text[max(0, s['start']-offset):min(heading.start(), s['end']-offset)]
                    for s in selected['excerpts'] if s['start']-offset < heading.start())
    cited = set(re.findall(r'\[(\d{1,3})\]', body))
    entries = list(re.finditer(r'(?m)^\[(\d{1,3})\][ \t]+', text[heading.end():]))
    result = []
    for i, entry in enumerate(entries):
        if entry[1] not in cited:
            continue
        a = heading.end() + entry.start()
        b = heading.end() + entries[i+1].start() if i+1 < len(entries) else len(text)
        if b-a > 1400 or any(s['start'] <= a+offset and s['end'] >= b+offset for s in selected['excerpts']):
            continue
        result.append({'start': a+offset, 'end': b+offset})
    return result


def append_references(source, selected, spans, extra_budget):
    """Use spare packet space for complete literal references, with exact offsets."""
    text = selected['text']; ranges = list(selected['excerpts']); count = 0
    offset = source.get('offset', 0)
    for span in spans:
        a, b = span['start'], span['end']
        addition = f'\n\n[Source excerpt characters {a}:{b}]\n' + source['text'][a-offset:b-offset]
        if len(addition) > extra_budget:
            continue
        text += addition; ranges.append(span); extra_budget -= len(addition); count += 1
    return {**selected, 'text': text, 'excerpts': ranges, 'linked_reference_count': count}


def overview_packet(rows, topic, plan, budget=48000, max_sources=40):
    """Include every source in normal libraries; balance facets for larger ones."""
    queries = [topic] + [f['query'] for f in plan.get('facets', [])]
    selected = list(rows)
    if len(rows) > max_sources:
        rankings = [rank_results([{'url': s['url'], 'title': s['title'],
                                  'excerpt': excerpt(s['text'], q, 2200)['text']} for s in rows], q, max_sources)
                    for q in queries]
        by_url = {s['url']: s for s in rows}
        chosen = {}
        for rank in range(max_sources):
            for ranking in rankings:
                if rank < len(ranking):
                    url = ranking[rank]['url']
                    chosen.setdefault(url, by_url[url])
                    if len(chosen) == max_sources:
                        break
            if len(chosen) == max_sources:
                break
        selected = list(chosen.values())
    query = ' '.join(queries + plan.get('fields', []))
    # Use spare room from short sources for longer documents. The former fixed
    # 7k cap cut table endings even when most of the shared budget was unused.
    ceiling = 12000
    size = ceiling if sum(min(ceiling,len(s['text'])) for s in selected)<=budget else min(ceiling,budget//max(1,len(selected)))
    ids = {s['id'] for s in selected}
    excerpts = [source_excerpt(s, query, size) for s in selected]
    links = [referenced_passages(s, e) for s, e in zip(selected, excerpts)]
    spare = max(0, budget-sum(len(e['text']) for e in excerpts))
    allowance = min(2400, spare//max(1, sum(bool(spans) for spans in links)))
    excerpts = [append_references(s, e, spans, allowance) if spans else e
                for s, e, spans in zip(selected, excerpts, links)]
    return {'source_excerpts': excerpts,
            'answer_word_budget':min(900,max(180,sum(min(size,len(s['text'])) for s in selected)//18)),
            'total_retained_sources': len(rows),
            'omitted_sources': [{'url': s['url'], 'title': s['title']} for s in rows if s['id'] not in ids],
            'note': 'Passages are literal excerpts from across each document; omitted spans are not evidence. '
                    'Sources listed only in omitted_sources were not supplied for synthesis. Do not infer their contents. '
                    'Numbered references identify the cited works; they do not supply unseen results. '
                    'Match authors, titles, versions and conditions before joining facts across sources; matching abbreviations alone are insufficient.'}


def balanced_excerpt(text, queries, limit=12000):
    """Reserve context for both overall intent and the focused retrieval query."""
    queries=list(dict.fromkeys(str(q).strip() for q in queries if str(q).strip()))[:2]
    if len(queries)<2 or len(text)<=limit:return excerpt(text, queries[0] if queries else '', limit)
    selected=[]
    for query in queries:
        selected.extend(excerpt(text,query,limit//len(queries))['excerpts'])
    merged=[]
    for span in sorted(selected,key=lambda s:s['start']):
        a,b=span['start'],span['end']
        if merged and a<=merged[-1]['end']:merged[-1]['end']=max(b,merged[-1]['end'])
        else:merged.append({'start':a,'end':b})
    body='\n\n'.join(f"[Source excerpt characters {s['start']}:{s['end']}]\n"+text[s['start']:s['end']] for s in merged)
    return {'text':body,'excerpts':merged,'total_chars':len(text),'excerpted':True}
