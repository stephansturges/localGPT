"""Carry archived provenance through native citation markers and source previews."""
import copy
from functools import wraps
import html
import json
from urllib.parse import urlsplit
import os


def original_url(record):
    url = record.get('source_url')
    if not isinstance(url, str) or any(character.isspace() or ord(character) < 32 for character in url):
        return None
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
            return None
    except ValueError:
        return None
    return url


def archive_source(url, text, file_id=None, title=None):
    # Match native fetch_url's external-source convention. The original URL,
    # rather than an internal filename, is the citation identity and destination.
    metadata = {'source': url, 'url': url, 'name': title or url,
                'evidence_kind': 'archived_source'}
    if file_id:
        metadata['file_id'] = file_id
    return {'source': {'id': url, 'name': url}, 'document': [text], 'metadata': [metadata]}


def wrap_sources(original):
    @wraps(original)
    def convert(tool_name, tool_params, tool_result, tool_id=''):
        encoded = isinstance(tool_result, str)
        try:
            data = json.loads(tool_result) if encoded else tool_result
        except (ValueError, TypeError):
            return original(tool_name, tool_params, tool_result, tool_id)
        if isinstance(data, dict) and 'error' in data:
            return original(tool_name, tool_params, tool_result, tool_id)
        if tool_id == 'local_wikipedia' and isinstance(data, dict):
            records = data.get('results', [data])
            sources = []
            for record in records if isinstance(records, list) else []:
                if not isinstance(record, dict) or record.get('evidence_kind') != 'local_wikipedia':
                    continue
                url = record.get('url', '')
                try:
                    parsed = urlsplit(url)
                except (ValueError, TypeError):
                    continue
                if parsed.scheme != 'https' or (not parsed.netloc or parsed.netloc != os.environ.get('LOCALGPT_WIKI_HOST')) or parsed.path != '/wikipedia/article':
                    continue
                passages = [p.get('text') for p in record.get('passages', []) if isinstance(p, dict) and isinstance(p.get('text'), str)]
                if not passages:
                    continue
                title = str(record.get('title', 'Wikipedia')) + ' · ' + str(record.get('language', '')) + ' · ' + str(record.get('snapshot', ''))
                metadata = {'source': url, 'url': url, 'name': title, 'evidence_kind': 'local_wikipedia', 'snapshot': record.get('snapshot')}
                sources.append({'source': {'id': url, 'name': title}, 'document': ['\n\n'.join(passages)], 'metadata': [metadata]})
            return sources
        if tool_name in ('view_knowledge_file', 'view_file') and isinstance(data, dict):
            if data.get('evidence_kind') == 'generated_overview':
                # Keep the tool result accessible, but do not promote a generated
                # working document into the independent-source citation catalog.
                return []
            if data.get('evidence_kind') == 'archived_source' and (url := original_url(data)):
                text = data.get('text') if isinstance(data.get('text'), str) else data.get('content')
                if isinstance(text, str) and text:
                    return [archive_source(url, text, data.get('id'), data.get('title'))]
                return []
        if tool_name in ('query_knowledge_files', 'query_chat_files') and isinstance(data, list) and all(isinstance(row, dict) for row in data):
            rows = [row for row in data if row.get('evidence_kind') != 'generated_overview']
            if not rows:
                return []
            result = original(tool_name, tool_params, json.dumps(rows, ensure_ascii=False) if encoded else rows, tool_id)
            records = {row['file_id']: row for row in rows if row.get('file_id')
                       and row.get('evidence_kind') == 'archived_source' and original_url(row)}
            result = copy.deepcopy(result)
            for source in result:
                record = records.get(source.get('source', {}).get('id'))
                if not record:
                    continue
                url = original_url(record)
                source['source'] = {'id': url, 'name': url}
                for metadata in source.get('metadata', []):
                    metadata.update(source=url, url=url, evidence_kind='archived_source')
            return result
        # Unannotated uploaded documents and other tools retain native behavior.
        return original(tool_name, tool_params, tool_result, tool_id)
    return convert


def wrap_context(original):
    @wraps(original)
    def render(sources, *args, **kwargs):
        safe = copy.deepcopy(sources)
        for source in safe:
            identity = source.get('source', {})
            if any(meta.get('evidence_kind') in ('archived_source', 'local_wikipedia') and meta.get('url') == identity.get('id')
                   for meta in source.get('metadata', [])):
                # Native context concatenates these attributes without escaping.
                # Escape only our external identities; preserve the raw metadata
                # source key so numbering/deduplication continues to use real URLs.
                for key in ('id', 'name'):
                    if isinstance(identity.get(key), str):
                        identity[key] = html.escape(identity[key], quote=True)
        return original(safe, *args, **kwargs)
    return render


def install():
    import open_webui.utils.middleware as middleware
    for name, wrapper in (('get_citation_source_from_tool_result', wrap_sources),
                          ('get_source_context', wrap_context)):
        original = getattr(middleware, name)
        if not getattr(original, '_localgpt_native_citations', False):
            selected = wrapper(original)
            selected._localgpt_native_citations = True
            setattr(middleware, name, selected)
