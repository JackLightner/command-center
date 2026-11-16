/* notebook.js: the Notebook tab. Pages in nested folders, written in a Notion-like editor (TipTap, saved
   locally in vendor/tiptap/ by tools/vendor_tiptap.py). An ES module, so it runs after live.js.

   The server is the source of truth (db.py notebook functions). A note is loaded on its own (GET /notes/<id>),
   edited here, and saved 0.8 s after you stop typing (PATCH with base_version). If the note changed elsewhere
   (Claude via MCP) the server refuses with 409 and the current note, and we ask which version to keep, so
   nothing is overwritten silently. Notes stay outside live.js's 500 ms diff loop and 20 s refresh: a refresh
   can never swap text under the cursor.

   Node and mark names must match app/notedoc.py (callout, embed, noteLink, preformatted, image caption...).
   A note of kind 'board' is a whiteboard: drawBoard() hands the page to boards.js (imported the first time one
   opens) and the same saving, conflicts, tree and Trash apply; NB.board stands in for NB.editor.

   Print mode: web/print-note.html (made by build_web.py) loads this same file with body.nb-print. Instead of the
   Notebook tab it draws one page, read-only, as tall as its content (printNote), so Edge can print it to a PDF
   (GET /api/notes/<id>/pdf, app/pdfexport.py). Embeds print as link cards; boards are not supported. */
import {
  Editor, Extension, Node, mergeAttributes, StarterKit, Underline, Subscript, Superscript, Highlight, TextStyle,
  Color, FontFamily, TextAlign, Link, TaskList, TaskItem, Placeholder, Table, TableRow, TableCell, TableHeader, Image,
  Suggestion
} from './vendor/tiptap/index.js';
import { Selection, TextSelection, PluginKey } from './vendor/tiptap/tiptap-pm__state.js';

const L = window.__live;
const PRINT = document.body.classList.contains('nb-print');               // web/print-note.html: the PDF's page
const SAVE_DELAY = 800, SAVE_MAX_WAIT = 5000, REFRESH_MS = 20000;
const FONTS = { default: 'Default', serif: 'Serif', mono: 'Mono' };
const TEXT_COLORS = [['Default', null], ['Gray', '#9b9a97'], ['Brown', '#b48a6b'], ['Orange', '#e0915f'], ['Yellow', '#d8b85a'],
  ['Green', '#7fbf8f'], ['Blue', '#6fa8dc'], ['Purple', '#a98bd6'], ['Pink', '#d77fa7'], ['Red', '#e98d8d']];
const BG_COLORS = [['Default', null], ['Gray', 'rgba(155,155,155,.25)'], ['Brown', 'rgba(161,120,85,.32)'], ['Orange', 'rgba(217,119,87,.3)'],
  ['Yellow', 'rgba(214,180,70,.3)'], ['Green', 'rgba(110,170,120,.3)'], ['Blue', 'rgba(90,140,200,.32)'],
  ['Purple', 'rgba(150,110,200,.32)'], ['Pink', 'rgba(200,100,150,.3)'], ['Red', 'rgba(220,100,100,.3)']];
/* table cell highlights use the text highlight colours, so the two match: [label, name (stored in the page, notedoc.CELL_COLORS), colour] */
const CELL_COLORS = BG_COLORS.map(c => [c[0], c[1] && c[0].toLowerCase(), c[1]]);
const CELL_FILL = Object.fromEntries(CELL_COLORS.filter(c => c[1]).map(c => [c[1], c[2]]));
const CELL_OLD = { grey: 'gray', violet: 'purple', rose: 'pink', teal: 'green' };   // 0.73's own colours, shown as their nearest
const cellName = v => (v && (CELL_FILL[v] ? v : CELL_OLD[v])) || null;
const INLINE_FONTS = [['Default', null, 'var(--ui)'], ['Sans', '"Segoe UI", system-ui, sans-serif', '"Segoe UI", sans-serif'],
  ['Serif', 'Georgia, "Times New Roman", serif', 'Georgia, serif'], ['Mono', '"Cascadia Mono", Consolas, monospace', 'Consolas, monospace']];
const ALIGNS = [['left', 'Left', 'M4 6h16M4 12h10M4 18h13'], ['center', 'Center', 'M4 6h16M7 12h10M5.5 18h13'],
  ['right', 'Right', 'M4 6h16M10 12h10M7 18h13'], ['justify', 'Justify', 'M4 6h16M4 12h16M4 18h16']];
const EMOJIS = '📝 📌 💡 ✅ 🎯 🚀 📈 📊 🧪 🔍 🗓️ 📣 ✉️ 💬 🧠 📚 🗂️ 📁 ⭐ 🔥 ⚡ 🌱 🛠️ 🧩 💰 🛒 🎁 🏷️ 🎉 🤝 👥 🙋 ⚠️ ❗ ❓ 🔒 🔗 🖼️ 🎥 🧾 🏁 ⏳ 🌀 🌙 ☕ 🍀 🦉 🐢'.split(' ');
const EMBED_OK = /^https:\/\/(www\.youtube(-nocookie)?\.com\/embed\/|player\.vimeo\.com\/video\/|www\.loom\.com\/embed\/|www\.figma\.com\/embed|docs\.google\.com\/)/;
const SAFE_HREF = /^(https?:\/\/[^\s/]|mailto:[^\s]|#notebook\/\d+$)/i;

/* ================================================================ state */
const T = { folders: [], notes: [], shared: [], loaded: false };               // the tree (no bodies)
const NB = { cur: null, editor: null, board: null, view: null, nb: null, host: null, scope: 0, side: null, main: null, opening: 0, stale: false, newFolder: null, renaming: null };
/* A campaign's own notes (Campaigns > Notes) run on this same page. While a campaign is chosen NB.scope is its id: the tree and every
   call are for that campaign only, and links point at #campaigns/<id>/notes/<note>. campaigns.js moves .nb into its tab and calls
   __notebook.attach(id, host) / detach(). The Notebook itself never sees these pages (the server keeps them apart). */
const base = () => NB.scope ? '#campaigns/' + NB.scope + '/notes' : '#notebook';
const lastKey = () => 'nb.last' + (NB.scope ? '.c' + NB.scope : '');
const withScope = o => NB.scope ? Object.assign({ campaign_id: NB.scope }, o) : o;
function sharedOf(id) { return NB.scope ? T.shared.find(n => n.id === id) || null : null; }      // a Notebook page a campaign page links to
function hrefOf(id) { return NB.scope && !T.notes.some(n => n.id === id) ? '#notebook/' + id : base() + '/' + id; }
const SET = { brand: true };                                       // the saved setting: Command Center header on a page's PDF (server setting pdf_branding)
const SV = { pending: {}, first: 0, timer: null, inflight: null, conflict: null, offline: false, error: null, retry: 3000 };

/* ================================================================ helpers */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const svg = (d, cls) => '<svg class="ic' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
const use = (name, cls) => '<svg class="ic' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
const I = {
  chev: 'M6 9l6 6 6-6', plus: 'M12 5v14M5 12h14', page: 'M7 3h7l5 5v13H7zM14 3v5h5', folder: 'M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z',
  star: 'M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z', link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  smile: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14a4 4 0 0 0 7 0M9 9.5h.01M15 9.5h.01', unlink: 'M10 14a4 4 0 0 0 5.7 0l1.3-1.3M14 10a4 4 0 0 0-5.7 0L7 11.3M4 4l16 16',
  board: 'M3 4.5h18v12H3zM12 16.5V20M8 20h8M7 8.5h4v4H7zM14 10.5h3',
  clip: 'M16.5 6.5l-7.8 7.8a2 2 0 0 0 2.8 2.8l7.8-7.8a4 4 0 0 0-5.6-5.6l-7.8 7.8a6 6 0 0 0 8.5 8.5L20 14'
};
function el(html) { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; }
function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }
function say(msg) { if (typeof toast === 'function') toast(esc(msg)); }
function noteOf(id) { return T.notes.find(n => n.id === id) || null; }
function folderOf(id) { return T.folders.find(f => f.id === id) || null; }
function titleOf(n) { return (n && n.title) || 'Untitled'; }
function iconOf(n) { return n.icon ? esc(n.icon) : svg(n.kind === 'board' ? I.board : I.page); }
function active() {
  if (NB.scope) return !!(NB.host && NB.host.isConnected && NB.host.closest('.view.is-active'));
  return !!(NB.view && NB.view.classList.contains('is-active') && !NB.scope);
}

/* the page's own fetch: like live.js's api() but keeps the response body on errors (409 carries `current`) */
function call(method, path, body, extra) {
  return fetch('/api' + path, Object.assign({
    method, cache: 'no-store', headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined
  }, extra || {})).then(r => r.json().catch(() => null).then(j => {
    if (!r.ok) { const e = new Error((j && j.error) || ('Request failed (' + r.status + ')')); e.status = r.status; e.body = j; throw e; }
    return j;
  }), err => { const e = new Error('Network error'); e.network = true; e.cause = err; throw e; });
}

/* "Edited 5 minutes ago"; the server's times are local 'YYYY-MM-DD HH:MM:SS' */
function ago(s) {
  if (!s) return '';
  const t = new Date(s.replace(' ', 'T')).getTime(), m = Math.round((Date.now() - t) / 60000);
  if (!isFinite(m) || m < 1) return 'just now';
  if (m < 60) return m + (m === 1 ? ' minute ago' : ' minutes ago');
  const h = Math.round(m / 60);
  if (h < 24) return h + (h === 1 ? ' hour ago' : ' hours ago');
  const d = new Date(t);
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' });
}

/* ================================================================ editor schema (matches app/notedoc.py) */
const Callout = Node.create({
  name: 'callout', group: 'block', content: 'block+', defining: true,
  addAttributes() { return { icon: { default: '💡' }, color: { default: 'note' } }; },
  parseHTML() {
    return [{ tag: 'div[data-callout]', contentElement: '.nb-callout-body',
      getAttrs: d => ({ icon: d.getAttribute('data-icon') || '💡', color: d.getAttribute('data-callout') || 'note' }) }];
  },
  renderHTML({ node }) {
    return ['div', { class: 'nb-callout', 'data-callout': node.attrs.color || 'note', 'data-icon': node.attrs.icon || '💡' },
      ['span', { class: 'nb-callout-ic', contenteditable: 'false' }, node.attrs.icon || '💡'], ['div', { class: 'nb-callout-body' }, 0]];
  },
  /* same DOM as renderHTML, but the icon is a button that opens the emoji picker (`cico`) while the page can be edited */
  addNodeView() {
    return ({ node, getPos, editor }) => {
      const dom = document.createElement('div'), body = document.createElement('div');
      const ic = document.createElement(editor.isEditable ? 'button' : 'span');
      dom.className = 'nb-callout'; body.className = 'nb-callout-body'; ic.className = 'nb-callout-ic'; ic.contentEditable = 'false';
      if (editor.isEditable) {
        ic.type = 'button'; ic.title = 'Change icon'; ic.setAttribute('aria-label', 'Change icon'); ic.setAttribute('aria-haspopup', 'dialog');
        ic.addEventListener('mousedown', e => e.preventDefault());           // keep the text cursor where it was
        ic.addEventListener('click', () => cico.open(ic, getPos, editor));
      }
      dom.append(ic, body);
      const paint = n => {
        dom.dataset.callout = n.attrs.color || 'note'; dom.dataset.icon = n.attrs.icon || '💡'; ic.textContent = n.attrs.icon || '💡';
      };
      paint(node);
      return {
        dom, contentDOM: body,
        update: n => { if (n.type.name !== 'callout') return false; paint(n); return true; },
        stopEvent: e => ic.contains(e.target),
        ignoreMutation: m => m.type !== 'selection' && !body.contains(m.target)
      };
    };
  }
});

const Preformatted = Node.create({
  name: 'preformatted', group: 'block', content: 'text*', marks: '', code: true, defining: true,
  parseHTML() { return [{ tag: 'pre.nb-pre', preserveWhitespace: 'full', priority: 60 }]; },
  renderHTML() { return ['pre', { class: 'nb-pre' }, 0]; }
});

const NoteLink = Node.create({
  name: 'noteLink', group: 'inline', inline: true, atom: true, selectable: true,
  addAttributes() { return { id: { default: null }, title: { default: null } }; },
  parseHTML() { return [{ tag: 'a[data-note]', getAttrs: a => ({ id: +a.getAttribute('data-note') || null, title: a.textContent }) }]; },
  renderHTML({ node }) {
    const n = noteOf(node.attrs.id);                                     // show the note's current title
    return ['a', { class: 'nb-nlink', 'data-note': node.attrs.id, href: hrefOf(node.attrs.id) },
      n ? titleOf(n) : (node.attrs.title || 'Missing page')];
  },
  renderText({ node }) { return node.attrs.title || ''; },
  addNodeView() {
    return ({ node }) => {
      const a = document.createElement('a'), v = { a, node };
      a.className = 'nb-nlink'; a.contentEditable = 'false';
      paintLink(a, node); LINK_VIEWS.add(v);
      return {
        dom: a,
        update: n => { if (n.type.name !== 'noteLink') return false; v.node = n; paintLink(a, n); return true; },
        destroy: () => LINK_VIEWS.delete(v)
      };
    };
  }
});

/* captions under images and embeds: a plain input inside the node view, written into the node's `caption` */
function captionField(getPos, editor, type) {
  if (PRINT) { const d = document.createElement('div'); d.className = 'nb-cap-in'; return d; }   // plain text on the PDF
  const cap = document.createElement('input');
  cap.className = 'nb-cap-in'; cap.placeholder = 'Add a caption'; cap.setAttribute('aria-label', 'Caption'); cap.spellcheck = true;
  cap.addEventListener('input', () => {
    const pos = getPos(); if (typeof pos !== 'number') return;
    const n = editor.state.doc.nodeAt(pos); if (!n || n.type.name !== type) return;
    const v = cap.value.trim() ? cap.value : null;
    if (n.attrs.caption !== v) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, null, Object.assign({}, n.attrs, { caption: v })));
  });
  cap.addEventListener('keydown', e => {
    const pos = getPos(); if (typeof pos !== 'number') return;
    if (e.key === 'Enter' || e.key === 'ArrowDown' || e.key === 'Escape') {      // on to the line below (made if there is none)
      e.preventDefault();
      const n = editor.state.doc.nodeAt(pos), after = pos + n.nodeSize;
      const tr = editor.state.tr;
      if (after >= tr.doc.content.size) tr.insert(after, editor.schema.nodes.paragraph.create());
      tr.setSelection(Selection.near(tr.doc.resolve(after + 1)));
      editor.view.dispatch(tr.scrollIntoView()); editor.view.focus();
    }
    if (e.key === 'ArrowUp' || (e.key === 'Backspace' && !cap.value)) { e.preventDefault(); editor.commands.setNodeSelection(pos); editor.view.focus(); }
  });
  return cap;
}
function setCaption(cap, n) {
  if (PRINT) { cap.textContent = n.attrs.caption || ''; return; }
  if (document.activeElement !== cap) cap.value = n.attrs.caption || '';
}

const Embed = Node.create({
  name: 'embed', group: 'block', atom: true, draggable: true,
  addAttributes() { return { src: { default: null }, caption: { default: null } }; },
  parseHTML() { return [{ tag: 'div[data-embed]', getAttrs: d => ({ src: d.getAttribute('data-embed'), caption: d.getAttribute('data-caption') }) }]; },
  renderHTML({ node }) {
    const { src, caption } = node.attrs, out = ['div', { class: 'nb-embed', 'data-embed': src, 'data-caption': caption }];
    if (!PRINT && src && EMBED_OK.test(src)) {
      out.push(['iframe', { src, title: caption || 'Embedded media', loading: 'lazy', allowfullscreen: 'true', referrerpolicy: 'strict-origin-when-cross-origin',
        sandbox: 'allow-scripts allow-same-origin allow-presentation allow-popups' }]);
    } else out.push(['a', { href: src && SAFE_HREF.test(src) ? src : null, target: '_blank', rel: 'noopener noreferrer' }, caption || src || 'Embedded media']);
    if (caption) out.push(['div', { class: 'nb-cap' }, caption]);
    return out;
  },
  addNodeView() {
    return ({ node, getPos, editor }) => {
      const box = document.createElement('div'), frame = document.createElement('div'), cap = captionField(getPos, editor, 'embed');
      box.className = 'nb-embed'; frame.className = 'nb-embed-frame';
      box.append(frame, cap);
      let shown = null;
      const paint = n => {
        const src = n.attrs.src || '';
        if (src !== shown) {
          shown = src; frame.innerHTML = '';
          if (!PRINT && src && EMBED_OK.test(src)) {                        // a player can't print: it becomes a link card
            const f = document.createElement('iframe');
            Object.entries({ src, title: n.attrs.caption || 'Embedded media', loading: 'lazy', allowfullscreen: 'true',
              referrerpolicy: 'strict-origin-when-cross-origin', sandbox: 'allow-scripts allow-same-origin allow-presentation allow-popups' })
              .forEach(([k, v]) => f.setAttribute(k, v));
            frame.appendChild(f);
          } else {
            const a = document.createElement('a');
            if (SAFE_HREF.test(src)) a.href = src;
            a.target = '_blank'; a.rel = 'noopener noreferrer'; a.className = 'nb-embed-card';
            a.innerHTML = svg(I.link) + '<span><b></b><small></small></span>';
            a.querySelector('b').textContent = n.attrs.caption || hostOf(src) || 'Link';
            a.querySelector('small').textContent = PRINT ? src : src + ' · Ctrl+click to open';
            frame.appendChild(a);
          }
        }
        setCaption(cap, n); box.classList.toggle('nb-nocap', !n.attrs.caption);
      };
      paint(node);
      return {
        dom: box, update: n => { if (n.type.name !== 'embed') return false; paint(n); return true; },
        stopEvent: e => e.target === cap, ignoreMutation: () => true,
        selectNode: () => box.classList.add('ProseMirror-selectednode'), deselectNode: () => box.classList.remove('ProseMirror-selectednode')
      };
    };
  }
});
function hostOf(u) { try { return new URL(u).hostname.replace(/^www\./, ''); } catch (e) { return ''; } }

/* Resizing an image: grab handles on all four edges and corners (IMG_HANDLES), proportions kept. `width` is a whole percent of the text column (10-100, the
   range notedoc.py IMAGE_WIDTH_MIN / MAX keeps), null = natural size. While you drag only the DOM changes; letting go
   is one transaction (one undo step, one autosave). It snaps to IMG_SNAPS and to the natural size within IMG_PULL px
   (Shift = no snapping); each catch pulses the bar (and vibrates where a device can). Double-click a bar = natural size.
   With the image selected, [ and ] step down / up through the same stops. */
/* grab handles: which way each one moves the picture's edge (x, y); all of them keep its proportions */
const IMG_HANDLES = { l: [-1, 0], r: [1, 0], t: [0, -1], b: [0, 1], tl: [-1, -1], tr: [1, -1], bl: [-1, 1], br: [1, 1] };
const IMG_SNAPS = [25, 33, 50, 66, 75, 100], IMG_PULL = 8, IMG_MIN_PX = 80, IMG_MIN_PCT = 10;
const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
function imgPct(v) { const w = Number(v); return Number.isFinite(w) && w >= IMG_MIN_PCT && w <= 100 ? Math.round(w) : null; }
function imgSetWidth(editor, pos, w) {
  const n = editor.state.doc.nodeAt(pos); if (!n || n.type.name !== 'image') return false;
  w = imgPct(w);
  if ((n.attrs.width ?? null) !== w) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, null, Object.assign({}, n.attrs, { width: w })));
  return true;
}
/* the stops for one image, in percent of its column: IMG_SNAPS plus its natural size when that fits */
function imgStops(fig, img) {
  const col = fig.getBoundingClientRect().width || 1, nat = img.naturalWidth ? img.naturalWidth / col * 100 : null;
  const s = IMG_SNAPS.map(p => ({ pct: p, natural: false }));
  if (nat && nat < 100 && nat >= IMG_MIN_PCT) s.push({ pct: nat, natural: true });
  return { col, nat, stops: s.sort((a, b) => a.pct - b.pct) };
}
function imgStep(editor, dir) {
  const sel = editor.state.selection, n = sel.node;
  if (!n || n.type.name !== 'image') return false;
  const fig = editor.view.nodeDOM(sel.from), img = fig && fig.querySelector('img');
  if (!img || !img.naturalWidth) return true;
  const { col, nat, stops } = imgStops(fig, img), now = img.getBoundingClientRect().width / col * 100;
  const next = dir > 0 ? stops.find(s => s.pct > now + 0.5) : stops.slice().reverse().find(s => s.pct < now - 0.5);
  if (!next) return true;
  imgSetWidth(editor, sel.from, next.natural || (nat && Math.abs(next.pct - nat) < 0.5) ? null : next.pct);
  return true;
}
function pulse(node, frames, ms) { if (!calm() && node.animate) node.animate(frames, { duration: ms, easing: 'cubic-bezier(.34,1.56,.64,1)' }); }

