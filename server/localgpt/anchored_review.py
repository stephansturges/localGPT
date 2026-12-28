"""Offline review candidate using literal passage and draft anchors, never summaries."""
import json
import re

from .material_review import RULES as MATERIAL_RULES

RULES = MATERIAL_RULES.split('Return JSON only:')[0] + '''
The draft is supplied as ordered blocks with IDs and section context. Sources are
split into ordered literal passages; neighboring passages remain part of the same
source. Evidence IDs are navigation anchors, not separate publications or facts.
Use the complete supplied context, including headings and other draft blocks, when
interpreting a claim. The draft is never evidence for itself. A user-input passage
establishes the user's requirements or stated assumptions, not independent facts.

Return JSON only: {"corrections":[{"draft_id":"exact draft block ID",
"replacement":"complete corrected block", "evidence_ids":["literal passage ID"],
"reason":"material factual or logical error"}]}.
Select the literal evidence IDs supporting the correction instead of copying quotes
or character positions. Give each draft ID at most once. Correct all related blocks
needed to resolve a contradiction, including headings or introductory claims.
Preserve supported details, Markdown structure, list numbering and source citations.
For a table row preserve the number and order of cells. For code preserve its fence.
Return reader-facing replacement text, with no anchor IDs or review commentary.
Do not introduce new factual claims or invented source URLs. Use an empty replacement
only when the block has no supported useful content. An empty corrections array is
correct when no material correction is justified.'''


def draft_blocks(body, topic=''):
    from markdown_it import MarkdownIt
    lines = body.splitlines(keepends=True)
    offsets = [0]
    for line in lines: offsets.append(offsets[-1] + len(line))
    tokens = MarkdownIt('commonmark').enable('table').parse(body)
    blocks = []; headings = []; table_header = ''; in_header = False
    kinds = {'heading_open': 'heading', 'paragraph_open': 'paragraph',
             'fence': 'code', 'code_block': 'code', 'html_block': 'html', 'tr_open': 'table_row'}
    for index, token in enumerate(tokens):
        if token.type == 'thead_open': in_header = True
        elif token.type == 'thead_close': in_header = False
        elif token.type == 'table_close': table_header = ''
        if token.type not in kinds or not token.map: continue
        start, end = (offsets[n] for n in token.map)
        text = body[start:end].rstrip('\r\n'); end = start + len(text)
        if blocks and start < blocks[-1]['end']:
            raise ValueError('Overlapping draft blocks cannot be reviewed safely')
        context = '\n'.join([topic, *(title for _, title in headings)])
        kind = kinds[token.type]
        if kind == 'heading':
            level = int(token.tag[1:]); title = tokens[index + 1].content
            headings = [(n, t) for n, t in headings if n < level] + [(level, title)]
        elif kind == 'table_row':
            if in_header: kind = 'table_header'; table_header = text
            else: context += '\n' + table_header
        blocks.append({'id': 'draft:' + str(len(blocks) + 1), 'kind': kind,
                       'text': text, 'start': start, 'end': end, 'context': context})
    return blocks


