/* boardui.js: hide, bring back and move the menus on a board (boards.js mounts this beside Excalidraw, which has no
   setting for any of it). The panels are Excalidraw's own: Menu (top left), Tools (top middle), Style (left, shows
   while a tool or shape is picked), Code and Library (top right), Zoom and undo, Help, plus the board bar above the
   canvas. Nothing here touches Excalidraw's DOM except classes on the board's host and two CSS variables per panel
   (boards.css does the hiding and the offsets), so its redraws can't undo it.

   The way back is always on screen: a small button on the canvas (`.bd-dock`, drag it anywhere) opens a list of every
   panel with a switch each, Hide all (Ctrl+.), Move panels and Reset layout. Move panels puts a grab area over each
   visible panel (drag it, or arrow keys with it focused). What you set is kept in this browser only, never on the
   server and never in the board (so it can't count as an edit): per board in `bd.ui.<id>`, and the last choice as
   the starting point for new boards in `bd.ui`. Classes start with bd-. */

export const PANELS = [
  { k: 'menu', label: 'Menu', sel: '.App-menu_top__left > :first-child' },
  { k: 'tools', label: 'Tools', sel: '.shapes-section' },
  { k: 'props', label: 'Style', sel: '.selected-shape-actions', look: '.selected-shape-actions .App-menu__left' },   // the section is 0 high; the island inside is the panel you see
  { k: 'top', label: 'Code and Library', sel: '.layer-ui__wrapper__top-right' },
  { k: 'zoom', label: 'Zoom and undo', sel: '.layer-ui__wrapper__footer-left' },
  { k: 'help', label: 'Help', sel: '.layer-ui__wrapper__footer-right' },
  { k: 'bar', label: 'Board bar', sel: null }                               // the page's own bar: shown or hidden, never moved
];
const KEYS = PANELS.map(p => p.k);
const GLOBAL = 'bd.ui', DOCK = 36, EDGE = 8, KEEP = 28, STEP = 10;

const EYE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>';
const EYE_OFF = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18M10.6 5.6A10 10 0 0112 5.5c6.4 0 10 6.5 10 6.5a17 17 0 01-3.1 3.9M6.5 7.2C3.9 9 2 12 2 12s3.6 6.5 10 6.5c1.5 0 2.9-.4 4.1-.9"/></svg>';
const DOCK_ICON = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M3.5 9.5h17M9.5 9.5v10"/></svg>';

function read(key) { try { return JSON.parse(localStorage.getItem(key) || 'null'); } catch (e) { return null; } }
function write(key, v) { try { localStorage.setItem(key, JSON.stringify(v)); } catch (e) { /* private window: stays for this visit */ } }
const num = n => typeof n === 'number' && isFinite(n);

/* whatever was saved, made safe to use */
export function norm(s) {
  s = s && typeof s === 'object' ? s : {};
  const pos = {};
  KEYS.forEach(k => { const p = s.pos && s.pos[k]; if (k !== 'bar' && Array.isArray(p) && num(p[0]) && num(p[1])) pos[k] = [Math.round(p[0]), Math.round(p[1])]; });
  const d = s.dock;
  return {
    off: Array.isArray(s.off) ? KEYS.filter(k => s.off.includes(k)) : [],
    all: !!s.all, pos,
    dock: d && num(d.x) && num(d.y) ? { x: Math.min(1, Math.max(0, d.x)), y: Math.min(1, Math.max(0, d.y)) } : { x: 1, y: .5 }
  };
}

