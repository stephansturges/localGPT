"""Offline aggregation of individually checked assertions; not enabled in chat."""


def assessment_batch(value, requirements, evidence):
    """Keep each decision attached to exactly one unchanged target assertion."""
    rows = value.get('assessments') if isinstance(value, dict) else None
    required = {r['id']: r for r in requirements}; known = {e['id'] for e in evidence}
    if len(required) != len(requirements) or not required or not isinstance(rows, list) or len(rows) != len(required):
        raise ValueError('Every target assertion requires exactly one decision')
    result = {}; statuses = {'established', 'not_established', 'invalid_decomposition'}
    for row in rows:
        identifier = row.get('requirement_id') if isinstance(row, dict) else None
        if not isinstance(identifier, str) or identifier not in required or identifier in result:
            raise ValueError('Unknown or repeated assertion decision')
        refs = row.get('evidence_ids')
        if (row.get('target_assertion_status') not in statuses or not isinstance(refs, list) or not refs
                or any(not isinstance(r, str) or r not in known for r in refs)
                or any(not isinstance(row.get(k), str) or not row[k].strip() for k in ('source_facts', 'comparison'))):
            raise ValueError('Invalid assertion decision or supporting evidence')
        result[identifier] = {'requirement': required[identifier],
            'assessment': {k: v for k, v in row.items() if k != 'requirement_id'}}
    return [result[r['id']] for r in requirements]


def extend_packet(packet, additions):
    """Append complete originals without renumbering earlier evidence references."""
    from .anchored_review import source_passages
    result = list(packet); used = {p['id'] for p in packet}
    if len(used) != len(packet):
        raise ValueError('Repeated evidence identity')
    next_id = 1
    for source in additions:
        existing = [p for p in result if p['source_id'] == source['id']]
        if existing:
            ordered = sorted(existing, key=lambda p: p['start'])
            if ''.join(p['text'] for p in ordered) != source['text'] or any(
                    p['url'] != source.get('url') or p['title'] != source.get('title', '') for p in ordered):
                raise ValueError('An existing source changed during evidence extension')
            continue
        for passage in source_passages([source]):
            while 'evidence:' + str(next_id) in used:
                next_id += 1
            passage['id'] = 'evidence:' + str(next_id); used.add(passage['id'])
            result.append(passage)
    return result


def validate_packet(packet, sources, topic):
    """Require complete, literal source coverage with stable, unique identifiers."""
    originals = [*sources, {'id': '__question__', 'url': None, 'title': 'User request',
                            'text': topic, 'evidence_kind': 'user_input'}]
    by_id = {s['id']: s for s in originals}
    if len(by_id) != len(originals):
        raise ValueError('Repeated source identity')
    identifiers = set(); grouped = {s['id']: [] for s in originals}
    for passage in packet:
        identifier = passage.get('id'); source = by_id.get(passage.get('source_id'))
        if not isinstance(identifier, str) or not identifier or identifier in identifiers or source is None:
            raise ValueError('Unknown or repeated evidence identity')
        start, end = passage.get('start'), passage.get('end')
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start < end <= len(source['text']):
            raise ValueError('Invalid evidence range')
        if passage.get('text') != source['text'][start:end] or any(
                passage.get(key) != source.get(key, default)
                for key, default in [('url', None), ('title', ''), ('evidence_kind', 'source')]):
            raise ValueError('Evidence is not the literal identified source')
        identifiers.add(identifier); grouped[source['id']].append(passage)
    for source in originals:
        position = 0
        for passage in sorted(grouped[source['id']], key=lambda p: p['start']):
            if passage['start'] != position:
                raise ValueError('Missing or overlapping source evidence')
            position = passage['end']
        if position != len(source['text']):
            raise ValueError('Incomplete source evidence')
    return packet


def comparisons(checks, requirements, assessments, evidence):
    """A supported neighboring assertion cannot override an unsupported one.

    Completeness here means every *decomposed* assertion received a decision.
    It does not prove the model faithfully decomposed every original assertion.
    """
    check_ids = {c['id'] for c in checks}
    required = {r['id']: r for r in requirements}
    known_evidence = {e['id'] for e in evidence}
    if len(check_ids) != len(checks) or len(required) != len(requirements) or not required:
        raise ValueError('Missing or duplicate requirement identity')
    if {r['check_id'] for r in requirements} != check_ids:
        raise ValueError('Every target needs a decomposition')
    by_id = {}
    for row in assessments:
        requirement = row.get('requirement') if isinstance(row, dict) else None
        if not isinstance(requirement, dict) or not isinstance(requirement.get('id'), str):
            raise ValueError('Malformed assessed requirement')
        identifier = requirement['id']
        if identifier not in required or identifier in by_id or requirement != required[identifier]:
            raise ValueError('Unknown, repeated or changed assessed requirement')
        decision = row.get('assessment')
        if not isinstance(decision, dict):
            raise ValueError('Missing assessment')
        status = decision.get('target_assertion_status')
        if status == 'invalid_decomposition':
            raise ValueError('The decomposition changed a claim and must be repaired before revision')
        if status not in ('established', 'not_established'):
            raise ValueError('Invalid assertion status')
        refs = decision.get('evidence_ids')
        if not isinstance(refs, list) or not refs or any(not isinstance(r, str) or r not in known_evidence for r in refs):
            raise ValueError('Missing or unknown assertion evidence')
        if not isinstance(decision.get('comparison'), str) or not decision['comparison'].strip():
            raise ValueError('Missing comparison explanation')
        by_id[identifier] = row
    if set(by_id) != set(required):
        raise ValueError('Every decomposed assertion requires exactly one assessment')
    result = []
    for check in checks:
        rows = [by_id[r['id']] for r in requirements if r['check_id'] == check['id']]
        failed = [row for row in rows if row['assessment']['target_assertion_status'] == 'not_established']
        relevant = failed or rows
        result.append({'check_id': check['id'], 'verdict': 'discrepancy' if failed else 'consistent',
            'reason': '\n'.join(row['requirement']['assertion'] + '\n' + row['assessment']['comparison'] for row in relevant),
            'evidence_ids': list(dict.fromkeys(r for row in relevant for r in row['assessment']['evidence_ids']))})
    return result