const Figure = Image.extend({
  addAttributes() {
    return Object.assign({}, this.parent && this.parent(), {
      caption: { default: null, parseHTML: img => { const f = img.closest('figure'); const c = f && f.querySelector('figcaption'); return c ? c.textContent : null; } },
      width: { default: null, parseHTML: img => imgPct(img.getAttribute('data-width')),
        renderHTML: a => a.width ? { 'data-width': a.width, style: 'width:' + a.width + '%' } : {} }
    });
  },
  addKeyboardShortcuts() {
    return { ']': () => imgStep(this.editor, 1), '[': () => imgStep(this.editor, -1) };
  },
  renderHTML({ HTMLAttributes }) {
    const a = Object.assign({}, HTMLAttributes), cap = a.caption;
    delete a.caption;
    const img = ['img', mergeAttributes(this.options.HTMLAttributes, a)];
    return cap ? ['figure', { class: 'nb-fig' }, img, ['figcaption', {}, cap]] : ['figure', { class: 'nb-fig' }, img];
  },
  addNodeView() {
    return ({ node, getPos, editor }) => {
      const fig = document.createElement('figure'), box = document.createElement('div'), img = document.createElement('img');
      const cap = captionField(getPos, editor, 'image'), broken = document.createElement('div');
      fig.className = 'nb-fig'; box.className = 'nb-fig-box'; img.draggable = false;
      broken.className = 'nb-broken'; broken.textContent = 'This image couldn’t be loaded'; broken.hidden = true;
      box.appendChild(img);
      fig.append(box, broken, cap);
      const bars = editor.isEditable ? Object.keys(IMG_HANDLES).map(side => {
        const b = document.createElement('span');
        b.className = 'nb-rs nb-rs-' + side; b.dataset.side = side; b.contentEditable = 'false';
        b.appendChild(document.createElement('i'));                          // the part you see (and that pulses)
        b.setAttribute('role', 'slider'); b.setAttribute('aria-label', 'Image size');
        b.setAttribute('aria-orientation', IMG_HANDLES[side][0] ? 'horizontal' : 'vertical');
        b.setAttribute('aria-valuemin', String(IMG_MIN_PCT)); b.setAttribute('aria-valuemax', '100');
        b.addEventListener('pointerdown', e => grab(e, side));
        b.addEventListener('dblclick', e => { e.preventDefault(); e.stopPropagation(); const p = getPos(); if (typeof p === 'number') imgSetWidth(editor, p, null); });
        box.appendChild(b);
        return b;
      }) : [];
      const chip = document.createElement('span');
      chip.className = 'nb-rs-chip'; chip.hidden = true; chip.setAttribute('aria-hidden', 'true');
      if (bars.length) box.appendChild(chip);
      let drag = null;
      const setLive = pct => { box.style.width = pct + '%'; img.style.width = '100%'; };
      function grab(e, side) {
        if (e.button !== 0 || !img.naturalWidth) return;
        e.preventDefault(); e.stopPropagation();
        const pos = getPos(); if (typeof pos !== 'number') return;
        editor.commands.setNodeSelection(pos);
        const bar = e.currentTarget, { col, nat, stops } = imgStops(fig, img);
        const r0 = box.getBoundingClientRect(), [sx, sy] = IMG_HANDLES[side];
        drag = { bar, x0: e.clientX, y0: e.clientY, w0: r0.width, h0: r0.height || 1, sx, sy, col, nat, stops, pct: null, natural: false, hit: null };
        bar.setPointerCapture(e.pointerId);
        fig.classList.add('nb-rs-on'); fig.style.cursor = getComputedStyle(bar).cursor; chip.hidden = false;
        const move = ev => {
          const d = drag; if (!d) return;
          const minPx = Math.max(IMG_MIN_PX, d.col * IMG_MIN_PCT / 100);
          // the proportions stay: a side moves the width, the top or bottom the height (and so the width), a corner whichever moved more
          const wx = d.w0 + d.sx * (ev.clientX - d.x0), wy = d.w0 + d.sy * (ev.clientY - d.y0) * d.w0 / d.h0;
          const want = !d.sx ? wy : !d.sy ? wx : (Math.abs(wx - d.w0) >= Math.abs(wy - d.w0) ? wx : wy);
          const px = Math.min(d.col, Math.max(minPx, want));
          let pct = px / d.col * 100, hit = null;
          if (!ev.shiftKey) for (const s of d.stops) if (Math.abs(s.pct - pct) / 100 * d.col <= IMG_PULL) { hit = s; pct = s.pct; break; }
          if (hit && hit !== d.hit) {                                         // caught a stop: the bar pulses, a phone buzzes
            pulse(d.bar.firstChild, [{ transform: 'scale(1)' }, { transform: 'scale(1.4)' }, { transform: 'scale(1)' }], 180);
            pulse(chip, [{ transform: 'translate(-50%, -50%) scale(1)' }, { transform: 'translate(-50%, -50%) scale(1.12)' }, { transform: 'translate(-50%, -50%) scale(1)' }], 180);
            if (navigator.vibrate) try { navigator.vibrate(8); } catch (err) { /* not allowed here */ }
          }
          d.hit = hit; d.pct = pct; d.natural = !!(hit && hit.natural);
          box.classList.toggle('nb-rs-snap', !!hit);
          setLive(pct);
          chip.textContent = d.natural ? 'Original' : Math.round(pct) + '%';
          d.bar.setAttribute('aria-valuenow', String(Math.round(pct)));
        };
        const up = () => {
          const d = drag; drag = null;
          bar.removeEventListener('pointermove', move); bar.removeEventListener('pointerup', up); bar.removeEventListener('pointercancel', up);
          fig.classList.remove('nb-rs-on'); fig.style.cursor = ''; box.classList.remove('nb-rs-snap'); chip.hidden = true;
          if (!d || d.pct === null) return;                                  // a click without a drag changes nothing
          const p = getPos();
          const w = d.natural || (d.nat && Math.abs(d.pct - d.nat) < 0.5) ? null : Math.min(100, Math.max(IMG_MIN_PCT, Math.round(d.pct)));
          if (typeof p === 'number') imgSetWidth(editor, p, w);
          paint(shown);                                                       // also puts the size back if nothing was saved
          box.style.transformOrigin = 'left top';                            // the picture is pinned there
          pulse(box, [{ transform: 'scale(1.012)' }, { transform: 'scale(1)' }], 200);   // the settle
        };
        bar.addEventListener('pointermove', move); bar.addEventListener('pointerup', up); bar.addEventListener('pointercancel', up);
      }
      img.addEventListener('error', () => { broken.hidden = false; img.hidden = true; });
      img.addEventListener('load', () => { broken.hidden = true; img.hidden = false; });
      img.title = 'Double-click to see it full size';
      let shown = node;
      img.addEventListener('dblclick', e => { e.preventDefault(); lightbox.open(img.currentSrc || img.src, shown.attrs.caption, img.alt); });
      const paint = n => {
        shown = n;
        if (img.getAttribute('src') !== (n.attrs.src || '')) img.setAttribute('src', n.attrs.src || '');
        img.alt = n.attrs.alt || n.attrs.caption || '';
        setCaption(cap, n); fig.classList.toggle('nb-nocap', !n.attrs.caption);
        if (drag) return;                                                     // mid-drag the pointer owns the size
        const w = imgPct(n.attrs.width);
        if (w) setLive(w); else { box.style.width = ''; img.style.width = ''; }
        fig.classList.toggle('nb-sized', !!w);
        bars.forEach(b => b.setAttribute('aria-valuenow', String(w || 100)));
      };
      paint(node);
      return {
        dom: fig, update: n => { if (n.type.name !== 'image') return false; paint(n); return true; },
        stopEvent: e => e.target === cap || !!(e.target.closest && e.target.closest('.nb-rs')), ignoreMutation: () => true,
        selectNode: () => fig.classList.add('ProseMirror-selectednode'), deselectNode: () => fig.classList.remove('ProseMirror-selectednode')
      };
    };
  }
});

/* set an attribute on every paragraph and heading in the selection; true if anything changed */
function setTextblockAttr(tr, attr, fn) {
  let changed = false;
  tr.doc.nodesBetween(tr.selection.from, tr.selection.to, (node, pos) => {
    if (node.type.name !== 'paragraph' && node.type.name !== 'heading') return;
    const v = fn(node.attrs[attr]);
    if (v !== node.attrs[attr]) { tr.setNodeMarkup(pos, null, Object.assign({}, node.attrs, { [attr]: v })); changed = true; }
    return false;
  });
  return changed;
}
const NO_TAB = ['listItem', 'taskItem', 'table', 'codeBlock', 'preformatted'];

/* Indent: paragraphs and headings step in 1.75em at a time (0-8). Tab / Shift-Tab, or /indent and /outdent.
   Lists, tables and code keep their own Tab (nest a list item, next cell, ...). */
const Indent = Extension.create({
  name: 'indent',
  addGlobalAttributes() {
    return [{ types: ['paragraph', 'heading'], attributes: { indent: {
      default: 0,
      parseHTML: e => Math.min(8, +e.getAttribute('data-indent') || 0),
      renderHTML: a => a.indent ? { 'data-indent': a.indent, style: 'margin-left:' + (a.indent * 1.75) + 'em' } : {}
    } } }];
  },
  addCommands() {
    const step = d => () => ({ tr }) => setTextblockAttr(tr, 'indent', v => Math.max(0, Math.min(8, (v || 0) + d)));
    return { indent: step(1), outdent: step(-1) };
  },
  addKeyboardShortcuts() {
    const key = d => () => {
      const ed = this.editor;
      if (NO_TAB.some(t => ed.isActive(t))) return false;
      const changed = d > 0 ? ed.commands.indent() : ed.commands.outdent();
      return d > 0 || changed;                                         // Tab is always ours outside lists; Shift-Tab at 0 leaves the page
    };
    return { Tab: key(1), 'Shift-Tab': key(-1) };
  }
});

/* Spacing: a paragraph or heading can be Compact (tight lines, no gap above) or Relaxed (airy lines, more room above).
   Normal is no attribute. */
const SPACINGS = [['tight', 'Compact spacing'], [null, 'Normal spacing'], ['loose', 'Relaxed spacing']];
const Spacing = Extension.create({
  name: 'spacing',
  addGlobalAttributes() {
    return [{ types: ['paragraph', 'heading'], attributes: { spacing: {
      default: null,
      parseHTML: e => (/^(tight|loose)$/.test(e.getAttribute('data-spacing')) ? e.getAttribute('data-spacing') : null),
      renderHTML: a => a.spacing ? { 'data-spacing': a.spacing } : {}
    } } }];
  },
  addCommands() { return { setSpacing: v => ({ tr }) => setTextblockAttr(tr, 'spacing', () => v || null) }; }
});

/* indent or outdent the current block: list items nest / un-nest, text blocks shift */
function indentBlock(e, d) {
  for (const t of ['taskItem', 'listItem']) {
    if (e.isActive(t)) return d > 0 ? e.chain().focus().sinkListItem(t).run() : e.chain().focus().liftListItem(t).run();
  }
  return d > 0 ? e.chain().focus().indent().run() : e.chain().focus().outdent().run();
}

/* ---- block types: shared by the selection toolbar, the / menu and the block handle ---- */
const BLOCKS = [['p', 'Text'], ['h1', 'Heading 1'], ['h2', 'Heading 2'], ['h3', 'Heading 3'], ['h4', 'Heading 4'], ['h5', 'Heading 5'],
  ['h6', 'Heading 6'], ['ul', 'Bulleted list'], ['ol', 'Numbered list'], ['task', 'Checklist'], ['quote', 'Quote'], ['callout', 'Callout'],
  ['code', 'Code'], ['pre', 'Preformatted']];
function blockKind(e) {
  if (e.isActive('taskList')) return 'task';
  if (e.isActive('bulletList')) return 'ul';
  if (e.isActive('orderedList')) return 'ol';
  if (e.isActive('callout')) return 'callout';
  if (e.isActive('blockquote')) return 'quote';
  if (e.isActive('codeBlock')) return 'code';
  if (e.isActive('preformatted')) return 'pre';
  for (let l = 1; l <= 6; l++) if (e.isActive('heading', { level: l })) return 'h' + l;
  return 'p';
}
/* add "turn the selected blocks into k" to a command chain (clearNodes first: out of lists, quotes, callouts) */
const KEEP_ON_TURN = ['textAlign', 'indent', 'spacing'];
function turnChain(c, k) {
  /* clearNodes drops a block's alignment, indent and spacing: note them first, put them back on the converted blocks */
  let kept = [];
  c = c.command(({ tr }) => {
    kept = [];
    tr.doc.nodesBetween(tr.selection.from, tr.selection.to, node => {
      if (node.type.name === 'paragraph' || node.type.name === 'heading') { kept.push(node.attrs); return false; }
    });
    return true;
  });
  c = turnBase(c.clearNodes(), k);
  return c.command(({ tr }) => {
    let i = 0;
    tr.doc.nodesBetween(tr.selection.from, tr.selection.to, (node, pos) => {
      if (node.type.name !== 'paragraph' && node.type.name !== 'heading') return;
      const was = kept[i++];
      if (!was) return false;
      const next = {};
      for (const a of KEEP_ON_TURN) if (a in node.attrs && was[a] !== undefined && was[a] !== node.attrs[a]) next[a] = was[a];
      if (Object.keys(next).length) tr.setNodeMarkup(pos, null, Object.assign({}, node.attrs, next));
      return false;
    });
    return true;
  });
}
function turnBase(c, k) {
  if (k === 'p') c.setParagraph();
  else if (/^h\d$/.test(k)) c.setHeading({ level: +k[1] });
  else if (k === 'ul') c.toggleBulletList();
  else if (k === 'ol') c.toggleOrderedList();
  else if (k === 'task') c.toggleTaskList();
  else if (k === 'quote') c.toggleBlockquote();
  else if (k === 'callout') c.wrapIn('callout', { icon: '💡', color: 'note' });
  else if (k === 'code') c.setCodeBlock();
  else if (k === 'pre') c.setNode('preformatted');
  return c;
}
function turnInto(e, k) { return turnChain(e.chain().focus(), k).run(); }

/* Up from the very start of the page goes to the title, like Notion */
const TitleNav = Extension.create({
  name: 'titleNav',
  addKeyboardShortcuts() {
    return {
      ArrowUp: () => { const s = this.editor.state.selection; if (s.empty && s.from <= 1) { focusTitle(true); return true; } return false; },
      'Alt-F10': () => tb.focusFirst()
    };
  }
});

/* Block shortcuts (Notion's): Ctrl+D duplicate, Ctrl+Shift+Up/Down move, Ctrl+/ the block menu */
const BlockKeys = Extension.create({
  name: 'blockKeys',
  addKeyboardShortcuts() {
    const cur = () => blockFromPos(this.editor.state.doc, this.editor.state.selection.from);
    return {
      'Mod-d': () => { const b = cur(); return b ? blockOps.duplicate(this.editor, b.pos) : false; },
      'Mod-Shift-ArrowUp': () => { const b = cur(); return b ? blockOps.step(this.editor, b.pos, -1) : false; },
      'Mod-Shift-ArrowDown': () => { const b = cur(); return b ? blockOps.step(this.editor, b.pos, 1) : false; },
      'Mod-/': () => { const b = cur(); if (!b) return false; bh.openMenuFor(b.pos); return true; }
    };
  }
});

/* "/" opens the command menu (not inside code); slash.* draws it */
const SlashCommands = Extension.create({
  name: 'slashCommands',
  addProseMirrorPlugins() {
    return [Suggestion({
      editor: this.editor, char: '/', startOfLine: false, decorationClass: 'nb-slash-q',
      allow: ({ state, range }) => !state.doc.resolve(range.from).parent.type.spec.code,
      items: ({ query }) => slashFilter(query),
      command: ({ editor, range, props }) => slashRun(editor, range, props),
      render: () => slash.renderer()
    })];
  }
});

/* a table cell's highlight: a colour name from CELL_COLORS (notedoc.CELL_COLORS); the cell carries its colour as --cbg and
   notebook.css paints it inside the borders */
const CellBg = {
  addAttributes() {
    return {
      ...this.parent?.(),
      background: {
        default: null,
        parseHTML: el => cellName(el.getAttribute('data-bg')),
        renderHTML: a => { const n = cellName(a.background); return n ? { 'data-bg': n, style: '--cbg:' + CELL_FILL[n] } : {}; }
      }
    };
  }
};

function extensions() {
  return [
    StarterKit.configure({ heading: { levels: [1, 2, 3, 4, 5, 6] }, dropcursor: { color: '#d97757', width: 2 } }),
    Underline, Subscript, Superscript, Highlight.configure({ multicolor: true }), TextStyle, Color, FontFamily,
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    Link.configure({ openOnClick: false, autolink: true, linkOnPaste: true, defaultProtocol: 'https', protocols: ['mailto'],
      isAllowedUri: href => SAFE_HREF.test(href), HTMLAttributes: { rel: 'noopener noreferrer', target: '_blank', title: 'Ctrl+click to open' } }),
    TaskList, TaskItem.configure({ nested: true }),
    Table.configure({ resizable: false }), TableRow, TableHeader.extend(CellBg), TableCell.extend(CellBg),
    Figure.configure({ inline: false, allowBase64: false }), Callout, Preformatted, Embed, NoteLink, Indent, Spacing,
    TitleNav, BlockKeys, SlashCommands, PageLinks,
    Placeholder.configure({
      includeChildren: false,
      placeholder: ({ node }) => node.type.name === 'heading' ? 'Heading ' + node.attrs.level
        : node.type.name === 'paragraph' ? 'Write, or press ‘/’ for commands' : ''
    })
  ];
}

