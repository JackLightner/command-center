/* boards.js: a Notebook page of kind 'board', a Miro-style whiteboard (Excalidraw, saved locally in vendor/excalidraw/
   by tools/vendor_excalidraw.py). notebook.js imports this the first time a board opens, so the 6 MB editor only
   loads for boards, and it owns everything else (tree, title, saving, conflicts, Trash).

   The board's doc is { type: 'board', elements, background } (app/boarddoc.py checks it; the server works out
   `files`). Images are uploaded the moment they land (generateIdForFile), so an image's fileId IS its upload name
   and it loads from /api/files/<name>. Where you were looking (scroll + zoom) is kept per board in this browser,
   not on the server, so panning around never counts as an edit.

   Controls on top of Excalidraw's own: the mouse wheel zooms toward the pointer (a trackpad still scrolls, pinch
   still zooms), and holding the wheel button pans (Excalidraw's). Live code cards (cards.js) are embeddables that
   Excalidraw draws with our own sandboxed frame (renderEmbeddable); "Code" adds one, pasting HTML makes one, and
   "Edit code" on a selected card opens the editor beside the board. boardui.js hides, restores and moves the menus.
   Classes start with bd-. */
import { Excalidraw, MainMenu, React, createRoot, getSceneVersion, FONT_FAMILY, restoreElements, newElementWith,
  sceneCoordsToViewportCoords, CaptureUpdateAction } from './vendor/excalidraw/index.js';
import { boardChrome } from './boardui.js';
import { CARD_LINK, STARTER, isCard, cardOf, makeCardFrame, cardEditor } from './cards.js';

const h = React.createElement;
const ZOOM_MIN = 0.1, ZOOM_MAX = 30, ZOOM_STEP = 1.1;
const IMAGE_TYPES = /^image\/(png|jpeg|gif|webp)$/;
const FONT_SIZES = [10, 12, 14, 16, 18, 20, 24, 28, 32, 36, 40, 48, 56, 64, 72, 96, 128];
const BOUND_PAD = 5;                                                     // Excalidraw's gap between a shape and the text in it
/* Excalidraw runs in its light theme, so nothing on the board is colour-inverted and images show their true colours.
   The paper is the app's dark background unless a board is set to white; the pen follows the paper. */
const DARK_PAPER = '#1f1e1c', WHITE_PAPER = '#ffffff';
const inkFor = dark => (dark ? '#f3f1ea' : '#1e1e1e');
const CardFrame = makeCardFrame(React);
const PAPER_ICON = h('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true', fill: 'none', stroke: 'currentColor', strokeWidth: 1.75, strokeLinejoin: 'round' },
  h('path', { d: 'M6 3h9l4 4v14H6z' }), h('path', { d: 'M15 3v4h4' }));
const CODE_ICON =h('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, h('path', { d: 'M8 7l-5 5 5 5M16 7l5 5-5 5' }));

function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }

function isDarkPaper(c) {
  const m = /^#([0-9a-f]{3,8})$/i.exec(c || ''); if (!m) return false;
  const x = m[1].length < 6 ? m[1].split('').map(d => d + d).join('') : m[1];
  const [r, g, b] = [0, 2, 4].map(i => parseInt(x.slice(i, i + 2), 16));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128;
}

/* a mouse wheel notch (whole-number steps, nothing sideways) zooms; a trackpad's small, fractional, two-axis scroll pans */
function isWheelNotch(e) { return e.deltaX === 0 && Number.isInteger(e.deltaY) && Math.abs(e.deltaY) >= 50; }

/* pasted text that is clearly a web page or a piece of one */
function looksLikeHtml(t) { return /^\s*<(!doctype|html|head|body|style|script|div|section|main|header|footer|nav|article|svg|h[1-6]|p|ul|form|table|button|span|a|img)[\s>/]/i.test(t || ''); }