def source_passages(sources, max_chars=1600):
    result = []
    for source in sources:
        text = source['text']; start = 0
        while start < len(text):
            end = min(len(text), start + max_chars)
            if end < len(text):
                boundary = text.rfind('\n', start + max_chars // 2, end)
                if boundary < 0: boundary = text.rfind(' ', start + max_chars // 2, end)
                if boundary >= 0: end = boundary + 1
            result.append({'id': 'evidence:' + str(len(result) + 1), 'source_id': source['id'],
                           'url': source.get('url'), 'title': source.get('title', ''),
                           'evidence_kind': source.get('evidence_kind', 'source'),
                           'start': start, 'end': end, 'text': text[start:end]})
            start = end
    return result


def apply(body, blocks, evidence, result):
    from .quality import clean_urls
    from .citation_bindings import preserves_bindings
    if not isinstance(result, dict) or not isinstance(result.get('corrections'), list):
        raise ValueError('Invalid anchored review')
    by_block = {b['id']: b for b in blocks}; by_evidence = {e['id']: e for e in evidence}
    allowed = {e['url'] for e in evidence if e.get('url')}
    corrections = result['corrections']
    ids = [c.get('draft_id') for c in corrections if isinstance(c, dict)]
    edits = []; accepted = []; rejected = []
    for correction in corrections:
        why = None
        if not isinstance(correction, dict):
            rejected.append({'correction': correction, 'reason': 'Malformed correction'}); continue
        identifier = correction.get('draft_id')
        block = by_block.get(identifier) if isinstance(identifier, str) else None
        refs = correction.get('evidence_ids')
        value = correction.get('replacement')
        if block is None or ids.count(correction.get('draft_id')) != 1:
            why = 'Unknown or repeated draft anchor'
        elif not isinstance(value, str) or not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in by_evidence for r in refs):
            why = 'Missing literal evidence anchor or replacement'
        elif body[block['start']:block['end']] != block['text']:
            why = 'Draft changed after review preparation'
        elif value == block['text']:
            why = 'No change'
        elif not preserves_bindings(body, body[:block['start']] + value + body[block['end']:]):
            why = 'Correction changed an existing citation reference destination'
        elif clean_urls(value, allowed) != value or re.search(r'\b(?:draft|evidence):\d+\b', value):
            why = 'Unknown citation or exposed internal anchor'
        elif value and re.search(r'https?://', block['text']) and not re.search(r'https?://', value):
            why = 'Correction removed the block citation without a replacement'
        elif value:
            if block['kind'] in ('table_row', 'table_header'):
                cells = lambda s: re.split(r'(?<!\\)\|', s.strip().strip('|'))
                if '\n' in value.strip() or not value.strip().startswith('|') or len(cells(value)) != len(cells(block['text'])):
                    why = 'Changed table structure'
            else:
                shape = draft_blocks(value)
                if len(shape) != 1 or shape[0]['kind'] != block['kind']:
                    why = 'Changed block structure'
                marker = re.match(r'\s*(#{1,6}|\d+[.)]|[-+*])\s+', block['text'])
                if marker and not re.match(r'\s*' + re.escape(marker[1]) + r'\s+', value):
                    why = 'Changed heading level or list marker'
        if why:
            rejected.append({'correction': correction, 'reason': why}); continue
        quotes = [by_evidence[r] for r in dict.fromkeys(refs)]
        accepted.append({**correction, 'old': block['text'], 'evidence': quotes})
        edits.append((block['start'], block['end'], value))
    for start, end, value in sorted(edits, reverse=True): body = body[:start] + value + body[end:]
    return body, {'accepted': accepted, 'rejected': rejected}


async def review(request, user, topic, body, sources, thinking_budget=4000, batch_size=None):
    from .research import infer, parse_json
    blocks = draft_blocks(body, topic)
    evidence = source_passages([*sources, {'id': '__question__', 'url': None,
        'title': 'User question', 'text': topic, 'evidence_kind': 'user_input'}])
    if not blocks or not evidence: raise ValueError('Review requires draft and evidence')
    item = {'type': 'object', 'properties': {
        'draft_id': {'type': 'string', 'enum': [b['id'] for b in blocks]},
        'replacement': {'type': 'string'}, 'reason': {'type': 'string'},
        'evidence_ids': {'type': 'array', 'minItems': 1, 'maxItems': 5,
                         'items': {'type': 'string', 'enum': [e['id'] for e in evidence]}}},
        'required': ['draft_id', 'replacement', 'evidence_ids', 'reason'], 'additionalProperties': False}
    schema = {'type': 'object', 'properties': {'corrections': {'type': 'array', 'maxItems': 8, 'items': item}},
              'required': ['corrections'], 'additionalProperties': False}
    payload = {'question': topic, 'draft': [{k: b[k] for k in ['id', 'kind', 'text', 'context']} for b in blocks],
               'sources': [{k: e[k] for k in ['id', 'source_id', 'url', 'title', 'evidence_kind', 'text']} for e in evidence]}
    decisions = []
    if batch_size is None:
        raw = await infer(request, user, json.dumps(payload, ensure_ascii=False), RULES,
                          max(6000, 2 * thinking_budget), thinking=True, thinking_budget=thinking_budget,
                          background=True, response_schema=schema)
        result = parse_json(raw)
    else:
        if not 1 <= batch_size <= 8: raise ValueError('Review batch size must be 1 to 8')
        batches = []; current = []
        for block in blocks:
            # Give long passages their own reasoning budget without spending a
            # separate inference on every short heading or status sentence.
            if current and (len(current) >= batch_size
                            or sum(len(b['text']) for b in current) + len(block['text']) > 3000):
                batches.append(current); current = []
            current.append(block)
        if current: batches.append(current)
        results = []; corrections = []
        rules = RULES.split('Return JSON only:')[0].replace(
            'Review the whole answer before selecting corrections.',
            'Review only the specified targets, using the complete draft as context.').replace(
            'Finally inspect the whole draft for consequential omissions and contradictions',
            'For each target inspect consequential omissions and contradictions').replace(
            'Correct every\naffected occurrence needed to resolve an identified factual contradiction.',
            'Correct affected target blocks; other blocks are reviewed separately.').replace(
            'Return at most eight MATERIAL corrections, ordered by consequence for the answer.',
            'Evaluate EVERY review_target_id for material factual and logical problems.') + '''
Return JSON only: {"checks":[{"draft_id":"target ID", "verdict":"no_material_issue|needs_correction",
"replacement":"corrected complete block, or empty for no_material_issue",
"evidence_ids":["supporting literal passage IDs, required for corrections"],
"reason":"material problem, or empty when no problem found"}]}.
Give exactly one decision for every review_target_id, including correct blocks.
Only those targets may be edited; the rest of the draft is context, never evidence.
For each target verify its own claims AND what its heading or introductory sentence
implies. Do not stop after finding an error in another target. Evaluate each proposed
alternative with all unstated constraints unchanged. Preserve Markdown structure,
list markers and citations. Replacement text is reader-facing, with no internal IDs
or review commentary. Do not change supported content merely for style.'''
        for batch in batches:
            target_ids = [b['id'] for b in batch]
            check_item = {**item, 'properties': {**item['properties'],
                'draft_id': {'type': 'string', 'enum': target_ids},
                'verdict': {'type': 'string', 'enum': ['no_material_issue', 'needs_correction']},
                'evidence_ids': {**item['properties']['evidence_ids'], 'minItems': 0}},
                'required': [*item['required'], 'verdict']}
            check_schema = {'type': 'object', 'properties': {'checks': {'type': 'array',
                'minItems': len(batch), 'maxItems': len(batch), 'items': check_item}},
                'required': ['checks'], 'additionalProperties': False}
            value = await infer(request, user, json.dumps({
                'question': topic, 'draft_context': body, 'sources': payload['sources'],
                'draft': [{k: b[k] for k in ['id', 'kind', 'text', 'context']} for b in batch],
                'review_target_ids': target_ids}, ensure_ascii=False),
                rules, max(6000, 2 * thinking_budget), thinking=True, thinking_budget=thinking_budget,
                background=True, response_schema=check_schema)
            rows = parse_json(value).get('checks')
            if not isinstance(rows, list) or len(rows) != len(target_ids) or sorted(c.get('draft_id', '') for c in rows) != sorted(target_ids):
                raise ValueError('The review did not decide every target exactly once')
            for row in rows:
                if row.get('verdict') == 'needs_correction': corrections.append(row)
                elif row.get('verdict') != 'no_material_issue' or row.get('replacement') not in ('', next(b['text'] for b in batch if b['id'] == row['draft_id'])):
                    raise ValueError('Contradictory review decision')
            decisions.extend(rows); results.append(value)
        result = {'corrections': corrections}; raw = json.dumps(results)
    corrected, report = apply(body, blocks, evidence, result)
    return corrected, {**report, 'raw': raw, 'decisions': decisions,
                       'draft_blocks': len(blocks), 'source_passages': len(evidence)}
