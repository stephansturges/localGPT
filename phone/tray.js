// Local files only. Keep the same preview when a sibling is removed, even
// when the caller edits its files array in place.
const trays = new WeakMap();

function sizeLabel(bytes) {
  if (bytes < 1024) return bytes + ' B';
  const unit = bytes < 1024 ** 2 ? 1 : bytes < 1024 ** 3 ? 2 : 3;
  const amount = bytes / 1024 ** unit;
  return Number(amount.toFixed(amount < 10 ? 1 : 0)) + ' ' + ['B', 'KB', 'MB', 'GB'][unit];
}

// Check a short signature before creating an image URL. A renamed SVG or
// text file must never be passed to the image decoder as a preview.
async function raster(file) {
  const b = new Uint8Array(await file.slice(0, 32).arrayBuffer());
  const s = String.fromCharCode(...b);
  if (s.startsWith('\xff\xd8\xff')) return 'image/jpeg';
  if (s.startsWith('\x89PNG\r\n\x1a\n')) return 'image/png';
  if (/^GIF8[79]a/.test(s)) return 'image/gif';
  if (s.startsWith('RIFF') && s.slice(8, 12) === 'WEBP') return 'image/webp';
  if (s.startsWith('BM')) return 'image/bmp';
  if (s.slice(4, 8) === 'ftyp') {
    if (/avif|avis/.test(s)) return 'image/avif';
    if (/heic|heix|hevc|mif1/.test(s)) return 'image/heic';
  }
}

function element(tag, cls, text) {
  const e = document.createElement(tag);
  e.className = cls;
  if (text) e.textContent = text;
  return e;
}

function dispose(card) {
  card.disposed = true;
  if (card.url) URL.revokeObjectURL(card.url);
  card.url = null;
}

async function preview(card) {
  const {file, el, label} = card;
  try {
    const mime = await raster(file);
    if (!mime || card.disposed) return;
    const image = element('img', 'tray-preview');
    image.alt = file.name;
    image.decoding = 'async';
    image.draggable = false;
    card.url = URL.createObjectURL(file.slice(0, file.size, mime));
    image.src = card.url;
    await image.decode();
    if (card.disposed) return;
    label.replaceWith(image);
    el.classList.add('tray-photo');
  } catch {
    // Unsupported formats (including some HEIC photos) keep the file chip.
    dispose(card);
  } finally {
    el.classList.remove('tray-loading');
  }
}

function makeCard(file) {
  const el = element('div', 'tray-item');
  el.setAttribute('role', 'listitem');
  const label = element('div', 'tray-info');
  const ext = file.name.match(/^.+\.([a-z0-9]{1,10})$/i)?.[1]?.toUpperCase();
  const name = element('bdi', 'tray-name', file.name);
  name.title = file.name;
  label.append(name, element('small', 'tray-meta', (ext ? ext + ' · ' : '') + sizeLabel(file.size)));
  const remove = element('button', 'tray-remove');
  remove.type = 'button';
  remove.setAttribute('aria-label', 'Remove ' + file.name);
  const mark = element('span', 'tray-cross', '×');
  mark.setAttribute('aria-hidden', 'true');
  remove.append(mark);
  el.append(label, remove);
  const card = {el, label, file, remove};
  if (file.size > 0 && file.size <= 20 * 1024 ** 2 && !/svg/i.test(file.type) && !/\.svgz?$/i.test(file.name)
      && (/^image\//i.test(file.type) || /\.(?:jpe?g|png|gif|webp|heic|heif|avif|bmp)$/i.test(file.name))) {
    el.classList.add('tray-loading');
    preview(card);
  }
  return card;
}

export function renderTray(trail, files, onRemove) {
  const old = trays.get(trail) || [];
  const previous = old.slice();
  const focused = old.findIndex(card => card.remove === document.activeElement);
  const next = files.map((file, i) => {
    const index = previous.findIndex(card => card.file === file);
    const card = index < 0 ? makeCard(file) : previous.splice(index, 1)[0];
    card.remove.onclick = () => onRemove(i);
    return card;
  });
  previous.forEach(dispose);
  trays.set(trail, next);
  trail.classList.add('tray');
  trail.setAttribute('role', 'list');
  trail.setAttribute('aria-label', 'Attachments');
  trail.replaceChildren(...next.map(card => card.el));
  if (focused !== -1) {
    const target = next.find(card => card === old[focused]) || next[Math.min(focused, next.length - 1)];
    (target?.remove || trail.parentElement?.querySelector('#chat-input'))?.focus();
  } else if (old.length && next.length > old.length && !previous.length) {
    trail.scrollLeft = trail.scrollWidth;
  } else if (!old.length || previous.length === old.length) {
    trail.scrollLeft = 0;
  }
}
