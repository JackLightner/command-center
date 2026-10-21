/* notebook.js: the Notebook tab. Pages in nested folders, written in a Notion-like editor (TipTap, saved
   locally in vendor/tiptap/ by tools/vendor_tiptap.py). An ES module, so it runs after live.js.

   The server is the source of truth (db.py notebook functions). A note is loaded on its own (GET /notes/<id>),
   edited here, and saved 0.8 s after you stop typing (PATCH with base_version). If the note changed elsewhere
   (Claude via MCP) the server refuses with 409 and the current note, and we ask which version to keep, so
   nothing is overwritten silently. Notes stay outside live.js's 500 ms diff loop and 20 s refresh: a refresh
   can never swap text under the cursor.

   Node and mark names must match app/notedoc.py (callout, embed, noteLink, preformatted, image caption...). */
import {
  Editor, Extension, Node, mergeAttributes, StarterKit, Underline, Subscript, Superscript, Highlight, TextStyle,
  Color, FontFamily, TextAlign, Link, TaskList, TaskItem, Placeholder, Table, TableRow, TableCell, TableHeader, Image
} from './vendor/tiptap/index.js';

const L = window.__live;
const SAVE_DELAY = 800, SAVE_MAX_WAIT = 5000, REFRESH_MS = 20000;
const FONTS = { default: 'Default', serif: 'Serif', mono: 'Mono' };
const TEXT_COLORS = [['Default', null], ['Gray', '#9b9a97'], ['Brown', '#b48a6b'], ['Orange', '#e0915f'], ['Yellow', '#d8b85a'],
  ['Green', '#7fbf8f'], ['Blue', '#6fa8dc'], ['Purple', '#a98bd6'], ['Pink', '#d77fa7'], ['Red', '#e98d8d']];
const BG_COLORS = [['Default', null], ['Gray', 'rgba(155,155,155,.25)'], ['Brown', 'rgba(161,120,85,.32)'], ['Orange', 'rgba(217,119,87,.3)'],
  ['Yellow', 'rgba(214,180,70,.3)'], ['Green', 'rgba(110,170,120,.3)'], ['Blue', 'rgba(90,140,200,.32)'],
  ['Purple', 'rgba(150,110,200,.32)'], ['Pink', 'rgba(200,100,150,.3)'], ['Red', 'rgba(220,100,100,.3)']];
const INLINE_FONTS = [['Default', null, 'var(--ui)'], ['Sans', '"Segoe UI", system-ui, sans-serif', '"Segoe UI", sans-serif'],
  ['Serif', 'Georgia, "Times New Roman", serif', 'Georgia, serif'], ['Mono', '"Cascadia Mono", Consolas, monospace', 'Consolas, monospace']];
const ALIGNS = [['left', 'Left', 'M4 6h16M4 12h10M4 18h13'], ['center', 'Center', 'M4 6h16M7 12h10M5.5 18h13'],
  ['right', 'Right', 'M4 6h16M10 12h10M7 18h13'], ['justify', 'Justify', 'M4 6h16M4 12h16M4 18h16']];
