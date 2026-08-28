// Tiny DOM helpers plus the shared components: toast, modal, image picker, lightbox.

export function h(tag, attrs = {}, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
    else if (k === 'value') el.value = v;
    else if (v === true) el.setAttribute(k, '');
    else el.setAttribute(k, v);
  }
  for (const kid of kids.flat(3)) {
    if (kid === null || kid === undefined || kid === false) continue;
    el.append(kid.nodeType ? kid : document.createTextNode(String(kid)));
  }
  return el;
}

export const clear = (node) => { while (node.firstChild) node.removeChild(node.firstChild); };
export const mount = (node, ...kids) => { clear(node); node.append(...kids.flat(3).filter(Boolean)); };

/* ---------------- toast ---------------- */
export function toast(message, kind = '') {
  const box = document.getElementById('toasts');
  const t = h('div', { class: 'toast ' + kind, role: 'status' }, message);
  box.append(t);
  setTimeout(() => { t.style.opacity = '0'; t.style.transition = 'opacity .3s'; }, 3200);
  setTimeout(() => t.remove(), 3600);
}
export const ok = (m) => toast(m, 'ok');
export const bad = (m) => toast(m, 'bad');

/* ---------------- modal ---------------- */
export function modal({ title, body, actions = [], wide = false, onClose }) {
  const back = h('div', { class: 'backdrop' });
  const close = () => { back.remove(); document.removeEventListener('keydown', esc); if (onClose) onClose(); };
  const esc = (e) => { if (e.key === 'Escape') close(); };
  const foot = h('footer', {}, actions.map((a) =>
    h('button', {
      class: 'btn ' + (a.kind || ''), type: 'button',
      onclick: async (ev) => {
        const btn = ev.currentTarget;
        if (a.close !== false && !a.onClick) return close();
        btn.disabled = true;
        try { const r = await a.onClick(close); if (r !== false && a.close !== false) close(); }
        finally { btn.disabled = false; }
      }
    }, a.label)));
  const box = h('div', { class: 'modal' + (wide ? ' wide' : ''), role: 'dialog', 'aria-modal': 'true' },
    h('header', {}, h('h2', {}, title), h('span', { class: 'spacer' }),
      h('button', { class: 'btn ghost sm', type: 'button', 'aria-label': 'Close', onclick: close }, '✕')),
    h('div', { class: 'content' }, body),
    actions.length ? foot : null);
  back.append(box);
  back.addEventListener('mousedown', (e) => { if (e.target === back) close(); });
  document.addEventListener('keydown', esc);
  document.body.append(back);
  const first = box.querySelector('input,select,textarea,button');
  if (first) setTimeout(() => first.focus(), 30);
  return close;
}

export function confirmDialog(title, message, { danger = false, confirmLabel = 'Confirm' } = {}) {
  return new Promise((resolve) => {
    modal({
      title,
      body: typeof message === 'string' ? h('p', {}, message) : message,
      onClose: () => resolve(false),
      actions: [
        { label: 'Cancel' },
        { label: confirmLabel, kind: danger ? 'danger' : 'primary', onClick: () => { resolve(true); } }
      ]
    });
  });
}

/* ---------------- images ---------------- */
export const MAX_EDGE = 1280;

export function pickImage() {
  return new Promise((resolve) => {
    const input = h('input', { type: 'file', accept: 'image/*', style: 'display:none' });
    input.addEventListener('change', async () => {
      const file = input.files && input.files[0];
      input.remove();
      if (!file) return resolve(null);
      try { resolve(await resizeToDataUrl(file)); }
      catch (e) { bad(e.message || 'That image could not be read.'); resolve(null); }
    });
    document.body.append(input);
    input.click();
  });
}