export function boardChrome(host, box, boardId) {
  const main = host.closest('.nb-main');
  const KEY = 'bd.ui.' + boardId;
  let S = norm(read(KEY) || read(GLOBAL)), arranging = false, menuOpen = false, raf = 0, drag = null, dockMoved = false;
  const panelEl = p => (p.sel ? box.querySelector(p.look || p.sel) : null);   // the part you see, to measure
  const isOff = k => S.all || S.off.includes(k);

  /* ---- the dock and its list */
  const dock = document.createElement('button');
  dock.type = 'button'; dock.className = 'bd-dock'; dock.innerHTML = DOCK_ICON;
  dock.setAttribute('aria-haspopup', 'menu'); dock.setAttribute('aria-expanded', 'false'); dock.setAttribute('aria-label', 'Board layout'); dock.title = 'Board layout';
  const menu = document.createElement('div');
  menu.className = 'bd-dockm'; menu.setAttribute('role', 'menu'); menu.setAttribute('aria-label', 'Board layout'); menu.hidden = true;
  const layer = document.createElement('div');
  layer.className = 'bd-arr-layer'; layer.hidden = true;
  const grabs = {};
  PANELS.forEach(p => {
    if (!p.sel) return;
    const g = document.createElement('div');
    g.className = 'bd-arr'; g.tabIndex = 0; g.hidden = true; g.dataset.k = p.k;
    g.setAttribute('role', 'button'); g.setAttribute('aria-label', 'Move ' + p.label + '. Arrow keys move it.');
    layer.appendChild(g); grabs[p.k] = g;
  });
  host.append(layer, dock, menu);

  function save() { write(KEY, S); write(GLOBAL, S); }

  function drawMenu() {
    let h = PANELS.map(p => '<button type="button" role="menuitemcheckbox" class="bd-dm-row" data-k="' + p.k + '" aria-checked="' + (!isOff(p.k)) + '">' +
      '<span class="bd-dm-ic">' + (isOff(p.k) ? EYE_OFF : EYE) + '</span>' + p.label + '</button>').join('');
    h += '<div class="bd-dm-sep" role="separator"></div>' +
      '<button type="button" role="menuitem" class="bd-dm-row" data-do="all">' + (S.all ? 'Show all' : 'Hide all') + '<kbd>Ctrl .</kbd></button>' +
      '<button type="button" role="menuitemcheckbox" class="bd-dm-row" data-do="arrange" aria-checked="' + arranging + '">Move panels</button>' +
      '<button type="button" role="menuitem" class="bd-dm-row" data-do="reset">Reset layout</button>';
    menu.innerHTML = h;
  }

  /* ---- applying the state: classes and variables only */
  function apply() {
    host.classList.toggle('bd-all', S.all);
    if (main) { main.classList.toggle('bd-all', S.all); main.classList.toggle('bd-off-bar', S.off.includes('bar')); }
    KEYS.forEach(k => { if (k !== 'bar') host.classList.toggle('bd-off-' + k, S.off.includes(k)); });
    PANELS.forEach(p => {
      if (!p.sel) return;
      const o = S.pos[p.k];
      host.style.setProperty('--bd-' + p.k + '-x', (o ? o[0] : 0) + 'px');
      host.style.setProperty('--bd-' + p.k + '-y', (o ? o[1] : 0) + 'px');
    });
    host.classList.toggle('bd-arranging', arranging);
    dock.classList.toggle('bd-dock-on', S.all || S.off.length > 0);
    place();
    if (menuOpen) drawMenu();
    layerTick();
  }

  /* ---- dock placement: a fraction of the free space, so a resized window keeps it on screen */
  function place() {
    const W = host.clientWidth, H = host.clientHeight;
    dock.style.left = Math.round(EDGE + S.dock.x * Math.max(0, W - DOCK - 2 * EDGE)) + 'px';
    dock.style.top = Math.round(EDGE + S.dock.y * Math.max(0, H - DOCK - 2 * EDGE)) + 'px';
    if (menuOpen) placeMenu();
  }
  function placeMenu() {
    const W = host.clientWidth, H = host.clientHeight, d = dock.offsetLeft, t = dock.offsetTop, mw = menu.offsetWidth, mh = menu.offsetHeight;
    const left = d + DOCK / 2 > W / 2 ? d - mw - 6 : d + DOCK + 6;
    menu.style.left = Math.max(EDGE, Math.min(W - mw - EDGE, left)) + 'px';
    menu.style.top = Math.max(EDGE, Math.min(H - mh - EDGE, t + DOCK / 2 - mh / 2)) + 'px';
  }
  function setMenu(on, focus) {
    menuOpen = on; menu.hidden = !on; dock.setAttribute('aria-expanded', String(on));
    if (on) { drawMenu(); placeMenu(); if (focus) { const f = menu.querySelector('.bd-dm-row'); if (f) f.focus(); } }
  }

  dock.addEventListener('pointerdown', e => {
    if (e.button !== 0) return;
    drag = { dock: true, x: e.clientX, y: e.clientY, sx: S.dock.x, sy: S.dock.y, on: false };
    dock.setPointerCapture(e.pointerId);
  });
  dock.addEventListener('pointermove', e => {
    if (!drag || !drag.dock) return;
    const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
    if (!drag.on && Math.hypot(dx, dy) < 5) return;
    drag.on = true; dockMoved = true;
    const fw = Math.max(1, host.clientWidth - DOCK - 2 * EDGE), fh = Math.max(1, host.clientHeight - DOCK - 2 * EDGE);
    S.dock = { x: Math.min(1, Math.max(0, drag.sx + dx / fw)), y: Math.min(1, Math.max(0, drag.sy + dy / fh)) };
    place();
  });
  dock.addEventListener('pointerup', () => { if (drag && drag.dock && drag.on) save(); drag = null; });
  dock.addEventListener('pointercancel', () => { drag = null; });
  dock.addEventListener('click', () => { if (dockMoved) { dockMoved = false; return; } setMenu(!menuOpen, false); });
  dock.addEventListener('keydown', e => { if (e.key === 'ArrowDown' && !menuOpen) { e.preventDefault(); setMenu(true, true); } });

  menu.addEventListener('click', e => {
    const row = e.target.closest('.bd-dm-row'); if (!row) return;
    if (row.dataset.k) toggle(row.dataset.k);
    else if (row.dataset.do === 'all') hideAll();
    else if (row.dataset.do === 'arrange') arrange(!arranging);
    else if (row.dataset.do === 'reset') reset();
  });
  menu.addEventListener('keydown', e => {
    const rows = [...menu.querySelectorAll('.bd-dm-row')], i = rows.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); rows[(i + (e.key === 'ArrowDown' ? 1 : -1) + rows.length) % rows.length].focus(); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); setMenu(false); dock.focus(); }
  });
  const outside = e => { if (menuOpen && !menu.contains(e.target) && !dock.contains(e.target)) setMenu(false); };
  document.addEventListener('pointerdown', outside, true);

  /* ---- the actions */
  function toggle(k) {
    S.off = S.off.includes(k) ? S.off.filter(x => x !== k) : S.off.concat(k);
    if (S.all) { S.all = false; S.off = KEYS.filter(x => x !== k); }     // switching one on while all are hidden shows just that one
    save(); apply();
  }
  function hideAll() {
    S.all = !S.all;
    if (S.all) arranging = false;
    save(); apply();
  }
  function arrange(on) {
    arranging = on;
    if (on && S.all) { S.all = false; save(); }
    apply();
  }
  function reset() { S = norm({}); arranging = false; save(); apply(); }

  /* ---- moving a panel: its grab area sits over it; the offset is CSS (relative left/top), so a redraw by Excalidraw can't lose it */
  function layerTick() {
    cancelAnimationFrame(raf);
    layer.hidden = !arranging;
    if (!arranging) { Object.values(grabs).forEach(g => { g.hidden = true; }); return; }
    const hr = host.getBoundingClientRect();
    PANELS.forEach(p => {
      const g = grabs[p.k]; if (!g) return;
      const el = panelEl(p);
      if (!el || isOff(p.k)) { g.hidden = true; return; }
      const r = el.getBoundingClientRect();
      if (r.width < 2 || r.height < 2) { g.hidden = true; return; }
      g.hidden = false;
      g.style.left = Math.round(r.left - hr.left - 3) + 'px'; g.style.top = Math.round(r.top - hr.top - 3) + 'px';
      g.style.width = Math.round(r.width + 6) + 'px'; g.style.height = Math.round(r.height + 6) + 'px';
    });
    raf = requestAnimationFrame(layerTick);                              // panels appear and resize as tools and selections change
  }

  /* the offset that keeps at least KEEP px of the panel inside the board */
  function clampTo(p, x, y) {
    const el = panelEl(p); if (!el) return [x, y];
    const cur = S.pos[p.k] || [0, 0], hr = host.getBoundingClientRect(), r = el.getBoundingClientRect();
    const bx = r.left - cur[0], by = r.top - cur[1];                     // where it would sit with no offset
    const minX = hr.left + KEEP - r.width - bx, maxX = hr.right - KEEP - bx;
    const minY = hr.top + KEEP - r.height - by, maxY = hr.bottom - KEEP - by;
    return [Math.round(Math.min(maxX, Math.max(minX, x))), Math.round(Math.min(maxY, Math.max(minY, y)))];
  }
  function moveTo(p, x, y) {
    const o = clampTo(p, x, y);
    if (o[0] === 0 && o[1] === 0) delete S.pos[p.k]; else S.pos[p.k] = o;
    host.style.setProperty('--bd-' + p.k + '-x', o[0] + 'px'); host.style.setProperty('--bd-' + p.k + '-y', o[1] + 'px');
  }
  layer.addEventListener('pointerdown', e => {
    const g = e.target.closest('.bd-arr'); if (!g || e.button !== 0) return;
    const p = PANELS.find(x => x.k === g.dataset.k), o = S.pos[p.k] || [0, 0];
    drag = { p, x: e.clientX, y: e.clientY, ox: o[0], oy: o[1] };
    g.setPointerCapture(e.pointerId); g.classList.add('bd-arr-on'); e.preventDefault();
  });
  layer.addEventListener('pointermove', e => { if (drag && drag.p) moveTo(drag.p, drag.ox + e.clientX - drag.x, drag.oy + e.clientY - drag.y); });
  const drop = () => { if (drag && drag.p) { layer.querySelectorAll('.bd-arr-on').forEach(g => g.classList.remove('bd-arr-on')); save(); } drag = null; };
  layer.addEventListener('pointerup', drop); layer.addEventListener('pointercancel', drop);
  layer.addEventListener('keydown', e => {
    const g = e.target.closest('.bd-arr'); if (!g) return;
    const d = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }[e.key];
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); arrange(false); dock.focus(); return; }
    if (!d) return;
    e.preventDefault(); e.stopPropagation();
    const p = PANELS.find(x => x.k === g.dataset.k), o = S.pos[p.k] || [0, 0], s = e.shiftKey ? STEP * 4 : STEP;
    moveTo(p, o[0] + d[0] * s, o[1] + d[1] * s); save();
  });

  /* ---- keyboard: Ctrl . hides and shows everything, from anywhere on the page */
  const onKey = e => {
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && (e.key === '.' || e.code === 'Period')) { e.preventDefault(); e.stopPropagation(); hideAll(); }
  };
  document.addEventListener('keydown', onKey, true);

  /* a smaller window can strand a moved panel: bring each back in reach, and keep the dock on screen */
  const ro = new ResizeObserver(() => {
    place();
    let moved = false;
    PANELS.forEach(p => { const o = S.pos[p.k]; if (!o || !panelEl(p)) return; const c = clampTo(p, o[0], o[1]); if (c[0] !== o[0] || c[1] !== o[1]) { moveTo(p, c[0], c[1]); moved = true; } });
    if (moved) save();
  });
  ro.observe(host);

  apply();

  return {
    apply,
    state: () => JSON.parse(JSON.stringify(S)),
    hideAll, toggle, arrange, reset,
    destroy() {
      cancelAnimationFrame(raf); ro.disconnect();
      document.removeEventListener('pointerdown', outside, true); document.removeEventListener('keydown', onKey, true);
      dock.remove(); menu.remove(); layer.remove();
      if (main) main.classList.remove('bd-all', 'bd-off-bar');
      host.classList.remove('bd-all', 'bd-arranging');
    }
  };
}