/* ================================================================ mount and routing */
function mount() {
  if (document.getElementById('v-notebook')) return;
  NB.view = el('<section class="view" id="v-notebook" data-view="notebook" aria-label="Notebook">' +
    '<div class="nb"><nav class="nb-side" aria-label="Notebook pages"></nav><div class="nb-main"></div></div></section>');
  document.getElementById('main').appendChild(NB.view);
  NB.nb = $('.nb', NB.view);
  NB.side = $('.nb-side', NB.view);
  NB.main = $('.nb-main', NB.view);
  const nav = document.getElementById('nav'), after = nav.querySelector('a[href="#campaigns"]') || nav.querySelector('a[href="#calendar"]');
  const a = el('<a href="#notebook">' + svg(I.page) + 'Notebook</a>');
  nav.insertBefore(a, after ? after.nextSibling : null);
  NB.side.addEventListener('click', onSideClick);
  NB.side.addEventListener('keydown', onSideKey);
  NB.side.addEventListener('contextmenu', onSideContext);
  NB.side.addEventListener('dblclick', onSideDblClick);
  td.attach(NB.side);
  NB.main.addEventListener('click', onMainClick);
  NB.main.addEventListener('input', onMainInput);
  NB.main.addEventListener('keydown', onMainKey);
  // a file dropped beside the text (not on it) is added at the end, instead of the browser opening it
  const hasFiles = e => e.dataTransfer && [...e.dataTransfer.types].indexOf('Files') >= 0;
  NB.nb.addEventListener('dragover', e => { if (hasFiles(e)) e.preventDefault(); });
  NB.nb.addEventListener('drop', e => {
    if (!hasFiles(e) || e.target.closest('.ProseMirror, .bd-host')) return;
    e.preventDefault();
    if (NB.editor) uploadImages(NB.editor, e.dataTransfer.files, NB.editor.state.doc.content.size);
    else if (!NB.board) say('Open a page first, then drop the image on it.');
  });
  document.body.appendChild(tb.el);
  document.body.appendChild(slash.el);
  document.body.appendChild(links.el);
  [media.el, media.file, cico.el, tt.el, lightbox.el].forEach(x => document.body.appendChild(x));
  [rm.el, mv.el, ap.el, trash.el, td.line].forEach(x => document.body.appendChild(x));
  hookSearch();
  hookLinks();
  if (/^#notebook/.test(location.hash) && typeof route === 'function') route();   // the mockup routed before this view existed
}

function hashId() {
  const m = (NB.scope ? new RegExp('^#campaigns/' + NB.scope + '/notes(?:/(\\d+))?') : /^#notebook(?:\/(\d+))?/).exec(location.hash || '');
  return m ? (m[1] ? +m[1] : 0) : null;
}
function hashCard() { const m = NB.scope ? null : /^#notebook\/\d+\/card\/([\w-]+)$/.exec(location.hash || ''); return m ? m[1] : null; }

async function onRoute() {
  const id = hashId();
  if (id === null) { tb.hide(); if (NB.cur) flush(); return; }
  if (!T.loaded) await loadTree();
  if (id === 0) {                                                        // #notebook: the last page you had open, else the first
    const last = +remember(lastKey());
    const pick = noteOf(last) || T.notes.find(n => !n.parent_id && !n.folder_id) || T.notes[0];
    if (pick) { location.replace(base() + '/' + pick.id); return; }
    closeNote(); drawSide(); drawBlank(); return;
  }
  if (NB.cur && NB.cur.id === id) { drawSide(); if (hashCard() && NB.board) NB.board.openCard(hashCard()); return; }
  openNote(id);
}

async function loadTree() {
  try {
    const scope = NB.scope;
    const [t, s, sh] = await Promise.all([call('GET', scope ? '/campaigns/' + scope + '/notebook' : '/notebook'), call('GET', '/settings').catch(() => null),
      scope ? call('GET', '/notebook').catch(() => null) : null]);
    if (scope !== NB.scope) return;                                      // the campaign changed while this was loading
    if (s) SET.brand = s.pdf_branding !== 'off';
    T.folders = t.folders; T.notes = t.notes; T.shared = sh ? sh.notes : []; T.loaded = true;
    t.notes.concat(T.shared).forEach(n => { KNOWN_TITLES[n.id] = titleOf(n); });
  } catch (e) { if (!T.loaded) say(e.network ? 'Can’t reach the server.' : e.message); }
}

/* ================================================================ sidebar */
function openSet() { try { return new Set(JSON.parse(remember('nb.open') || '[]')); } catch (e) { return new Set(); } }
function setOpen(key, on) { const s = openSet(); on ? s.add(key) : s.delete(key); remember('nb.open', JSON.stringify([...s])); }
function kidsOfNote(id) { return T.notes.filter(n => n.parent_id === id); }
function notesIn(fid) { return T.notes.filter(n => !n.parent_id && (n.folder_id || null) === fid); }
function foldersIn(pid) { return T.folders.filter(f => (f.parent_id || null) === pid); }

function noteDescIds(id) {                                                 // sub-pages at any depth
  const out = [], walk = p => kidsOfNote(p).forEach(k => { out.push(k.id); walk(k.id); });
  walk(id); return out;
}
function folderTreeIds(id) { const out = [id], walk = p => foldersIn(p).forEach(f => { out.push(f.id); walk(f.id); }); walk(id); return out; }
function folderPath(fid) {
  const parts = []; let f = fid ? folderOf(fid) : null, guard = 0;
  while (f && guard++ < 50) { parts.unshift(f.name); f = f.parent_id ? folderOf(f.parent_id) : null; }
  return parts.join(' / ');
}
function notePath(n) {                                                    // "Growth / BFCM / Parent page"
  const parts = []; let p = n.parent_id ? noteOf(n.parent_id) : null, guard = 0;
  while (p && guard++ < 50) { parts.unshift(titleOf(p)); p = p.parent_id ? noteOf(p.parent_id) : null; }
  const fp = folderPath(n.folder_id);
  return [fp].concat(parts).filter(Boolean).join(' / ');
}
const isRenaming = (kind, id) => NB.renaming && NB.renaming.kind === kind && NB.renaming.id === id;
const renameInput = (val, ph) => '<input class="nb-rename" data-rename value="' + esc(val) + '" placeholder="' + ph + '" aria-label="New name" spellcheck="false">';
const moreBtn = (kind, id, label) => '<button class="nb-ra" data-more="' + kind + ':' + id + '" aria-haspopup="menu" title="Rename, move, delete…" aria-label="More actions for ' + esc(label) + '">' + use('dots') + '</button>';

function noteRow(n, d, open, fav) {
  const kids = kidsOfNote(n.id), key = 'n' + n.id, isOpen = open.has(key);
  const on = NB.cur && NB.cur.id === n.id, icon = '<span class="nb-ri">' + iconOf(n) + '</span>';
  let h = '<div class="nb-row' + (on ? ' nb-on' : '') + '" role="treeitem" style="--d:' + d + '" data-note="' + n.id + '"' +
    (kids.length && !fav ? ' aria-expanded="' + isOpen + '"' : '') + (on ? ' aria-current="page"' : '') + '>' +
    '<button class="nb-tw' + (kids.length && !fav ? '' : ' nb-leaf') + '" data-toggle="' + key + '" tabindex="-1" aria-label="Show sub-pages">' + svg(I.chev) + '</button>' +
    (!fav && isRenaming('note', n.id) ? '<span class="nb-rl">' + icon + renameInput(n.title || '', 'Untitled') + '</span>'
      : '<a class="nb-rl" href="' + base() + '/' + n.id + '" draggable="false">' + icon + '<span class="nb-rt' + (n.title ? '' : ' nb-untitled') + '">' + esc(titleOf(n)) + '</span></a>') +
    moreBtn('note', n.id, titleOf(n)) +
    (fav ? '' : '<button class="nb-ra" data-new-sub="' + n.id + '" title="Add a page inside" aria-label="Add a page inside ' + esc(titleOf(n)) + '">' + svg(I.plus) + '</button>') + '</div>';
  if (!fav && kids.length && isOpen) kids.forEach(k => { h += noteRow(k, d + 1, open); });
  return h;
}
function folderRow(f, d, open) {
  const key = 'f' + f.id, isOpen = open.has(key), icon = '<span class="nb-ri">' + (f.icon ? esc(f.icon) : svg(I.folder)) + '</span>';
  let h = '<div class="nb-row" role="treeitem" style="--d:' + d + '" data-folder="' + f.id + '" aria-expanded="' + isOpen + '">' +
    '<button class="nb-tw" data-toggle="' + key + '" tabindex="-1" aria-label="Open folder">' + svg(I.chev) + '</button>' +
    (isRenaming('folder', f.id) ? '<span class="nb-rl">' + icon + renameInput(f.name, 'Folder name') + '</span>'
      : '<button class="nb-rl" data-toggle="' + key + '">' + icon + '<span class="nb-rt">' + esc(f.name) + '</span></button>') +
    moreBtn('folder', f.id, f.name) +
    '<button class="nb-ra" data-new-in="' + f.id + '" title="Add a page to this folder" aria-label="Add a page to ' + esc(f.name) + '">' + svg(I.plus) + '</button></div>';
  if (isOpen) {
    const sub = foldersIn(f.id), notes = notesIn(f.id);
    sub.forEach(s => { h += folderRow(s, d + 1, open); });
    notes.forEach(n => { h += noteRow(n, d + 1, open); });
    if (NB.newFolder === f.id) h += newFolderRow(d + 1);
    if (!sub.length && !notes.length && NB.newFolder !== f.id) h += '<div class="nb-empty-f" style="--d:' + (d + 1) + '">Empty</div>';
  }
  return h;
}
function newFolderRow(d) {
  return '<div class="nb-newf" style="padding-left:calc(' + d + ' * 14px + 4px)"><input data-newfolder placeholder="Folder name" aria-label="New folder name"></div>';
}

/* open the folders and pages around a page so its row shows; saved like any expand, so you can still collapse them */
function revealNote(id) {
  let n = noteOf(id), guard = 0;
  while (n && n.parent_id && guard++ < 50) { setOpen('n' + n.parent_id, true); n = noteOf(n.parent_id); }
  let f = n && n.folder_id ? folderOf(n.folder_id) : null;
  while (f && guard++ < 100) { setOpen('f' + f.id, true); f = f.parent_id ? folderOf(f.parent_id) : null; }
}

function drawSide() {
  if (!NB.side) return;
  const open = openSet(), favs = T.notes.filter(n => n.favorite);
  const scroll = NB.side.scrollTop;
  let h = '';
  if (favs.length) {
    h += '<h2>Favorites</h2><div class="nb-favs" role="tree" aria-label="Favorites">';
    favs.forEach(n => { h += noteRow(n, 0, open, true); });
    h += '</div>';
  }
  h += '<h2 class="nb-droptop" title="Drop here to move to the top level">Pages</h2><div class="nb-tree" role="tree" aria-label="Pages">';
  foldersIn(null).forEach(f => { h += folderRow(f, 0, open); });
  notesIn(null).forEach(n => { h += noteRow(n, 0, open); });
  if (NB.newFolder === 0) h += newFolderRow(0);
  h += '</div><div class="nb-side-foot"><button data-new-page>' + svg(I.plus) + 'New page</button>' +
    (NB.scope ? '' : '<button data-new-board>' + svg(I.board) + 'New board</button>') +
    '<button data-new-folder>' + svg(I.folder) + 'New folder</button>' +
    '<button data-trash aria-haspopup="dialog">' + use('trash') + 'Trash</button></div>';
  NB.side.innerHTML = h;
  NB.side.scrollTop = scroll;
  paintLinks();
  if (NB.cur) drawRefs();
  const inp = $('[data-newfolder]', NB.side); if (inp) inp.focus();
  const rn = $('[data-rename]', NB.side); if (rn && document.activeElement !== rn) { rn.focus(); rn.select(); }
}

function onSideClick(e) {
  const t = e.target;
  if (t.closest('[data-rename]')) return;
  const more = t.closest('[data-more]');
  if (more) { const [kind, id] = more.dataset.more.split(':'); rm.toggle(kind, +id, more); return; }
  const tog = t.closest('[data-toggle]');
  if (tog) { const k = tog.dataset.toggle, row = tog.closest('.nb-row'); setOpen(k, row.getAttribute('aria-expanded') !== 'true'); drawSide(); return; }
  const sub = t.closest('[data-new-sub]'); if (sub) { newPage({ parent_id: +sub.dataset.newSub }); return; }
  const inF = t.closest('[data-new-in]'); if (inF) { setOpen('f' + inF.dataset.newIn, true); newPage({ folder_id: +inF.dataset.newIn }); return; }
  if (t.closest('[data-new-page]')) { newPage({}); return; }
  if (t.closest('[data-new-board]')) { newPage({ kind: 'board' }); return; }
  if (t.closest('[data-new-folder]')) { NB.newFolder = 0; drawSide(); return; }
  const tr = t.closest('[data-trash]'); if (tr) trash.toggle(tr);
}
function rowOf(node) {
  const row = node && node.closest && node.closest('.nb-row');
  if (!row) return null;
  return row.dataset.note ? { kind: 'note', id: +row.dataset.note, row } : { kind: 'folder', id: +row.dataset.folder, row };
}
function onSideKey(e) {
  const rn = e.target.closest('[data-rename]');
  if (rn) {
    if (e.key === 'Enter') { e.preventDefault(); finishRename(true); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finishRename(false); }
    return;
  }
  const inp = e.target.closest('[data-newfolder]');
  if (!inp) {
    const r = rowOf(e.target); if (!r) return;
    if (e.key === 'F2' && !r.row.closest('.nb-favs')) { e.preventDefault(); startRename(r.kind, r.id); }
    if (e.key === 'ContextMenu' || (e.key === 'F10' && e.shiftKey)) { e.preventDefault(); rm.toggle(r.kind, r.id, r.row.querySelector('[data-more]')); }
    return;
  }
  if (e.key === 'Escape') { e.stopPropagation(); NB.newFolder = null; drawSide(); }
  if (e.key === 'Enter') {
    e.preventDefault();
    const name = inp.value.trim(), parent = NB.newFolder || null;
    NB.newFolder = null;
    if (!name) { drawSide(); return; }
    call('POST', '/note-folders', withScope({ name, parent_id: parent })).then(f => {
      T.folders.push(Object.assign({ note_count: 0 }, f)); setOpen('f' + f.id, true);
      if (parent) setOpen('f' + parent, true);
      drawSide();
    }, err => { say(err.message); drawSide(); });
  }
}
function onSideContext(e) {
  const r = rowOf(e.target); if (!r || e.target.closest('input')) return;
  e.preventDefault();
  rm.toggle(r.kind, r.id, r.row.querySelector('[data-more]'), { x: e.clientX, y: e.clientY });
}
function onSideDblClick(e) {
  const r = rowOf(e.target); if (!r || r.row.closest('.nb-favs') || e.target.closest('button.nb-ra, input')) return;
  e.preventDefault(); startRename(r.kind, r.id);
}

/* ---- rename in place (F2, double-click, or the row menu) ---- */
function startRename(kind, id) { rm.close(); NB.renaming = { kind, id }; drawSide(); }
async function finishRename(save) {
  const r = NB.renaming; if (!r) return;
  const inp = $('[data-rename]', NB.side), val = inp ? inp.value.trim() : '';
  NB.renaming = null;
  if (!save) { drawSide(); return; }
  if (r.kind === 'folder') {
    const f = folderOf(r.id);
    if (!val || !f || val === f.name) { drawSide(); return; }
    f.name = val; drawSide(); if (NB.cur) redrawLabels();
    try { Object.assign(f, await call('PATCH', '/note-folders/' + r.id, { name: val })); }
    catch (e) { say(e.message); await loadTree(); drawSide(); }
    return;
  }
  const n = noteOf(r.id);
  if (!n || val === (n.title || '')) { drawSide(); return; }
  if (NB.cur && NB.cur.id === r.id) {                                       // the open page: same path as typing in its title
    NB.cur.title = val; n.title = val;
    const t = $('.nb-title, .bd-title', NB.main); if (t) t.value = val;
    queue({ title: true }); redrawLabels(); drawSide();
    return;
  }
  n.title = val; drawSide();
  try { syncMeta(await call('PATCH', '/notes/' + r.id, { title: val, base_version: n.version })); }
  catch (e) { say(e.status === 409 ? 'That page changed elsewhere; try again.' : e.message); await loadTree(); drawSide(); }
}
document.addEventListener('focusout', e => {                               // clicking away from the box keeps the new name
  if (e.target.matches && e.target.matches('[data-rename]') && NB.renaming) {
    setTimeout(() => { if (NB.renaming && document.activeElement !== $('[data-rename]', NB.side)) finishRename(true); }, 0);
  }
});

async function newPage(where) {
  if (!(await flush())) return;
  try {
    const n = await call('POST', '/notes', Object.assign({ title: '' }, withScope(where)));
    T.notes.push(metaOf(n));
    if (where.parent_id) setOpen('n' + where.parent_id, true);
    NB.focusTitle = true;
    location.hash = base() + '/' + n.id;
  } catch (e) { say(e.network ? 'Can’t reach the server. Try again in a moment.' : e.message); }
}
function metaOf(n) {
  const keys = ['id', 'folder_id', 'parent_id', 'campaign_id', 'kind', 'title', 'icon', 'cover', 'font', 'small_text', 'full_width', 'favorite', 'version', 'position', 'created_at', 'updated_at', 'trashed_at'];
  const m = {}; keys.forEach(k => { m[k] = n[k]; }); return m;
}
function syncMeta(n) {                                                    // keep the tree's copy in step after a save
  const m = noteOf(n.id);
  if (m) Object.assign(m, metaOf(n)); else T.notes.push(metaOf(n));
}

/* ================================================================ opening a note */
function closeNote() {
  bh.hide(); tt.hide(); media.close(false); cico.close(false);
  if (NB.editor) { NB.editor.destroy(); NB.editor = null; }
  if (NB.board) { NB.board.destroy(); NB.board = null; }
  if (NB.main) NB.main.classList.remove('bd-mode');
  NB.cur = null; tb.hide();
}

async function openNote(id) {
  const ticket = ++NB.opening;
  if (!(await flush())) {                                                // unsaved edits that can't reach the server: stay put
    if (NB.cur) history.replaceState(null, '', base() + '/' + NB.cur.id);
    return;
  }
  let n;
  try { n = await call('GET', '/notes/' + id); }
  catch (e) {
    if (ticket !== NB.opening) return;
    if (e.status === 404) { say('That page no longer exists.'); remember(lastKey(), ''); location.replace(base()); return; }
    say(e.network ? 'Can’t reach the server.' : e.message); return;
  }
  if (ticket !== NB.opening || hashId() !== id) return;
  const home = n.campaign_id || 0;                                       // a campaign's page opens in its campaign, a Notebook page in the Notebook
  if (home !== NB.scope) { location.replace(home ? '#campaigns/' + home + '/notes/' + id : '#notebook/' + id); return; }
  if (n.trashed_at) { say('That page is in the Trash.'); location.replace(base()); return; }
  closeNote();
  NB.cur = n; syncMeta(n); remember(lastKey(), String(id));
  revealNote(id);
  SV.pending = {}; SV.conflict = null; SV.error = null;
  drawPage();
  drawSide();
}

function crumbs(n, here = true) {                                         // here=false: just the path leading to it (a board's bar)
  const parts = [];
  let p = n.parent_id ? noteOf(n.parent_id) : null, guard = 0;
  while (p && guard++ < 50) { parts.unshift('<a href="' + base() + '/' + p.id + '">' + (p.icon ? esc(p.icon) + ' ' : '') + esc(titleOf(p)) + '</a>'); p = p.parent_id ? noteOf(p.parent_id) : null; }
  let f = n.folder_id ? folderOf(n.folder_id) : null;
  while (f && guard++ < 100) { parts.unshift('<span>' + esc(f.name) + '</span>'); f = f.parent_id ? folderOf(f.parent_id) : null; }
  if (here) parts.push('<span class="nb-here">' + (n.icon ? esc(n.icon) + ' ' : '') + esc(titleOf(n)) + '</span>');
  else if (parts.length) parts.push('');
  return parts.join('<span class="nb-sep">/</span>');
}

function pageClasses(n) {
  return 'nb-page nb-f-' + (n.font || 'default') + (n.small_text ? ' nb-small' : '') + (n.full_width ? ' nb-wide' : '');
}

function drawPage() {
  const n = NB.cur;
  if (n.kind === 'board') { drawBoard(); return; }
  NB.main.innerHTML =
    '<div class="nb-bar"><div class="nb-crumbs">' + crumbs(n) + '</div><span class="nb-status" aria-live="polite"></span>' +
    '<button class="nb-ib" data-fav aria-pressed="' + !!n.favorite + '" title="Add to Favorites" aria-label="Favorite">' + svg(I.star) + '</button>' +
    '<div class="nb-tbm"><button class="nb-ib" data-pmenu aria-haspopup="menu" aria-expanded="false" title="Page settings" aria-label="Page settings">' + use('dots') + '</button>' +
    '<div class="nb-menu nb-pmenu" role="menu" hidden></div></div></div>' +
    '<article class="' + pageClasses(n) + '">' +
    '<div class="nb-conflict-slot"></div>' +
    '<div class="nb-icon-wrap">' + (n.icon ? '<button class="nb-icon" data-icon-pick aria-label="Change icon">' + esc(n.icon) + '</button>' : '') +
    '<div class="nb-menu nb-imenu" role="dialog" aria-label="Choose an icon" hidden></div></div>' +
    '<div class="nb-headtools">' + (n.icon ? '' : '<button data-icon-pick>' + svg(I.smile) + 'Add icon</button>') + '</div>' +
    '<textarea class="nb-title" rows="1" placeholder="New page" aria-label="Page title" spellcheck="true"' + (window.SNAPSHOT ? ' readonly' : '') + '>' + esc(n.title) + '</textarea>' +
    '<div class="nb-editor"></div><div class="nb-refs"></div></article>';
  NB.editor = new Editor({
    element: $('.nb-editor', NB.main),
    extensions: extensions(),
    content: n.doc,
    editable: !window.SNAPSHOT,                                            // a shared snapshot is only read
    editorProps: {
      attributes: { class: 'nb-prose', 'aria-label': 'Page content', 'aria-multiline': 'true', role: 'textbox', spellcheck: 'true' },
      handlePaste: (view, event) => {                                      // a pasted picture is uploaded and shown
        const files = event.clipboardData ? [...event.clipboardData.files] : [];
        if (!files.some(f => IMAGE_TYPES.test(f.type))) return false;
        uploadImages(NB.editor, files, view.state.selection.from); return true;
      },
      handleDrop: (view, event, slice, moved) => {
        const files = !moved && event.dataTransfer ? [...event.dataTransfer.files] : [];
        if (!files.length) return false;
        event.preventDefault();
        const at = view.posAtCoords({ left: event.clientX, top: event.clientY });
        uploadImages(NB.editor, files, at ? at.pos : view.state.selection.from); return true;
      }
    },
    onUpdate: () => { queue({ doc: true }); bh.typing(); tt.update(); },
    onSelectionUpdate: () => { tb.update(); tt.update(); },
    onFocus: () => { tb.update(); tt.update(); },
    onBlur: ({ event }) => {
      const to = event && event.relatedTarget;
      if (!(to && tb.el.contains(to))) tb.hide();
      if (!(to && tt.el.contains(to))) tt.hide(); if (NB.stale) refreshCurrent(); }
  });
  $('.nb-editor', NB.main).addEventListener('click', onEditorClick);
  /* typing puts the table tools away (and keeps them away) until you click in the table again */
  const ned = $('.nb-editor', NB.main);
  const hush = () => { NB.tableMode = false; NB.quiet = true; NB.dbl = false; tt.hide(); tb.hide(); };
  ned.addEventListener('keydown', e => {
    if (e.shiftKey && /^(Arrow|Home$|End$)/.test(e.key)) NB.quiet = false;   // selecting with the keyboard brings the tools back
    if ((e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey) || e.key === 'Backspace' || e.key === 'Delete' || e.key === 'Enter') hush();
  }, true);
  ned.addEventListener('beforeinput', hush, true);                          // typed, pasted or composed text, whatever the keys
  ned.addEventListener('mousedown', () => { NB.quiet = false; NB.dbl = false; }, true);
  /* a double-click in a table cell brings the text bar up, even on an empty cell or blank space where there is no word to select */
  ned.addEventListener('dblclick', e => {
    if (!e.target.closest('td, th')) return;
    NB.dbl = true; NB.tableMode = false;
    setTimeout(() => { tt.hide(); tb.update(); }, 0);                         // after the click has settled the selection
  });
  bh.attach($('.nb-editor', NB.main));
  const page = $('.nb-page', NB.main);
  page.addEventListener('mousemove', bh.onMove);
  page.addEventListener('mouseleave', bh.typing);
  status();
  drawConflict();
  drawRefs();
  if (NB.focusTitle) { NB.focusTitle = false; focusTitle(false); }
}

/* a board: one bar (the path to it, then its icon and title, editable in place) and the whiteboard filling the rest */
let boardsMod = null;
function loadBoards() {
  if (!boardsMod) {
    window.EXCALIDRAW_ASSET_PATH = '/vendor/excalidraw/';                 // its fonts, from the local copy
    if (!document.querySelector('link[href="vendor/excalidraw/index.css"]')) document.head.appendChild(el('<link rel="stylesheet" href="vendor/excalidraw/index.css">'));
    boardsMod = import('./boards.js').catch(e => { boardsMod = null; throw e; });
  }
  return boardsMod;
}
function drawBoard() {
  const n = NB.cur;
  if (NB.board) { NB.board.destroy(); NB.board = null; }
  NB.main.classList.add('bd-mode');
  NB.main.innerHTML =
    '<div class="nb-bar"><div class="nb-crumbs bd-path">' + crumbs(n, false) + '</div>' +
    '<div class="nb-icon-wrap"><button class="bd-icon" data-icon-pick aria-label="' + (n.icon ? 'Change icon' : 'Add icon') + '">' + iconOf(n) + '</button>' +
    '<div class="nb-menu nb-imenu" role="dialog" aria-label="Choose an icon" hidden></div></div>' +
    '<input class="bd-title" placeholder="New board" aria-label="Board title" spellcheck="true" value="' + esc(n.title) + '">' +
    '<span class="nb-status" aria-live="polite"></span>' +
    '<button class="nb-ib" data-fav aria-pressed="' + !!n.favorite + '" title="Add to Favorites" aria-label="Favorite">' + svg(I.star) + '</button>' +
    '<div class="nb-tbm"><button class="nb-ib" data-pmenu aria-haspopup="menu" aria-expanded="false" title="Board settings" aria-label="Board settings">' + use('dots') + '</button>' +
    '<div class="nb-menu nb-pmenu" role="menu" hidden></div></div></div>' +
    '<div class="nb-conflict-slot bd-conflict"></div>' +
    '<div class="bd-canvas"><div class="bd-loading">Opening the board…</div></div>';
  status(); drawConflict();
  const host = $('.bd-canvas', NB.main), ticket = NB.opening;
  loadBoards().then(m => {
    if (NB.cur !== n || ticket !== NB.opening || !host.isConnected) return;
    host.innerHTML = '';
    NB.board = m.mountBoard(host, n, {
      onChange: () => queue({ doc: true }),
      say, focusCard: hashCard(),
      attach: (cardId, btn) => ap.open('#notebook/' + n.id + '/card/' + cardId, btn),
      uploading: d => { UP.count = Math.max(0, UP.count + d); status(); }
    });
  }, () => { host.innerHTML = '<div class="bd-loading">Couldn’t load the whiteboard. Reload the page to try again.</div>'; });
  if (NB.focusTitle) { NB.focusTitle = false; focusTitle(false); }
}

function focusTitle(atEnd) {
  const t = $('.nb-title, .bd-title', NB.main); if (!t) return;
  t.focus();
  const p = atEnd ? t.value.length : t.value.length;
  t.setSelectionRange(p, p);
}

/* under the page: sub-pages it doesn't already link to, and the pages that link here (with the linking sentence) */
function linkedHere() {
  const ids = new Set();
  if (NB.editor) NB.editor.state.doc.descendants(n => { if (n.type.name === 'noteLink' && n.attrs.id) ids.add(+n.attrs.id); });
  return ids;
}
function drawRefs() {
  const box = NB.main && $('.nb-refs', NB.main); if (!box || !NB.cur) return;
  const here = linkedHere(), subs = kidsOfNote(NB.cur.id).filter(n => !here.has(n.id)), back = NB.cur.backlinks || [];
  const open = remember('nb.backOpen') !== '0', ic = n => '<span class="nb-ri">' + iconOf(n) + '</span>';
  let h = '';
  if (subs.length) {
    h += '<section class="nb-ref" aria-label="Sub-pages"><h2>Sub-pages <span>' + subs.length + '</span></h2>' +
      subs.map(n => '<a class="nb-ref-row" href="#notebook/' + n.id + '">' + ic(n) + '<span class="nb-ref-t"><b>' + esc(titleOf(n)) + '</b></span></a>').join('') + '</section>';
  }
  if (back.length) {
    h += '<section class="nb-ref" aria-label="Linked from"><h2><button class="nb-ref-tog" data-backtog aria-expanded="' + open + '">' + svg(I.chev) +
      'Linked from <span>' + back.length + '</span></button></h2>' + (open ? back.map(b => {
        const n = noteOf(b.id) || b;
        return '<a class="nb-ref-row" href="#notebook/' + b.id + '">' + ic(n) + '<span class="nb-ref-t"><b>' + esc(titleOf(n)) + '</b>' +
          (b.context ? '<small>' + esc(b.context).replace(/«/g, '<mark>').replace(/»/g, '</mark>') + '</small>' : '') + '</span></a>';
      }).join('') : '') + '</section>';
  }
  box.innerHTML = h;
}
async function loadBacklinks() {
  const n = NB.cur; if (!n) return;
  try { const b = await call('GET', '/notes/' + n.id + '/backlinks'); if (NB.cur === n) { n.backlinks = b; drawRefs(); } } catch (e) { /* next refresh */ }
}

function drawBlank() {
  NB.main.innerHTML = '<div class="nb-blank"><h1>' + (NB.scope ? 'No notes for this campaign yet' : 'Your notebook is empty') + '</h1>' + (NB.scope ? ''
    : '<p>Pages hold notes, plans and meeting write-ups. Folders keep them together, and pages can link to each other.</p>') + '<button class="btn primary" data-new-page>' + svg(I.plus) + 'New page</button></div>';
}

/* ================================================================ page interactions */
function onEditorClick(e) {
  const nl = e.target.closest('a.nb-nlink');
  if (nl) {
    e.preventDefault();
    if (nl.classList.contains('nb-gone')) say('That page is in the Trash or was deleted. Restore it from the Trash to open it.');
    else location.hash = hrefOf(+nl.dataset.note);
    return;
  }
  const a = e.target.closest('a[href]');
  if (a && (e.ctrlKey || e.metaKey)) { e.preventDefault(); const h = a.getAttribute('href'); if (SAFE_HREF.test(h)) window.open(h, '_blank', 'noopener'); }
}

function onMainInput(e) {
  if (e.target.matches('.nb-title, .bd-title')) {
    NB.cur.title = e.target.value.replace(/\n/g, ' ');
    KNOWN_TITLES[NB.cur.id] = titleOf(NB.cur);
    queue({ title: true });
    const m = noteOf(NB.cur.id); if (m) m.title = NB.cur.title;
    redrawLabels();
  }
}
function redrawLabels() {                                                  // title edits show in the tree and crumbs as you type
  const c = $('.nb-crumbs', NB.main); if (c && NB.cur.kind !== 'board') c.innerHTML = crumbs(NB.cur);   // a board's bar holds its title box
  const row = NB.side && NB.side.querySelector('.nb-row[data-note="' + NB.cur.id + '"] .nb-rt');
  if (row) { row.textContent = titleOf(NB.cur); row.classList.toggle('nb-untitled', !NB.cur.title); }
}

function onMainKey(e) {
  const t = e.target;
  if (t.matches('.nb-title')) {
    if (e.key === 'Enter' || (e.key === 'ArrowDown' && t.selectionStart === t.value.length)) {
      e.preventDefault(); if (NB.editor) NB.editor.commands.focus('start');
    }
    return;
  }
  if (t.matches('.bd-title')) {
    if (e.key === 'Enter' || e.key === 'Escape') { e.preventDefault(); if (NB.board) NB.board.focus(); }
    return;
  }
  if (e.key === 'Escape') {
    const open = NB.main.querySelector('.nb-menu:not([hidden]):not(.nb-bmenu)');
    if (open) { e.stopPropagation(); closeMenus(); }
  }
  if (t.closest('.nb-emojis') && /^Arrow/.test(e.key)) {
    const b = [...t.closest('.nb-emojis').children], i = b.indexOf(t), step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 }[e.key];
    const nx = b[i + step]; if (nx) { e.preventDefault(); nx.focus(); }
  }
}

function closeMenus() {                                                   // page menus; the block menu (bh) closes itself
  NB.main.querySelectorAll('.nb-menu:not([hidden]):not(.nb-bmenu)').forEach(m => { m.hidden = true; });
  NB.main.querySelectorAll('[aria-expanded="true"]').forEach(b => b.setAttribute('aria-expanded', 'false'));
}

function onMainClick(e) {
  const t = e.target;
  if (t.closest('[data-new-page]')) { newPage({}); return; }
  if (t.closest('[data-fav]')) { setFlag('favorite', !NB.cur.favorite); return; }
  const pm = t.closest('[data-pmenu]');
  if (pm) { const m = pm.nextElementSibling, opening = m.hidden; closeMenus(); if (opening) { m.innerHTML = pageMenuHTML(); m.hidden = false; pm.setAttribute('aria-expanded', 'true'); const f = m.querySelector('button'); if (f) f.focus(); } return; }
  if (t.closest('[data-icon-pick]')) {
    const m = $('.nb-imenu', NB.main), opening = m.hidden; closeMenus();
    if (opening) { m.innerHTML = iconMenuHTML(); m.hidden = false; const f = m.querySelector('button'); if (f) f.focus(); }
    return;
  }
  const em = t.closest('[data-emoji]');
  if (em) { closeMenus(); setIcon(em.dataset.emoji || null); return; }
  const font = t.closest('[data-font]');
  if (font) { setFlag('font', font.dataset.font); $('.nb-pmenu', NB.main).innerHTML = pageMenuHTML(); return; }
  if (t.closest('[data-brand]')) { setBrand(!SET.brand); return; }
  const tog = t.closest('[data-flag]');
  if (tog) { setFlag(tog.dataset.flag, !NB.cur[tog.dataset.flag]); $('.nb-pmenu', NB.main).innerHTML = pageMenuHTML(); return; }
  const act = t.closest('[data-act]');
  if (act) { closeMenus(); pageAction(act.dataset.act); return; }
  if (t.closest('[data-backtog]')) { remember('nb.backOpen', remember('nb.backOpen') === '0' ? '1' : '0'); drawRefs(); return; }
  const cf = t.closest('[data-conflict]');
  if (cf) { resolveConflict(cf.dataset.conflict); return; }
  if (!t.closest('.nb-menu')) closeMenus();
  if (t.matches('.nb-page') && NB.editor) NB.editor.commands.focus('end');      // clicking the empty space below the text
}

function pageMenuHTML() {
  const n = NB.cur;
  if (n.kind === 'board') {
    return '<button class="nb-opt" role="menuitem" data-act="copy-md">' + use('copy') + 'Copy outline</button>' +
      '<button class="nb-opt" role="menuitem" data-act="duplicate">' + svg(I.board) + 'Duplicate</button>' +
      '<button class="nb-opt" role="menuitem" data-act="move">' + svg('M5 12h14M13 6l6 6-6 6') + 'Move to…</button>' +
      '<button class="nb-opt" role="menuitem" data-act="attach">' + svg(I.clip) + 'Attach to a task…</button>' +
      '<button class="nb-opt" role="menuitem" data-act="trash">' + use('trash') + 'Move to Trash</button>';
  }
  const fonts = Object.keys(FONTS).map(k => '<button role="menuitemradio" aria-checked="' + ((n.font || 'default') === k) + '" data-font="' + k + '">' +
    '<b style="font-family:' + (k === 'serif' ? 'var(--serif)' : k === 'mono' ? 'Consolas,monospace' : 'var(--ui)') + '">Ag</b>' + FONTS[k] + '</button>').join('');
  const tg = (flag, label) => '<button class="nb-opt nb-tog" role="menuitemcheckbox" aria-checked="' + !!n[flag] + '" data-flag="' + flag + '">' + label +
    '<span class="sw" aria-checked="' + !!n[flag] + '"></span></button>';
  return '<h6>Style</h6><div class="nb-fonts" role="group" aria-label="Font">' + fonts + '</div>' + tg('small_text', 'Small text') + tg('full_width', 'Full width') +
    '<hr><button class="nb-opt" role="menuitem" data-act="copy-md">' + use('copy') + 'Copy as Markdown</button>' +
    '<button class="nb-opt" role="menuitem" data-act="export-pdf">' + svg('M12 4v11M7 11l5 5 5-5M5 20h14') + 'Export as PDF</button>' +
    '<button class="nb-opt nb-tog" role="menuitemcheckbox" aria-checked="' + SET.brand + '" data-brand>Command Center branding' +
    '<span class="sw" aria-checked="' + SET.brand + '"></span></button>' +
    '<button class="nb-opt" role="menuitem" data-act="duplicate">' + svg(I.page) + 'Duplicate</button>' +
    '<button class="nb-opt" role="menuitem" data-act="move">' + svg('M5 12h14M13 6l6 6-6 6') + 'Move to…</button>' +
    '<button class="nb-opt" role="menuitem" data-act="attach">' + svg(I.clip) + 'Attach to a task…</button>' +
    '<button class="nb-opt" role="menuitem" data-act="trash">' + use('trash') + 'Move to Trash</button>';
}
function iconMenuHTML() {
  return '<div class="nb-emojis">' + EMOJIS.map(x => '<button data-emoji="' + x + '" aria-label="' + x + '">' + x + '</button>').join('') + '</div>' +
    (NB.cur.icon ? '<hr><button class="nb-opt" data-emoji="">Remove icon</button>' : '');
}

function setIcon(icon) {
  NB.cur.icon = icon;
  const m = noteOf(NB.cur.id); if (m) m.icon = icon;
  saveNow({ icon: icon || '' });
  const wrap = $('.nb-icon-wrap', NB.main), tools = $('.nb-headtools', NB.main);
  if (NB.cur.kind === 'board') { const b = $('.bd-icon', wrap); b.innerHTML = iconOf(NB.cur); b.setAttribute('aria-label', icon ? 'Change icon' : 'Add icon'); redrawLabels(); drawSide(); return; }
  const old = $('.nb-icon', wrap); if (old) old.remove();
  if (icon) wrap.insertBefore(el('<button class="nb-icon" data-icon-pick aria-label="Change icon">' + esc(icon) + '</button>'), wrap.firstChild);
  tools.innerHTML = icon ? '' : '<button data-icon-pick>' + svg(I.smile) + 'Add icon</button>';
  redrawLabels(); drawSide();
}

function setFlag(k, v) {
  NB.cur[k] = v;
  const m = noteOf(NB.cur.id); if (m) m[k] = v;
  const page = $('.nb-page', NB.main); if (page) page.className = pageClasses(NB.cur);
  const fav = $('[data-fav]', NB.main); if (fav) fav.setAttribute('aria-pressed', !!NB.cur.favorite);
  saveNow({ [k]: v });
  if (k === 'favorite') drawSide();
}

/* Export as PDF: saved first so the file has your latest edits; the server prints it with Edge, and if it can't the
   browser's print dialog opens on the same page */
let exporting = false;
/* the "Command Center branding" switch in the page menu: kept on the server so Claude's exports follow it too */
async function setBrand(on) {
  SET.brand = on;
  const menu = $('.nb-pmenu', NB.main); if (menu) menu.innerHTML = pageMenuHTML();
  try { await call('PUT', '/settings/pdf_branding', { value: on ? 'on' : 'off' }); }
  catch (e) {
    SET.brand = !on;
    const m = $('.nb-pmenu', NB.main); if (m) m.innerHTML = pageMenuHTML();
    say(e.network ? 'Can’t reach the server.' : 'Couldn’t save that: ' + e.message);
  }
}
async function exportPdf(n) {
  if (exporting) return;
  exporting = true;
  try {
    if (!(await flush())) return;                                        // unsaved edits that can't reach the server: don't print stale text
    say('Making the PDF…');
    const r = await fetch('/api/notes/' + n.id + '/pdf' + (SET.brand ? '' : '?brand=0'), { cache: 'no-store' });
    if (r.status === 503) {
      const w = window.open('print-note.html?note=' + n.id + (SET.brand ? '' : '&brand=0') + '&dialog=1', '_blank');
      say(w ? 'Couldn’t make the PDF here, so the print dialog opens instead.' : 'Couldn’t make the PDF. Allow pop-ups for this page and try again.');
      return;
    }
    if (!r.ok) { const j = await r.json().catch(() => null); throw new Error((j && j.error) || 'Request failed (' + r.status + ')'); }
    const cd = r.headers.get('Content-Disposition') || '', m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)"?/i.exec(cd);
    const b = await r.blob(), a = document.createElement('a'), url = URL.createObjectURL(b);
    a.href = url; a.download = m ? decodeURIComponent(m[1]) : titleOf(n) + '.pdf';
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 30000);
    say('PDF saved to your Downloads.');
  } catch (e) { say(e.network || e instanceof TypeError ? 'Can’t reach the server.' : 'Couldn’t make the PDF: ' + e.message); }
  finally { exporting = false; }
}