export function resizeToDataUrl(file) {
  return new Promise((resolve, reject) => {
    if (!file.type.startsWith('image/')) return reject(new Error('That file is not an image.'));
    const reader = new FileReader();
    reader.onerror = () => reject(new Error('That image could not be read.'));
    reader.onload = () => {
      const img = new Image();
      img.onerror = () => reject(new Error('That image could not be decoded.'));
      img.onload = () => {
        const scale = Math.min(1, MAX_EDGE / Math.max(img.width, img.height));
        const w = Math.max(1, Math.round(img.width * scale));
        const hh = Math.max(1, Math.round(img.height * scale));
        const canvas = h('canvas', { width: w, height: hh });
        const cx = canvas.getContext('2d');
        cx.fillStyle = '#ffffff';
        cx.fillRect(0, 0, w, hh);
        cx.drawImage(img, 0, 0, w, hh);
        let out = canvas.toDataURL('image/jpeg', 0.82);
        if (scale === 1 && file.size < 220 * 1024 && file.type === 'image/png') {
          out = canvas.toDataURL('image/png');
        }
        if (out.length * 0.75 > 2 * 1024 * 1024) {
          out = canvas.toDataURL('image/jpeg', 0.6);
        }
        resolve(out);
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  });
}

export function imgSrc(path) {
  if (!path) return null;
  return path.startsWith('data:') ? path : '/' + path.replace(/^\/+/, '');
}

export function lightbox(src) {
  const box = h('div', { class: 'lightbox', onclick: () => box.remove() }, h('img', { src, alt: '' }));
  document.addEventListener('keydown', function esc(e) {
    if (e.key === 'Escape') { box.remove(); document.removeEventListener('keydown', esc); }
  });
  document.body.append(box);
}

/** Question image: fixed-height contained box that never breaks the layout. */
export function questionImage(path, alt = 'Question image') {
  const src = imgSrc(path);
  if (!src) return null;
  const img = h('img', { src, alt, loading: 'lazy' });
  const box = h('div', { class: 'qimage', onclick: () => lightbox(src) }, img);
  img.addEventListener('error', () => mount(box, h('div', { class: 'img-missing' }, '🖼 image unavailable')));
  return box;
}

/** Choice thumbnail: always 120×120 so rows stay the same height with or without an image. */
export function choiceThumb(path) {
  const src = imgSrc(path);
  if (!src) return null;
  const img = h('img', { src, alt: '', loading: 'lazy' });
  const box = h('div', {
    class: 'choice-thumb',
    onclick: (e) => { e.preventDefault(); e.stopPropagation(); lightbox(src); }
  }, img);
  img.addEventListener('error', () => mount(box, h('div', { class: 'img-missing' }, '🖼')));
  return box;
}

/* ---------------- files ---------------- */

/** Offers a JSON object to the browser as a download. */
export function downloadJson(filename, data) {
  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
  const url = URL.createObjectURL(blob);
  const a = h('a', { href: url, download: filename, style: 'display:none' });
  document.body.append(a);
  a.click();
  setTimeout(() => { a.remove(); URL.revokeObjectURL(url); }, 1000);
}

/** Opens a file picker and returns the parsed JSON, or null if cancelled. */
export function pickJsonFile() {
  return new Promise((resolve, reject) => {
    const input = h('input', { type: 'file', accept: '.json,application/json', style: 'display:none' });
    input.addEventListener('change', () => {
      const file = input.files && input.files[0];
      input.remove();
      if (!file) return resolve(null);
      const reader = new FileReader();
      reader.onerror = () => reject(new Error('That file could not be read.'));
      reader.onload = () => {
        try { resolve({ name: file.name, data: JSON.parse(reader.result) }); }
        catch { reject(new Error(`${file.name} is not valid JSON.`)); }
      };
      reader.readAsText(file);
    });
    document.body.append(input);
    input.click();
  });
}

export function slug(text) {
  return (text || 'quiz').toLowerCase().replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '').slice(0, 60) || 'quiz';
}

/* ---------------- formatting ---------------- */
export const pct = (v) => (v === null || v === undefined ? '—' : `${Math.round(v * 10) / 10}%`);

export function duration(sec) {
  if (sec === null || sec === undefined) return '—';
  const m = Math.floor(sec / 60), s = sec % 60;
  return m ? `${m}m ${s}s` : `${s}s`;
}

export function clock(sec) {
  sec = Math.max(0, Math.floor(sec));
  const m = Math.floor(sec / 60), s = sec % 60;
  return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`;
}

export function when(iso) {
  if (!iso) return '—';
  const d = new Date(iso.replace(' ', 'T'));
  if (isNaN(d)) return iso;
  return d.toLocaleDateString(undefined, { year: 'numeric', month: 'short', day: 'numeric' });
}

export function money(amount, currency) {
  const n = Number(amount || 0);
  return `${currency || 'PHP'} ${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

export function empty(icon, title, detail, action) {
  return h('div', { class: 'empty' },
    h('div', { class: 'ico' }, icon), h('h3', {}, title),
    detail ? h('p', { class: 'sub' }, detail) : null, action || null);
}

export function loading(label = 'Loading…') {
  return h('div', { class: 'skel' }, h('span', { class: 'spin' }), ' ' + label);
}

export function field(labelText, control, hint) {
  return h('label', { class: 'field' }, h('span', {}, labelText), control,
    hint ? h('div', { class: 'hint' }, hint) : null);
}

export const ROLE_LABEL = { superuser: 'Superuser', admin: 'Admin', maker: 'Quiz Maker', student: 'Student' };