const EMOJIS = '📝 📌 💡 ✅ 🎯 🚀 📈 📊 🧪 🔍 🗓️ 📣 ✉️ 💬 🧠 📚 🗂️ 📁 ⭐ 🔥 ⚡ 🌱 🛠️ 🧩 💰 🛒 🎁 🏷️ 🎉 🤝 👥 🙋 ⚠️ ❗ ❓ 🔒 🔗 🖼️ 🎥 🧾 🏁 ⏳ 🌀 🌙 ☕ 🍀 🦉 🐢'.split(' ');
const EMBED_OK = /^https:\/\/(www\.youtube(-nocookie)?\.com\/embed\/|player\.vimeo\.com\/video\/|www\.loom\.com\/embed\/|www\.figma\.com\/embed|docs\.google\.com\/)/;
const SAFE_HREF = /^(https?:\/\/[^\s/]|mailto:[^\s]|#notebook\/\d+$)/i;

/* ================================================================ state */
const T = { folders: [], notes: [], loaded: false };               // the tree (no bodies)
const NB = { cur: null, editor: null, view: null, side: null, main: null, opening: 0, stale: false, newFolder: null };
const SV = { pending: {}, first: 0, timer: null, inflight: null, conflict: null, offline: false, error: null, retry: 3000 };

/* ================================================================ helpers */
const $ = (s, r = document) => r.querySelector(s);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const svg = (d, cls) => '<svg class="ic' + (cls ? ' ' + cls : '') + '" viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
const use = (name, cls) => '<svg class="ic' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
const I = {
  chev: 'M6 9l6 6 6-6', plus: 'M12 5v14M5 12h14', page: 'M7 3h7l5 5v13H7zM14 3v5h5', folder: 'M3 6.5A1.5 1.5 0 0 1 4.5 5H9l2 2h8.5A1.5 1.5 0 0 1 21 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-15A1.5 1.5 0 0 1 3 17.5z',
  star: 'M12 3.5l2.6 5.3 5.9.9-4.3 4.1 1 5.8-5.2-2.7-5.2 2.7 1-5.8-4.3-4.1 5.9-.9z', link: 'M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1',
  smile: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM8.5 14a4 4 0 0 0 7 0M9 9.5h.01M15 9.5h.01', unlink: 'M10 14a4 4 0 0 0 5.7 0l1.3-1.3M14 10a4 4 0 0 0-5.7 0L7 11.3M4 4l16 16'
};
function el(html) { const t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; }
function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }
function say(msg) { if (typeof toast === 'function') toast(esc(msg)); }
function noteOf(id) { return T.notes.find(n => n.id === id) || null; }
function folderOf(id) { return T.folders.find(f => f.id === id) || null; }
function titleOf(n) { return (n && n.title) || 'Untitled'; }
function active() { return NB.view && NB.view.classList.contains('is-active'); }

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
  }
});

const Preformatted = Node.create({
  name: 'preformatted', group: 'block', content: 'text*', marks: '', code: true, defining: true,
  parseHTML() { return [{ tag: 'pre.nb-pre', preserveWhitespace: 'full', priority: 60 }]; },
  renderHTML() { return ['pre', { class: 'nb-pre' }, 0]; }
});

const Embed = Node.create({
  name: 'embed', group: 'block', atom: true, draggable: true,
  addAttributes() { return { src: { default: null }, caption: { default: null } }; },
  parseHTML() { return [{ tag: 'div[data-embed]', getAttrs: d => ({ src: d.getAttribute('data-embed'), caption: d.getAttribute('data-caption') }) }]; },
  renderHTML({ node }) {
    const { src, caption } = node.attrs, out = ['div', { class: 'nb-embed', 'data-embed': src, 'data-caption': caption }];
    if (src && EMBED_OK.test(src)) {
      out.push(['iframe', { src, title: caption || 'Embedded media', loading: 'lazy', allowfullscreen: 'true', referrerpolicy: 'strict-origin-when-cross-origin',
        sandbox: 'allow-scripts allow-same-origin allow-presentation allow-popups' }]);
    } else out.push(['a', { href: src && SAFE_HREF.test(src) ? src : null, target: '_blank', rel: 'noopener noreferrer' }, caption || src || 'Embedded media']);
    if (caption) out.push(['div', { class: 'nb-cap' }, caption]);
    return out;
  }
});

const NoteLink = Node.create({
  name: 'noteLink', group: 'inline', inline: true, atom: true, selectable: true,
  addAttributes() { return { id: { default: null }, title: { default: null } }; },
  parseHTML() { return [{ tag: 'a[data-note]', getAttrs: a => ({ id: +a.getAttribute('data-note') || null, title: a.textContent }) }]; },
  renderHTML({ node }) {
    const n = noteOf(node.attrs.id);                                     // show the note's current title
    return ['a', { class: 'nb-nlink', 'data-note': node.attrs.id, href: '#notebook/' + node.attrs.id },
      n ? titleOf(n) : (node.attrs.title || 'Missing page')];
  },
  renderText({ node }) { return node.attrs.title || ''; }
});