async function pageAction(a) {
  const n = NB.cur; if (!n) return;
  if (a === 'copy-md') {
    if (!(await flush())) return;
    try {
      const r = await call('GET', '/notes/' + n.id + '?markdown=1');
      await navigator.clipboard.writeText((r.title ? '# ' + r.title + '\n\n' : '') + r.markdown);
      say('Copied as Markdown');
    } catch (e) { say(e.network ? 'Can’t reach the server.' : 'Couldn’t copy: ' + e.message); }
  }
  if (a === 'export-pdf') exportPdf(n);
  if (a === 'duplicate') {
    if (!(await flush())) return;
    try { const d = await call('POST', '/notes/' + n.id + '/duplicate'); syncMeta(d); location.hash = base() + '/' + d.id; }
    catch (e) { say(e.message); }
  }
  if (a === 'trash') trashNote(n.id);
  if (a === 'move') mv.open({ kind: 'note', id: n.id }, $('[data-pmenu]', NB.main));
  if (a === 'attach') ap.open('#notebook/' + n.id, $('[data-pmenu]', NB.main));
}

/* ================================================================ saving */
function hasPending() { return Object.keys(SV.pending).length > 0 || !!SV.inflight || !!SV.conflict; }

function queue(fields) {
  if (!NB.cur) return;
  if (!Object.keys(SV.pending).length) SV.first = Date.now();
  Object.assign(SV.pending, fields);
  schedule();
  status();
}
function saveNow(fields) { Object.assign(SV.pending, fields); SV.first = 0; clearTimeout(SV.timer); flush(); status(); }
function schedule(ms) {
  clearTimeout(SV.timer);
  if (SV.conflict) return;
  const wait = ms != null ? ms : (Date.now() - SV.first > SAVE_MAX_WAIT ? 0 : SAVE_DELAY);
  SV.timer = setTimeout(() => { flush(); }, wait);
}

function bodyFor(pending) {
  const b = { base_version: NB.cur.version };
  Object.keys(pending).forEach(k => {
    if (k === 'doc') b.doc = NB.board ? NB.board.getDoc() : freshLinkTitles(NB.editor ? NB.editor.getJSON() : NB.cur.doc);
    else if (k === 'title') b.title = NB.cur.title;
    else b[k] = pending[k];
  });
  return b;
}

/* send what's pending; resolves true when nothing is left unsaved */
function flush() {
  clearTimeout(SV.timer);
  if (SV.inflight) return SV.inflight.then(() => flush());
  if (SV.conflict) { say('This page changed elsewhere. Choose which version to keep first.'); return Promise.resolve(false); }
  if (!NB.cur || !Object.keys(SV.pending).length) return Promise.resolve(true);
  const note = NB.cur, sent = SV.pending, body = bodyFor(sent);
  SV.pending = {};
  status('saving');
  SV.inflight = call('PATCH', '/notes/' + note.id, body).then(res => {
    SV.offline = false; SV.error = null; SV.retry = 3000;
    note.version = res.version; note.updated_at = res.updated_at; note.links = res.links;
    syncMeta(res);
    if (note === NB.cur) drawRefs();
    return true;
  }, e => {
    SV.pending = Object.assign({}, sent, SV.pending);                   // nothing sent was saved: keep it queued
    if (e.status === 409 && e.body && e.body.current) { SV.conflict = e.body.current; drawConflict(); say('This page changed elsewhere. Your edits are kept here until you choose.'); return false; }
    if (e.network) { SV.offline = true; schedule(SV.retry); SV.retry = Math.min(SV.retry * 2, 30000); return false; }
    SV.pending = {};                                                     // the server refused the content itself (e.g. too large)
    SV.error = e.message; say('Couldn’t save this page: ' + e.message);
    return false;
  }).then(ok => { SV.inflight = null; status(); return ok && !Object.keys(SV.pending).length ? true : (ok ? flush() : false); });
  return SV.inflight;
}

function status(mode) {
  const s = NB.main && $('.nb-status', NB.main); if (!s || !NB.cur) return;
  let txt, warn = false;
  if (SV.conflict) { txt = 'Not saved: changed elsewhere'; warn = true; }
  else if (SV.offline) { txt = 'Not saved yet, retrying…'; warn = true; }
  else if (SV.error) { txt = 'Couldn’t save'; warn = true; }
  else if (UP.count) txt = UP.count === 1 ? 'Uploading an image…' : 'Uploading ' + UP.count + ' images…';
  else if (mode === 'saving' || SV.inflight || Object.keys(SV.pending).length) txt = 'Saving…';
  else txt = 'Edited ' + ago(NB.cur.updated_at);
  s.textContent = txt; s.classList.toggle('nb-warn', warn);
}

function drawConflict() {
  const slot = NB.main && $('.nb-conflict-slot', NB.main); if (!slot) return;
  slot.innerHTML = SV.conflict ? '<div class="nb-conflict" role="alert"><span>This ' + (NB.cur.kind === 'board' ? 'board' : 'page') + ' was changed somewhere else (probably by Claude) after you opened it. ' +
    'Your latest edits aren’t saved yet.</span><button data-conflict="load">Show the other version</button>' +
    '<button class="nb-pri" data-conflict="keep">Keep mine</button></div>' : '';
  status();
}
function resolveConflict(how) {
  const c = SV.conflict; if (!c) return;
  SV.conflict = null;
  if (how === 'keep') {                                                   // save ours on top of the newer version
    NB.cur.version = c.version;
    SV.pending = Object.assign({ doc: true, title: true }, SV.pending);
    drawConflict(); flush();
  } else {                                                                // take theirs
    SV.pending = {};
    NB.cur = c; syncMeta(c);
    if (NB.editor) { NB.editor.destroy(); NB.editor = null; }
    if (NB.board) { NB.board.replace(c.doc); drawConflict(); drawSide(); return; }
    drawPage(); drawSide();
  }
}

/* before the tab closes: send anything unsaved with keepalive, and ask only if that might not land */
window.addEventListener('beforeunload', e => {
  if (!NB.cur || (!Object.keys(SV.pending).length && !SV.inflight && !SV.conflict)) return;
  let risky = !!SV.conflict || SV.offline || !!SV.inflight;
  if (Object.keys(SV.pending).length && !SV.conflict) {
    const body = JSON.stringify(bodyFor(SV.pending));
    if (body.length < 60000) {
      try { fetch('/api/notes/' + NB.cur.id, { method: 'PATCH', keepalive: true, headers: { 'Content-Type': 'application/json' }, body }); }
      catch (err) { risky = true; }
    } else risky = true;
  }
  if (risky) { e.preventDefault(); e.returnValue = ''; }
});

/* ================================================================ changes made elsewhere (Claude) */
async function refresh() {
  if (!active() || document.querySelector('[data-newfolder]') || NB.renaming || td.busy() || rm.isOpen()) return;
  await loadTree();
  drawSide();
  if (NB.cur) loadBacklinks();
  if (NB.cur) {
    const m = noteOf(NB.cur.id);
    if (!m) return;                                                      // trashed elsewhere: leave the open page alone until you move on
    if (m.version > NB.cur.version) { NB.stale = true; refreshCurrent(); }
    else if (NB.cur) status();
  }
}
async function refreshCurrent() {
  if (!NB.cur || hasPending() || (NB.editor && NB.editor.isFocused) || (NB.board && NB.board.busy()) ||
    document.activeElement === $('.nb-title, .bd-title', NB.main)) return;
  NB.stale = false;
  try {
    const n = await call('GET', '/notes/' + NB.cur.id);
    if (!NB.cur || n.id !== NB.cur.id || hasPending() || n.version <= NB.cur.version) return;
    if (NB.board) {                                                     // swap the drawing in where you are looking
      NB.cur = n; syncMeta(n); NB.board.replace(n.doc);
      const t = $('.bd-title', NB.main); if (t) t.value = n.title || '';
      redrawLabels(); drawSide(); status(); return;
    }
    const y = window.scrollY;
    NB.cur = n; syncMeta(n); drawPage(); drawSide(); window.scrollTo(0, y);
  } catch (e) { /* the next refresh tries again */ }
}
setInterval(() => { if (!document.hidden) refresh(); if (NB.cur) status(); }, REFRESH_MS);
window.addEventListener('focus', () => refresh());

/* ================================================================ selection toolbar */
/* the table cell a position is in (depth of the cell node), or 0 */
function cellAround($p) {
  for (let d = $p.depth; d > 0; d--) { const n = $p.node(d).type.name; if (n === 'tableCell' || n === 'tableHeader') return d; }
  return 0;
}

const tb = (() => {
  const blocks = BLOCKS;
  const marks = [['bold', '<b>B</b>', 'Bold', 'Ctrl+B'], ['italic', '<i>I</i>', 'Italic', 'Ctrl+I'], ['underline', '<u>U</u>', 'Underline', 'Ctrl+U'],
    ['strike', '<s>S</s>', 'Strikethrough', 'Ctrl+Shift+S'], ['code', svg('M8 7l-5 5 5 5M16 7l5 5-5 5'), 'Inline code', 'Ctrl+E'],
    ['superscript', 'x<sup>2</sup>', 'Superscript', 'Ctrl+.'], ['subscript', 'x<sub>2</sub>', 'Subscript', 'Ctrl+,']];
  const root = el('<div class="nb-tb" role="toolbar" aria-label="Text formatting" hidden></div>');
  let linkMode = false;

  function ed() { return NB.editor; }
  function blockNow() { return blockKind(ed()); }
  function draw() {
    const e = ed(), b = blockNow(), codeish = b === 'code' || b === 'pre';
    if (linkMode) {
      const href = e.getAttributes('link').href || '';
      root.innerHTML = '<div class="nb-linkrow"><input type="url" data-link-input placeholder="Paste a link, then press Enter" aria-label="Link address" value="' + esc(href) + '">' +
        '<button data-link-apply title="Apply">' + svg('M5 12l5 5L20 7') + '</button>' +
        (href ? '<button data-link-remove title="Remove link" aria-label="Remove link">' + svg(I.unlink) + '</button>' : '') + '</div>';
      const i = root.querySelector('input'); i.focus(); i.select();
      return;
    }
    let h = '<div class="nb-tbm"><button class="nb-turn" data-menu="turn" aria-haspopup="menu" aria-expanded="false" title="Turn into">' +
      esc(blocks.find(x => x[0] === b)[1]) + svg(I.chev, 'nb-chev') + '</button><div class="nb-menu" role="menu" hidden>' +
      '<h6>Turn into</h6>' + blocks.map(x => '<button class="nb-opt" role="menuitemradio" aria-checked="' + (x[0] === b) + '" data-turn="' + x[0] + '">' + x[1] + '</button>').join('') + '</div></div>';
    if (!codeish) {
      h += '<span class="nb-sepv"></span>';
      h += marks.map(m => '<button data-mark="' + m[0] + '" aria-pressed="' + e.isActive(m[0]) + '" title="' + m[2] + ' (' + m[3] + ')" aria-label="' + m[2] + '">' + m[1] + '</button>').join('');
      h += '<span class="nb-sepv"></span><button data-link aria-pressed="' + e.isActive('link') + '" title="Link" aria-label="Link">' + svg(I.link) + '</button>';
      const tc = e.getAttributes('textStyle').color, hc = e.getAttributes('highlight').color;
      h += '<div class="nb-tbm"><button data-menu="color" aria-haspopup="menu" aria-expanded="false" title="Text color and highlight" aria-label="Color">' +
        '<span class="nb-sw" style="color:' + (tc || 'var(--text)') + ';background:' + (hc || 'transparent') + '">A</span>' + svg(I.chev, 'nb-chev') + '</button><div class="nb-menu" role="menu" hidden>' +
        '<h6>Text color</h6>' + TEXT_COLORS.map(c => '<button class="nb-opt" role="menuitemradio" aria-checked="' + ((tc || null) === c[1]) + '" data-color="' + (c[1] || '') + '"><span class="nb-sw" style="color:' + (c[1] || 'var(--text)') + '">A</span>' + c[0] + '</button>').join('') +
        '<h6>Highlight</h6>' + BG_COLORS.map(c => '<button class="nb-opt" role="menuitemradio" aria-checked="' + ((e.isActive('highlight') ? (hc || BG_COLORS[4][1]) : null) === c[1]) + '" data-bg="' + (c[1] || '') + '"><span class="nb-sw" style="background:' + (c[1] || 'transparent') + '">A</span>' + c[0] + '</button>').join('') +
        '</div></div>';
      const ff = e.getAttributes('textStyle').fontFamily || null;
      h += '<div class="nb-tbm"><button data-menu="font" aria-haspopup="menu" aria-expanded="false" title="Font" aria-label="Font">Aa' + svg(I.chev, 'nb-chev') + '</button><div class="nb-menu" role="menu" hidden>' +
        '<h6>Font</h6>' + INLINE_FONTS.map(f => '<button class="nb-opt" role="menuitemradio" aria-checked="' + (ff === f[1]) + '" data-ff="' + esc(f[1] || '') + '"><span class="nb-gl" style="font-family:' + f[2] + '">Ag</span>' + f[0] + '</button>').join('') + '</div></div>';
    }
    if (b === 'p' || /^h/.test(b)) {
      const al = (ALIGNS.find(a => e.isActive({ textAlign: a[0] })) || ALIGNS[0]);
      h += '<div class="nb-tbm"><button data-menu="align" aria-haspopup="menu" aria-expanded="false" title="Alignment" aria-label="Alignment">' + svg(al[2]) + svg(I.chev, 'nb-chev') + '</button><div class="nb-menu" role="menu" hidden>' +
        '<h6>Align</h6>' + ALIGNS.map(a => '<button class="nb-opt" role="menuitemradio" aria-checked="' + (a === al) + '" data-align="' + a[0] + '">' + svg(a[2]) + a[1] + '</button>').join('') + '</div></div>';
    }
    if (cellAround(e.state.selection.$from)) h += '<span class="nb-sepv"></span><button data-tmode="table" title="Table tools" aria-label="Table tools">' + svg('M4 4h16v16H4zM4 10h16M10 4v16') + '</button>';
    root.innerHTML = h;
  }
  function place() {
    const e = ed(), v = e.view, { from, to } = e.state.selection;
    const a = v.coordsAtPos(from), b = v.coordsAtPos(to);
    const w = root.offsetWidth, hgt = root.offsetHeight;
    let top = Math.min(a.top, b.top) - hgt - 10;
    if (top < 112) top = Math.max(a.bottom, b.bottom) + 10;                 // under the selection when there's no room above (sticky bars)
    let left = (Math.min(a.left, b.left) + Math.max(a.right, b.right)) / 2 - w / 2;
    left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
    root.style.top = Math.round(top) + 'px'; root.style.left = Math.round(left) + 'px';
  }
  function update() {
    const e = ed();
    if (!e || !active()) return hide();
    const s = e.state.selection;
    const focusedHere = e.isFocused || root.contains(document.activeElement);
    const cell = cellAround(s.$from);                                       // selected text in a cell gets a way over to the table tools
    if (!cell) { NB.quiet = false; NB.dbl = false; }
    if ((s.empty && !(cell && NB.dbl)) || !focusedHere || s.node || s.$anchorCell || (cell && NB.tableMode)) { if (!root.contains(document.activeElement)) hide(); return; }
    if (root.contains(document.activeElement) && !root.hidden) return;   // don't redraw under the keyboard
    linkMode = false;
    draw(); root.hidden = false; place();
  }
  function hide() { root.hidden = true; linkMode = false; }
  function chain() { return ed().chain().focus(); }
  function turn(k) { turnInto(ed(), k); }
  function cleanHref(v) {
    v = (v || '').trim();
    if (!v) return '';
    if (!/^[a-z][\w+.-]*:/i.test(v) && !/^#/.test(v)) v = (/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(v) ? 'mailto:' : 'https://') + v;
    return SAFE_HREF.test(v) ? v : null;
  }
  function applyLink() {
    const i = root.querySelector('[data-link-input]'), v = cleanHref(i && i.value);
    if (v === null) { say('Links must be web addresses (http or https) or email.'); return; }
    if (!v) chain().extendMarkRange('link').unsetLink().run();
    else chain().extendMarkRange('link').setLink({ href: v }).run();
    linkMode = false; hide(); ed().commands.focus();
  }

  root.addEventListener('mousedown', e => { if (!e.target.closest('input')) e.preventDefault(); });   // keep the text selected
  root.addEventListener('click', e => {
    const t = e.target, e2 = ed(); if (!e2) return;
    if (t.closest('[data-tmode]')) { NB.tableMode = true; NB.quiet = false; hide(); tt.update(); return; }
    const menuBtn = t.closest('[data-menu]');
    if (menuBtn) {
      const m = menuBtn.nextElementSibling, opening = m.hidden;
      root.querySelectorAll('.nb-menu').forEach(x => { x.hidden = true; });
      root.querySelectorAll('[data-menu]').forEach(x => x.setAttribute('aria-expanded', 'false'));
      if (opening) { m.hidden = false; menuBtn.setAttribute('aria-expanded', 'true'); }
      return;
    }
    const mk = t.closest('[data-mark]');
    if (mk) { const k = mk.dataset.mark, cmd = 'toggle' + k[0].toUpperCase() + k.slice(1); chain()[cmd]().run(); draw(); place(); return; }
    const tu = t.closest('[data-turn]'); if (tu) { turn(tu.dataset.turn); draw(); place(); return; }
    const co = t.closest('[data-color]');
    if (co) { co.dataset.color ? chain().setColor(co.dataset.color).run() : chain().unsetColor().run(); draw(); place(); return; }
    const bg = t.closest('[data-bg]');
    if (bg) { bg.dataset.bg ? chain().setHighlight({ color: bg.dataset.bg }).run() : chain().unsetHighlight().run(); draw(); place(); return; }
    const ff = t.closest('[data-ff]');
    if (ff) { ff.dataset.ff ? chain().setFontFamily(ff.dataset.ff).run() : chain().unsetFontFamily().run(); draw(); place(); return; }
    const al = t.closest('[data-align]');
    if (al) { al.dataset.align === 'left' ? chain().unsetTextAlign().run() : chain().setTextAlign(al.dataset.align).run(); draw(); place(); return; }
    if (t.closest('[data-link]')) { linkMode = true; draw(); place(); return; }
    if (t.closest('[data-link-apply]')) { applyLink(); return; }
    if (t.closest('[data-link-remove]')) { chain().extendMarkRange('link').unsetLink().run(); linkMode = false; hide(); return; }
  });
  root.addEventListener('keydown', e => {
    if (e.target.matches('[data-link-input]')) {
      if (e.key === 'Enter') { e.preventDefault(); applyLink(); }
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); linkMode = false; hide(); ed().commands.focus(); }
      return;
    }
    if (e.key === 'Escape') {
      e.stopPropagation();
      const open = root.querySelector('.nb-menu:not([hidden])');
      if (open) { open.hidden = true; const b = open.previousElementSibling; b.setAttribute('aria-expanded', 'false'); b.focus(); }
      else { hide(); ed().commands.focus(); }
      return;
    }
    if (e.key === 'ArrowLeft' || e.key === 'ArrowRight' || e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      const inMenu = e.target.closest('.nb-menu');
      const items = inMenu ? [...inMenu.querySelectorAll('button')] : [...root.querySelectorAll(':scope > button, :scope > .nb-tbm > button')];
      const horiz = !inMenu && (e.key === 'ArrowLeft' || e.key === 'ArrowRight');
      const vert = inMenu && (e.key === 'ArrowUp' || e.key === 'ArrowDown');
      if (!horiz && !vert) return;
      e.preventDefault();
      const i = items.indexOf(e.target), d = (e.key === 'ArrowRight' || e.key === 'ArrowDown') ? 1 : -1;
      const nx = items[(i + d + items.length) % items.length]; if (nx) nx.focus();
    }
  });
  root.addEventListener('focusout', e => { if (!root.contains(e.relatedTarget) && !(ed() && ed().isFocused) && !(e.relatedTarget && e.relatedTarget.closest('.nb-prose'))) hide(); });
  window.addEventListener('scroll', () => { if (!root.hidden && ed()) place(); }, { passive: true });
  window.addEventListener('resize', () => { if (!root.hidden && ed()) place(); });
  return {
    el: root, update, hide,
    focusFirst() { if (root.hidden) return false; const b = root.querySelector('button'); if (b) b.focus(); return true; }
  };
})();

