"""Preserve document structure which changes the meaning of extracted evidence."""
import re

from bs4 import BeautifulSoup, Tag, Comment, Declaration, Doctype, ProcessingInstruction
from markdownify import MarkdownConverter

RELATED = {'related news', 'related articles', 'recommended articles', 'recommended for you',
           'you may also like', 'trending', 'latest news', 'more stories', 'read next',
           'related capabilities'}
MAX_DISCOVERED_LINKS = 512


def discover_links(main, base_url):
    """Keep bibliography targets even after a long linked article body.

    Context is literal citation metadata, never evidence from the linked work.
    No domain, subject or language establishes authority here.
    """
    from urllib.parse import urljoin
    from .store import canonical
    try:
        current = canonical(base_url)
    except (ValueError, TypeError):
        return []
    unique = {}
    for tag in main.find_all('a', href=True):
        try:
            url = canonical(urljoin(base_url, tag['href']))
        except (ValueError, TypeError):
            continue
        if len(url) > 4000 or url == current:
            continue  # In-page footnote/back links are not another source.
        record = {'url': url, 'title': tag.get_text(' ', strip=True)[:240]}
        citation = tag.find_parent('cite')
        if citation is None:
            citation = next((parent for parent in tag.parents if isinstance(parent, Tag) and
                             (parent.get('role') in ('doc-biblioentry', 'doc-bibliography') or
                              'references' in parent.get('class', []))), None)
            if citation is not None:
                citation = tag.find_parent('li') or tag.find_parent('p') or tag
        if citation is not None:
            record.update(citation=True, citation_context=citation.get_text(' ', strip=True)[:600])
        if url not in unique or record.get('citation') and not unique[url].get('citation'):
            unique[url] = record
    # Sort only discovery metadata. The evidence document remains unchanged.
    # The bounded inventory is ranked for each question later, before exposing
    # a much smaller subset to the planner or interactive source-reading tools.
    return sorted(unique.values(), key=lambda row: not row.get('citation', False))[:MAX_DISCOVERED_LINKS]


def structured_html(element):
    """Keep spanning cells as HTML instead of inventing a rectangular Markdown table."""
    clone = BeautifulSoup(str(element), 'html.parser')
    for tag in clone.find_all(True):
        tag.attrs = {k: v for k, v in tag.attrs.items()
                     if k in ('rowspan', 'colspan', 'scope', 'start', 'value', 'reversed')}
    return '\n\n' + str(clone) + '\n\n'


class EvidenceConverter(MarkdownConverter):
    def convert_a(self, el, text, parent_tags):
        # Discovery links are returned separately with their resolved source URL.
        return text

    def convert_img(self, el, text, parent_tags):
        # An alt label is not an extraction of pixels or a plotted measurement.
        return ''

    def convert_pre(self, el, text, parent_tags):
        value = el.get_text('', strip=False)
        if not value: return ''
        fence = '`' * max(3, 1 + max((len(x) for x in re.findall(r'`+', value)), default=0))
        language = ''
        for tag in [el, *el.find_all('code')]:
            for cls in tag.get('class', []):
                match = re.fullmatch(r'(?:language|lang)-([A-Za-z0-9_+.-]+)', cls)
                if match: language = match[1]; break
            if language: break
        # Read the original text: the generic converter trims edge whitespace.
        return '\n\n' + fence + language + '\n' + value + ('' if value.endswith('\n') else '\n') + fence + '\n\n'

    def convert_ins(self, el, text, parent_tags):
        return '<ins>' + text + '</ins>'

    def convert_table(self, el, text, parent_tags):
        rows = [r for r in el.find_all('tr') if r.find_parent('table') is el]
        widths = {len(r.find_all(['td', 'th'], recursive=False)) for r in rows}
        if el.find('table') or any(c.has_attr('rowspan') or c.has_attr('colspan')
                                 for c in el.find_all(['td', 'th'])) or len(widths) > 1:
            return structured_html(el)
        return super().convert_table(el, text, parent_tags)

    def convert_td(self, el, text, parent_tags):
        return super().convert_td(el, text.replace('|', '\\|'), parent_tags)

    convert_th = convert_td

    def convert_caption(self, el, text, parent_tags):
        return text.strip() + '\n\n'

    def convert_ol(self, el, text, parent_tags):
        if el.has_attr('reversed') or any(c.has_attr('value') for c in el.find_all('li', recursive=False)):
            return structured_html(el)
        return super().convert_ol(el, text, parent_tags)


def document(raw, base_url=''):
    # HTML void elements (notably malformed img tags) must never swallow following sections.
    soup = BeautifulSoup(raw, 'lxml')
    title = soup.title.get_text(' ', strip=True) if soup.title else ''
    # Navigation is also published as generic containers or layout tables.
    # Remove it before discovery and conversion: conversion deliberately strips
    # classes, after which a navigation table is indistinguishable from data.
    # Use explicit component semantics, never link density or topic words.
    for tag in soup.select('script, style, nav, footer, noscript, form, aside, head, '
                           '[role="navigation"], .navbox'):
        tag.decompose()
    # Article headers often carry the author, publication date and qualifications.
    for tag in soup.find_all('header'):
        if not tag.find_parent(['main', 'article']): tag.decompose()
    for node in soup.find_all(string=lambda value: isinstance(value, (Comment, Declaration, Doctype, ProcessingInstruction))):
        node.extract()
    main = soup.select_one('article.markdown-body') or soup.select_one('#readme') or soup.find('main') or soup.find('article') or soup
    nodes = list(main.descendants)
    for i, node in enumerate(nodes):
        if isinstance(node, Tag) and re.fullmatch(r'h[1-6]', node.name or ''):
            if ' '.join(node.get_text(' ', strip=True).casefold().split()) in RELATED:
                # Remove only the tail after the actual section heading. TOC
                # links and mentions in prose do not end an article.
                for tail in reversed(nodes[i:]): tail.extract()
                break
    links = discover_links(main, base_url) if base_url else []
    converter = EvidenceConverter(heading_style='ATX', bullets='-', strip_pre=None,
                                  sub_symbol='<sub>', sup_symbol='<sup>',
                                  escape_asterisks=False, escape_underscores=False,
                                  table_infer_header=False)
    return title, converter.convert_soup(main), links
