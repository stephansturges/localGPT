import { btn, icon, node } from './view.js';
import {linkCitations} from './citations.js';
import {researchLink, researchRuns} from './research-links.js';

// Older saved answers can carry private blocks inline. An unfinished block
// stays hidden while streaming, including when a closing tag hasn't arrived.
const privateTags = /<(\/?)(think(?:ing)?|reason(?:ing)?|thought|analysis|code_interpreter|tool_call|tool_response|tool_result|details)\b[^>]*>|<(\|begin_of_thought\||\|end_of_thought\|)>|◁(\/?)think▷/gi;

function publicText(text) {
  if (!text.includes('<') && !text.includes('◁')) return text;
  const stack = [];
  let start = 0, visible = '';
  for (const match of text.matchAll(privateTags)) {
    const tag = match[2]?.toLowerCase() || 'think';
    const close = match[1] || match[4] || match[3]?.toLowerCase() === '|end_of_thought|';
    if (close) {
      if (stack.at(-1) !== tag) continue;
      stack.pop();
      if (!stack.length) start = match.index + match[0].length;
    } else {
      if (tag === 'details' && !stack.length &&
          !/\btype\s*=\s*["']?(?:reasoning|tool_calls?|code_interpreter)\b/i.test(match[0])) continue;
      if (!stack.length) visible += text.slice(start, match.index);
      stack.push(tag);
    }
  }
  return stack.length ? visible : visible + text.slice(start);
}

function textParts(parts) {
  if (typeof parts === 'string') return parts;
  if (!Array.isArray(parts)) return '';
  return parts.filter(p => (p?.type === 'text' || p?.type === 'output_text') &&
    typeof p.text === 'string').map(p => p.text).join('');
}

export function visibleText(message) {
  if (message?.role === 'user') return textParts(message.content);
  if (!message || (message.role && message.role !== 'assistant')) return '';
  // Structured output is authoritative. Never fall back to a flattened
  // transcript of a reasoning-only or tool-only response.
  const text = Array.isArray(message.output) && message.output.length
    ? message.output.filter(item => item?.type === 'message' && (!item.role || item.role === 'assistant'))
      .map(item => textParts(item.content)).filter(Boolean).join('\n\n')
    : textParts(message.content);
  return publicText(text);
}

// Load only when opening a saved chat or sending the first prompt. Use the
// native import path in the deployed client and a bundled one in unit tests.
let format, request;
export function prepareMarkup() {
  if (!request) {
    const loader = typeof __LOCALGPT_FORMATTER__ === 'string'
      ? import(__LOCALGPT_FORMATTER__)
      : import('./formatter.js');
    request = loader.then(m => {format = m.format;}, () => {request = null;});
  }
  return request;
}

function scrollingRegion(el, label) {
  el.tabIndex = 0;
  el.setAttribute('role', 'region');
  el.setAttribute('aria-label', label);
}

function enhanceCode(code) {
  const pre = code.parentElement;
  const language = pre.dataset.language || 'Code';
  const label = language === 'Code' ? 'code' : language + ' code';
  scrollingRegion(pre, label);
  const wrap = node('div', 'replyCode');
  const bar = node('div', 'codeBar');
  const feedback = node('span', 'codeFeedback');
  feedback.setAttribute('role', 'status');
  const copy = btn('Copy ' + label, null, copyCode, 'codeCopy');
  copy.append(icon('copy', 16), 'Copy');
  const toggle = btn('Wrap lines', null, () => {
    const enabled = wrap.classList.toggle('wrapped');
    toggle.setAttribute('aria-pressed', String(enabled));
    toggle.textContent = enabled ? 'Unwrap' : 'Wrap';
  }, 'codeWrap');
  toggle.setAttribute('aria-pressed', 'false');
  toggle.textContent = 'Wrap';
  bar.append(node('span', 'codeLanguage', language), feedback, toggle, copy);
  pre.replaceWith(wrap);
  wrap.append(bar, pre);

  let reset, busy = false;
  async function copyCode() {
    if (busy) return;
    busy = true;
    clearTimeout(reset);
    try {
      await navigator.clipboard.writeText(code.textContent);
      copy.replaceChildren(icon('tick', 16), 'Copied');
      feedback.textContent = 'Code copied to clipboard.';
    } catch {
      // Some mobile browsers disable clipboard access. Leave just the code
      // selected for the user's native copy action.
      window.getSelection()?.selectAllChildren(code);
      copy.replaceChildren('Copy manually');
      feedback.textContent = 'Clipboard unavailable. Select the code and copy it manually.';
    } finally {
      busy = false;
      reset = setTimeout(() => {
        copy.replaceChildren(icon('copy', 16), 'Copy');
        feedback.textContent = '';
      }, 2000);
    }
  }
}

function plain(el, text) {
  const current = el.firstElementChild;
  if (!text) {
    if (el.firstChild) el.replaceChildren();
  } else if (current?.matches('p.plain') && el.childNodes.length === 1) {
    if (current.textContent !== text) current.textContent = text;
  } else {
    const p = document.createElement('p');
    p.className = 'plain';
    p.textContent = text;
    el.replaceChildren(p);
  }
}

export function renderMessage(el, message, streaming = false) {
  const text = visibleText(message);
  if (streaming || !text || message?.role === 'user') return plain(el, text);
  try {
    if (!format) {
      // Preserve a readable and inert answer if loading the formatter fails.
      plain(el, text);
      const pending = el.firstElementChild;
      prepareMarkup().then(() => {
        if (format && pending === el.firstElementChild && pending?.textContent === text && el.isConnected) {
          renderMessage(el, message);
        }
      });
      return;
    }
    const content = format(text);
    if (message.role === 'assistant' && text.includes('[')) linkCitations(content, message.sources);
    // Buttons and scroll regions come from the client, never from Markdown.
    for (const code of content.querySelectorAll('pre > code')) enhanceCode(code);
    for (const table of content.querySelectorAll('table')) {
      const wrap = node('div', 'replyTable');
      scrollingRegion(wrap, 'Scrollable table');
      table.replaceWith(wrap);
      wrap.append(table);
    }
    // The native button opens this same report. Preserve inline text, links to
    // other runs and copied Markdown. Never infer a successful run from prose.
    const runs = researchRuns(message);
    for (const link of content.querySelectorAll('a[href]')) {
      if (runs.length && runs.includes(researchLink(link.href))) {
        const paragraph = link.closest('p');
        if (paragraph?.parentNode === content && paragraph.textContent.trim() === link.textContent.trim()
            && !paragraph.querySelector('img') && paragraph.querySelectorAll('a').length === 1) {
          paragraph.remove();
          continue;
        }
      }
      link.target = '_blank';
      link.rel = 'noopener noreferrer nofollow';
    }
    for (const img of content.querySelectorAll('img')) {
      img.loading = 'lazy';
      img.decoding = 'async';
    }
    el.replaceChildren(content);
  } catch {
    // Keep unusually nested or malformed Markdown readable and inert.
    plain(el, text);
  }
}