/* ================================================================ the / menu */
const ALIGN_PATH = Object.fromEntries(ALIGNS.map(a => [a[0], a[2]]));
const SLASH = [
  ['Basic blocks', [
    ['p', 'Text', 'Plain text', 'paragraph plain normal', '', 'T'],
    ['h1', 'Heading 1', 'Big section heading', 'title h1', '#', 'H1'],
    ['h2', 'Heading 2', 'Medium section heading', 'subtitle h2', '##', 'H2'],
    ['h3', 'Heading 3', 'Small section heading', 'h3', '###', 'H3'],
    ['h4', 'Heading 4', 'Smaller heading', 'h4', '####', 'H4'],
    ['h5', 'Heading 5', 'Minor heading', 'h5', '#####', 'H5'],
    ['h6', 'Heading 6', 'Small caps label', 'h6 label', '######', 'H6'],
    ['ul', 'Bulleted list', 'A simple bulleted list', 'bullet unordered ul list', '-', '•'],
    ['ol', 'Numbered list', 'A list with numbers', 'ordered number ol list', '1.', '1.'],
    ['task', 'Checklist', 'Track tasks with checkboxes', 'todo to-do task checkbox list', '[]', '☑'],
    ['quote', 'Quote', 'Capture a quote', 'blockquote citation', '>', '❝'],
    ['callout', 'Callout', 'Make a note stand out', 'note tip warning info box highlight', '', '💡'],
    ['code', 'Code', 'A block of code', 'code snippet program', '```', '</>'],
    ['pre', 'Preformatted', 'Fixed-width text, spaces kept', 'pre monospace plain fixed ascii', '', '⌸'],
    ['hr', 'Divider', 'A line between sections', 'hr horizontal rule separator line', '---', '—'],
    ['table', 'Table', 'A 3 × 3 table with a header row', 'grid rows columns', '', '▦'],
    ['br', 'Line break', 'New line in the same block', 'br newline soft return', 'Shift+Enter', '↵']]],
  ['Media', [
    ['image', 'Image', 'Upload one, or paste a link', 'image picture photo screenshot upload img', '', '🖼'],
    ['embed', 'Embed', 'YouTube, Vimeo, Loom, Figma, Google Docs', 'embed video youtube vimeo loom figma google docs sheets slides iframe media', '', '▶']]],
  ['Pages', [
    ['page', 'Page', 'A new sub-page inside this one', 'page subpage sub-page new child doc', '', '📄'],
    ['link', 'Link to page', 'Link to another page', 'link mention reference page backlink', '[[', '↗']]],
  ['Layout', [
    ['al-left', 'Align left', '', 'alignment left', 'Ctrl+Shift+L', 'svg:left'],
    ['al-center', 'Align center', '', 'alignment centre center middle', 'Ctrl+Shift+E', 'svg:center'],
    ['al-right', 'Align right', '', 'alignment right', 'Ctrl+Shift+R', 'svg:right'],
    ['al-justify', 'Justify', '', 'alignment justify justified', 'Ctrl+Shift+J', 'svg:justify'],
    ['indent', 'Indent', 'Move the block right', 'indent tab nest', 'Tab', '→'],
    ['outdent', 'Outdent', 'Move the block left', 'outdent unindent dedent', 'Shift+Tab', '←'],
    ['sp-tight', 'Compact spacing', 'Tighter lines', 'spacing line height compact tight', '', '≡'],
    ['sp-normal', 'Normal spacing', 'Default line spacing', 'spacing line height normal default', '', '☰'],
    ['sp-loose', 'Relaxed spacing', 'More room between lines', 'spacing line height relaxed loose double', '', '𝌆']]]
].map(([group, items]) => [group, items.map(([k, t, d, kw, hint, ic]) => ({ k, t, d, kw, hint, ic, group }))]);
const SLASH_ALL = SLASH.flatMap(g => g[1]);

function slashFilter(q) {
  q = (q || '').toLowerCase().trim();
  if (!q) return SLASH_ALL;
  const scored = [];
  SLASH_ALL.forEach(it => {
    const t = it.t.toLowerCase(), words = (t + ' ' + it.kw).split(/\s+/);
    let s = t.startsWith(q) ? 0 : words.some(w => w.startsWith(q)) ? 1 : (t + ' ' + it.kw).includes(q) ? 2 : -1;
    if (s < 0 && /^h\d$/.test(q) && it.k === q) s = 0;
    if (s >= 0) scored.push([s, it]);
  });
  return scored.sort((a, b) => a[0] - b[0]).map(x => x[1]);
}

function slashRun(e, range, it) {
  const c = e.chain().focus().deleteRange(range), k = it.k;
  if (window.track) window.track('action', { area: 'slash', action: k });        // page events (track.js)
  if (BLOCKS.some(b => b[0] === k)) return turnChain(c, k).run();
  if (k === 'hr') return c.setHorizontalRule().run();
  if (k === 'table') return c.insertTable({ rows: 3, cols: 3, withHeaderRow: true }).run();
  if (k === 'br') return c.setHardBreak().run();
  if (k === 'link') return c.insertContent('[[').run();                       // opens the page picker
  if (k.startsWith('al-')) return (k === 'al-left' ? c.unsetTextAlign() : c.setTextAlign(k.slice(3))).run();
  if (k.startsWith('sp-')) return c.setSpacing({ tight: 'tight', loose: 'loose' }[k.slice(3)] || null).run();
  c.run();
  if (k === 'indent' || k === 'outdent') return indentBlock(e, k === 'indent' ? 1 : -1);
  if (k === 'page') return newSubpage(e, '', true);
  if (k === 'image' || k === 'embed') return media.open(k, e);
}

/* A popup that follows a Suggestion plugin (the / menu, the [[ and @ page picker): arrow keys, Enter/Tab, Esc
   closes it and leaves what you typed as text. opts: label, row(item) -> inner HTML, groupOf(item, props). */
function suggestPopup(opts) {
  const root = el('<div class="nb-menu nb-slash" role="listbox" aria-label="' + esc(opts.label) + '" hidden></div>');
  let props = null, items = [], idx = 0, dismissed = null, lastHit = '';
  function draw() {
    if (!items.length) { root.innerHTML = '<div class="nb-sl-none">No results</div>'; return; }
    let h = '', group = null;
    items.forEach((it, i) => {
      const g = opts.groupOf ? opts.groupOf(it, props) : null;
      if (g && g !== group) { group = g; h += '<h6>' + esc(g) + '</h6>'; }
      h += '<button class="nb-opt nb-sl" role="option" data-i="' + i + '" aria-selected="' + (i === idx) + '" tabindex="-1">' + opts.row(it, props) + '</button>';
    });
    root.innerHTML = h;
    const cur = root.querySelector('[aria-selected="true"]'); if (cur) cur.scrollIntoView({ block: 'nearest' });
  }
  function place() {
    const r = props && props.clientRect && props.clientRect(); if (!r) return;
    const below = window.innerHeight - r.bottom - 14, above = r.top - 76, w = root.offsetWidth;   // 76: under the sticky bars
    const down = below >= 220 || below >= above;
    root.style.maxHeight = Math.round(Math.max(120, Math.min(380, down ? below : above))) + 'px';
    const h = root.offsetHeight;
    root.style.top = Math.round(down ? r.bottom + 6 : r.top - h - 6) + 'px';
    root.style.left = Math.round(Math.max(8, Math.min(r.left, window.innerWidth - w - 8))) + 'px';
  }
  function show(p, keepIdx) {
    props = p;
    if (dismissed === p.range.from) return;                             // Esc closed it: stay closed while typing on
    dismissed = null;
    if (opts.onUpdate && opts.onUpdate(p)) return;
    const next = p.items || [];
    if (next.length) lastHit = p.query || '';
    // nothing matches and you've typed a few letters past the last match: treat it as plain text
    if (!next.length && (p.query || '').length > lastHit.length + 3) { root.hidden = true; return; }
    if (!keepIdx || items.length !== next.length) idx = 0;
    items = next;
    draw(); root.hidden = false; place();
    bh.hide(); tb.hide();
  }
  function move(d) { if (!items.length) return; idx = (idx + d + items.length) % items.length; draw(); }
  function pick(i) { const it = items[i]; if (it && props) props.command(it); }
  root.addEventListener('mousedown', e => e.preventDefault());                // keep the cursor in the text
  root.addEventListener('click', e => { const b = e.target.closest('[data-i]'); if (b) pick(+b.dataset.i); });
  root.addEventListener('mousemove', e => {
    const b = e.target.closest('[data-i]'); if (!b || +b.dataset.i === idx) return;
    idx = +b.dataset.i; root.querySelectorAll('[data-i]').forEach(x => x.setAttribute('aria-selected', +x.dataset.i === idx));
  });
  window.addEventListener('scroll', () => { if (!root.hidden) place(); }, { passive: true });
  return {
    el: root,
    renderer() {
      return {
        onStart: p => { lastHit = ''; dismissed = null; show(p, false); },
        onUpdate: p => show(p, true),
        onKeyDown: ({ event }) => {
          if (root.hidden) return false;
          if (event.key === 'ArrowDown') { move(1); return true; }
          if (event.key === 'ArrowUp') { move(-1); return true; }
          if (event.key === 'Enter' || event.key === 'Tab') { if (!items.length) { root.hidden = true; return false; } pick(idx); return true; }
          if (event.key === 'Escape') { root.hidden = true; dismissed = props && props.range.from; return true; }
          return false;
        },
        onExit: () => { root.hidden = true; props = null; items = []; }
      };
    }
  };
}

const slash = suggestPopup({
  label: 'Insert or change a block',
  groupOf: (it, p) => (p && p.query ? null : it.group),
  row: it => '<span class="nb-sl-ic">' + (it.ic.startsWith('svg:') ? svg(ALIGN_PATH[it.ic.slice(4)]) : esc(it.ic)) + '</span>' +
    '<span class="nb-sl-t"><b>' + esc(it.t) + '</b></span>' +
    (it.hint ? '<kbd>' + esc(it.hint) + '</kbd>' : '')
});

/* ================================================================ links between pages: [[ and @ */
function linkItems(query) {
  const q = (query || '').replace(/\]+$/, '').trim().toLowerCase(), here = NB.cur && NB.cur.id;
  let notes = T.notes.filter(n => n.id !== here).concat(NB.scope ? T.shared.map(n => Object.assign({}, n, { _nb: 1 })) : []);
  if (q) {
    notes = notes.map(n => {
      const t = titleOf(n).toLowerCase(), all = t + ' ' + wherePath(n).toLowerCase();
      return [t === q ? 0 : t.startsWith(q) ? 1 : t.split(/\s+/).some(w => w.startsWith(q)) ? 2 : all.includes(q) ? 3 : -1, n];
    }).filter(x => x[0] >= 0).sort((a, b) => a[0] - b[0]).map(x => x[1]);
  } else {
    notes = notes.slice().sort((a, b) => (b.updated_at || '').localeCompare(a.updated_at || ''));   // most recently edited first
  }
  const out = notes.slice(0, 8).map(n => ({ kind: 'note', n }));
  if (NB.cur) out.push({ kind: 'new', title: (query || '').replace(/\]+$/, '').trim() });
  return out;
}
function wherePath(n) { return n._nb ? 'Notebook' : notePath(n); }
function insertLink(e, range, n) {
  e.chain().focus().deleteRange(range)
    .insertContent([{ type: 'noteLink', attrs: { id: n.id, title: titleOf(n) } }, { type: 'text', text: ' ' }]).run();
}
function linkRun(e, range, it) {
  if (it.kind === 'note') return insertLink(e, range, it.n);
  e.chain().focus().deleteRange(range).run();
  return newSubpage(e, it.title, false);
}
/* make a sub-page of the open page and put a link to it where the cursor is; open it when `go` */
async function newSubpage(e, title, go) {
  const parent = NB.cur; if (!parent) return;
  let n;
  try { n = await call('POST', '/notes', { title: title || '', parent_id: parent.id }); }
  catch (err) { say(err.network ? 'Can’t reach the server. Try again in a moment.' : err.message); return; }
  T.notes.push(metaOf(n)); setOpen('n' + parent.id, true); drawSide();
  if (NB.cur !== parent || NB.editor !== e) return;                        // you moved on meanwhile: the page exists, no link
  e.chain().focus().insertContent([{ type: 'noteLink', attrs: { id: n.id, title: titleOf(n) } }, { type: 'text', text: ' ' }]).run();
  if (go) {
    if (!(await flush())) return;
    NB.focusTitle = true; location.hash = base() + '/' + n.id;
  } else say('Added the sub-page “' + titleOf(n) + '”');
}

const links = suggestPopup({
  label: 'Link to a page',
  groupOf: it => (it.kind === 'new' ? 'New' : 'Link to a page'),
  row: it => it.kind === 'new'
    ? '<span class="nb-sl-ic">' + svg(I.plus) + '</span><span class="nb-sl-t"><b>' + (it.title ? 'New sub-page “' + esc(it.title) + '”' : 'New sub-page') +
      '</b><small>Inside ' + esc(titleOf(NB.cur)) + '</small></span>'
    : '<span class="nb-sl-ic">' + iconOf(it.n) + '</span><span class="nb-sl-t"><b>' + esc(titleOf(it.n)) + '</b>' +
      '<small>' + esc(wherePath(it.n) || 'Top level') + '</small></span>',
  onUpdate: p => {                                                          // "[[Title]]" typed out in full links straight away
    if (!/\]\]$/.test(p.query || '')) return false;
    const want = p.query.slice(0, -2).trim().toLowerCase();
    const n = T.notes.concat(NB.scope ? T.shared : []).find(x => NB.cur && x.id !== NB.cur.id && titleOf(x).toLowerCase() === want);
    if (n) { insertLink(p.editor, p.range, n); return true; }
    return false;
  }
});

/* [[ anywhere, @ after a space or at the start of a line (so email addresses don't trigger it) */
const PageLinks = Extension.create({
  name: 'pageLinks',
  addProseMirrorPlugins() {
    const base = {
      editor: this.editor, decorationClass: 'nb-slash-q',
      allow: ({ state, range }) => !state.doc.resolve(range.from).parent.type.spec.code,
      items: ({ query }) => linkItems(query),
      command: ({ editor, range, props }) => linkRun(editor, range, props),
      render: () => links.renderer()
    };
    return [
      Suggestion(Object.assign({}, base, { char: '[[', pluginKey: new PluginKey('nbLinkBrackets'), allowSpaces: true, allowedPrefixes: null })),
      Suggestion(Object.assign({}, base, { char: '@', pluginKey: new PluginKey('nbLinkAt') }))
    ];
  }
});

/* page links show the page's current title and icon; renames elsewhere repaint them (paintLinks) */
const LINK_VIEWS = new Set();
const KNOWN_TITLES = {};                                                     // last title seen per page, kept after it's trashed
/* links store the title they were made with; each save writes the pages' current titles into them */
function freshLinkTitles(doc) {
  (function walk(n) {
    if (n.type === 'noteLink' && n.attrs && KNOWN_TITLES[n.attrs.id]) n.attrs.title = KNOWN_TITLES[n.attrs.id];
    (n.content || []).forEach(walk);
  })(doc);
  return doc;
}
function paintLink(a, node) {
  const id = node.attrs.id, n = noteOf(id) || sharedOf(id);
  a.dataset.note = id; a.href = hrefOf(id);
  a.textContent = n ? titleOf(n) : (KNOWN_TITLES[id] || node.attrs.title || 'Untitled');
  if (n && n.icon) a.dataset.icon = n.icon; else delete a.dataset.icon;
  const gone = T.loaded && !n;
  a.classList.toggle('nb-gone', gone);
  a.title = gone ? 'This page is in the Trash or was deleted' : 'Open ' + titleOf(n || { title: node.attrs.title });
}
function paintLinks() { LINK_VIEWS.forEach(v => paintLink(v.a, v.node)); }

/* ================================================================ blocks: what the handle and the shortcuts act on */
const LIST_ITEMS = ['listItem', 'taskItem'];
/* the block at a document position: the innermost list item, else the whole top-level block (a table, a callout...) */
function blockFromPos(doc, pos) {
  pos = Math.max(0, Math.min(pos, doc.content.size));
  const $p = doc.resolve(pos);
  if ($p.depth === 0) {
    if ($p.nodeAfter) return { pos };
    if ($p.nodeBefore) return { pos: pos - $p.nodeBefore.nodeSize };
    return null;
  }
  for (let d = $p.depth; d >= 1; d--) {
    const t = $p.node(d).type.name;
    if (t === 'table' || t === 'tableCell' || t === 'tableHeader') return { pos: $p.before(1) };
    if (LIST_ITEMS.indexOf(t) >= 0) return { pos: $p.before(d) };
  }
  return { pos: $p.before(1) };
}
function siblingsOf(doc, pos) {
  const $p = doc.resolve(pos), start = $p.start(), out = [];
  $p.parent.forEach((node, offset) => out.push({ pos: start + offset, node }));
  return { list: out, index: $p.index(), end: $p.end() };
}

