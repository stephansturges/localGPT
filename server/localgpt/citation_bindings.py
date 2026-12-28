"""Protect existing reference destinations during local factual corrections.

This checks provenance structure, not whether a source supports a claim.
"""
import re

from markdown_it import MarkdownIt
from markdown_it.common.utils import normalizeReference


def bindings(body):
    env = {}
    tokens = MarkdownIt('commonmark').parse(body, env)
    found = {}

    def add(label, url):
        found.setdefault(normalizeReference(label), set()).add(url)

    for label, value in env.get('references', {}).items():
        add(label, value['href'])
    # These informal bibliography entries are ordinary paragraphs to Markdown.
    # Reading only inline tokens excludes code fences and indented code examples.
    for token in tokens:
        if token.type != 'inline':
            continue
        for line in token.content.splitlines():
            match = re.match(r'^\[(\d+)\]\s+(.*)', line)
            if not match:
                continue
            label, rest = match.groups()
            direct = re.match(r'<?(https?://[^\s<>]+)', rest)
            if direct:
                add(label, direct[1].rstrip('.,;'))
                continue
            # Also support [2] [Source title](https://...) and reference links.
            parsed = MarkdownIt('commonmark').parseInline(rest, env)
            children = parsed[0].children or []
            if children and children[0].type == 'link_open':
                add(label, children[0].attrGet('href'))
    return found


def preserves_bindings(before, after):
    original = bindings(before)
    if not original:
        return True
    changed = bindings(after)
    return all(changed.get(label) == destinations for label, destinations in original.items())
