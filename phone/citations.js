// Called only after the socket's active chat and message checks. Reloaded
// messages already carry this same catalog in history.messages[id].sources.
export function receiveSources(message, type, data) {
  if ((type === 'source' || type === 'citation') && data && typeof data === 'object') {
    if (!Array.isArray(message.sources)) message.sources = [];
    message.sources.push(data);
  } else if ((type === 'chat:completion' || type === 'response:completion') && data?.sources?.length &&
             Array.isArray(data.sources)) {
    message.sources = data.sources.slice();
  }
}

function destination(value) {
  if (typeof value !== 'string' || !/^https?:\/\/[^/]/i.test(value) || /[\s\\\x00-\x1f\x7f]/.test(value)) return null;
  try {
    const url = new URL(value);
    return url.username || url.password ? null : url.href;
  } catch { return null; }
}

export function citationLinks(sources) {
  // Match WebUI get_source_context: zip document and metadata, number each
  // identity once, and reserve positions even for files and unusable URLs.
  const ids = new Map();
  for (const item of Array.isArray(sources) ? sources : []) {
    if (!Array.isArray(item?.document) || !Array.isArray(item.metadata)) continue;
    const count = Math.min(item.document.length, item.metadata.length);
    for (let i = 0; i < count; i++) {
      const meta = item.metadata[i];
      const id = meta?.source || item.source?.id || 'N/A';
      const href = destination(id);
      const valid = href && (!meta?.url || destination(meta.url) === href);
      if (!ids.has(id) || !valid) ids.set(id, valid ? href : null);
    }
  }
  return [...ids.values()];
}

export function linkCitations(fragment, sources) {
  const links = citationLinks(sources);
  if (!links.some(Boolean)) return;
  const walker = document.createTreeWalker(fragment, NodeFilter.SHOW_TEXT);
  const nodes = [];
  while (walker.nextNode()) {
    const text = walker.currentNode;
    if (text.data.includes('[') && !text.parentElement?.closest('a, pre, code')) nodes.push(text);
  }
  for (const text of nodes) {
    const replacement = document.createDocumentFragment();
    let start = 0;
    for (const match of text.data.matchAll(/\[([1-9]\d{0,5})\]/g)) {
      const href = links[Number(match[1]) - 1];
      if (!href) continue;
      const link = document.createElement('a');
      link.href = href;
      link.textContent = match[0];
      link.setAttribute('aria-label', 'Source ' + match[1] + ' on ' + link.hostname);
      replacement.append(text.data.slice(start, match.index), link);
      start = match.index + match[0].length;
    }
    if (start) {
      replacement.append(text.data.slice(start));
      text.replaceWith(replacement);
    }
  }
}