const blockOps = {
  /* move the block at pos so it lands before sibling `to` (or last when to = count) */
  moveTo(e, pos, to) {
    const { state, view } = e, node = state.doc.nodeAt(pos);
    const { list, index, end } = siblingsOf(state.doc, pos);
    if (!node || to === index || to === index + 1 || to < 0 || to > list.length) return false;
    const target = to < list.length ? list[to].pos : end;
    const tr = state.tr.delete(pos, pos + node.nodeSize);
    const at = tr.mapping.map(target);
    tr.insert(at, node);
    tr.setSelection(Selection.near(tr.doc.resolve(at + 1)));
    view.dispatch(tr.scrollIntoView());
    e.commands.focus();
    return true;
  },
  step(e, pos, d) {
    const { index, list } = siblingsOf(e.state.doc, pos);
    if (d < 0 ? index === 0 : index === list.length - 1) return true;       // already at the edge: swallow the key
    return this.moveTo(e, pos, d < 0 ? index - 1 : index + 2);
  },
  duplicate(e, pos) {
    const { state, view } = e, node = state.doc.nodeAt(pos); if (!node) return false;
    const at = pos + node.nodeSize, tr = state.tr.insert(at, node);
    tr.setSelection(Selection.near(tr.doc.resolve(at + 1)));
    view.dispatch(tr.scrollIntoView()); e.commands.focus();
    return true;
  },
  remove(e, pos) {
    const { state, view } = e, doc = state.doc;
    let node = doc.nodeAt(pos), $p = doc.resolve(pos);
    while ($p.depth > 0 && $p.parent.childCount === 1) { pos = $p.before(); node = $p.parent; $p = doc.resolve(pos); }   // an only child takes its wrapper with it
    const tr = state.tr;
    if ($p.depth === 0 && doc.childCount === 1) tr.replaceWith(0, doc.content.size, state.schema.nodes.paragraph.create());
    else tr.delete(pos, pos + node.nodeSize);
    tr.setSelection(Selection.near(tr.doc.resolve(Math.min(pos, tr.doc.content.size)), pos > 0 ? -1 : 1));
    view.dispatch(tr); e.commands.focus();
    return true;
  },
  turn(e, pos, k) {
    const { state, view } = e, node = state.doc.nodeAt(pos); if (!node) return false;
    const a = Selection.near(state.doc.resolve(pos + 1)), b = Selection.near(state.doc.resolve(pos + node.nodeSize - 1), -1);
    view.dispatch(state.tr.setSelection(TextSelection.between(a.$from, b.$to)));
    return turnInto(e, k);
  },
  /* "+": a new empty block below (a new item when it's a list item), then "/" so the menu opens */
  addBelow(e, pos) {
    const { state, view } = e, node = state.doc.nodeAt(pos), P = state.schema.nodes.paragraph;
    if (!node) return;
    if (node.type.name === 'paragraph' && !node.content.size) {
      view.dispatch(state.tr.setSelection(TextSelection.create(state.doc, pos + 1)));
    } else {
      const item = LIST_ITEMS.indexOf(node.type.name) >= 0;
      const fresh = item ? node.type.create(node.type.name === 'taskItem' ? { checked: false } : null, P.create()) : P.create();
      const at = pos + node.nodeSize, tr = state.tr.insert(at, fresh);
      tr.setSelection(TextSelection.create(tr.doc, at + (item ? 2 : 1)));
      view.dispatch(tr.scrollIntoView());
    }
    e.chain().focus().insertContent('/').run();
  }
};

/* ================================================================ the block handle: + and ⋮⋮ beside each block */
const bh = (() => {
  const GRIP = 'M9 6h.01M9 12h.01M9 18h.01M15 6h.01M15 12h.01M15 18h.01';
  const handle = el('<div class="nb-bh" hidden><button class="nb-bh-add" tabindex="-1" title="Add a block below" aria-label="Add a block below">' + svg(I.plus) + '</button>' +
    '<button class="nb-bh-grip" tabindex="-1" title="Drag to move · Click for options" aria-label="Block options (Ctrl+/)" aria-haspopup="menu">' + svg(GRIP) + '</button></div>');
  const line = el('<div class="nb-drop" hidden></div>');
  const ghost = el('<div class="nb-ghost" hidden></div>');
  const menu = el('<div class="nb-menu nb-bmenu" role="menu" aria-label="Block options" hidden></div>');
  let host = null, target = null, drag = null, raf = 0, turnOpen = false;

  const ed = () => NB.editor;
  const hostRect = () => host.getBoundingClientRect();
  function domOf(pos) { const d = ed().view.nodeDOM(pos); return d && d.nodeType === 1 ? d : null; }

  function attach(h) {
    host = h;
    host.append(handle, line, ghost, menu);
    hide(); closeMenu(false);
  }
  function hide() { if (!menu.hidden || drag) return; handle.hidden = true; target = null; }
  function showAt(pos) {
    const dom = domOf(pos); if (!dom) { handle.hidden = true; return; }
    target = { pos };
    const hr = hostRect(), r = dom.getBoundingClientRect();
    const first = dom.matches('li') ? (dom.querySelector('p,h1,h2,h3,h4,h5,h6') || dom) : (dom.querySelector('.nb-callout-body > *') || dom);
    const lh = Math.min(parseFloat(getComputedStyle(first).lineHeight) || 26, r.height || 26);
    const isBullet = dom.matches('li') && !dom.closest('ul[data-type="taskList"]');
    handle.style.top = Math.round(r.top - hr.top + (first === dom ? 0 : first.getBoundingClientRect().top - r.top) + (lh - 26) / 2) + 'px';
    handle.style.left = Math.round(r.left - hr.left - 50 - (isBullet ? 20 : 0)) + 'px';
    handle.hidden = false;
  }
  function onMove(ev) {
    if (drag || !menu.hidden || !ed() || !host) return;
    if (handle.contains(ev.target)) return;
    if (!slash.el.hidden) return;
    cancelAnimationFrame(raf);
    raf = requestAnimationFrame(() => {
      const view = ed().view, pr = view.dom.getBoundingClientRect();
      if (ev.clientY < pr.top - 4 || ev.clientY > pr.bottom + 4) { hide(); return; }
      const x = Math.min(Math.max(ev.clientX, pr.left + 4), pr.right - 4);
      const hit = view.posAtCoords({ left: x, top: ev.clientY });
      if (!hit) { hide(); return; }
      const doc = view.state.doc, atom = hit.inside >= 0 && doc.nodeAt(hit.inside);
      const b = atom && atom.isAtom && atom.isBlock && doc.resolve(hit.inside).depth === 0 ? { pos: hit.inside } : blockFromPos(doc, hit.pos);
      if (b) showAt(b.pos); else hide();
    });
  }

  /* ---- the menu ---- */
  function menuHTML() {
    if (turnOpen) {
      const cur = target ? kindAt(target.pos) : null;
      return '<button class="nb-opt" role="menuitem" data-b="back">← Back</button><h6>Turn into</h6>' +
        BLOCKS.map(b => '<button class="nb-opt" role="menuitemradio" aria-checked="' + (b[0] === cur) + '" data-b="turn" data-k="' + b[0] + '">' + b[1] + '</button>').join('');
    }
    const it = (k, label, key, icon) => '<button class="nb-opt" role="menuitem" data-b="' + k + '">' + (icon || '') + '<span>' + label + '</span>' + (key ? '<kbd>' + key + '</kbd>' : '') + '</button>';
    return it('turnmenu', 'Turn into', '', svg('M4 7h16M4 12h10M4 17h7')).replace('</button>', '<span class="nb-more" aria-hidden="true">›</span></button>') + it('dup', 'Duplicate', 'Ctrl+D', use('copy')) +
      it('up', 'Move up', 'Ctrl+Shift+↑', svg('M12 19V5M5 12l7-7 7 7')) + it('down', 'Move down', 'Ctrl+Shift+↓', svg('M12 5v14M19 12l-7 7-7-7')) +
      '<hr>' + it('del', 'Delete', 'Del', use('trash'));
  }
  function kindAt(pos) {
    const n = ed().state.doc.nodeAt(pos); if (!n) return null;
    const t = n.type.name, inner = n.firstChild && n.firstChild.type.name;
    if (t === 'listItem') return ed().state.doc.resolve(pos).parent.type.name === 'orderedList' ? 'ol' : 'ul';
    if (t === 'taskItem') return 'task';
    if (t === 'heading') return 'h' + n.attrs.level;
    return { paragraph: 'p', blockquote: 'quote', callout: 'callout', codeBlock: 'code', preformatted: 'pre', bulletList: 'ul', orderedList: 'ol', taskList: 'task' }[t] || (inner === 'paragraph' ? 'p' : null);
  }
  function openMenuFor(pos) {
    showAt(pos); if (!target) return;
    turnOpen = false;
    ed().commands.setNodeSelection(pos);                                     // the block shows as selected while its menu is open
    menu.innerHTML = menuHTML(); menu.hidden = false;
    const hr = hostRect(), r = handle.getBoundingClientRect();
    menu.style.left = Math.round(r.left - hr.left) + 'px'; menu.style.top = Math.round(r.bottom - hr.top + 4) + 'px';
    const f = menu.querySelector('button'); if (f) f.focus();
  }
  function closeMenu(refocus) {
    const was = !menu.hidden;
    menu.hidden = true; turnOpen = false;
    if (was && refocus && ed()) ed().commands.focus();
  }
  function act(b, k) {
    const e = ed(), pos = target && target.pos; if (pos == null) return;
    if (b === 'turnmenu') { turnOpen = true; menu.innerHTML = menuHTML(); menu.querySelector('button').focus(); return; }
    if (b === 'back') { turnOpen = false; menu.innerHTML = menuHTML(); menu.querySelector('button').focus(); return; }
    closeMenu(false);
    if (b === 'turn') blockOps.turn(e, pos, k);
    if (b === 'dup') blockOps.duplicate(e, pos);
    if (b === 'up') blockOps.step(e, pos, -1);
    if (b === 'down') blockOps.step(e, pos, 1);
    if (b === 'del') blockOps.remove(e, pos);
    handle.hidden = true; target = null;
  }
  menu.addEventListener('click', e => { const b = e.target.closest('[data-b]'); if (b) act(b.dataset.b, b.dataset.k); });
  menu.addEventListener('keydown', e => {
    const items = [...menu.querySelectorAll('button')], i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]; if (n) n.focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); closeMenu(true); }
    else if (e.key === 'Delete' || e.key === 'Backspace') { e.preventDefault(); act('del'); }
    else if (e.key === 'ArrowLeft' && turnOpen) { e.preventDefault(); act('back'); }
    else if (e.key === 'ArrowRight' && document.activeElement && document.activeElement.dataset.b === 'turnmenu') { e.preventDefault(); act('turnmenu'); }
  });
  document.addEventListener('mousedown', e => { if (!menu.hidden && !menu.contains(e.target) && !handle.contains(e.target)) closeMenu(false); });

  /* ---- dragging: pointer events on the grip, a line shows where the block will land among its siblings ---- */
  const grip = $('.nb-bh-grip', handle);
  grip.addEventListener('pointerdown', e => {
    if (e.button !== 0 || !target) return;
    e.preventDefault();
    drag = { x: e.clientX, y: e.clientY, pos: target.pos, moved: false, to: null };
    try { grip.setPointerCapture(e.pointerId); } catch (err) { /* moves still arrive while over the grip */ }
  });
  grip.addEventListener('pointermove', e => {
    if (!drag) return;
    if (!drag.moved) {
      if (Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 4) return;
      drag.moved = true; closeMenu(false); document.body.classList.add('nb-grabbing');
      const dom = domOf(drag.pos);
      if (dom) { const hr = hostRect(), r = dom.getBoundingClientRect(); Object.assign(ghost.style, { top: (r.top - hr.top) + 'px', left: (r.left - hr.left) + 'px', width: r.width + 'px', height: r.height + 'px' }); ghost.hidden = false; }
    }
    dropAt(e.clientY);
    if (e.clientY < 130) window.scrollBy(0, -14); else if (e.clientY > window.innerHeight - 40) window.scrollBy(0, 14);
  });
  function dropAt(y) {
    const doc = ed().state.doc, { list } = siblingsOf(doc, drag.pos), hr = hostRect();
    const rects = list.map(s => { const d = domOf(s.pos); return d ? d.getBoundingClientRect() : null; });
    let to = list.length;
    for (let i = 0; i < list.length; i++) { const r = rects[i]; if (r && y < r.top + r.height / 2) { to = i; break; } }
    drag.to = to;
    const ref = rects[Math.min(to, list.length - 1)] || rects.find(Boolean); if (!ref) return;
    const prev = to > 0 ? rects[to - 1] : null;
    const ly = to < list.length ? (prev ? (prev.bottom + rects[to].top) / 2 : rects[to].top - 2) : rects[list.length - 1].bottom + 2;
    const left = Math.min(...rects.filter(Boolean).map(r => r.left)), right = Math.max(...rects.filter(Boolean).map(r => r.right));
    Object.assign(line.style, { top: Math.round(ly - hr.top - 1) + 'px', left: Math.round(left - hr.left) + 'px', width: Math.round(right - left) + 'px' });
    line.hidden = false;
  }
  function endDrag(commit) {
    const d = drag; drag = null;
    line.hidden = true; ghost.hidden = true; document.body.classList.remove('nb-grabbing');
    if (!d) return;
    if (!d.moved) { if (commit) openMenuFor(d.pos); return; }
    if (commit && d.to != null) blockOps.moveTo(ed(), d.pos, d.to);
    handle.hidden = true; target = null;
  }
  grip.addEventListener('pointerup', () => endDrag(true));
  grip.addEventListener('pointercancel', () => endDrag(false));
  window.addEventListener('keydown', e => { if (drag && drag.moved && e.key === 'Escape') { e.preventDefault(); endDrag(false); } }, true);
  $('.nb-bh-add', handle).addEventListener('mousedown', e => e.preventDefault());
  $('.nb-bh-add', handle).addEventListener('click', () => { if (target) { const p = target.pos; handle.hidden = true; target = null; blockOps.addBelow(ed(), p); } });

  return { attach, onMove, hide: () => { closeMenu(false); handle.hidden = true; target = null; }, typing: hide, openMenuFor };
})();

/* ================================================================ moving pages and folders */
/* put a floating panel next to an anchor (a rect or a point), inside the window */
function placeFixed(node, r) {
  node.style.left = '0px'; node.style.top = '0px';
  const w = node.offsetWidth, h = node.offsetHeight;
  let left = r.left, top = r.bottom + 4;
  if (top + h > window.innerHeight - 8) top = Math.max(8, r.top - h - 4);
  left = Math.max(8, Math.min(left, window.innerWidth - w - 8));
  node.style.left = Math.round(left) + 'px'; node.style.top = Math.round(top) + 'px';
}
async function afterMove(openKeys) {
  (openKeys || []).forEach(k => setOpen(k, true));
  await loadTree();
  if (NB.cur) {
    const m = noteOf(NB.cur.id);
    if (m) { NB.cur.folder_id = m.folder_id; NB.cur.parent_id = m.parent_id; redrawLabels(); }
  }
  drawSide();
}
/* a note goes into a folder (folder_id), under a page (parent_id), or to the top level (both null);
   position = its place among its new siblings, null = last */
async function moveNoteTo(id, folder_id, parent_id, position) {
  try {
    await call('POST', '/notes/' + id + '/move', { folder_id, parent_id, position: position == null ? null : position });
    await afterMove([parent_id ? 'n' + parent_id : folder_id ? 'f' + folder_id : null].filter(Boolean));
  } catch (e) { say(e.message); await afterMove(); }
}
async function moveFolderTo(id, parent_id, position) {
  try {
    await call('POST', '/note-folders/' + id + '/move', { parent_id, position: position == null ? null : position });
    await afterMove(parent_id ? ['f' + parent_id] : []);
  } catch (e) { say(e.message); await afterMove(); }
}

/* ---- the row menu ("…" on a row, right-click, Shift+F10) ---- */
const rm = (() => {
  const root = el('<div class="nb-menu nb-rmenu" role="menu" hidden></div>');
  let it = null, confirm = false, anchorBtn = null;
  const item = (act, label, icon, cls) => '<button class="nb-opt' + (cls ? ' ' + cls : '') + '" role="menuitem" data-r="' + act + '">' + (icon || '') + '<span>' + label + '</span></button>';
  function html() {
    if (it.kind === 'folder') {
      const f = folderOf(it.id); if (!f) return '';
      if (confirm) {
        const ids = new Set(folderTreeIds(f.id)), n = T.notes.filter(x => ids.has(x.folder_id)).length, subs = ids.size - 1;
        return '<div class="nb-confirm"><b>Delete “' + esc(f.name) + '”?</b><p>' +
          (n ? (n === 1 ? '1 page moves' : n + ' pages move') + ' to the Trash, where you can restore ' + (n === 1 ? 'it' : 'them') + '. ' : '') +
          (subs ? (subs === 1 ? '1 folder inside is' : subs + ' folders inside are') + ' deleted too.' : (n ? '' : 'The folder is empty.')) + '</p>' +
          '<div class="nb-confirm-b"><button class="nb-danger" data-r="delete-yes">Delete folder</button><button data-r="cancel">Cancel</button></div></div>';
      }
      return item('rename', 'Rename', svg('M4 20h4L19 9l-4-4L4 16zM14 6l4 4'), '') + item('newpage', 'New page here', svg(I.plus)) +
        item('newboard', 'New board here', svg(I.board)) +
        item('newfolder', 'New folder inside', svg(I.folder)) + item('move', 'Move to…', svg('M5 12h14M13 6l6 6-6 6')) + '<hr>' +
        item('delete', 'Delete folder', use('trash'), 'nb-danger');
    }
    const n = noteOf(it.id); if (!n) return '';
    return item('rename', 'Rename', svg('M4 20h4L19 9l-4-4L4 16zM14 6l4 4')) +
      item('fav', n.favorite ? 'Remove from Favorites' : 'Add to Favorites', svg(I.star)) +
      item('newsub', 'Add a page inside', svg(I.plus)) + item('dup', 'Duplicate', use('copy')) +
      item('move', 'Move to…', svg('M5 12h14M13 6l6 6-6 6')) + '<hr>' + item('trash', 'Move to Trash', use('trash'), 'nb-danger');
  }
  function open(kind, id, anchor, point) {
    close(false);
    it = { kind, id }; confirm = false; anchorBtn = anchor || null;
    root.innerHTML = html(); root.hidden = false;
    const r = point ? { left: point.x, right: point.x, top: point.y, bottom: point.y } : anchor.getBoundingClientRect();
    placeFixed(root, r);
    if (anchor) anchor.setAttribute('aria-expanded', 'true');
    const f = root.querySelector('button'); if (f) f.focus();
  }
  function close(refocus) {
    if (root.hidden) return;
    root.hidden = true;
    if (anchorBtn) { anchorBtn.setAttribute('aria-expanded', 'false'); if (refocus && anchorBtn.isConnected) anchorBtn.focus(); }
  }
  async function act(a) {
    if (root.hidden || !it) return;
    const target = it;
    if (a === 'delete') { confirm = true; root.innerHTML = html(); root.querySelector('[data-r="cancel"]').focus(); return; }
    if (a === 'cancel') { confirm = false; root.innerHTML = html(); root.querySelector('button').focus(); return; }
    const anchor = anchorBtn;
    close(false);
    if (a === 'rename') return startRename(target.kind, target.id);
    if (a === 'move') return mv.open(target, anchor);
    if (target.kind === 'folder') {
      if (a === 'newpage') { setOpen('f' + target.id, true); return newPage({ folder_id: target.id }); }
      if (a === 'newboard') { setOpen('f' + target.id, true); return newPage({ folder_id: target.id, kind: 'board' }); }
      if (a === 'newfolder') { setOpen('f' + target.id, true); NB.newFolder = target.id; return drawSide(); }
      if (a === 'delete-yes') {
        const f = folderOf(target.id), ids = new Set(folderTreeIds(target.id));
        const openGone = NB.cur && ids.has(NB.cur.folder_id);
        if (openGone && !(await flush())) return;
        try {
          const r = await call('DELETE', '/note-folders/' + target.id);
          say('Deleted “' + (f ? f.name : 'folder') + '”.' + (r.notes_trashed ? ' ' + r.notes_trashed + (r.notes_trashed === 1 ? ' page is' : ' pages are') + ' in the Trash.' : ''));
          if (openGone) { closeNote(); remember(lastKey(), ''); location.hash = base(); }
          await afterMove();
        } catch (e) { say(e.message); }
      }
      return;
    }
    if (a === 'fav') {
      const n = noteOf(target.id); if (!n) return;
      if (NB.cur && NB.cur.id === n.id) return setFlag('favorite', !NB.cur.favorite);
      try { syncMeta(await call('PATCH', '/notes/' + n.id, { favorite: !n.favorite })); drawSide(); } catch (e) { say(e.message); }
      return;
    }
    if (a === 'newsub') return newPage({ parent_id: target.id });
    if (a === 'dup') {
      if (!(await flush())) return;
      try { const d = await call('POST', '/notes/' + target.id + '/duplicate'); await loadTree(); location.hash = base() + '/' + d.id; drawSide(); }
      catch (e) { say(e.message); }
      return;
    }
    if (a === 'trash') return trashNote(target.id);
  }
  root.addEventListener('click', e => { const b = e.target.closest('[data-r]'); if (b) act(b.dataset.r); });
  root.addEventListener('keydown', e => {
    const items = [...root.querySelectorAll('button')], i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = items[(i + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length]; if (n) n.focus(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
  });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target) && !e.target.closest('[data-more]')) close(false); });
  return {
    el: root, close, isOpen: () => !root.hidden,
    toggle(kind, id, anchor, point) { if (!root.hidden && it && it.kind === kind && it.id === id && !point) close(true); else open(kind, id, anchor, point); }
  };
})();

/* trash a page from anywhere (row menu, page menu); Undo restores it */
async function trashNote(id) {
  const n = noteOf(id); if (!n) return;
  const isOpen = NB.cur && (NB.cur.id === id || noteDescIds(id).indexOf(NB.cur.id) >= 0);
  if (isOpen && !(await flush())) return;
  try {
    const r = await call('POST', '/notes/' + id + '/trash');
    T.notes = T.notes.filter(x => r.trashed.indexOf(x.id) < 0);
    if (isOpen) {
      const next = n.parent_id || 0;
      closeNote(); remember(lastKey(), next ? String(next) : '');
      location.hash = next ? base() + '/' + next : base();
    }
    drawSide();
    if (typeof toastUndo === 'function') {
      toastUndo('Moved “' + esc(titleOf(n)) + '” to Trash', () => {
        call('POST', '/notes/' + id + '/restore').then(async () => { await loadTree(); drawSide(); if (isOpen) location.hash = base() + '/' + id; }, e => say(e.message));
      });
    } else say('Moved to Trash');
  } catch (e) { say(e.message); }
}

