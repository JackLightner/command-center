/* Page events (0.50): a quiet record of what you do in the page, for the Usage page. It changes nothing you see.
   - view: which page is on screen and for how long (counted only while the window is visible, focused and you've
     touched it in the last 10 minutes), sent when you leave the page or close the window.
   - board: Projects / campaign board changes (table/board/Gantt, sort, group, filters, Hide completed, search),
     found by comparing the board's own state (P, pMode) after each toolbar draw, so nothing is hooked into clicks.
   - search: each Ctrl K use: what you typed, what kind of result you picked (or none) and which one
     (its address, by Enter or a click), how many results, how long.
   - open: the comment drawer (openThread) and a field picker on a board (cpOpen).
   - undo: the Undo button on the toast (with the toast's words, quoted titles left out).
   - action: named buttons: the notebook page menu and formatting toolbar (and slash commands, which notebook.js
     reports through window.track), Growth Update, code cards, Admin.
   Events queue here and go to POST /api/ui-events every 10 s, when the tab hides and as it closes (keepalive).
   The kinds and their fields are fixed on the server (db.UI_EVENTS); a renamed control simply stops being counted.
*/
(function () {
  'use strict';
  var FLUSH_MS = 10000, IDLE_MS = 10 * 60000, BATCH = 200, KEEP = 1000;
  var Q = [], warned = false;
  function now() { return Date.now(); }
  function slug(v) {
    v = String(v == null ? '' : v).toLowerCase().replace(/[^a-z0-9_.-]+/g, '-').replace(/^-+|-+$/g, '').slice(0, 40);
    return /^[a-z0-9]/.test(v) ? v : null;
  }
  function viewOf(h) {                     // the page, never an id: #projects/K12 -> projects, #campaigns/3/tasks -> campaign/tasks
    var p = String(h || '').replace(/^#/, '').split('/'), a = (p[0] || 'board').toLowerCase(), v = a;
    if ((a === 'reporting' || a === 'admin') && p[1]) v = a + '/' + p[1];
    else if (a === 'tests' && p[1]) v = 'test';
    else if (a === 'campaigns' && p[1]) v = 'campaign' + (p[2] ? '/' + p[2] : '');
    v = v.toLowerCase().replace(/[^a-z0-9_/-]+/g, '-').slice(0, 60);
    return /^[a-z0-9][a-z0-9_/-]*$/.test(v) ? v : 'other';
  }

  /* ---------- the queue ---------- */
  function track(kind, detail) {
    var e = { kind: kind, view: cur.view, t: now() };
    for (var k in detail || {}) if (detail[k] != null) e[k] = detail[k];
    Q.push(e);
    if (Q.length > KEEP) Q.splice(0, Q.length - KEEP);
  }
  function flush() {
    if (!Q.length) return;
    var batch = Q.splice(0, BATCH), t = now();
    var out = batch.map(function (e) {
      var o = {}; for (var k in e) if (k !== 't') o[k] = e[k];
      o.ago_ms = Math.max(0, Math.min(86400000, t - e.t));
      return o;
    });
    try {
      fetch('/api/ui-events', { method: 'POST', keepalive: true, cache: 'no-store', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ events: out }) })
        .then(function (r) {
          if (!r.ok && !warned) { warned = true; r.json().then(function (j) { console.warn('track.js: page events refused:', j && j.error); }, function () { }); }
        }, function () { Q = batch.concat(Q).slice(-KEEP); });     // the server is away: try again next time
    } catch (err) { }
    if (Q.length) setTimeout(flush, 0);
  }
  setInterval(flush, FLUSH_MS);

  /* ---------- views: time on screen ---------- */
  var cur = { view: viewOf(location.hash), secs: 0 }, lastInput = now();
  ['pointerdown', 'keydown', 'wheel', 'pointermove'].forEach(function (ev) {
    addEventListener(ev, function () { lastInput = now(); }, { capture: true, passive: true });
  });
  setInterval(function () {
    if (document.visibilityState === 'visible' && document.hasFocus() && now() - lastInput < IDLE_MS) cur.secs++;
  }, 1000);
  function endView() {
    if (cur.secs >= 1) track('view', { seconds: cur.secs });
    cur.secs = 0;
  }
  addEventListener('hashchange', function () {
    var v = viewOf(location.hash);
    if (v === cur.view) return;
    endView(); cur.view = v;
  });
  addEventListener('pagehide', function () { endView(); flush(); });
  document.addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') flush(); });

  /* ---------- boards: compare the board's own state after each toolbar draw ---------- */
  var FILTERS = ['who', 'st', 'pr', 'lp', 'ch'], board = null;
  function boardNow() {
    var P = window.P; if (!P || typeof P !== 'object') return null;
    var s = {
      ctx: window.CMP_SCOPE ? 'campaign-' + window.CMP_SCOPE : 'projects',
      mode: window.pMode, sort: P.sort === 'none' ? 'none' : P.sort + (P.dir < 0 ? '-desc' : ''),
      group: P.group, hide_done: P.hideDone ? 'on' : 'off', search: P.q ? 'on' : 'off'
    };
    FILTERS.forEach(function (k) {
      var m = P[k] || {}; s[k] = Object.keys(m).filter(function (v) { return m[v]; }).length;
    });
    return s;
  }
  function boardDiff() {
    var s = boardNow(); if (!s) return;
    var was = board; board = s;
    if (!was || was.ctx !== s.ctx) return;            // a different board (or a campaign's own): that's its starting point
    var name = window.CMP_SCOPE ? 'campaign' : 'projects';
    ['mode', 'sort', 'group', 'hide_done', 'search'].forEach(function (k) {
      if (was[k] !== s[k]) track('board', { board: name, change: k, value: slug(s[k]) });
    });
    FILTERS.forEach(function (k) {
      if (was[k] !== s[k]) track('board', { board: name, change: 'filter', value: k + '-' + s[k] });
    });
  }
  function wrap(name, after) {
    if (typeof window[name] !== 'function') return;
    var orig = window[name];
    window[name] = function () { var r = orig.apply(this, arguments); try { after.apply(this, arguments); } catch (e) { } return r; };
  }
  wrap('renderToolbar', boardDiff);
  boardDiff();

  /* ---------- drawers and field pickers ---------- */
  function onWhat(id) {
    id = String(id || '');
    return /\.s\d/.test(id) ? 'subtask' : /^T-/.test(id) ? 'test' : /^K/.test(id) ? 'task' : 'other';
  }
  wrap('openThread', function (id) { track('open', { what: 'thread', on: onWhat(id) }); });
  wrap('cpOpen', function (cell, x, k) { track('open', { what: 'field', field: slug(k), on: onWhat(x && x.id) }); });

  /* ---------- Ctrl K ---------- */
  var srch = null;
  function pickType(go) {
    go = String(go || '');
    return /^#projects\//.test(go) ? 'task' : /^#tests\//.test(go) ? 'test' : /^#notebook\/./.test(go) ? 'note'
      : /^#campaigns\/./.test(go) ? 'campaign' : /^#(reporting|metric)/.test(go) ? 'report' : 'page';
  }
  function endSearch(go) {
    if (!srch) return;
    var s = srch, box = s.input.closest('.search');
    srch = null;
    track('search', {
      query: s.q || null, picked: go ? pickType(go) : 'none', target: go || null, seconds: Math.round((now() - s.t) / 1000),
      results: box ? box.querySelectorAll('.spop button[data-go]').length : 0
    });
  }
  document.addEventListener('focusin', function (e) {
    var i = e.target.closest && e.target.closest('.search input');
    if (i && !srch) srch = { t: now(), input: i, q: i.value || '' };
  }, true);
  document.addEventListener('input', function (e) { if (srch && e.target === srch.input) srch.q = srch.input.value; }, true);
  document.addEventListener('focusout', function (e) {
    if (!srch || e.target !== srch.input) return;
    var s = srch; setTimeout(function () { if (srch === s) endSearch(null); }, 300);
  }, true);
  document.addEventListener('keydown', function (e) {
    if (!srch || e.target !== srch.input || e.key !== 'Enter') return;
    var box = srch.input.closest('.search'), sel = box && (box.querySelector('.spop button[aria-selected="true"]') || box.querySelector('.spop button[data-go]'));
    if (sel) endSearch(sel.dataset.go);
  }, true);
  document.addEventListener('click', function (e) {          // a mouse pick: the input blurs first, so without this it reads as "none"
    var b = srch && e.target.closest && e.target.closest('.spop button[data-go]');
    if (b) endSearch(b.dataset.go);
  }, true);

  /* ---------- named buttons and Undo (capture: read before the page's own handlers redraw) ---------- */
  function act(area, name) { var a = slug(name); if (a) track('action', { area: area, action: a }); }
  function fmtName(b) {
    var d = b.dataset;
    return d.mark || (d.turn != null ? 'turn-' + d.turn : d.color != null ? 'color' : d.bg != null ? 'highlight'
      : d.ff != null ? 'font' : d.align != null ? 'align-' + d.align : d.linkApply != null ? 'link' : 'unlink');
  }
  document.addEventListener('click', function (e) {
    var t = e.target, b; if (!t || !t.closest) return;
    if ((b = t.closest('#toast .tundo'))) {
      var m = t.closest('#toast').querySelector('span');
      track('undo', { what: m ? m.textContent.replace(/[“"‘][^”"’]*[”"’]/g, '…').slice(0, 120) : null });
    } else if ((b = t.closest('.nb-tt [data-cbg]'))) {
      act('format', 'cell-' + (b.dataset.cbg ? b.dataset.scope : 'clear'));
    } else if ((b = t.closest('.nb-tb [data-mark], .nb-tb [data-turn], .nb-tb [data-color], .nb-tb [data-bg], .nb-tb [data-ff], .nb-tb [data-align], .nb-tb [data-link-apply], .nb-tb [data-link-remove]'))) {
      act('format', fmtName(b));
    } else if ((b = t.closest('#v-notebook [data-act]'))) act('notebook', b.dataset.act);
    else if ((b = t.closest('#v-weekly [data-gu]'))) act('growth', b.dataset.gu);
    else if ((b = t.closest('#v-wrapup [data-act]'))) act('wrapup', b.dataset.act);
    else if ((b = t.closest('.lo-sky [data-lo]'))) act('wrapup', 'liftoff-' + b.dataset.lo);
    else if ((b = t.closest('[data-cardact]'))) act('card', b.dataset.cardact);
    else if ((b = t.closest('#v-admin [data-adm]'))) act('admin', b.dataset.adm);
  }, true);

  window.track = track;                    // for modules (notebook.js slash commands): window.track(kind, detail)
  window.__track = { queue: function () { return Q.slice(); }, flush: flush, view: function () { return cur; }, viewOf: viewOf };
})();
