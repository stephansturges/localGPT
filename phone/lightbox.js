import {btn, icon, node} from './view.js';

const installed = new WeakMap();
const file = /^\/api\/v1\/files\/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}\/content$/i;
const raster = /^(?:jpe?g|png|apng|webp|gif|bmp|avif|heic|heif|tiff?)$/i;

function eligible(link, image) {
  if (!image?.complete || !image.naturalWidth || !image.naturalHeight) return false;
  const path = link.pathname;
  if (!file.test(path) || link.href !== location.origin + path || image.currentSrc !== link.href) return false;
  const mime = image.dataset.mime?.split(';')[0].trim();
  return mime ? /^image\//i.test(mime) && raster.test(mime.slice(6))
    : raster.test(image.alt.split('.').pop());
}

export function installLightbox(app, thread) {
  if (installed.has(thread)) return installed.get(thread);
  let dismiss;
  function close() {
    dismiss?.();
    dismiss = null;
  }
  installed.set(thread, close);
  thread.addEventListener('click', event => {
    if (dismiss || event.defaultPrevented || event.button || event.altKey || event.shiftKey ||
        event.ctrlKey || event.metaKey || !window.HTMLDialogElement?.prototype.showModal) return;
    const link = event.target.closest('a.attachment');
    const image = link?.querySelector(':scope > img');
    if (!eligible(link, image) || link.hasAttribute('download')) return;
    dismiss = openImage(app, link, image, close);
    event.preventDefault();
  });
  return close;
}

function openImage(app, link, image, close) {
  const dialog = node('dialog', 'lightbox');
  dialog.setAttribute('aria-label', 'Image viewer');
  const head = node('div', 'lightboxHead');
  const title = node('div', 'lightboxName');
  title.append(node('bdi', '', image.alt || 'Image'),
    node('small', '', image.naturalWidth + ' × ' + image.naturalHeight));
  const original = node('a');
  original.href = link.href;
  original.target = '_blank';
  original.rel = 'noopener noreferrer';
  original.setAttribute('aria-label', 'Open original in new tab');
  original.append(icon('jump', 20));
  head.append(btn('Close image', 'close', close), title, original);

  const stage = node('div', 'lightboxStage');
  const tools = node('div', 'lightboxTools');
  const out = btn('Zoom out', null, () => zoom(scale - 1));
  out.textContent = '−';
  const reset = btn('Fit image to screen', null, () => zoom(1));
  const level = node('span');
  level.setAttribute('role','status');
  reset.append(level);
  const plus = btn('Zoom in', 'add', () => zoom(scale + 1));
  tools.append(out, reset, plus);
  dialog.append(head, stage, tools);
  app.append(dialog);
  dialog.showModal();
  dialog.oncancel = e => { e.preventDefault(); close(); };

  // Move the decoded image. No duplicate attachment request, blob or canvas.
  const slot = node('span');
  slot.style.width = image.width + 'px';
  slot.style.height = image.height + 'px';
  image.replaceWith(slot);
  stage.append(image);

  let x = 0, y = 0, scale = 1, drag, lastTap;
  let w, h, fit;
  function measure() {
    w = stage.clientWidth;
    h = stage.clientHeight;
    fit = Math.min(w/image.naturalWidth, h/image.naturalHeight);
    pan(x, y);
  }
  function pan(left, top) {
    const clamp = (v, limit) => Math.max(-limit, Math.min(v, limit));
    x = clamp(left, Math.max(0, (image.naturalWidth*fit*scale - w)/2));
    y = clamp(top, Math.max(0, (image.naturalHeight*fit*scale - h)/2));
    stage.style.setProperty('--image-transform', `translate(${x}px,${y}px) scale(${scale})`);
  }
  function zoom(next, dx = 0, dy = 0) {
    next = Math.max(1, Math.min(next, 4));
    const ratio = next / scale;
    scale = next;
    // Disabling the focused button transfers key events out of the dialog
    // in Chromium. Keep pan and keyboard zoom available at both limits.
    if ((scale === 4 && document.activeElement === plus) ||
        (scale === 1 && document.activeElement === out)) reset.focus({preventScroll:true});
    out.disabled = scale === 1;
    plus.disabled = scale === 4;
    level.textContent = scale + '×';
    stage.classList.toggle('zoomed', scale > 1);
    pan(dx + (x-dx)*ratio, dy + (y-dy)*ratio);
  }
  measure();
  zoom(1);
  const observer = new ResizeObserver(measure);
  observer.observe(stage);
  stage.onpointerdown = e => {
    if (!e.isPrimary || e.button) { drag = lastTap = null; return; }
    stage.setPointerCapture(e.pointerId);
    drag = {id:e.pointerId, left:x, top:y, x:e.clientX, y:e.clientY, t:e.timeStamp};
  };
  stage.onpointermove = e => {
    if (drag?.id !== e.pointerId) return;
    const dx = e.clientX-drag.x, dy = e.clientY-drag.y;
    if (Math.hypot(dx, dy) > 8) drag.moved = true;
    if (scale > 1) pan(drag.left + dx, drag.top + dy);
  };
  stage.onpointercancel = () => { drag = lastTap = null; };
  stage.onpointerup = e => {
    if (drag?.id !== e.pointerId) return;
    const tap = !drag.moved && e.timeStamp-drag.t < 400;
    drag = null;
    if (tap && lastTap && e.timeStamp-lastTap.t < 330 &&
        Math.hypot(lastTap.x-e.clientX, lastTap.y-e.clientY) < 32) {
      const rect = stage.getBoundingClientRect();
      zoom(scale === 1 ? 2 : 1, e.clientX-rect.left-w/2, e.clientY-rect.top-h/2);
      lastTap = null;
    } else lastTap = tap && {t:e.timeStamp, x:e.clientX, y:e.clientY};
  };
  dialog.onkeydown = e => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.key === '+' || e.key === '=') zoom(scale + 1);
    else if (e.key === '-') zoom(scale - 1);
    else if (e.key === '0') zoom(1);
    else if (e.key === 'ArrowLeft') pan(x+48, y);
    else if (e.key === 'ArrowRight') pan(x-48, y);
    else if (e.key === 'ArrowUp') pan(x, y+48);
    else if (e.key === 'ArrowDown') pan(x, y-48);
    else return;
    e.preventDefault();
  };
  return () => {
    observer.disconnect();
    slot.replaceWith(image);
    dialog.close();
    dialog.remove();
    if (link.isConnected) link.focus({preventScroll:true});
  };
}