/* ---- Move to…: a searchable list of destinations ---- */
const mv = (() => {
  const root = el('<div class="nb-menu nb-move" role="dialog" aria-label="Move to" hidden>' +
    '<input class="nb-mv-q" placeholder="Move to a folder or page…" aria-label="Find a destination" spellcheck="false">' +
    '<div class="nb-mv-list" role="listbox" aria-label="Destinations"></div></div>');
  const q = $('.nb-mv-q', root), list = $('.nb-mv-list', root);
  let src = null, items = [], idx = 0, anchor = null;
  function destinations() {
    const out = [{ kind: 'top', label: 'Top level', sub: 'Not in a folder', icon: svg('M3 11l9-8 9 8M5 10v10h14V10') }];
    const badF = src.kind === 'folder' ? new Set(folderTreeIds(src.id)) : new Set();
    const badN = src.kind === 'note' ? new Set([src.id].concat(noteDescIds(src.id))) : new Set();
    const walk = (pid, depth) => foldersIn(pid).forEach(f => {
      if (badF.has(f.id)) return;
      out.push({ kind: 'folder', id: f.id, label: f.name, sub: folderPath(f.parent_id), depth, icon: f.icon ? esc(f.icon) : svg(I.folder) });
      walk(f.id, depth + 1);
    });
    walk(null, 0);
    if (src.kind === 'note') {
      T.notes.forEach(n => { if (!badN.has(n.id)) out.push({ kind: 'note', id: n.id, label: titleOf(n), sub: notePath(n) || 'Top level', icon: iconOf(n), page: true }); });
    }
    return out;
  }
  function isHere(d) {
    if (src.kind === 'folder') { const f = folderOf(src.id); return d.kind === 'top' ? !f.parent_id : d.kind === 'folder' && f.parent_id === d.id; }
    const n = noteOf(src.id);
    if (d.kind === 'note') return n.parent_id === d.id;
    if (n.parent_id) return false;
    return d.kind === 'top' ? !n.folder_id : n.folder_id === d.id;
  }
  function draw() {
    const term = q.value.trim().toLowerCase();
    items = destinations().filter(d => !term || (d.label + ' ' + d.sub).toLowerCase().indexOf(term) >= 0);
    idx = Math.min(idx, Math.max(0, items.length - 1));
    let h = '', group = null;
    items.forEach((d, i) => {
      const g = d.page ? 'Inside a page' : 'Folders';
      if (g !== group && !term) { group = g; h += '<h6>' + g + '</h6>'; }
      h += '<button class="nb-opt nb-mv-i" role="option" data-i="' + i + '" aria-selected="' + (i === idx) + '" tabindex="-1"' +
        (!term && !d.page && d.depth ? ' style="padding-left:' + (8 + d.depth * 14) + 'px"' : '') + '>' +
        '<span class="nb-ri">' + d.icon + '</span><span class="nb-mv-t"><b>' + esc(d.label) + '</b>' +
        (term || d.page ? '<small>' + esc(d.sub) + '</small>' : '') + '</span>' + (isHere(d) ? '<kbd>Here now</kbd>' : '') + '</button>';
    });
    list.innerHTML = h || '<div class="nb-sl-none">Nothing matches</div>';
    const cur = list.querySelector('[aria-selected="true"]'); if (cur) cur.scrollIntoView({ block: 'nearest' });
  }
  function pick(i) {
    const d = items[i]; if (!d) return;
    const s = src; close();
    if (isHere(d)) return;
    if (s.kind === 'folder') moveFolderTo(s.id, d.kind === 'folder' ? d.id : null);
    else if (d.kind === 'note') moveNoteTo(s.id, null, d.id);
    else moveNoteTo(s.id, d.kind === 'folder' ? d.id : null, null);
  }
  function close() { root.hidden = true; if (anchor && anchor.isConnected) anchor.focus(); anchor = null; }
  q.addEventListener('input', () => { idx = 0; draw(); });
  q.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (items.length) { idx = (idx + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; draw(); } }
    if (e.key === 'Enter') { e.preventDefault(); pick(idx); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
  });
  list.addEventListener('mousedown', e => e.preventDefault());
  list.addEventListener('click', e => { const b = e.target.closest('[data-i]'); if (b) pick(+b.dataset.i); });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target)) close(); });
  return {
    el: root,
    open(s, anchorEl) {
      src = s; anchor = anchorEl || null; idx = 0; q.value = '';
      draw(); root.hidden = false;
      const r = (anchorEl && anchorEl.isConnected ? anchorEl : NB.side).getBoundingClientRect();
      placeFixed(root, anchorEl && anchorEl.isConnected ? r : { left: r.left + 12, right: r.left + 12, top: r.top + 40, bottom: r.top + 40 });
      q.focus();
    }
  };
})();

/* ---- Attach to a task…: puts a link to this page, board or code card on an open task or a campaign
   (db.add_attachment accepts #notebook/<id> and #notebook/<id>/card/<card>); it shows in the task's Links. */
const ap = (() => {
  const root = el('<div class="nb-menu nb-move" role="dialog" aria-label="Attach to a task or campaign" hidden>' +
    '<input class="nb-mv-q" placeholder="Attach to a task or campaign…" aria-label="Find a task or campaign" spellcheck="false">' +
    '<div class="nb-mv-list" role="listbox" aria-label="Tasks and campaigns"></div></div>');
  const q = $('.nb-mv-q', root), list = $('.nb-mv-list', root);
  let url = null, all = [], items = [], idx = 0, anchor = null, loading = false;
  function draw() {
    const term = q.value.trim().toLowerCase();
    items = all.filter(d => !term || (d.label + ' ' + d.sub).toLowerCase().indexOf(term) >= 0).slice(0, 80);
    idx = Math.min(idx, Math.max(0, items.length - 1));
    let h = '', group = null;
    items.forEach((d, i) => {
      if (d.group !== group) { group = d.group; h += '<h6>' + group + '</h6>'; }
      h += '<button class="nb-opt nb-mv-i" role="option" data-i="' + i + '" aria-selected="' + (i === idx) + '" tabindex="-1">' +
        '<span class="nb-mv-t"><b>' + esc(d.label) + '</b><small>' + esc(d.sub) + '</small></span></button>';
    });
    list.innerHTML = h || '<div class="nb-sl-none">' + (loading ? 'Loading…' : 'Nothing matches') + '</div>';
    const cur = list.querySelector('[aria-selected="true"]'); if (cur) cur.scrollIntoView({ block: 'nearest' });
  }
  async function load() {
    loading = true; all = []; draw();
    try {
      const [tasks, camps] = await Promise.all([call('GET', '/tasks'), call('GET', '/campaigns')]);
      all = tasks.map(t => ({ group: 'Tasks', type: 'task', id: t.id, label: t.title, sub: [t.project, t.status].filter(Boolean).join(' · ') }))
        .concat(camps.filter(c => c.status !== 'Closed').map(c => ({ group: 'Campaigns', type: 'campaign', id: c.id, label: c.name, sub: c.status })));
    } catch (e) { say(e.network ? 'Can’t reach the server.' : e.message); }
    loading = false; draw();
  }
  async function pick(i) {
    const d = items[i]; if (!d) return;
    const link = url; close();
    try {
      await call('POST', '/' + d.type + 's/' + d.id + '/attachments', { url: link });
      say('Attached to “' + d.label + '”');
      if (L && L.pull) L.pull(true);                                         // so the task's Links show it now
    } catch (e) { say(e.network ? 'Can’t reach the server.' : e.message); }
  }
  function close() { root.hidden = true; if (anchor && anchor.isConnected) anchor.focus(); anchor = null; }
  q.addEventListener('input', () => { idx = 0; draw(); });
  q.addEventListener('keydown', e => {
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); if (items.length) { idx = (idx + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length; draw(); } }
    if (e.key === 'Enter') { e.preventDefault(); pick(idx); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
  });
  list.addEventListener('mousedown', e => e.preventDefault());
  list.addEventListener('click', e => { const b = e.target.closest('[data-i]'); if (b) pick(+b.dataset.i); });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target)) close(); });
  return {
    el: root,
    open(link, anchorEl) {
      url = link; anchor = anchorEl || null; idx = 0; q.value = '';
      root.hidden = false; load();
      const r = (anchorEl && anchorEl.isConnected ? anchorEl : NB.main).getBoundingClientRect();
      placeFixed(root, r);
      q.focus();
    }
  };
})();

/* a task's Links can point at a page, board or code card (#notebook/...): the mockup shows only web links, so let these
   through, and open them here rather than in a new tab */
const NOTE_LINK = /^#notebook\/\d+(\/card\/[\w-]+)?$/;
function hookLinks() {
  if (typeof safeHref !== 'function' || window.safeHref.nbHooked) return;
  const base = window.safeHref;
  window.safeHref = function (u) { return NOTE_LINK.test(u || '') ? u : base.apply(this, arguments); };
  window.safeHref.nbHooked = true;
  document.addEventListener('click', e => {
    const a = e.target.closest && e.target.closest('a[href^="#notebook/"][target="_blank"]');
    if (!a || !NOTE_LINK.test(a.getAttribute('href'))) return;
    e.preventDefault();
    const x = document.querySelector('.th-x'); if (x && x.offsetParent) x.click();           // close the comment drawer
    location.hash = a.getAttribute('href');
  }, true);
}

/* ---- dragging rows in the Pages tree ----
   A page dropped on a folder goes into it; on a page, becomes its sub-page (middle of the row) or lands just
   above / below it (top or bottom edge). A folder goes into another folder or above / below one. Dropping on the
   "Pages" heading moves it to the top level. Keyboard users have Move to… in the row menu. */
const td = (() => {
  const line = el('<div class="nb-tdrop" hidden></div>');
  let src = null, start = null, moved = false, drop = null, suppress = false, overRow = null;
  function clear() {
    line.hidden = true;
    if (overRow) { overRow.classList.remove('nb-dropinto'); overRow = null; }
    const top = $('.nb-droptop', NB.side); if (top) top.classList.remove('nb-dropinto');
  }
  function allowed(t) {                                                        // can src land on/near target t?
    if (src.kind === 'folder') {
      if (t.kind !== 'folder') return false;
      return folderTreeIds(src.id).indexOf(t.id) < 0;
    }
    if (t.kind === 'note') return t.id !== src.id && noteDescIds(src.id).indexOf(t.id) < 0;
    return true;
  }
  function hit(x, y) {
    const node = document.elementFromPoint(x, y);
    if (!node || !NB.side.contains(node)) return null;
    if (node.closest('.nb-droptop')) return { zone: 'top' };
    const r = rowOf(node);
    if (!r || !r.row.closest('.nb-tree') || !allowed(r)) return null;
    const rect = r.row.getBoundingClientRect(), rel = (y - rect.top) / rect.height;
    const expanded = r.row.getAttribute('aria-expanded') === 'true';
    let zone = 'into';
    if (src.kind === 'note' && r.kind === 'note') zone = rel < .28 ? 'before' : rel > .72 && !expanded ? 'after' : 'into';
    if (src.kind === 'folder') zone = rel < .28 ? 'before' : rel > .72 && !expanded ? 'after' : 'into';
    return { zone, t: r, rect };
  }
  function show(h) {
    clear(); drop = h;
    if (!h) return;
    if (h.zone === 'top') { $('.nb-droptop', NB.side).classList.add('nb-dropinto'); return; }
    if (h.zone === 'into') { overRow = h.t.row; overRow.classList.add('nb-dropinto'); return; }
    const d = +getComputedStyle(h.t.row).getPropertyValue('--d') || 0;
    Object.assign(line.style, { top: Math.round((h.zone === 'before' ? h.rect.top : h.rect.bottom) - 1) + 'px',
      left: Math.round(h.rect.left + 24 + d * 14) + 'px', width: Math.round(h.rect.width - 28 - d * 14) + 'px' });
    line.hidden = false;
  }
  function commit() {
    const h = drop, s = src; if (!h) return;
    if (h.zone === 'top') return s.kind === 'note' ? moveNoteTo(s.id, null, null) : moveFolderTo(s.id, null);
    const t = h.t;
    if (h.zone === 'into') {
      if (s.kind === 'folder') return moveFolderTo(s.id, t.id);
      return t.kind === 'folder' ? moveNoteTo(s.id, t.id, null) : moveNoteTo(s.id, null, t.id);
    }
    if (s.kind === 'folder') {
      const g = folderOf(t.id), sibs = foldersIn(g.parent_id || null).filter(f => f.id !== s.id);
      return moveFolderTo(s.id, g.parent_id || null, sibs.indexOf(g) + (h.zone === 'after' ? 1 : 0));
    }
    const n = noteOf(t.id), sibs = (n.parent_id ? kidsOfNote(n.parent_id) : notesIn(n.folder_id || null)).filter(x => x.id !== s.id);
    return moveNoteTo(s.id, n.parent_id ? null : (n.folder_id || null), n.parent_id || null, sibs.indexOf(n) + (h.zone === 'after' ? 1 : 0));
  }
  function end(ok) {
    const was = moved;
    if (was) { document.body.classList.remove('nb-grabbing'); if (src && src.row.isConnected) src.row.classList.remove('nb-dragsrc'); }
    if (was && ok) commit();
    clear(); src = null; moved = false; drop = null;
    if (was) { suppress = true; setTimeout(() => { suppress = false; }, 0); }   // only the click that ends this drag
  }
  return {
    line,
    attach(side) {
      side.addEventListener('pointerdown', e => {
        if (e.button !== 0 || NB.renaming) return;
        const r = rowOf(e.target);
        if (!r || !r.row.closest('.nb-tree') || e.target.closest('button.nb-ra, button.nb-tw, input')) return;
        src = r; start = { x: e.clientX, y: e.clientY }; moved = false;
      });
      side.addEventListener('click', e => { if (suppress) { suppress = false; e.preventDefault(); e.stopPropagation(); } }, true);
      document.addEventListener('pointermove', e => {
        if (!src) return;
        if (!moved) {
          if (Math.hypot(e.clientX - start.x, e.clientY - start.y) < 5) return;
          moved = true; rm.close(); document.body.classList.add('nb-grabbing'); src.row.classList.add('nb-dragsrc');
        }
        show(hit(e.clientX, e.clientY));
        const sr = NB.side.getBoundingClientRect();
        if (e.clientY < sr.top + 30) NB.side.scrollTop -= 10; else if (e.clientY > sr.bottom - 30) NB.side.scrollTop += 10;
      });
      document.addEventListener('pointerup', () => { if (src) end(true); });
      document.addEventListener('pointercancel', () => { if (src) end(false); });
      window.addEventListener('keydown', e => { if (src && moved && e.key === 'Escape') { e.preventDefault(); end(false); } }, true);
    },
    busy: () => !!src && moved
  };
})();

/* ---- the Trash: restore, delete forever, empty ---- */
const trash = (() => {
  const root = el('<div class="nb-menu nb-trash" role="dialog" aria-label="Trash" hidden>' +
    '<div class="nb-tr-h"><b>Trash</b><small>Restore a page, or delete it for good.</small></div>' +
    '<input class="nb-mv-q" placeholder="Search the Trash" aria-label="Search the Trash" spellcheck="false">' +
    '<div class="nb-tr-list"></div><div class="nb-tr-foot"></div></div>');
  const q = $('input', root), list = $('.nb-tr-list', root), foot = $('.nb-tr-foot', root);
  let items = [], ask = null, anchor = null, loading = false;
  function roots() { const ids = new Set(items.map(n => n.id)); return items.filter(n => !ids.has(n.parent_id)); }
  function subCount(id) { let c = 0; const walk = p => items.forEach(n => { if (n.parent_id === p) { c++; walk(n.id); } }); walk(id); return c; }
  function draw() {
    const term = q.value.trim().toLowerCase();
    const rs = roots().filter(n => !term || (titleOf(n) + ' ' + (n.preview || '')).toLowerCase().indexOf(term) >= 0);
    list.innerHTML = loading && !items.length ? '<div class="nb-sl-none">Loading…</div>' : !rs.length ? '<div class="nb-sl-none">' + (term ? 'Nothing matches' : 'The Trash is empty') + '</div>' :
      rs.map(n => {
        const subs = subCount(n.id), where = folderPath(n.folder_id);
        if (ask === n.id) {
          return '<div class="nb-tr-row nb-confirm"><span>Delete “' + esc(titleOf(n)) + '”' + (subs ? ' and ' + subs + (subs === 1 ? ' sub-page' : ' sub-pages') : '') +
            ' forever? This can’t be undone.</span><div class="nb-confirm-b"><button class="nb-danger" data-kill-yes="' + n.id + '">Delete forever</button>' +
            '<button data-kill-no>Cancel</button></div></div>';
        }
        return '<div class="nb-tr-row"><span class="nb-ri">' + iconOf(n) + '</span><span class="nb-mv-t"><b>' + esc(titleOf(n)) + '</b>' +
          '<small>' + esc([where || 'Top level', 'deleted ' + ago(n.trashed_at), subs ? '+' + subs + (subs === 1 ? ' sub-page' : ' sub-pages') : ''].filter(Boolean).join(' · ')) + '</small></span>' +
          '<button class="nb-ib" data-restore="' + n.id + '" title="Restore" aria-label="Restore ' + esc(titleOf(n)) + '">' + svg('M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5') + '</button>' +
          '<button class="nb-ib" data-kill="' + n.id + '" title="Delete forever" aria-label="Delete ' + esc(titleOf(n)) + ' forever">' + use('trash') + '</button></div>';
      }).join('');
    foot.innerHTML = ask === 'all'
      ? '<div class="nb-confirm"><span>Delete ' + (items.length === 1 ? 'the page' : 'all ' + items.length + ' pages') + ' in the Trash forever? This can’t be undone.</span>' +
        '<div class="nb-confirm-b"><button class="nb-danger" data-empty-yes>Empty Trash</button><button data-kill-no>Cancel</button></div></div>'
      : '<button class="nb-tr-empty" data-empty' + (items.length ? '' : ' disabled') + '>Empty Trash</button>';
  }
  function place() {                                                       // above or below the button, whichever has room
    if (root.hidden || !anchor || !anchor.isConnected) return;
    const r = anchor.getBoundingClientRect(), up = r.top - 70, down = window.innerHeight - r.bottom - 10;
    root.style.maxHeight = Math.round(Math.min(480, Math.max(up, down))) + 'px';
    placeFixed(root, r);                                                    // below if it fits, otherwise above
  }
  async function load() {
    loading = true; draw();
    try { items = await call('GET', '/notes?trashed=1' + (NB.scope ? '&campaign_id=' + NB.scope : '')); } catch (e) { say(e.message); }
    loading = false; draw();
  }
  async function run(fn, msg) {
    try { await fn(); if (msg) say(msg); } catch (e) { say(e.message); }
    ask = null; await Promise.all([load(), loadTree()]); drawSide();
    if (hashId() === 0 && !NB.cur && T.notes.length) onRoute();             // a restore into an empty notebook opens it
  }
  root.addEventListener('click', e => {
    const t = e.target;
    const rs = t.closest('[data-restore]');
    if (rs) { const n = items.find(x => x.id === +rs.dataset.restore); return run(() => call('POST', '/notes/' + rs.dataset.restore + '/restore'), 'Restored “' + titleOf(n) + '”'); }
    const k = t.closest('[data-kill]'); if (k) { ask = +k.dataset.kill; draw(); const b = $('[data-kill-yes]', root); if (b) b.focus(); return; }
    const ky = t.closest('[data-kill-yes]'); if (ky) return run(() => call('DELETE', '/notes/' + ky.dataset.killYes), 'Deleted forever');
    if (t.closest('[data-kill-no]')) { ask = null; draw(); q.focus(); return; }
    if (t.closest('[data-empty]')) { ask = 'all'; draw(); const b = $('[data-empty-yes]', root); if (b) b.focus(); return; }
    if (t.closest('[data-empty-yes]')) return run(() => call('POST', '/notes/empty-trash', NB.scope ? { campaign_id: NB.scope } : undefined), 'The Trash is empty');
  });
  q.addEventListener('input', draw);
  root.addEventListener('keydown', e => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); if (ask) { ask = null; draw(); q.focus(); } else close(); } });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target) && !e.target.closest('[data-trash]')) close(); });
  function close() { if (root.hidden) return; root.hidden = true; ask = null; if (anchor && anchor.isConnected) anchor.focus(); }
  return {
    el: root,
    toggle(btn) {
      if (!root.hidden) return close();
      anchor = btn; q.value = ''; ask = null; root.hidden = false;
      load().then(place); place(); q.focus();
    }
  };
})();

/* ================================================================ notes in the app's Ctrl K search */
function hookSearch() {
  if (typeof searchIndex !== 'function' || typeof searchRender !== 'function' || window.searchIndex.nbHooked) return;
  const baseIndex = window.searchIndex, baseRender = window.searchRender;
  const snippet = s => esc(s || '').replace(/«/g, '<mark>').replace(/»/g, '</mark>').replace(/\n/g, ' ');
  window.searchIndex = function () {
    const idx = baseIndex.apply(this, arguments);
    if (!NB.scope) idx.push(['Notebook', '#notebook', 'Page']);
    T.notes.forEach(n => idx.push([titleOf(n), base() + '/' + n.id, 'Note', notePath(n) || (NB.scope ? 'Campaign notes' : 'Notebook')]));
    return idx;
  };
  window.searchIndex.nbHooked = true;
  let timer = 0, seq = 0;
  window.searchRender = function (box, q) {
    baseRender.apply(this, arguments);
    clearTimeout(timer);
    const term = (q || '').trim(), my = ++seq;
    if (term.length < 2) return;
    timer = setTimeout(async () => {                                        // words inside notes come from the server's search
      let hits;
      try { hits = await call('GET', '/notes/search?limit=8&q=' + encodeURIComponent(term) + (NB.scope ? '&campaign_id=' + NB.scope : '')); } catch (e) { return; }
      const input = box.querySelector('input'), pop = box.querySelector('.spop');
      if (my !== seq || !input || input.value.trim() !== term || !pop || pop.hidden) return;
      const have = new Set([...pop.querySelectorAll('[data-go]')].map(b => b.dataset.go));
      const fresh = hits.filter(h => !have.has(base() + '/' + h.id));
      if (!fresh.length) return;
      const none = pop.querySelector('.none'); if (none) none.remove();
      pop.insertAdjacentHTML('beforeend', '<div class="sg">In notes</div>' + fresh.map(h =>
        '<button class="nb-sres" role="option" data-go="' + base() + '/' + h.id + '" aria-selected="false"><span>' + (h.icon ? esc(h.icon) + ' ' : '') + esc(titleOf(h)) +
        '</span><small class="nb-snip">' + snippet(h.snippet) + '</small></button>').join(''));
      if (!pop.querySelector('[aria-selected="true"]')) { const f = pop.querySelector('button'); if (f) f.setAttribute('aria-selected', 'true'); }
    }, 160);
  };
}

/* ================================================================ images, embeds, tables */
const UP = { count: 0 };                                                   // uploads in flight (shown in the status)
const IMAGE_TYPES = /^image\/(png|jpeg|gif|webp)$/;
const UPLOAD_LIMIT = 10 * 1024 * 1024;

/* put a block at pos; an empty paragraph there is replaced rather than left above and below it */
function insertBlockAt(e, pos, json) {
  const doc = e.state.doc, $p = doc.resolve(Math.max(0, Math.min(pos, doc.content.size)));
  if ($p.depth >= 1 && $p.parent.type.name === 'paragraph' && !$p.parent.content.size) {
    return e.chain().focus().insertContentAt({ from: $p.before(), to: $p.after() }, json).run();
  }
  return e.chain().focus().insertContentAt($p.pos, json).run();
}

async function uploadImages(e, files, pos) {
  files = [...(files || [])];
  const imgs = files.filter(f => IMAGE_TYPES.test(f.type));
  if (!imgs.length) { say('Only PNG, JPG, GIF and WebP images can be added to a page.'); return; }
  if (imgs.length < files.length) say('Only the images were added; other files were skipped.');
  UP.count += imgs.length; status();
  for (const f of imgs) {
    try {
      if (f.size > UPLOAD_LIMIT) throw new Error('“' + (f.name || 'That image') + '” is over 10 MB.');
      const fd = new FormData(); fd.append('file', f, f.name || 'image');
      let r;
      try { r = await fetch('/api/files', { method: 'POST', body: fd, cache: 'no-store' }); }
      catch (err) { throw new Error('Can’t reach the server, so the image wasn’t added.'); }
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error((j && j.error) || 'The upload failed.');
      if (NB.editor !== e) continue;                                       // you moved to another page meanwhile
      const named = f.name && !/^image\.\w+$/i.test(f.name) ? f.name.replace(/\.\w+$/, '') : null;
      insertBlockAt(e, pos, { type: 'image', attrs: { src: j.url, alt: named } });
      pos = e.state.selection.to;                                          // the next one goes below it
    } catch (err) { say(err.message); }
    finally { UP.count--; status(); }
  }
}

