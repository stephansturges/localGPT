"""Offline inventory of assertions omitted from a bounded review plan.

Coverage decisions are model judgments, not a certificate of entailment. The
validator ensures every supplied block has an explicit, traceable disposition.
"""
import json
from . import factored_review

RULES = '''Inventory the substantive assertions in every assigned draft block.
The full draft resolves context, pronouns and conditions; it is not evidence.
Existing requirements are unverified propositions already scheduled for checking.
Do not answer the user request, decide truth, propose corrections, or add facts.

For each assigned draft_id, list existing_requirement_ids that cover assertions
in that block and additional_assertions not covered by those requirements.
Each additional assertion has an anchor copied literally from that block and
an assertion expressing one precise proposition made there, with references and
conditions resolved from the surrounding draft. A statement appearing elsewhere
in the same paragraph is not coverage of a different assertion. Preserve scope,
quantifiers, timing, mechanism, necessity, sufficiency and conditional changes.
Headings, summaries, table entries and list introductions can assert substantive
claims too. A list introduction applies to its members: resolve that scope when
formulating assertions. Preserve a labeled interpretation as an interpretation,
checking attributed intentions and factual premises without requiring one unique
reading. Do not convert a hypothetical proposal into a claim about current facts.

Reuse a requirement only if it checks the same proposition, including its scope
and qualifiers. If every assertion is already covered, additional_assertions is
empty. If the block makes no substantive assertion, both lists are empty and
non_claim_reason explains why. Otherwise non_claim_reason is empty. Account for
every assigned block exactly once. Return JSON only with blocks. Each block may
have at most 16 additional assertions. If this limit prevents complete coverage,
set needs_split=true for that block; never silently drop remaining assertions.'''


def schema(blocks, requirements):
    obj = factored_review.object_schema
    return obj({'blocks': {'type': 'array', 'minItems': len(blocks), 'maxItems': len(blocks),
        'items': obj({'draft_id': {'type': 'string', 'enum': [b['id'] for b in blocks]},
            'existing_requirement_ids': {'type': 'array', 'items': {
                'type': 'string', 'enum': [r['id'] for r in requirements]}},
            'additional_assertions': {'type': 'array', 'maxItems': 16, 'items': obj({
                'anchor': {'type': 'string'}, 'assertion': {'type': 'string'}})},
            'non_claim_reason': {'type': 'string'}, 'needs_split': {'type': 'boolean'}})}})


def validate(value, blocks, requirements):
    rows = value.get('blocks') if isinstance(value, dict) else None
    known = {b['id']: b for b in blocks}; prior = {r['id'] for r in requirements}
    if len(known) != len(blocks) or len(prior) != len(requirements):
        raise ValueError('Repeated input identity')
    if not isinstance(rows, list) or len(rows) != len(blocks):
        raise ValueError('Every assigned block needs an explicit coverage decision')
    seen = set()
    for row in rows:
        identifier = row.get('draft_id') if isinstance(row, dict) else None
        if not isinstance(identifier, str) or identifier not in known or identifier in seen:
            raise ValueError('Unknown or repeated coverage block')
        seen.add(identifier)
        if row.get('needs_split') is not False:
            raise ValueError('Coverage is incomplete; split the block before continuing')
        refs = row.get('existing_requirement_ids'); added = row.get('additional_assertions')
        reason = row.get('non_claim_reason')
        if not isinstance(refs, list) or any(not isinstance(r, str) or r not in prior for r in refs) or len(set(refs)) != len(refs):
            raise ValueError('Unknown or repeated existing requirement')
        if not isinstance(added, list) or len(added) > 16 or not isinstance(reason, str):
            raise ValueError('Invalid coverage disposition')
        if bool(reason.strip()) != (not refs and not added):
            raise ValueError('Non-claim explanations cannot hide checked or unreviewed assertions')
        assertions = set()
        for item in added:
            anchor = item.get('anchor') if isinstance(item, dict) else None
            assertion = item.get('assertion') if isinstance(item, dict) else None
            if not isinstance(anchor, str) or not anchor.strip() or anchor not in known[identifier]['text']:
                raise ValueError('Additional assertion anchor is not literal block text')
            if not isinstance(assertion, str) or not assertion.strip() or assertion in assertions:
                raise ValueError('Empty or repeated additional assertion')
            assertions.add(assertion)
    return rows


async def inventory(request, user, question, blocks, requirements, infer, batch_size=4):
    if not isinstance(batch_size, int) or batch_size < 1:
        raise ValueError('Batch size must be positive')
    from .research import parse_json
    result = []
    for start in range(0, len(blocks), batch_size):
        assigned = blocks[start:start + batch_size]
        payload = {'user_request': question, 'draft_context': blocks,
                   'existing_requirements': requirements, 'assigned_blocks': assigned}
        raw = await infer(request, user, json.dumps(payload, ensure_ascii=False), RULES, 6000,
            thinking=True, thinking_budget=1800, background=True, response_schema=schema(assigned, requirements))
        result.extend(validate(parse_json(raw), assigned, requirements))
    return validate({'blocks': result}, blocks, requirements)


def augment(checks, requirements, coverage, blocks):
    """Preserve old identities and append explicitly anchored missing assertions."""
    validate({'blocks': coverage}, blocks, requirements)
    result_checks = list(checks); result_requirements = list(requirements)
    check_ids = {c['id'] for c in checks}; requirement_ids = {r['id'] for r in requirements}
    if len(check_ids) != len(checks) or {r['check_id'] for r in requirements} != check_ids:
        raise ValueError('Existing checks and requirements disagree')
    for block in coverage:
        for item in block['additional_assertions']:
            c = 1
            while 'coverage-check:' + str(c) in check_ids:
                c += 1
            identifier = 'coverage-check:' + str(c); check_ids.add(identifier)
            r = 1
            while 'coverage-requirement:' + str(r) in requirement_ids:
                r += 1
            requirement_id = 'coverage-requirement:' + str(r); requirement_ids.add(requirement_id)
            result_checks.append({'id': identifier, 'draft_ids': [block['draft_id']],
                'claims': [item['anchor']], 'question': 'Is the exact assertion established: ' + item['assertion']})
            result_requirements.append({'id': requirement_id, 'check_id': identifier, **item})
    return result_checks, result_requirements