const Figure = Image.extend({
  addAttributes() {
    return Object.assign({}, this.parent && this.parent(), {
      caption: { default: null, parseHTML: img => { const f = img.closest('figure'); const c = f && f.querySelector('figcaption'); return c ? c.textContent : null; } }
    });
  },
  renderHTML({ HTMLAttributes }) {
    const a = Object.assign({}, HTMLAttributes), cap = a.caption;
    delete a.caption;
    const img = ['img', mergeAttributes(this.options.HTMLAttributes, a)];
    return cap ? ['figure', { class: 'nb-fig' }, img, ['figcaption', {}, cap]] : ['figure', { class: 'nb-fig' }, img];
  }
});

/* Tab / Shift-Tab indent paragraphs and headings (lists, tables and code keep their own Tab) */
const Indent = Extension.create({
  name: 'indent',
  addGlobalAttributes() {
    return [{ types: ['paragraph', 'heading'], attributes: { indent: {
      default: 0,
      parseHTML: e => Math.min(8, +e.getAttribute('data-indent') || 0),
      renderHTML: a => a.indent ? { 'data-indent': a.indent, style: 'margin-left:' + (a.indent * 1.75) + 'em' } : {}
    } } }];
  },
  addKeyboardShortcuts() {
    const step = d => () => {
      const ed = this.editor;
      if (['listItem', 'taskItem', 'table', 'codeBlock', 'preformatted'].some(t => ed.isActive(t))) return false;
      const { state } = ed, tr = state.tr;
      let changed = false;
      state.doc.nodesBetween(state.selection.from, state.selection.to, (node, pos) => {
        if (node.type.name !== 'paragraph' && node.type.name !== 'heading') return;
        const v = Math.max(0, Math.min(8, (node.attrs.indent || 0) + d));
        if (v !== (node.attrs.indent || 0)) { tr.setNodeMarkup(pos, null, Object.assign({}, node.attrs, { indent: v })); changed = true; }
        return false;
      });
      if (changed) ed.view.dispatch(tr);
      return d > 0 || changed;                                         // Tab is always ours outside lists; Shift-Tab at 0 leaves the page
    };
    return { Tab: step(1), 'Shift-Tab': step(-1) };
  }
});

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

function extensions() {
  return [
    StarterKit.configure({ heading: { levels: [1, 2, 3, 4, 5, 6] }, dropcursor: { color: '#d97757', width: 2 } }),
    Underline, Subscript, Superscript, Highlight.configure({ multicolor: true }), TextStyle, Color, FontFamily,
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    Link.configure({ openOnClick: false, autolink: true, linkOnPaste: true, defaultProtocol: 'https', protocols: ['mailto'],
      isAllowedUri: href => SAFE_HREF.test(href), HTMLAttributes: { rel: 'noopener noreferrer', target: '_blank', title: 'Ctrl+click to open' } }),
    TaskList, TaskItem.configure({ nested: true }),
    Table.configure({ resizable: false }), TableRow, TableHeader, TableCell,
    Figure.configure({ inline: false, allowBase64: false }), Callout, Preformatted, Embed, NoteLink, Indent, TitleNav,
    Placeholder.configure({
      includeChildren: false,
      placeholder: ({ node, editor }) => node.type.name === 'heading' ? 'Heading ' + node.attrs.level
        : editor.isEmpty ? 'Start writing. Markdown works: # heading, - list, [] checklist, > quote' : ''
    })
  ];
}