export function mountBoard(host, note, hooks) {
  const viewKey = 'bd.view.' + note.id;
  let api = null, root = null, baseline = null, pointer = false, viewTimer = null, paper = null;
  let saved = null; try { saved = JSON.parse(remember(viewKey) || 'null'); } catch (e) { }

  const doc = note.doc || {};
  const filesOf = d => Object.keys(d.files || {}).map(id => ({ id, dataURL: '/api/files/' + id, mimeType: d.files[id].mimeType, created: 0 }));
  const sceneKey = (els, st) => getSceneVersion(els) + '|' + st.viewBackgroundColor;
  const byId = id => (api ? api.getSceneElements().find(e => e.id === id) : null) || null;

  /* ---- code cards */
  const editor = cardEditor({
    get: id => { const el = byId(id); return isCard(el) ? el : null; },
    update(id, patch) {
      const els = api.getSceneElementsIncludingDeleted();
      api.updateScene({
        elements: els.map(e => e.id === id ? newElementWith(e, { customData: Object.assign({}, e.customData, { card: Object.assign(cardOf(e), patch) }) }) : e)
      });
    },
    onOpen: () => host.classList.add('bd-editing'),
    say: hooks.say,
    attach: (id, btn) => hooks.attach && hooks.attach(id, btn),
    onClose: () => { host.classList.remove('bd-editing'); placeChip(); const c = box.querySelector('.excalidraw'); if (c) c.focus(); }
  });
  const chip = document.createElement('button');
  chip.className = 'bd-chip'; chip.hidden = true; chip.innerHTML = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="M8 7l-5 5 5 5M16 7l5 5-5 5"/></svg>Edit code';
  chip.addEventListener('click', () => { const id = chip.dataset.card; if (id) { editor.open(id); revealCard(id); placeChip(); } });

  /* with the editor open, move the board so the card sits in the space left of it (zooming out only if it doesn't fit) */
  function revealCard(id) {
    const el = byId(id); if (!el) return;
    const st = api.getAppState(), w = Math.max(240, st.width - (editor.el.offsetWidth || 480)), ht = st.height, pad = 60;
    let z = st.zoom.value;
    const vx = (el.x + st.scrollX) * z, vy = (el.y + st.scrollY) * z;
    if (vx >= pad && vy >= pad && vx + el.width * z <= w - pad && vy + el.height * z <= ht - pad) return;
    z = Math.min(z, Math.max(0.1, Math.min((w - 2 * pad) / el.width, (ht - 2 * pad) / el.height)));
    api.updateScene({ appState: { zoom: { value: z }, scrollX: w / 2 / z - (el.x + el.width / 2), scrollY: ht / 2 / z - (el.y + el.height / 2) } });
  }

  function selectedCard(st) {
    const ids = Object.keys(st.selectedElementIds || {}).filter(k => st.selectedElementIds[k]);
    if (ids.length !== 1) return null;
    const el = byId(ids[0]); return isCard(el) ? el : null;
  }
  function placeChip() {
    if (!api) return;
    const st = api.getAppState(), el = selectedCard(st);
    if (!el || editor.current() === el.id || st.activeEmbeddable || st.selectedElementsAreBeingDragged || st.resizingElement) { chip.hidden = true; return; }
    const p = sceneCoordsToViewportCoords({ sceneX: el.x + el.width, sceneY: el.y }, st), r = host.getBoundingClientRect();
    chip.style.left = Math.min(r.width - 120, Math.max(8, p.x - r.left - 110)) + 'px';
    chip.style.top = Math.max(8, p.y - r.top - 40) + 'px';
    chip.dataset.card = el.id; chip.hidden = false;
  }

  function addCard(extra) {
    const st = api.getAppState(), z = st.zoom.value, w = 720, ht = 450;
    const cx = st.width / 2 / z - st.scrollX, cy = st.height / 2 / z - st.scrollY;
    const els = api.getSceneElementsIncludingDeleted(), card = Object.assign({}, STARTER, extra || {});
    const id = 'card-' + Math.random().toString(36).slice(2, 12);
    const made = restoreElements([...els, { type: 'embeddable', id, x: cx - w / 2, y: cy - ht / 2, width: w, height: ht, link: CARD_LINK + 'card',
      customData: { card }, strokeColor: 'transparent', backgroundColor: 'transparent', roughness: 0 }], null);   // every field Excalidraw expects, and a place in the stacking order
    api.updateScene({ elements: [...els, made[made.length - 1]], appState: { selectedElementIds: { [id]: true } },
      captureUpdate: CaptureUpdateAction.IMMEDIATELY });
    editor.open(id);
    revealCard(id);
  }

  /* select a card and open its code (a link to #notebook/<id>/card/<card>), once the board is ready */
  let wantCard = hooks.focusCard || null;
  function openCard(id) {
    if (!api) { wantCard = id; return; }
    if (!isCard(byId(id))) { hooks.say('That code card is no longer on this board.'); return; }
    api.updateScene({ appState: { selectedElementIds: { [id]: true } } });
    editor.open(id); revealCard(id);
  }

  function onChange(els, st) {
    const key = sceneKey(els, st);
    if (wantCard) { const id = wantCard; wantCard = null; setTimeout(() => openCard(id)); }
    const dark = isDarkPaper(st.viewBackgroundColor);                    // paper changed: a pen still in the old default swaps too
    if (paper !== null && dark !== paper && st.currentItemStrokeColor === inkFor(paper)) setTimeout(() => api && api.updateScene({ appState: { currentItemStrokeColor: inkFor(dark) } }));
    paper = dark;
    if (baseline === null) baseline = key;                              // the first call is the board as loaded
    else if (key !== baseline) { baseline = key; hooks.onChange(); editor.sync(); }
    const sel = editor.current() && selectedCard(st);
    if (sel && sel.id !== editor.current()) editor.open(sel.id);        // the panel follows the card you pick
    placeChip(); syncSizeMenu();
    clearTimeout(viewTimer);
    viewTimer = setTimeout(() => remember(viewKey, JSON.stringify({ scrollX: st.scrollX, scrollY: st.scrollY, zoom: st.zoom.value })), 400);
  }

  /* ---- font size as a number menu, in the panel slot of Excalidraw's S / M / L / XL (it has no option for this). The menu
     sets the exact size on the selected text (or text inside the selected shapes and on selected arrows) and lays it out
     the way Excalidraw's own buttons do: text in a shape is re-wrapped and centred and the shape grows to fit it, an
     arrow's label stays on the arrow. With nothing selected it sets the size of the next text you type.
     The button lives in Excalidraw's panel, but its list opens beside the board (Excalidraw redraws its panel whenever
     focus or the selection moves, which would close a list inside it), and nothing in it takes focus away from text
     you're typing. */
  function fontTargets(st) {
    const els = api.getSceneElements(), sel = Object.assign({}, st.selectedElementIds), out = new Map();
    if (st.editingTextElement) sel[st.editingTextElement.id] = true;   // the text you're typing in right now
    els.forEach(e => {
      if (!sel[e.id] && !(e.containerId && sel[e.containerId])) return;
      if (e.type === 'text') out.set(e.id, e);
      (e.boundElements || []).forEach(b => { const t = b.type === 'text' && els.find(x => x.id === b.id); if (t) out.set(t.id, t); });
    });
    return [...out.values()];
  }
  function midpoint(a) {                                               // where Excalidraw puts an arrow's label
    const p = a.points || [[0, 0]], i = Math.floor((p.length - 1) / 2);
    const q = p.length % 2 ? p[i] : [(p[i][0] + p[i + 1][0]) / 2, (p[i][1] + p[i + 1][1]) / 2];
    return [a.x + q[0], a.y + q[1]];
  }
  function setFontSize(n) {
    const st = api.getAppState(), targets = fontTargets(st), all = api.getSceneElementsIncludingDeleted();
    if (!targets.length) { api.updateScene({ appState: { currentItemFontSize: n } }); return; }
    const ids = new Set(targets.map(t => t.id)), byId = new Map(all.map(e => [e.id, e]));
    const holders = targets.map(t => t.containerId && byId.get(t.containerId)).filter(Boolean);
    const sized = restoreElements([...targets.map(t => newElementWith(t, { fontSize: n })), ...holders], null, { refreshDimensions: true, repairBindings: true });   // Excalidraw re-measures only with both
    const fresh = new Map(sized.filter(e => ids.has(e.id)).map(e => [e.id, e])), grown = new Map();
    fresh.forEach((t, id) => {
      const c = t.containerId && byId.get(t.containerId);
      if (!c) return;
      if (c.type === 'arrow') { const [mx, my] = midpoint(c); fresh.set(id, Object.assign({}, t, { x: mx - t.width / 2, y: my - t.height / 2 })); return; }
      const box = grown.get(c.id) || c, need = t.height + BOUND_PAD * 2;
      const h = box.height < need ? need : box.height;
      if (h !== box.height) grown.set(c.id, newElementWith(box, { height: h }));
      const x = t.textAlign === 'left' ? box.x + BOUND_PAD : t.textAlign === 'right' ? box.x + box.width - BOUND_PAD - t.width : box.x + (box.width - t.width) / 2;
      const y = t.verticalAlign === 'top' ? box.y + BOUND_PAD : t.verticalAlign === 'bottom' ? box.y + h - BOUND_PAD - t.height : box.y + (h - t.height) / 2;
      fresh.set(id, Object.assign({}, t, { x, y }));
    });
    api.updateScene({ elements: all.map(e => fresh.get(e.id) || grown.get(e.id) || e), appState: { currentItemFontSize: n },
      captureUpdate: CaptureUpdateAction.IMMEDIATELY });
  }
  const sizeBtn = document.createElement('button'), sizeList = document.createElement('div');
  sizeBtn.type = 'button'; sizeBtn.className = 'bd-fs'; sizeBtn.setAttribute('aria-haspopup', 'listbox'); sizeBtn.setAttribute('aria-expanded', 'false');
  sizeList.className = 'bd-fs-list'; sizeList.setAttribute('role', 'listbox'); sizeList.setAttribute('aria-label', 'Font size'); sizeList.hidden = true;
  let curSize = '';
  function currentSize() {
    const st = api.getAppState(), t = fontTargets(st), sizes = [...new Set(t.map(e => Math.round(e.fontSize)))];
    return t.length ? (sizes.length === 1 ? sizes[0] : '') : Math.round(st.currentItemFontSize);
  }
  function openSizes() {
    const opts = [...new Set(FONT_SIZES.concat(curSize ? [curSize] : []))].sort((a, b) => a - b);
    sizeList.innerHTML = opts.map(s => '<button type="button" role="option" tabindex="-1" data-size="' + s + '" aria-selected="' + (s === curSize) + '">' + s + '</button>').join('');
    const b = sizeBtn.getBoundingClientRect(), r = host.getBoundingClientRect();
    sizeList.style.left = (b.left - r.left) + 'px'; sizeList.style.width = b.width + 'px';
    sizeList.style.top = (b.bottom - r.top + 4) + 'px'; sizeList.style.maxHeight = Math.max(160, r.bottom - b.bottom - 16) + 'px';
    sizeList.hidden = false; sizeBtn.setAttribute('aria-expanded', 'true');
    const on = sizeList.querySelector('[aria-selected="true"]'); if (on) on.scrollIntoView({ block: 'center' });
  }
  function closeSizes() { sizeList.hidden = true; sizeBtn.setAttribute('aria-expanded', 'false'); }
  const keepFocus = e => e.preventDefault();                             // a click here doesn't end the text you're typing
  sizeBtn.addEventListener('pointerdown', e => { keepFocus(e); e.stopPropagation(); sizeList.hidden ? openSizes() : closeSizes(); });
  sizeBtn.addEventListener('keydown', e => {
    e.stopPropagation();                                                 // keys here never reach the board's shortcuts
    if (e.key === 'Enter' || e.key === ' ' || e.key === 'ArrowDown') { e.preventDefault(); openSizes(); const f = sizeList.querySelector('[aria-selected="true"]') || sizeList.firstChild; if (f) f.focus(); }
    if (e.key === 'Escape') closeSizes();
  });
  sizeList.addEventListener('pointerdown', keepFocus);
  sizeList.addEventListener('click', e => { const b = e.target.closest('[data-size]'); if (b) { closeSizes(); setFontSize(+b.dataset.size); } });
  sizeList.addEventListener('keydown', e => {
    e.stopPropagation();
    const items = [...sizeList.children], i = items.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); const n = items[Math.max(0, Math.min(items.length - 1, i + (e.key === 'ArrowDown' ? 1 : -1)))]; if (n) n.focus(); }
    if (e.key === 'Escape') { e.preventDefault(); closeSizes(); sizeBtn.focus(); }
  });
  const outside = e => { if (!sizeList.hidden && !sizeList.contains(e.target) && e.target !== sizeBtn) closeSizes(); };
  document.addEventListener('pointerdown', outside, true);
  function syncSizeMenu() {
    const slot = box.querySelector('[data-testid^="fontSize-"]'), fs = slot && slot.closest('fieldset');
    if (!fs || !api) { if (!sizeList.hidden && !sizeBtn.isConnected) closeSizes(); return; }
    if (sizeBtn.parentNode !== fs) { fs.classList.add('bd-fs-slot'); fs.appendChild(sizeBtn); }
    const cur = currentSize();
    if (cur !== curSize || !sizeBtn.textContent) { curSize = cur; sizeBtn.textContent = cur || 'Mixed'; sizeBtn.setAttribute('aria-label', 'Font size ' + (cur || 'mixed')); }
  }
  const panelWatch = new MutationObserver(syncSizeMenu);                 // the panel is redrawn as the selection changes

  function onPaste(data, e) {
    if (e && e.target && editor.el.contains(e.target)) return false;    // typing in the code editor, not on the board
    if (data && !data.elements && !(data.files && Object.keys(data.files).length) && looksLikeHtml(data.text)) {
      addCard({ html: data.text, css: '' }); return false;
    }
    return true;
  }

  async function generateIdForFile(file) {                             // upload now; the upload's name becomes the image's id
    if (!IMAGE_TYPES.test(file.type)) { hooks.say('Only PNG, JPG, GIF and WebP images can go on a board.'); throw new Error('unsupported image'); }
    const fd = new FormData(); fd.append('file', file);
    hooks.uploading(1);
    try {
      const r = await fetch('/api/files', { method: 'POST', body: fd });
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error((j && j.error) || 'Upload failed (' + r.status + ')');
      return j.name;
    } catch (e) { hooks.say('Couldn’t add that image: ' + (e.message === 'Failed to fetch' ? 'can’t reach the server' : e.message)); throw e; }
    finally { hooks.uploading(-1); }
  }

  function onWheel(e) {                                                // capture phase, before Excalidraw's own wheel handling
    if (!api || e.ctrlKey || e.metaKey || !isWheelNotch(e)) return;
    if (e.target.closest && !e.target.closest('.excalidraw__canvas, .excalidraw-container')) return;
    if (e.target.closest && e.target.closest('.Island, .dropdown-menu, .sidebar, .Modal, .popover')) return;   // menus scroll as usual
    e.preventDefault(); e.stopPropagation();
    const st = api.getAppState(), z = st.zoom.value;
    const nz = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, e.deltaY < 0 ? z * ZOOM_STEP : z / ZOOM_STEP));
    if (nz === z) return;
    const cx = e.clientX - st.offsetLeft, cy = e.clientY - st.offsetTop;   // keep the point under the pointer still
    api.updateScene({ appState: { zoom: { value: nz }, scrollX: st.scrollX + cx / nz - cx / z, scrollY: st.scrollY + cy / nz - cy / z } });
  }

  function onKey(e) {                                                  // Ctrl K is the app's search everywhere, boards too
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k') return;
    e.preventDefault(); e.stopPropagation();
    const i = document.querySelector('.gbar .search input'); if (i) { i.focus(); i.select(); }
  }

  const D = MainMenu.DefaultItems;
  function PaperItem() {                                               // drawn each time the menu opens, so it names the other paper
    const dark = !api || isDarkPaper(api.getAppState().viewBackgroundColor);
    return h(MainMenu.Item, { icon: PAPER_ICON, onSelect: () => api.updateScene({ appState: { viewBackgroundColor: dark ? WHITE_PAPER : DARK_PAPER } }) }, dark ? 'White paper' : 'Dark paper');
  }
  const startPaper = doc.background || DARK_PAPER;
  function Board() {
    return h(Excalidraw, {
      excalidrawAPI: a => { api = a; },
      initialData: {
        elements: doc.elements || [],
        files: Object.fromEntries(filesOf(doc).map(f => [f.id, f])),
        appState: Object.assign({
          viewBackgroundColor: startPaper, currentItemStrokeColor: inkFor(isDarkPaper(startPaper)), currentItemRoughness: 0, currentItemFontFamily: FONT_FAMILY.Nunito,
          currentItemRoundness: 'round', currentItemStrokeWidth: 1
        }, saved ? { scrollX: saved.scrollX, scrollY: saved.scrollY, zoom: { value: saved.zoom } } : {}),
        scrollToContent: !saved
      },
      theme: 'light', langCode: 'en', autoFocus: false, handleKeyboardGlobally: false,
      UIOptions: { canvasActions: { loadScene: false, saveToActiveFile: false, export: false, toggleTheme: false } },
      onChange, onPaste, generateIdForFile,
      onLinkOpen: (el, ev) => { if (isCard(el)) { ev.preventDefault(); openCard(el.id); } },   // a card's link icon opens its code
      validateEmbeddable: url => (String(url).startsWith(CARD_LINK) ? true : undefined),
      renderEmbeddable: el => (isCard(el) ? h(CardFrame, { el }) : null),
      renderTopRightUI: () => h('button', { className: 'bd-addcard', onClick: () => addCard(), title: 'Add a code card' }, CODE_ICON, 'Code'),
      onPointerDown: () => { pointer = true; },
      onPointerUp: () => { pointer = false; }
    }, h(MainMenu, null, D.SaveAsImage && h(D.SaveAsImage), D.SearchMenu && h(D.SearchMenu), D.Help && h(D.Help),
      D.ClearCanvas && h(D.ClearCanvas), h(MainMenu.Separator), h(PaperItem), D.ChangeCanvasBackground && h(D.ChangeCanvasBackground)));
  }

  const box = document.createElement('div');
  box.className = 'bd-host';
  host.append(box, chip, editor.el, sizeList);                         // the chip, editor and size list sit beside Excalidraw, not in it
  panelWatch.observe(box, { childList: true, subtree: true });
  box.addEventListener('wheel', onWheel, { capture: true, passive: false });
  box.addEventListener('keydown', onKey, true);
  root = createRoot(box);
  root.render(h(Board));
  const chrome = boardChrome(host, box, note.id);                       // hide / move the menus (boardui.js)

  return {
    /* the board as it is now, for saving (code typed in the last moment included) */
    getDoc() {
      if (!api) return doc;
      editor.flush();
      return { type: 'board', elements: api.getSceneElements(), background: api.getAppState().viewBackgroundColor };
    },
    /* true while you are in the middle of something (drawing, dragging, typing on the board or in a card's code) */
    busy() {
      if (!api) return false;
      const st = api.getAppState(), a = document.activeElement;
      return pointer || !!(st.editingTextElement || st.newElement || st.multiElement || st.selectedElementsAreBeingDragged ||
        st.resizingElement || st.editingLinearElement || st.activeEmbeddable) || editor.el.contains(a) ||
        (box.contains(a) && /^(INPUT|TEXTAREA)$/.test(a.tagName));
    },
    /* a newer version from the server (Claude, another tab): swap it in where you are looking, without counting it as an edit */
    replace(next) {
      if (!api) return;
      baseline = null;
      api.addFiles(filesOf(next));                                        // restore: elements Claude added get every field Excalidraw expects
      api.updateScene({ elements: restoreElements(next.elements || [], api.getSceneElementsIncludingDeleted()), appState: { viewBackgroundColor: next.background || DARK_PAPER } });
      editor.sync();
    },
    focus() { const c = box.querySelector('.excalidraw'); if (c) c.focus(); },
    openCard,
    chrome,
    api: () => api,                                                     // Excalidraw's own API (console, tests)
    destroy() {
      clearTimeout(viewTimer);
      chrome.destroy(); editor.destroy(); chip.remove(); sizeList.remove(); document.removeEventListener('pointerdown', outside, true); host.classList.remove('bd-editing'); panelWatch.disconnect();
      box.removeEventListener('wheel', onWheel, { capture: true });
      box.removeEventListener('keydown', onKey, true);
      if (root) root.unmount();
      box.remove();
      root = null; api = null;
    }
  };
}