/* a pasted page link becomes something that can be shown in the page */
function toEmbed(url) {
  let u; try { u = new URL(url); } catch (e) { return null; }
  if (!/^https?:$/.test(u.protocol)) return null;
  const h = u.hostname.replace(/^(www|m)\./, '');
  let m;
  if (h === 'youtube.com' && u.searchParams.get('v')) return 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(u.searchParams.get('v'));
  if (h === 'youtube.com' && (m = u.pathname.match(/^\/(embed|shorts|live)\/([\w-]+)/))) return 'https://www.youtube-nocookie.com/embed/' + m[2];
  if (h === 'youtu.be' && (m = u.pathname.match(/^\/([\w-]+)/))) return 'https://www.youtube-nocookie.com/embed/' + m[1];
  if (h === 'vimeo.com' && (m = u.pathname.match(/^\/(\d+)/))) return 'https://player.vimeo.com/video/' + m[1];
  if (h === 'loom.com' && (m = u.pathname.match(/^\/(share|embed)\/(\w+)/))) return 'https://www.loom.com/embed/' + m[2];
  if (h === 'figma.com' && /^\/(file|design|proto|board)\//.test(u.pathname)) return 'https://www.figma.com/embed?embed_host=share&url=' + encodeURIComponent(u.href);
  if (h === 'docs.google.com' && (m = u.pathname.match(/^\/(document|spreadsheets|presentation)\/d\/([\w-]+)/))) {
    return 'https://docs.google.com/' + m[1] + '/d/' + m[2] + (m[1] === 'presentation' ? '/embed' : '/preview');
  }
  return u.href;                                                           // anything else shows as a link card
}

/* /image and /embed: a small panel at the cursor (upload, or paste a link) */
const media = (() => {
  const root = el('<div class="nb-menu nb-media" role="dialog" hidden></div>');
  const file = el('<input type="file" accept="image/png,image/jpeg,image/gif,image/webp" multiple hidden>');
  let kind = null, pos = 0, ed = null;
  function close(refocus) { if (root.hidden) return; root.hidden = true; if (refocus && ed) ed.commands.focus(); }
  function open(k, e) {
    kind = k; ed = e; pos = e.state.selection.from;
    root.setAttribute('aria-label', k === 'image' ? 'Add an image' : 'Embed a link');
    root.innerHTML = k === 'image'
      ? '<h6>Image</h6><button class="nb-md-up" data-upload>' + svg('M12 16V4M7 9l5-5 5 5M4 20h16') + 'Upload an image</button>' +
        '<label class="nb-md-l">or paste a link to one<input class="nb-mv-q" data-url type="url" placeholder="https://…/picture.png" spellcheck="false"></label>' +
        '<small>PNG, JPG, GIF or WebP, up to 10 MB. You can also paste or drop images straight into the page.</small>'
      : '<h6>Embed</h6><label class="nb-md-l">Paste a link<input class="nb-mv-q" data-url type="url" placeholder="YouTube, Vimeo, Loom, Figma or Google Docs" spellcheck="false"></label>' +
        '<small>Those play or open right in the page. Any other link shows as a card.</small>';
    root.hidden = false;
    const c = e.view.coordsAtPos(pos);
    placeFixed(root, { left: c.left, right: c.left, top: c.top, bottom: c.bottom });
    const f = root.querySelector(k === 'image' ? '[data-upload]' : '[data-url]'); if (f) f.focus();
  }
  function useUrl() {
    const v = (root.querySelector('[data-url]').value || '').trim();
    if (!v) return;
    const url = /^[a-z][\w+.-]*:/i.test(v) ? v : 'https://' + v;
    if (!/^https?:\/\/[^\s/]/i.test(url)) { say('That isn’t a web address (http or https).'); return; }
    close(false);
    if (kind === 'image') insertBlockAt(ed, pos, { type: 'image', attrs: { src: url } });
    else { const src = toEmbed(url); if (src) insertBlockAt(ed, pos, { type: 'embed', attrs: { src } }); }
  }
  root.addEventListener('click', e => { if (e.target.closest('[data-upload]')) file.click(); });
  root.addEventListener('keydown', e => {
    if (e.key === 'Enter' && e.target.matches('[data-url]')) { e.preventDefault(); useUrl(); }
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
  });
  file.addEventListener('change', () => { const fs = file.files; close(false); if (fs && fs.length) uploadImages(ed, fs, pos); file.value = ''; });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target)) close(false); });
  return { el: root, file, open, close };
})();

/* click a callout's icon: pick another emoji (the grid, or type / paste any emoji), or go back to its type's own icon */
const cico = (() => {
  const root = el('<div class="nb-menu nb-cico" role="dialog" aria-label="Callout icon" hidden></div>');
  const DEFAULTS = { note: '💡', tip: '✅', important: '❗', warning: '⚠️', caution: '🛑' };
  const GRID = [...new Set([...EMOJIS, ...'🚧 🧭 🔔 ✨ 🆕 📢 🎓 🧑‍💻 🔑 📎 🤔 👀'.split(' ')])];
  let ed = null, getPos = null, from = null, openedAt = 0;
  function close(refocus) {
    if (root.hidden) return;
    root.hidden = true; if (from) from.setAttribute('aria-expanded', 'false');
    const e = ed; from = null; ed = null; getPos = null;
    if (refocus && e) e.commands.focus();
  }
  function node() { const p = getPos && getPos(); const n = p == null ? null : ed.state.doc.nodeAt(p); return n && n.type.name === 'callout' ? { pos: p, n } : null; }
  function apply(icon) {
    const c = node(); if (!c) { close(false); return; }
    const next = icon || DEFAULTS[c.n.attrs.color] || DEFAULTS.note;
    if (next !== c.n.attrs.icon) ed.view.dispatch(ed.state.tr.setNodeMarkup(c.pos, null, { ...c.n.attrs, icon: next }));
    close(true);
  }
  /* the first emoji of whatever was typed or pasted; text that isn't an emoji is refused */
  function firstEmoji(v) {
    v = (v || '').trim(); if (!v) return '';
    const g = window.Intl && Intl.Segmenter ? [...new Intl.Segmenter(undefined, { granularity: 'grapheme' }).segment(v)][0].segment : [...v][0];
    return /\p{Extended_Pictographic}/u.test(g) && g.length <= 16 ? g : '';
  }
  function open(btn, gp, e) {
    if (!root.hidden && from === btn) { close(true); return; }
    close(false);
    ed = e; getPos = gp; from = btn;
    const c = node(); if (!c) return;
    root.innerHTML = '<div class="nb-emojis">' + GRID.map(x => '<button data-cemoji="' + x + '" aria-label="' + x + '">' + x + '</button>').join('') + '</div>' +
      '<label class="nb-md-l">or type an emoji<input class="nb-mv-q" data-cinput type="text" placeholder="Paste or type an emoji" spellcheck="false" autocomplete="off"></label>' +
      '<hr><button class="nb-opt" data-creset>Use the ' + esc(c.n.attrs.color || 'note') + ' icon ' + (DEFAULTS[c.n.attrs.color] || DEFAULTS.note) + '</button>';
    root.hidden = false; btn.setAttribute('aria-expanded', 'true');
    const r = btn.getBoundingClientRect();
    placeFixed(root, { left: r.left, right: r.right, top: r.top, bottom: r.bottom });
    const cur = root.querySelector('[data-cemoji="' + (c.n.attrs.icon || '') + '"]') || root.querySelector('[data-cemoji]');
    openedAt = Date.now();
    if (cur) cur.focus({ preventScroll: true });
  }
  root.addEventListener('click', e => {
    const b = e.target.closest('[data-cemoji]'); if (b) { apply(b.dataset.cemoji); return; }
    if (e.target.closest('[data-creset]')) apply('');
  });
  root.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(true); return; }
    if (e.key === 'Enter' && e.target.matches('[data-cinput]')) {
      e.preventDefault();
      const v = firstEmoji(e.target.value);
      if (v) apply(v); else say('That isn’t an emoji.');
      return;
    }
    const grid = e.target.closest('.nb-emojis');
    if (grid && /^Arrow/.test(e.key)) {
      const bs = [...grid.children], i = bs.indexOf(e.target), step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 }[e.key];
      const nx = bs[i + step];
      if (nx) { e.preventDefault(); nx.focus(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); root.querySelector('[data-cinput]').focus(); }
    }
  });
  document.addEventListener('mousedown', e => { if (!root.hidden && !root.contains(e.target) && !(from && from.contains(e.target))) close(false); });
  window.addEventListener('scroll', e => { if (!root.hidden && !root.contains(e.target) && Date.now() - openedAt > 300) close(false); }, true);
  return { el: root, open, close };
})();

/* when the cursor is in a table: rows, columns, header row, delete */
const tt = (() => {
  const root = el('<div class="nb-tb nb-tt" role="toolbar" aria-label="Table" hidden></div>');
  const B = (cmd, label, d) => '<button data-t="' + cmd + '" title="' + label + '" aria-label="' + label + '">' + svg(d) + '</button>';
  root.innerHTML =
    '<button data-tmode="text" title="Text formatting" aria-label="Text formatting">' + svg('M5 6h14M12 6v13') + '</button><span class="nb-sepv"></span>' +
    B('addRowBefore', 'Add a row above', 'M4 13h16v7H4zM12 3v7M8.5 6.5h7') + B('addRowAfter', 'Add a row below', 'M4 4h16v7H4zM12 14v7M8.5 17.5h7') +
    B('addColumnBefore', 'Add a column to the left', 'M13 4h7v16h-7zM3 12h7M6.5 8.5v7') + B('addColumnAfter', 'Add a column to the right', 'M4 4h7v16H4zM14 12h7M17.5 8.5v7') +
    '<span class="nb-sepv"></span>' +
    B('deleteRow', 'Delete this row', 'M4 9h16v6H4zM9 5l6 0M8 19h8') + B('deleteColumn', 'Delete this column', 'M9 4h6v16H9zM5 9v6M19 9v6') +
    '<span class="nb-sepv"></span>' +
    B('mergeCells', 'Merge the selected cells', 'M4 4h16v16H4zM4 12h4M16 12h4M8 9l-3 3 3 3M16 9l3 3-3 3') + B('splitCell', 'Split this cell', 'M4 4h16v16H4zM12 4v16M8 9l-3 3 3 3M16 9l3 3-3 3') +
    '<span class="nb-sepv"></span>' +
    '<button data-t="toggleHeaderRow" title="Header row" aria-label="Header row" aria-pressed="false">' + svg('M4 4h16v16H4zM4 9h16') + '<span>Header</span></button>' +
    '<span class="nb-sepv"></span>' +
    '<div class="nb-tbm"><button data-tmenu aria-haspopup="menu" aria-expanded="false" title="Highlight" aria-label="Highlight">' +
    svg('M12 3.5s6 6.3 6 10.2a6 6 0 0 1-12 0C6 9.8 12 3.5 12 3.5z') + svg(I.chev, 'nb-chev') + '</button>' +
    '<div class="nb-menu nb-cellm" role="menu" aria-label="Highlight" hidden></div></div>' +
    '<span class="nb-sepv"></span>' + B('deleteTable', 'Delete the table', 'M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14');
  const menuBtn = root.querySelector('[data-tmenu]'), menu = menuBtn.nextElementSibling;
  function tableAt(e) {
    const $f = e.state.selection.$from;
    for (let d = $f.depth; d > 0; d--) if ($f.node(d).type.name === 'table') return { pos: $f.before(d), node: $f.node(d) };
    return null;
  }
  const isCell = n => n && (n.type.name === 'tableCell' || n.type.name === 'tableHeader');
  /* positions of the cells a highlight applies to: the selected cells (or the one the cursor is in), or every cell of their rows */
  function cellsFor(scope) {
    const doc = NB.editor.state.doc, s = NB.editor.state.selection, cells = [];
    if (s.$anchorCell && s.forEachCell) s.forEachCell((n, pos) => cells.push(pos));
    else for (let d = s.$from.depth; d > 0; d--) if (isCell(s.$from.node(d))) { cells.push(s.$from.before(d)); break; }
    if (scope !== 'row') return cells;
    const out = [];
    new Set(cells.map(p => doc.resolve(p).before())).forEach(rp => {
      doc.nodeAt(rp).forEach((n, off) => { if (isCell(n)) out.push(rp + 1 + off); });
    });
    return out;
  }
  /* the colour every one of those cells has, '' when none of them has one, undefined when they differ */
  function colorOf(scope) {
    const doc = NB.editor.state.doc, set = new Set(cellsFor(scope).map(p => cellName(doc.nodeAt(p).attrs.background) || ''));
    return set.size === 1 ? [...set][0] : undefined;
  }
  function paint(scope, color) {
    const e = NB.editor, tr = e.state.tr;
    cellsFor(scope).forEach(p => {
      const n = tr.doc.nodeAt(p);
      if ((n.attrs.background || null) !== color) tr.setNodeMarkup(p, null, { ...n.attrs, background: color });   // an older name is rewritten too
    });
    if (tr.docChanged) e.view.dispatch(tr);
    e.commands.focus();
  }
  function menuHTML() {
    const s = NB.editor.state.selection, many = s.$anchorCell && cellsFor('cell').length > 1;
    const sec = (scope, label) => {
      const cur = colorOf(scope);
      return '<h6>' + label + '</h6><div class="nb-cellsw">' + CELL_COLORS.map(c => {
        const name = c[1] ? c[0] : 'None';
        return '<button role="menuitemradio" aria-checked="' + (cur === (c[1] || '')) + '" data-cbg="' + (c[1] || '') + '" data-scope="' + scope + '" title="' + name +
          '" aria-label="' + name + '"><span class="nb-cbg' + (c[1] ? '' : ' nb-cbg-none') + '"' + (c[1] ? ' style="background:' + c[2] + '"' : '') + '></span></button>';
      }).join('') + '</div>';
    };
    return sec('cell', many ? 'Selected cells' : 'This cell') + sec('row', many && new Set(cellsFor('cell').map(p => NB.editor.state.doc.resolve(p).before())).size > 1 ? 'These rows' : 'This row');
  }
  function closeMenu() { if (menu.hidden) return; menu.hidden = true; menuBtn.setAttribute('aria-expanded', 'false'); }
  function hide() { closeMenu(); root.hidden = true; }
  function update() {
    const e = NB.editor, s = e && e.state.selection;
    if (!e || !active() || !(e.isFocused || root.contains(document.activeElement))) return hide();
    const t = tableAt(e);
    if (!t) { NB.tableMode = false; NB.quiet = false; return hide(); }     // left the table: back to the text tools next time
    if (NB.quiet) return hide();                                           // typing: the table tools stay away
    if (!s.$anchorCell && !NB.tableMode) return hide();                    // a cursor or text selection gets the text toolbar; cells selected, or the Table button, get this one
    const dom = e.view.nodeDOM(t.pos); if (!dom || !dom.getBoundingClientRect) return hide();
    const head = t.node.firstChild && t.node.firstChild.firstChild && t.node.firstChild.firstChild.type.name === 'tableHeader';
    root.querySelector('[data-t="toggleHeaderRow"]').setAttribute('aria-pressed', !!head);
    for (const k of ['mergeCells', 'splitCell']) {                          // only what would work right now
      let can = false; try { can = e.can()[k](); } catch (_) {}
      const b = root.querySelector('[data-t="' + k + '"]'); b.disabled = !can; b.setAttribute('aria-disabled', !can);
    }
    root.hidden = false;
    /* sit just above the row(s) you're in (a long table's top or bottom can be off screen); below them when there's no room */
    const r = dom.getBoundingClientRect(), w = root.offsetWidth, h = root.offsetHeight, rows = rowsBox(e) || r;
    let top = rows.top - h - 8;
    if (top < 112) top = Math.min(rows.bottom + 8, window.innerHeight - h - 8);
    root.style.top = Math.round(Math.max(8, top)) + 'px';
    root.style.left = Math.round(Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8))) + 'px';
    if (!menu.hidden) flipMenu();
  }
  /* the screen box of the selected rows (the cursor's row when nothing is selected) */
  function rowsBox(e) {
    const doc = e.state.doc, ps = cellsFor('cell'); if (!ps.length) return null;
    const box = p => { const d = e.view.nodeDOM(doc.resolve(p).before()); return d && d.getBoundingClientRect ? d.getBoundingClientRect() : null; };
    const a = box(ps[0]), b = box(ps[ps.length - 1]);
    return a && b ? { top: Math.min(a.top, b.top), bottom: Math.max(a.bottom, b.bottom) } : null;
  }
  /* the Highlight menu opens upward when it wouldn't fit below the toolbar */
  function flipMenu() {
    menu.classList.remove('nb-up');
    if (menu.getBoundingClientRect().bottom > window.innerHeight - 8) menu.classList.add('nb-up');
  }
  root.addEventListener('mousedown', e => e.preventDefault());
  root.addEventListener('click', e => {
    if (!NB.editor) return;
    if (e.target.closest('[data-tmode]')) { NB.tableMode = false; hide(); tb.update(); return; }
    if (e.target.closest('[data-tmenu]')) {
      if (!menu.hidden) return closeMenu();
      menu.innerHTML = menuHTML(); menu.hidden = false; menuBtn.setAttribute('aria-expanded', 'true'); flipMenu();
      return;
    }
    const c = e.target.closest('[data-cbg]');
    if (c) { paint(c.dataset.scope, c.dataset.cbg || null); closeMenu(); update(); return; }
    const b = e.target.closest('[data-t]'); if (!b) return;
    closeMenu();
    const ok = NB.editor.chain().focus()[b.dataset.t]().run();
    if (!ok) say('That can’t be done here.');
    update();
  });
  document.addEventListener('mousedown', e => { if (!root.contains(e.target)) closeMenu(); }, true);
  window.addEventListener('keydown', e => {                                // the editor keeps focus, so Esc arrives there
    if (e.key === 'Escape' && !menu.hidden) { e.preventDefault(); e.stopPropagation(); closeMenu(); }
  }, true);
  window.addEventListener('scroll', () => { if (!root.hidden) update(); }, { passive: true });
  return { el: root, update, hide };
})();

/* ---- an image full size: double-click it; X, Esc or a click outside the picture closes ---- */
const lightbox = (() => {
  const root = el('<div class="nb-lb" role="dialog" aria-modal="true" aria-label="Image, full size" hidden>' +
    '<button class="nb-lb-x" aria-label="Close" title="Close (Esc)">' + use('x') + '</button>' +
    '<figure class="nb-lb-fig"><img alt=""><figcaption></figcaption></figure></div>');
  const x = $('.nb-lb-x', root), img = $('img', root), cap = $('figcaption', root);
  let back = null;
  function close() {
    if (root.hidden) return;
    root.hidden = true; document.body.classList.remove('nb-lb-open');
    img.removeAttribute('src');
    if (back && back.isConnected) back.focus({ preventScroll: true });
  }
  root.addEventListener('click', e => { if (e.target.closest('.nb-lb-x') || !e.target.closest('img, figcaption')) close(); });
  document.addEventListener('keydown', e => {
    if (root.hidden) return;
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
    if (e.key === 'Tab') { e.preventDefault(); x.focus(); }               // the close button is the only stop
  }, true);
  return {
    el: root,
    open(src, caption, alt) {
      if (!src) return;
      back = document.activeElement;
      img.src = src; img.alt = alt || caption || '';
      cap.textContent = caption || ''; cap.hidden = !caption;
      root.hidden = false; document.body.classList.add('nb-lb-open');
      tb.hide(); tt.hide(); bh.hide();
      x.focus({ preventScroll: true });
    },
    close
  };
})();

/* ================================================================ print mode (the PDF's page) */
/* one note, read-only, laid out as on screen; then the page's size is set to exactly its height so the PDF is one
   page. Past Chromium's page-height limit it falls back to ordinary pages of the same width. */
const PRINT_MAX_H = 18000;                                                   // px; Chromium stops at 200 in (19200 px)

/* the strip above a printed page: the app's mark, its name, and the day the page was last edited (no date if there isn't one) */
function brandHeader(n) {
  const d = n.updated_at || n.created_at, t = d ? new Date(String(d).replace(' ', 'T')) : null;
  const day = t && isFinite(t) ? t.toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : '';
  return '<div class="nb-brand"><img src="favicon.svg" alt="" width="22" height="22"><span class="nb-brand-name">Command Center</span>' +
    '<span class="nb-brand-date">' + esc(day) + '</span></div>';
}

async function printNote() {
  const q = new URLSearchParams(location.search), root = document.getElementById('nb-print'), id = +q.get('note');
  const brand = q.get('brand') !== '0';                                      // brand=0: the PDF without the header
  let n = null;
  try { [, n] = await Promise.all([loadTree(), call('GET', '/notes/' + id)]); } catch (e) { n = null; }
  if (!n || n.kind === 'board' || n.trashed_at) {
    root.innerHTML = '<p class="nb-print-err">' + (n && n.kind === 'board' ? 'Boards can’t be exported yet.' : 'That page isn’t available.') + '</p>';
    document.documentElement.dataset.ready = 'err';
    return;
  }
  document.title = titleOf(n);
  document.body.classList.toggle('nb-print-wide', !!n.full_width);
  root.innerHTML = '<article class="' + pageClasses(n) + (brand ? ' nb-branded' : '') + '">' + (brand ? brandHeader(n) : '') + (n.icon ? '<div class="nb-icon">' + esc(n.icon) + '</div>' : '') +
    '<h1 class="nb-title">' + esc(titleOf(n)) + '</h1><div class="nb-editor"></div></article>';
  new Editor({
    element: $('.nb-editor', root), extensions: extensions(), content: n.doc, editable: false,
    editorProps: { attributes: { class: 'nb-prose' } }
  });
  root.querySelectorAll('a.nb-nlink').forEach(a => a.removeAttribute('href'));   // a link to another page goes nowhere on paper
  const imgs = [...root.querySelectorAll('img')].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; setTimeout(r, 2000); }));
  const fonts = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
  await Promise.all([fonts, ...imgs]);
  setTimeout(() => {                                                         // not requestAnimationFrame: headless Edge stops drawing frames once a picture is on the page
    const w = Math.ceil(document.body.getBoundingClientRect().width), h = Math.ceil(document.body.getBoundingClientRect().height) + 2;
    const st = document.createElement('style');
    st.textContent = h <= PRINT_MAX_H ? '@page{size:' + w + 'px ' + h + 'px;margin:0}'
      : '@page{size:' + w + 'px ' + Math.round(w * 1.4142) + 'px;margin:0}';
    document.head.appendChild(st);
    document.documentElement.dataset.ready = '1';
    if (/[?&]dialog=1/.test(location.search)) window.print();
  }, 150);
}

/* ================================================================ start */
if (PRINT) printNote();
else {
  mount();
  window.addEventListener('hashchange', onRoute);
  document.addEventListener('click', e => { if (NB.main && e.target.isConnected && !NB.main.contains(e.target)) closeMenus(); });   // a redrawn menu's old button is detached: not an outside click
  if (hashId() !== null) onRoute();
  else loadTree();                                                           // so Ctrl K can find notes from any page
}
/* campaigns.js: put the page into a campaign's Notes tab (attach) and give it back (detach) */
async function setScope(id, host) {
  id = id || 0;
  if (id === NB.scope) {                                                    // the tab was redrawn: same campaign, new place for the page
    if (id && host && NB.nb.parentNode !== host) { NB.host = host; host.appendChild(NB.nb); }
    return;
  }
  await flush();                                                            // save the page that is open before leaving it
  closeNote();
  T.loaded = false; T.folders = []; T.notes = []; T.shared = [];
  NB.scope = id; NB.newFolder = null; NB.renaming = null;
  if (id) { NB.host = host; host.appendChild(NB.nb); NB.nb.classList.add('nb-in-cmp'); }
  else { NB.host = null; NB.view.appendChild(NB.nb); NB.nb.classList.remove('nb-in-cmp'); }
  drawSide(); drawBlank();                                                  // the other scope's pages must not show while this one loads
  if (hashId() !== null) await onRoute(); else await loadTree();
  drawSide();
}
window.__notebook = { state: NB, tree: T, save: SV, flush, attach: (id, host) => setScope(id, host), detach: () => setScope(0), route: onRoute };                 // handy in the console and for tests
