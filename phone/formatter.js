import { Marked } from 'marked';
import DOMPurify from 'dompurify';
function escapeHtml(text) {
  return text.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

const languages = new Map(Object.entries({
  py: 'Python', js: 'JavaScript', javascript: 'JavaScript', ts: 'TypeScript',
  typescript: 'TypeScript', sh: 'Shell', html: 'HTML', css: 'CSS', sql: 'SQL',
  json: 'JSON', yaml: 'YAML', yml: 'YAML', xml: 'XML', php: 'PHP', md: 'Markdown'
}));

function languageLabel(info) {
  // Use only the language. A fence can carry arbitrary metadata after it.
  const token = info?.trim().split(/\s+/, 1)[0];
  if (!token || !/^[a-z][a-z0-9_+#.-]{0,23}$/i.test(token)) return 'Code';
  return languages.get(token.toLowerCase()) || token[0].toUpperCase() + token.slice(1);
}

// Restrict images before sanitization so even a detached parser cannot
// trigger third-party requests. Accept only the authenticated file route.
const fileContent = /^\/api\/v1\/files\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\/content$/i;
const markdown = new Marked({
  gfm: true,
  breaks: true,
  renderer: {
    html({text}) { return escapeHtml(text); },
    code({text, lang}) {
      return `<pre data-language="${languageLabel(lang)}"><code>${escapeHtml(text)}</code></pre>\n`;
    },
    image({href, text}) {
      const alt = escapeHtml(text || 'Image');
      return fileContent.test(href) ? `<img src="${href}" alt="${alt}">` : alt;
    },
    link({href, tokens}) {
      const label = this.parser.parseInline(tokens);
      if (!/^(?:https?:\/\/|\/(?![\/\\])|#)/i.test(href)) return label;
      try {
        const url = new URL(href, location.href);
        if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password) return label;
        return `<a href="${escapeHtml(url.href)}">${label}</a>`;
      } catch {
        return label;
      }
    },
    checkbox({checked}) { return checked ? '☑ ' : '☐ '; }
  }
});

const sanitizeOptions = {
  RETURN_DOM_FRAGMENT: true,
  ALLOW_DATA_ATTR: false,
  ALLOW_ARIA_ATTR: false,
  ALLOWED_TAGS: ['p', 'br', 'hr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6', 'pre', 'code',
    'blockquote', 'strong', 'em', 'del', 'ul', 'ol', 'li', 'a', 'img', 'table', 'thead',
    'tbody', 'tr', 'th', 'td'],
  ALLOWED_ATTR: ['href', 'src', 'alt', 'start', 'align', 'data-language']
};

export function format(text){
  return DOMPurify.sanitize(markdown.parse(text), sanitizeOptions);
}
