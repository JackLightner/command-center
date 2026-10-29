/* A campaign's shareable file: this stands in for the server. The page's own scripts (live.js, campaigns.js, notebook.js)
   run on data embedded in the file. Every read is answered from it, every write is refused, the day is the day it was
   taken, stored files come from the file itself, and nothing that would change data works (default-deny: only what
   ALLOW lists responds). app/snapshot.py puts the data in; test_web.py and test_snapshot_page.py check the guard. */
(function () {
  'use strict';
  var D = window.SNAPSHOT = JSON.parse(document.getElementById('snap-data').textContent);
  var FILES = {}; try { FILES = JSON.parse(document.getElementById('snap-files').textContent); } catch (e) { }
  var root = document.documentElement;
  root.classList.add('snap');
  window.__errors = []; window.__blocked = []; window.__unhandled = [];
  window.addEventListener('error', function (e) {
    var t = e.target;
    window.__errors.push(t && t !== window && t.tagName ? 'load ' + t.tagName + ' ' + String(t.src || t.href).slice(0, 80)
      : String(e.message) + ' @' + String(e.filename || '').split('/').pop() + ':' + e.lineno);
  }, true);
  window.addEventListener('unhandledrejection', function (e) { window.__errors.push('rejection: ' + String(e.reason && e.reason.message || e.reason)); });

  /* ---------------------------------------------------------------- storage: kept apart per snapshot, and optional */
  var NS = 'snap.' + D.campaign_id + '.' + D.exported_at + '.', mem = {};
  try { localStorage.getItem('x'); } catch (e) {                                      // blocked (a sandboxed host): keep it in memory
    Object.defineProperty(window, 'localStorage', { configurable: true, value: {
      getItem: function (k) { return Object.prototype.hasOwnProperty.call(mem, k) ? mem[k] : null; },
      setItem: function (k, v) { mem[k] = String(v); }, removeItem: function (k) { delete mem[k]; }, clear: function () { mem = {}; } } });
  }
  try {
    var SP = Storage.prototype, g0 = SP.getItem, s0 = SP.setItem, r0 = SP.removeItem;
    SP.getItem = function (k) { return g0.call(this, this === window.localStorage ? NS + k : k); };
    SP.setItem = function (k, v) { return s0.call(this, this === window.localStorage ? NS + k : k, v); };
    SP.removeItem = function (k) { return r0.call(this, this === window.localStorage ? NS + k : k); };
  } catch (e) { }

  /* ---------------------------------------------------------------- the server: reads from the data, writes refused */
  function resp(body, status) { return Promise.resolve(new Response(JSON.stringify(body), { status: status || 200, headers: { 'Content-Type': 'application/json' } })); }
  var CID = String(D.campaign_id);
  window.fetch = function (u, o) {
    var url = String(u), method = ((o && o.method) || 'GET').toUpperCase();
    if (url.indexOf('/api/') !== 0) return Promise.reject(new TypeError('This file does not use the network.'));
    var p = url.slice(4), q = p.indexOf('?'), path = q < 0 ? p : p.slice(0, q), m;
    if (method !== 'GET') { window.__blocked.push(method + ' ' + p); return resp({ error: 'This is a snapshot; nothing can be changed here.' }, 405); }
    if (path === '/bootstrap') return resp(D.bootstrap);
    if (path === '/calendar') return resp(D.calendar);
    if (path === '/settings') return resp({});
    if (path === '/notebook') return resp({ folders: [], notes: [] });
    if (path === '/campaigns/' + CID + '/notebook') return resp(D.notebook);
    if (path === '/campaigns/' + CID + '/comments') return resp(D.comments);
    if ((m = /^\/notes\/(\d+)$/.exec(path)) && D.notes[m[1]]) return resp(D.notes[m[1]]);
    if ((m = /^\/notes\/(\d+)\/backlinks$/.exec(path)) && D.backlinks[m[1]]) return resp(D.backlinks[m[1]]);
    if (path === '/notes/search') return resp([]);
    if (!/^\/(kpis|ai|breakdowns|top3)/.test(path)) window.__unhandled.push(p);      // the page's startup asks for reports it doesn't show
    return resp({ error: 'Not in this snapshot.' }, 404);
  };

  /* ---------------------------------------------------------------- stored files come out of the file */
  var URLS = {}, BY_URL = {}, FILE_URL = /^\/api\/files\/([0-9a-f]{64}\.[a-z]+)$/;
  function fileURL(name) {
    if (URLS[name]) return URLS[name];
    var b64 = FILES[name]; if (!b64) return null;
    var bin = atob(b64), u8 = new Uint8Array(bin.length), i, meta = (D.files || []).filter(function (f) { return f.name === name; })[0];
    for (i = 0; i < bin.length; i++) u8[i] = bin.charCodeAt(i);
    URLS[name] = URL.createObjectURL(new Blob([u8], { type: meta ? meta.mime : 'application/octet-stream' }));
    if (meta) BY_URL[URLS[name]] = meta;
    return URLS[name];
  }
  /* what looks like a control but does nothing is taken out of the tab order, so the keyboard only stops where something happens */
  var INERT = '[data-km], .tt, .stp, .ed:not([data-ed="com"]), .nb-icon';
  function tidy(n) { if (n.matches(INERT)) { n.setAttribute('tabindex', '-1'); n.removeAttribute('title'); } }
  function swap(n) {
    if (n.nodeType === 1) tidy(n);
    if (n.nodeType !== 1) return;
    var attr = n.tagName === 'IMG' ? 'src' : n.tagName === 'A' ? 'href' : '', m = attr && FILE_URL.exec(n.getAttribute(attr) || '');
    if (m) n.setAttribute(attr, fileURL(m[1]) || '#');
  }
  new MutationObserver(function (list) {
    list.forEach(function (r) {
      if (r.type === 'attributes') { swap(r.target); return; }
      r.addedNodes.forEach(function (n) { if (n.nodeType === 1) { swap(n); n.querySelectorAll('img[src^="/api/files/"],a[href^="/api/files/"]').forEach(swap); n.querySelectorAll(INERT).forEach(tidy); } });
    });
  }).observe(document, { subtree: true, childList: true, attributes: true, attributeFilter: ['src', 'href'] });

  /* ---------------------------------------------------------------- a picture opens in the page, a PDF in a tab (or downloads) */
  /* A new tab works from a file on disk, but a site that frames the file may not allow one: a picture never needs it. */
  var lb = null, lbFrom = null;
  function closeLb() { if (lb) { lb.remove(); lb = null; if (lbFrom && lbFrom.isConnected) lbFrom.focus({ preventScroll: true }); } }
  function openLb(src, from) {
    closeLb(); lbFrom = from;
    lb = document.createElement('div'); lb.className = 'snap-lb'; lb.setAttribute('role', 'dialog'); lb.setAttribute('aria-label', 'Picture'); lb.tabIndex = -1;
    var im = new Image(); im.alt = ''; im.src = src; lb.appendChild(im);
    var x = document.createElement('button'); x.className = 'snap-lb-x'; x.setAttribute('aria-label', 'Close'); x.textContent = '×'; lb.appendChild(x);
    lb.addEventListener('click', closeLb);
    document.body.appendChild(lb); lb.focus();
  }
  document.addEventListener('click', function (e) {
    var t = e.target; if (!t.closest) return;
    var pic = t.closest('.nb-editor img[src^="blob:"]'); if (pic) { openLb(pic.getAttribute('src'), pic); return; }
    var a = t.closest('a[href^="blob:"]'), meta = a && BY_URL[a.getAttribute('href')]; if (!meta) return;
    if (/^image\//.test(meta.mime)) { e.preventDefault(); openLb(a.getAttribute('href'), a); return; }
    if (meta.mime === 'application/pdf') {
      e.preventDefault();
      if (!window.open(a.getAttribute('href'), '_blank')) {                       // no new tab allowed: save it instead
        var d = document.createElement('a'); d.href = a.getAttribute('href'); d.download = meta.original_name || 'file.pdf'; document.body.appendChild(d); d.click(); d.remove();
      }
    }
  });

  /* ---------------------------------------------------------------- where you are: this campaign, nothing else */
  var HOME = '#campaigns/' + CID;
  function stay() { var h = location.hash; if (h !== HOME && h.indexOf(HOME + '/') !== 0) location.replace(HOME); }
  stay(); window.addEventListener('hashchange', stay);
  document.addEventListener('DOMContentLoaded', function () { document.title = D.title || document.title; });
  var gbar = document.getElementById('gbar');
  if (gbar) { var chip = document.createElement('span'); chip.className = 'snap-chip'; chip.textContent = 'As of ' + D.label; chip.title = D.exported_at; gbar.appendChild(chip); }

  /* ---------------------------------------------------------------- default-deny: only these respond */
  var INTERACTIVE = 'a[href],button,input,select,textarea,summary,label,[role=button],[role=option],[role=tab],[role=treeitem],[role=menuitem],[role=checkbox],[role=switch],[tabindex],[contenteditable],[data-ed],[data-act],[draggable=true]';
  var ALLOW = [                                                    // the control itself must match
    '[data-tab]', '[data-go-tab]', '[data-task]', '[data-act^="cal-"]', '[data-act^="day-"]', '.cmp-det > summary',
    '.mg-h', '.exp', '.hidnote', '.col-hid', 'a.drill', '[data-ed="com"]',
    '.thread .th-x', '.thread .lk a',
    '#ptb .tbw > .dBtn:not(.primary)', '#tbSearchBtn', '#tbSearch', '#ptb [data-pv]', '#ptb [data-who]', '#ptb [data-f]', '#ptb [data-hd]',
    '#ptb [data-sort]', '#ptb [data-dir]', '#ptb [data-hide]', '#ptb [data-group]',
    '.nb-row', '.nb-tw', '.nb-rl', '.nb-crumbs a', '.nb-refs a'
  ].join(',');
  var ALLOW_IN = '.nb-editor, .nb-refs, .snap-lb';                           // everything inside is reading (the editor is switched off)
  var TYPING = '#tbSearch';                                        // the only field you can type in
  function open(t) {
    if (!(t instanceof Element)) return true;
    var it = t.closest(INTERACTIVE);
    return !it || it.matches(ALLOW) || !!it.closest(ALLOW_IN);
  }
  function typing(t) { return t instanceof Element && t.matches(TYPING); }
  function shut(e) { e.stopImmediatePropagation(); if (e.cancelable && !/^(pointer|mouse|dbl)/.test(e.type)) e.preventDefault(); }
  ['click', 'auxclick', 'dblclick', 'pointerdown', 'mousedown', 'mouseup', 'contextmenu', 'dragstart'].forEach(function (k) {
    window.addEventListener(k, function (e) { if (!open(e.target) || k === 'dblclick' || k === 'auxclick') shut(e); }, true);
  });
  ['input', 'beforeinput', 'change', 'cut', 'paste'].forEach(function (k) {
    window.addEventListener(k, function (e) { if (!typing(e.target)) shut(e); }, true);
  });
  ['dragenter', 'dragover', 'drop', 'submit'].forEach(function (k) { window.addEventListener(k, shut, true); });     // no dropped file ever opens or attaches
  window.addEventListener('keydown', function (e) {
    var t = e.target, k = e.key, mod = e.ctrlKey || e.metaKey;
    if (k === 'Escape' && lb) { closeLb(); e.stopImmediatePropagation(); e.preventDefault(); return; }       // the picture first, then the drawer behind it
    if (typing(t)) return;
    if (!open(t) || k === 'F2' || k === 'Delete' || k === 'Backspace' || (mod && /^(k|d|\/|ArrowUp|ArrowDown)$/i.test(k)) || (e.shiftKey && k === 'F10')) shut(e);
  }, true);
  window.__snapshot = { open: open, typing: typing, allow: ALLOW, fileURL: fileURL };
})();
