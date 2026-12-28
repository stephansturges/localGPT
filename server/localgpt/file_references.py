"""Explain invalid native file references without relaxing attachment access."""
import re


UUID_REFERENCE = re.compile(r'[0-9a-f]{8}(?:-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})?', re.I)


def reference_error(arguments, allowed_files, catalog):
    """Return a retryable error, or None when every supplied ID is exact.

    Suggestions come only from the caller's authorized attachment catalog.
    They never resolve a read: the caller must submit an exact ID again.
    None/empty optional filters retain the native tool's existing behavior.
    """
    invalid = []
    for key in ('file_id', 'file_ids'):
        value = arguments.get(key)
        if value is None or value == '' or (key == 'file_ids' and value == []):
            continue
        values = value if key == 'file_ids' and isinstance(value, list) else [value]
        if any(not isinstance(identifier, str) or not identifier for identifier in values):
            return {'error': 'Use a file ID string, or a list of file ID strings for file_ids.',
                    'code': 'invalid_file_reference_type'}
        invalid.extend(identifier for identifier in values if identifier not in allowed_files)
    invalid = list(dict.fromkeys(invalid))
    if not invalid:
        return None

    suggestions = []
    for identifier in invalid[:5]:
        if not UUID_REFERENCE.fullmatch(identifier):
            continue
        prefix = identifier[:8].lower()
        matches = sorted(file_id for file_id in catalog
                         if file_id in allowed_files and UUID_REFERENCE.fullmatch(file_id)
                         and file_id[:8].lower() == prefix)
        if matches:
            suggestions.append({
                'requested_file_id': identifier,
                'matching_prefix_count': len(matches),
                'candidates': [{
                    'id': file_id,
                    **{key: catalog[file_id].get(key) for key in
                       ('title', 'filename', 'source_url', 'knowledge_id')},
                } for file_id in matches[:3]],
            })
    return {
        'error': 'No attached file has one or more of the exact IDs supplied. '
                 'An ID may have been copied incorrectly; this does not establish '
                 'that the intended document is absent or unreadable.',
        'code': 'file_reference_not_found',
        'invalid_file_ids': [identifier[:256] for identifier in invalid[:5]],
        'invalid_file_id_count': len(invalid),
        'suggested_attached_files': suggestions,
        'retry': 'Compare candidate titles and URLs with the intended document, then retry '
                 'using its exact full id. Candidates are suggestions, not resolved reads. '
                 'If none fits, use list_knowledge or search_knowledge_files on the attached library.',
    }