/* ================================================================ mount and routing */
function mount() {
  if (document.getElementById('v-notebook')) return;
  NB.view = el('<section class="view" id="v-notebook" data-view="notebook" aria-label="Notebook">' +
    '<div class="nb"><nav class="nb-side" aria-label="Notebook pages"></nav><div class="nb-main"></div></div></section>');
  document.getElementById('main').appendChild(NB.view);
  NB.side = $('.nb-side', NB.view);
  NB.main = $('.nb-main', NB.view);
  const nav = document.getElementById('nav'), after = nav.querySelector('a[href="#campaigns"]') || nav.querySelector('a[href="#calendar"]');
  const a = el('<a href="#notebook">' + svg(I.page) + 'Notebook</a>');
  nav.insertBefore(a, after ? after.nextSibling : null);
  NB.side.addEventListener('click', onSideClick);
  NB.side.addEventListener('keydown', onSideKey);
  NB.main.addEventListener('click', onMainClick);
  NB.main.addEventListener('input', onMainInput);
  NB.main.addEventListener('keydown', onMainKey);
  document.body.appendChild(tb.el);
  if (/^#notebook/.test(location.hash) && typeof route === 'function') route();   // the mockup routed before this view existed
}

function hashId() { const m = /^#notebook(?:\/(\d+))?/.exec(location.hash || ''); return m ? (m[1] ? +m[1] : 0) : null; }

async function onRoute() {
  const id = hashId();
  if (id === null) { tb.hide(); if (NB.cur) flush(); return; }
  if (!T.loaded) await loadTree();
  if (id === 0) {                                                        // #notebook: the last page you had open, else the first
    const last = +remember('nb.last');
    const pick = noteOf(last) || T.notes.find(n => !n.parent_id && !n.folder_id) || T.notes[0];
    if (pick) { location.replace('#notebook/' + pick.id); return; }
    closeNote(); drawSide(); drawBlank(); return;
  }
  if (NB.cur && NB.cur.id === id) { drawSide(); return; }
  openNote(id);
}

async function loadTree() {
  try {
    const t = await call('GET', '/notebook');
    T.folders = t.folders; T.notes = t.notes; T.loaded = true;
  } catch (e) { if (!T.loaded) say(e.network ? 'Can’t reach the server.' : e.message); }
}

/* ================================================================ sidebar */
function openSet() { try { return new Set(JSON.parse(remember('nb.open') || '[]')); } catch (e) { return new Set(); } }
function setOpen(key, on) { const s = openSet(); on ? s.add(key) : s.delete(key); remember('nb.open', JSON.stringify([...s])); }
function kidsOfNote(id) { return T.notes.filter(n => n.parent_id === id); }
function notesIn(fid) { return T.notes.filter(n => !n.parent_id && (n.folder_id || null) === fid); }
function foldersIn(pid) { return T.folders.filter(f => (f.parent_id || null) === pid); }

function noteRow(n, d, open) {
  const kids = kidsOfNote(n.id), key = 'n' + n.id, isOpen = open.has(key);
  const on = NB.cur && NB.cur.id === n.id;
  let h = '<div class="nb-row' + (on ? ' nb-on' : '') + '" role="treeitem" style="--d:' + d + '" data-note="' + n.id + '"' +
    (kids.length ? ' aria-expanded="' + isOpen + '"' : '') + (on ? ' aria-current="page"' : '') + '>' +
    '<button class="nb-tw' + (kids.length ? '' : ' nb-leaf') + '" data-toggle="' + key + '" tabindex="-1" aria-label="Show sub-pages">' + svg(I.chev) + '</button>' +
    '<a class="nb-rl" href="#notebook/' + n.id + '"><span class="nb-ri">' + (n.icon ? esc(n.icon) : svg(I.page)) + '</span>' +
    '<span class="nb-rt' + (n.title ? '' : ' nb-untitled') + '">' + esc(titleOf(n)) + '</span></a>' +
    '<button class="nb-ra" data-new-sub="' + n.id + '" title="Add a page inside" aria-label="Add a page inside ' + esc(titleOf(n)) + '">' + svg(I.plus) + '</button></div>';
  if (kids.length && isOpen) kids.forEach(k => { h += noteRow(k, d + 1, open); });
  return h;
}
function folderRow(f, d, open) {
  const key = 'f' + f.id, isOpen = open.has(key);
  let h = '<div class="nb-row" role="treeitem" style="--d:' + d + '" data-folder="' + f.id + '" aria-expanded="' + isOpen + '">' +
    '<button class="nb-tw" data-toggle="' + key + '" tabindex="-1" aria-label="Open folder">' + svg(I.chev) + '</button>' +
    '<button class="nb-rl" data-toggle="' + key + '"><span class="nb-ri">' + (f.icon ? esc(f.icon) : svg(I.folder)) + '</span>' +
    '<span class="nb-rt">' + esc(f.name) + '</span></button>' +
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

function drawSide() {
  if (!NB.side) return;
  const open = openSet(), favs = T.notes.filter(n => n.favorite);
  // keep ancestors of the open note expanded so it is always visible
  if (NB.cur) {
    let n = noteOf(NB.cur.id), guard = 0;
    while (n && n.parent_id && guard++ < 50) { open.add('n' + n.parent_id); n = noteOf(n.parent_id); }
    let f = n && n.folder_id ? folderOf(n.folder_id) : null;
    while (f && guard++ < 100) { open.add('f' + f.id); f = f.parent_id ? folderOf(f.parent_id) : null; }
  }
  let h = '';
  if (favs.length) {
    h += '<h2>Favorites</h2><div role="tree" aria-label="Favorites">';
    favs.forEach(n => { h += noteRow(n, 0, new Set()); });
    h += '</div>';
  }
  h += '<h2>Pages</h2><div role="tree" aria-label="Pages">';
  foldersIn(null).forEach(f => { h += folderRow(f, 0, open); });
  notesIn(null).forEach(n => { h += noteRow(n, 0, open); });
  if (NB.newFolder === 0) h += newFolderRow(0);
  h += '</div><div class="nb-side-foot"><button data-new-page>' + svg(I.plus) + 'New page</button>' +
    '<button data-new-folder>' + svg(I.folder) + 'New folder</button></div>';
  NB.side.innerHTML = h;
  const inp = $('[data-newfolder]', NB.side); if (inp) inp.focus();
}

function onSideClick(e) {
  const t = e.target;
  const tog = t.closest('[data-toggle]');
  if (tog) { const k = tog.dataset.toggle, row = tog.closest('.nb-row'); setOpen(k, row.getAttribute('aria-expanded') !== 'true'); drawSide(); return; }
  const sub = t.closest('[data-new-sub]'); if (sub) { newPage({ parent_id: +sub.dataset.newSub }); return; }
  const inF = t.closest('[data-new-in]'); if (inF) { setOpen('f' + inF.dataset.newIn, true); newPage({ folder_id: +inF.dataset.newIn }); return; }
  if (t.closest('[data-new-page]')) { newPage({}); return; }
  if (t.closest('[data-new-folder]')) { NB.newFolder = 0; drawSide(); }
}
function onSideKey(e) {
  const inp = e.target.closest('[data-newfolder]');
  if (!inp) return;
  if (e.key === 'Escape') { e.stopPropagation(); NB.newFolder = null; drawSide(); }
  if (e.key === 'Enter') {
    e.preventDefault();
    const name = inp.value.trim(), parent = NB.newFolder || null;
    NB.newFolder = null;
    if (!name) { drawSide(); return; }
    call('POST', '/note-folders', { name, parent_id: parent }).then(f => {
      T.folders.push(Object.assign({ note_count: 0 }, f)); setOpen('f' + f.id, true); drawSide();
    }, err => { say(err.message); drawSide(); });
  }
}

async function newPage(where) {
  if (!(await flush())) return;
  try {
    const n = await call('POST', '/notes', Object.assign({ title: '' }, where));
    T.notes.push(metaOf(n));
    if (where.parent_id) setOpen('n' + where.parent_id, true);
    NB.focusTitle = true;
    location.hash = '#notebook/' + n.id;
  } catch (e) { say(e.network ? 'Can’t reach the server. Try again in a moment.' : e.message); }
}
function metaOf(n) {
  const keys = ['id', 'folder_id', 'parent_id', 'title', 'icon', 'cover', 'font', 'small_text', 'full_width', 'favorite', 'version', 'position', 'created_at', 'updated_at', 'trashed_at'];
  const m = {}; keys.forEach(k => { m[k] = n[k]; }); return m;
}
function syncMeta(n) {                                                    // keep the tree's copy in step after a save
  const m = noteOf(n.id);
  if (m) Object.assign(m, metaOf(n)); else T.notes.push(metaOf(n));
}

/* ================================================================ opening a note */
function closeNote() {
  if (NB.editor) { NB.editor.destroy(); NB.editor = null; }
  NB.cur = null; tb.hide();
}

async function openNote(id) {
  const ticket = ++NB.opening;
  if (!(await flush())) {                                                // unsaved edits that can't reach the server: stay put
    if (NB.cur) history.replaceState(null, '', '#notebook/' + NB.cur.id);
    return;
  }
  let n;
  try { n = await call('GET', '/notes/' + id); }
  catch (e) {
    if (ticket !== NB.opening) return;
    if (e.status === 404) { say('That page no longer exists.'); remember('nb.last', ''); location.replace('#notebook'); return; }
    say(e.network ? 'Can’t reach the server.' : e.message); return;
  }
  if (ticket !== NB.opening || hashId() !== id) return;
  if (n.trashed_at) { say('That page is in the Trash.'); location.replace('#notebook'); return; }
  closeNote();
  NB.cur = n; syncMeta(n); remember('nb.last', String(id));
  SV.pending = {}; SV.conflict = null; SV.error = null;
  drawPage();
  drawSide();
}

function crumbs(n) {
  const parts = [];
  let p = n.parent_id ? noteOf(n.parent_id) : null, guard = 0;
  while (p && guard++ < 50) { parts.unshift('<a href="#notebook/' + p.id + '">' + (p.icon ? esc(p.icon) + ' ' : '') + esc(titleOf(p)) + '</a>'); p = p.parent_id ? noteOf(p.parent_id) : null; }
  let f = n.folder_id ? folderOf(n.folder_id) : null;
  while (f && guard++ < 100) { parts.unshift('<span>' + esc(f.name) + '</span>'); f = f.parent_id ? folderOf(f.parent_id) : null; }
  parts.push('<span class="nb-here">' + (n.icon ? esc(n.icon) + ' ' : '') + esc(titleOf(n)) + '</span>');
  return parts.join('<span class="nb-sep">/</span>');
}

function pageClasses(n) {
  return 'nb-page nb-f-' + (n.font || 'default') + (n.small_text ? ' nb-small' : '') + (n.full_width ? ' nb-wide' : '');
}

function drawPage() {
  const n = NB.cur;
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
    '<textarea class="nb-title" rows="1" placeholder="New page" aria-label="Page title" spellcheck="true">' + esc(n.title) + '</textarea>' +
    '<div class="nb-editor"></div></article>';
  NB.editor = new Editor({
    element: $('.nb-editor', NB.main),
    extensions: extensions(),
    content: n.doc,
    editorProps: {
      attributes: { class: 'nb-prose', 'aria-label': 'Page content', 'aria-multiline': 'true', role: 'textbox', spellcheck: 'true' }
    },
    onUpdate: () => queue({ doc: true }),
    onSelectionUpdate: () => tb.update(),
    onFocus: () => tb.update(),
    onBlur: ({ event }) => { if (!(event && event.relatedTarget && tb.el.contains(event.relatedTarget))) tb.hide(); if (NB.stale) refreshCurrent(); }
  });
  $('.nb-editor', NB.main).addEventListener('click', onEditorClick);
  status();
  drawConflict();
  if (NB.focusTitle) { NB.focusTitle = false; focusTitle(false); }
}

function focusTitle(atEnd) {
  const t = $('.nb-title', NB.main); if (!t) return;
  t.focus();
  const p = atEnd ? t.value.length : t.value.length;
  t.setSelectionRange(p, p);
}

function drawBlank() {
  NB.main.innerHTML = '<div class="nb-blank"><h1>Your notebook is empty</h1><p>Pages hold notes, plans and meeting write-ups. ' +
    'Folders keep them together, and pages can link to each other.</p><button class="btn primary" data-new-page>' + svg(I.plus) + 'New page</button></div>';
}

/* ================================================================ page interactions */
function onEditorClick(e) {
  const nl = e.target.closest('a.nb-nlink');
  if (nl) { e.preventDefault(); location.hash = '#notebook/' + nl.dataset.note; return; }
  const a = e.target.closest('a[href]');
  if (a && (e.ctrlKey || e.metaKey)) { e.preventDefault(); const h = a.getAttribute('href'); if (SAFE_HREF.test(h)) window.open(h, '_blank', 'noopener'); }
}

function onMainInput(e) {
  if (e.target.matches('.nb-title')) {
    NB.cur.title = e.target.value.replace(/\n/g, ' ');
    queue({ title: true });
    const m = noteOf(NB.cur.id); if (m) m.title = NB.cur.title;
    redrawLabels();
  }
}
function redrawLabels() {                                                  // title edits show in the tree and crumbs as you type
  const c = $('.nb-crumbs', NB.main); if (c) c.innerHTML = crumbs(NB.cur);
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
  if (e.key === 'Escape') {
    const open = NB.main.querySelector('.nb-menu:not([hidden])');
    if (open) { e.stopPropagation(); closeMenus(); }
  }
  if (t.closest('.nb-emojis') && /^Arrow/.test(e.key)) {
    const b = [...t.closest('.nb-emojis').children], i = b.indexOf(t), step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -8, ArrowDown: 8 }[e.key];
    const nx = b[i + step]; if (nx) { e.preventDefault(); nx.focus(); }
  }
}

function closeMenus() {
  NB.main.querySelectorAll('.nb-menu:not([hidden])').forEach(m => { m.hidden = true; });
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
  const tog = t.closest('[data-flag]');
  if (tog) { setFlag(tog.dataset.flag, !NB.cur[tog.dataset.flag]); $('.nb-pmenu', NB.main).innerHTML = pageMenuHTML(); return; }
  const act = t.closest('[data-act]');
  if (act) { closeMenus(); pageAction(act.dataset.act); return; }
  const cf = t.closest('[data-conflict]');
  if (cf) { resolveConflict(cf.dataset.conflict); return; }
  if (!t.closest('.nb-menu')) closeMenus();
  if (t.matches('.nb-page') && NB.editor) NB.editor.commands.focus('end');      // clicking the empty space below the text
}

function pageMenuHTML() {
  const n = NB.cur;
  const fonts = Object.keys(FONTS).map(k => '<button role="menuitemradio" aria-checked="' + ((n.font || 'default') === k) + '" data-font="' + k + '">' +
    '<b style="font-family:' + (k === 'serif' ? 'var(--serif)' : k === 'mono' ? 'Consolas,monospace' : 'var(--ui)') + '">Ag</b>' + FONTS[k] + '</button>').join('');
  const tg = (flag, label) => '<button class="nb-opt nb-tog" role="menuitemcheckbox" aria-checked="' + !!n[flag] + '" data-flag="' + flag + '">' + label +
    '<span class="sw" aria-checked="' + !!n[flag] + '"></span></button>';
  return '<h6>Style</h6><div class="nb-fonts" role="group" aria-label="Font">' + fonts + '</div>' + tg('small_text', 'Small text') + tg('full_width', 'Full width') +
    '<hr><button class="nb-opt" role="menuitem" data-act="copy-md">' + use('copy') + 'Copy as Markdown</button>' +
    '<button class="nb-opt" role="menuitem" data-act="duplicate">' + svg(I.page) + 'Duplicate</button>' +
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
  if (a === 'duplicate') {
    if (!(await flush())) return;
    try { const d = await call('POST', '/notes/' + n.id + '/duplicate'); syncMeta(d); location.hash = '#notebook/' + d.id; }
    catch (e) { say(e.message); }
  }
  if (a === 'trash') {
    if (!(await flush())) return;
    try {
      const r = await call('POST', '/notes/' + n.id + '/trash');
      T.notes = T.notes.filter(x => r.trashed.indexOf(x.id) < 0);
      const next = n.parent_id ? n.parent_id : 0;
      closeNote(); remember('nb.last', next ? String(next) : '');
      location.hash = next ? '#notebook/' + next : '#notebook';
      if (typeof toastUndo === 'function') {
        toastUndo('Moved “' + esc(titleOf(n)) + '” to Trash', () => {
          call('POST', '/notes/' + n.id + '/restore').then(async () => { await loadTree(); location.hash = '#notebook/' + n.id; drawSide(); }, e => say(e.message));
        });
      } else say('Moved to Trash');
    } catch (e) { say(e.message); }
  }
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
    if (k === 'doc') b.doc = NB.editor ? NB.editor.getJSON() : NB.cur.doc;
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
  else if (mode === 'saving' || SV.inflight || Object.keys(SV.pending).length) txt = 'Saving…';
  else txt = 'Edited ' + ago(NB.cur.updated_at);
  s.textContent = txt; s.classList.toggle('nb-warn', warn);
}

function drawConflict() {
  const slot = NB.main && $('.nb-conflict-slot', NB.main); if (!slot) return;
  slot.innerHTML = SV.conflict ? '<div class="nb-conflict" role="alert"><span>This page was changed somewhere else (probably by Claude) after you opened it. ' +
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
  if (!active() || document.querySelector('[data-newfolder]')) return;
  await loadTree();
  drawSide();
  if (NB.cur) {
    const m = noteOf(NB.cur.id);
    if (!m) return;                                                      // trashed elsewhere: leave the open page alone until you move on
    if (m.version > NB.cur.version) { NB.stale = true; refreshCurrent(); }
    else if (NB.cur) status();
  }
}
async function refreshCurrent() {
  if (!NB.cur || hasPending() || (NB.editor && NB.editor.isFocused) || document.activeElement === $('.nb-title', NB.main)) return;
  NB.stale = false;
  try {
    const n = await call('GET', '/notes/' + NB.cur.id);
    if (!NB.cur || n.id !== NB.cur.id || hasPending() || n.version <= NB.cur.version) return;
    const y = window.scrollY;
    NB.cur = n; syncMeta(n); drawPage(); drawSide(); window.scrollTo(0, y);
  } catch (e) { /* the next refresh tries again */ }
}
setInterval(() => { if (!document.hidden) refresh(); if (NB.cur) status(); }, REFRESH_MS);
window.addEventListener('focus', () => refresh());

/* ================================================================ selection toolbar */
const tb = (() => {
  const blocks = [['p', 'Text'], ['h1', 'Heading 1'], ['h2', 'Heading 2'], ['h3', 'Heading 3'], ['h4', 'Heading 4'], ['h5', 'Heading 5'],
    ['h6', 'Heading 6'], ['ul', 'Bulleted list'], ['ol', 'Numbered list'], ['task', 'Checklist'], ['quote', 'Quote'], ['callout', 'Callout'],
    ['code', 'Code'], ['pre', 'Preformatted']];
  const marks = [['bold', '<b>B</b>', 'Bold', 'Ctrl+B'], ['italic', '<i>I</i>', 'Italic', 'Ctrl+I'], ['underline', '<u>U</u>', 'Underline', 'Ctrl+U'],
    ['strike', '<s>S</s>', 'Strikethrough', 'Ctrl+Shift+S'], ['code', svg('M8 7l-5 5 5 5M16 7l5 5-5 5'), 'Inline code', 'Ctrl+E'],
    ['superscript', 'x<sup>2</sup>', 'Superscript', 'Ctrl+.'], ['subscript', 'x<sub>2</sub>', 'Subscript', 'Ctrl+,']];
  const root = el('<div class="nb-tb" role="toolbar" aria-label="Text formatting" hidden></div>');
  let linkMode = false;

  function ed() { return NB.editor; }
  function blockNow() {
    const e = ed();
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
    if (s.empty || !focusedHere || s.node || s.$anchorCell) { if (!root.contains(document.activeElement)) hide(); return; }
    if (root.contains(document.activeElement) && !root.hidden) return;   // don't redraw under the keyboard
    linkMode = false;
    draw(); root.hidden = false; place();
  }
  function hide() { root.hidden = true; linkMode = false; }
  function chain() { return ed().chain().focus(); }
  function turn(k) {
    const c = chain().clearNodes();
    if (k === 'p') c.setParagraph();
    else if (/^h\d$/.test(k)) c.setHeading({ level: +k[1] });
    else if (k === 'ul') c.toggleBulletList();
    else if (k === 'ol') c.toggleOrderedList();
    else if (k === 'task') c.toggleTaskList();
    else if (k === 'quote') c.toggleBlockquote();
    else if (k === 'callout') c.wrapIn('callout', { icon: '💡', color: 'note' });
    else if (k === 'code') c.setCodeBlock();
    else if (k === 'pre') c.setNode('preformatted');
    c.run();
  }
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

/* ================================================================ start */
mount();
window.addEventListener('hashchange', onRoute);
document.addEventListener('click', e => { if (NB.main && e.target.isConnected && !NB.main.contains(e.target)) closeMenus(); });   // a redrawn menu's old button is detached: not an outside click
if (hashId() !== null) onRoute();
window.__notebook = { state: NB, tree: T, save: SV, flush };                 // handy in the console and for tests
