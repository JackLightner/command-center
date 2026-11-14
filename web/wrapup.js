/* wrapup.js: the Wrap-up screen, the Top 3 picker, and the small additions to Today
   (a gentle end-of-day prompt, last night's note, "Choose your top 3").

   It loads after live.js and talks to the same backend. Nothing here is a modal: the picker opens
   inline, in place. The Wrap-up screen saves your note and your picks as you go; ticking tasks
   done and stamping the end of your day happen only when you press "Finish the day". */
(function () {
  'use strict';
  var L = window.__live;
  if (!L || typeof TASKS === 'undefined') return;
  var S = L.state, api = L.api, MAX = 3;

  /* ============================================================ helpers */
  function el(html) { var t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; }
  function fmtTime(ts) {                                            // "2026-10-12 17:05:00" -> "5:05 PM"
    if (!ts) return '—';
    var h = +ts.slice(11, 13), m = ts.slice(14, 16);
    return ((h + 11) % 12 + 1) + ':' + m + ' ' + (h < 12 ? 'AM' : 'PM');
  }
  function fmtHM(hm) { return fmtTime('0000-00-00 ' + hm + ':00'); }   // "17:00" -> "5:00 PM"
  function fmtMin(m) { return m >= 60 ? Math.floor(m / 60) + 'h ' + (m % 60 ? m % 60 + 'm' : '') : m + 'm'; }
  function today() { return window.TODAY || L.isoOf(new Date()); }
  function dayName(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'long' }); }
  function longDate(iso) { return new Date(iso + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }); }
  function taskBySid(sid) { for (var i = 0; i < TASKS.length; i++) if (TASKS[i]._sid === sid) return TASKS[i]; return null; }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many || one + 's'); }
  function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }
  function icon(name, cls) { return '<svg class="ic' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="#i-' + name + '"/></svg>'; }
  function announce(root, msg) { var r = root.querySelector('.sr[aria-live]'); if (r) r.textContent = msg; }

  /* =========================================================== the picker
     One component, used on the Wrap-up screen (for the next working day) and inline on Today.
     Ids are the server's task ids. It never saves anything itself: it reports changes.
     The suggestions come in pages of PS, Campaigns first; `board: true` draws the three slots as a departures board. */
  var PS = 5;
  function makePicker(root, o) {
    var P = { picks: (o.picks || []).slice(), cands: o.cands || [], q: '', pg: 0, cur: 0, fresh: null, shown: [], board: !!o.board,
      title: o.title || '', onChange: o.onChange || function () { }, label: o.label || 'Top 3', create: !!o.create, making: false,
      onError: o.onError || function () { } };
    root.classList.add('wr-pick');
    if (P.board) root.classList.add('is-board');
    root.innerHTML =
      '<div class="wr-desk"><div class="wr-panel">' +
      (P.board ? '<div class="wr-bh" aria-hidden="true"><span>Slot</span><span>' + esc(P.title) + '</span><span>Project</span><span>Due</span><span></span></div>' : '') +
      '<ol class="wr-slots" aria-label="' + esc(P.label) + '"></ol>' +
      '<p class="wr-full" hidden>Top 3 is full. Remove one to swap it for another.</p></div>' +
      '<div class="wr-sugg">' +
      '<label class="wr-find">' + icon('search') + '<input type="search" placeholder="Find a task" autocomplete="off" aria-label="Find a task"></label>' +
      '<div class="wr-groups"></div>' +
      '<ul class="wr-list wr-results" role="list" hidden></ul></div></div><div class="sr" aria-live="polite"></div>';
    var slots = root.querySelector('.wr-slots'), full = root.querySelector('.wr-full'), sugg = root.querySelector('.wr-sugg'),
      suggList = sugg.querySelector('.wr-groups'), input = root.querySelector('input'), results = root.querySelector('.wr-results');

    function info(id) {
      var c = P.cands.filter(function (x) { return x.id === id; })[0];
      var t = taskBySid(id), due = c ? c.due_date : (t && t.due && t.due !== '—' && window.md2iso ? window.md2iso(t.due) : '');
      return { id: id, title: c ? c.title : t ? t.t : 'Task ' + id, cats: c ? c.channels : t ? t.ch : [], proj: c ? c.project : t ? t.proj : '',
        camp: c ? !!c.campaign_id : !!(t && t.cid), pr: c ? c.priority : t ? t.pr : '', due: due || '', rev: c ? !!c.revenue_linked : !!(t && t.link) };
    }
    function dueCell(iso) {                                           // mm/dd/yyyy; orange when it is due today or already late
      if (!iso) return '<span class="wr-due"></span>';
      var diff = Math.round((new Date(iso + 'T12:00:00') - new Date(today() + 'T12:00:00')) / 864e5);
      return '<span class="wr-due' + (diff <= 0 ? ' is-hot' : '') + '">' + iso.slice(5, 7) + '/' + iso.slice(8, 10) + '/' + iso.slice(0, 4) + '</span>';
    }
    function priCell(pr) {
      var n = { High: 3, Medium: 2, Low: 1 }[pr] || 0;
      if (!n) return '<span class="wr-pri"></span>';
      return '<span class="wr-pri" role="img" aria-label="' + esc(pr) + ' priority"><i class="on"></i><i' + (n > 1 ? ' class="on"' : '') + '></i><i' + (n > 2 ? ' class="on"' : '') + '></i></span>';
    }
    function addRow(i, n) {
      return '<li class="wr-row' + (n === P.cur ? ' is-cur' : '') + '"><div class="wr-t">' + esc(i.title) + '</div>' +
        (i.rev ? '<span class="wr-rev" role="img" aria-label="Tied to revenue"></span>' : '<span class="wr-rev"></span>') +
        dueCell(i.due) + priCell(i.pr) +
        '<button class="btn sm wr-add" data-act="add" data-id="' + i.id + '" aria-label="Add ' + esc(i.title) + ' to ' + esc(P.label) + '"' +
        (P.picks.length >= MAX ? ' disabled' : '') + '>' + icon('plus') + '</button></li>';
    }
    function drawSlots() {
      var out = '', next = true;
      for (var n = 0; n < MAX; n++) {
        var id = P.picks[n];
        if (id == null) {
          out += P.board
            ? '<li class="wr-slot wr-brow empty"><span class="wr-gate" aria-hidden="true">' + (n + 1) + '</span><span class="wr-t">– – – – – –</span><span></span><span></span><span></span></li>'
            : '<li class="wr-slot empty' + (next ? ' next' : '') + '"><span class="wr-rank" aria-hidden="true">' + (n + 1) + '</span><span></span><span></span></li>';
          next = false; continue;
        }
        var i = info(id), t = esc(i.title);
        var ctl = '<span class="wr-ctl"><button class="btn ghost up" data-act="up" data-id="' + id + '" aria-label="Move ' + t + ' up"' + (n === 0 ? ' disabled' : '') + '>' + icon('chev') + '</button>' +
          '<button class="btn ghost down" data-act="down" data-id="' + id + '" aria-label="Move ' + t + ' down"' + (n === P.picks.length - 1 ? ' disabled' : '') + '>' + icon('chev') + '</button>' +
          '<button class="btn ghost" data-act="remove" data-id="' + id + '" aria-label="Remove ' + t + '">' + icon('x') + '</button></span>';
        out += P.board
          ? '<li class="wr-slot wr-brow' + (P.fresh === id ? ' wr-flip' : '') + '"><span class="wr-gate" aria-hidden="true">' + (n + 1) + '</span><div class="wr-t">' + t + '</div>' +
            '<span class="wr-bc">' + esc(i.proj || '') + '</span>' + dueCell(i.due) + ctl + '</li>'
          : '<li class="wr-slot"><span class="wr-rank" aria-hidden="true">' + (n + 1) + '</span><div><div class="wr-t">' + t + '</div>' +
            (i.due || i.pr ? '<div class="wr-sm">' + dueCell(i.due) + priCell(i.pr) + '</div>' : '') + '</div>' + ctl + '</li>';
      }
      slots.innerHTML = out;
      full.hidden = P.picks.length < MAX;
    }
    function flat() {                                                 // every open suggestion in order: Campaigns first, then each channel best-scored first
      var groups = [], by = {};
      P.cands.filter(function (c) { return P.picks.indexOf(c.id) < 0; }).forEach(function (c) {
        var i = info(c.id), name = c.campaign_id ? 'Campaigns' : ((i.cats || []).filter(Boolean).join(', ') || 'No channel');
        if (!by[name]) { by[name] = { name: name, ids: [] }; groups.push(by[name]); }
        by[name].ids.push(c.id);
      });
      function pin(g) { return g.name === 'Campaigns' ? 0 : /\bCampaigns\b/.test(g.name) ? 1 : 2; }
      var out = [];
      groups.map(function (g, n) { return { g: g, n: n }; }).sort(function (a, b) { return pin(a.g) - pin(b.g) || a.n - b.n; })
        .forEach(function (x) { x.g.ids.forEach(function (id) { out.push({ group: x.g.name, id: id }); }); });
      return out;
    }
    function pager(pages) {
      if (pages < 2) return '<span></span>';
      return '<span class="wr-pg"><button class="btn ghost wr-car" data-act="pg-prev" aria-label="Previous tasks"' + (P.pg === 0 ? ' disabled' : '') + '>' + icon('chev') + '</button>' +
        '<button class="btn ghost wr-car" data-act="pg-next" aria-label="More tasks"' + (P.pg >= pages - 1 ? ' disabled' : '') + '>' + icon('chev') + '</button></span>';
    }
    function drawSugg() {
      var all = flat(), pages = Math.max(1, Math.ceil(all.length / PS));
      if (P.pg > pages - 1) P.pg = pages - 1;
      var page = all.slice(P.pg * PS, P.pg * PS + PS), html = '', last = null;
      if (!P.q.trim()) { P.shown = page.map(function (r) { return r.id; }); if (P.cur > P.shown.length - 1) P.cur = Math.max(0, P.shown.length - 1); }
      suggList.hidden = !all.length || !!P.q.trim();
      page.forEach(function (r, n) {
        if (r.group !== last) {                                       // the column names and the pager sit on the page's first heading line
          if (last !== null) html += '</ul></section>';
          html += '<section class="wr-group"><div class="wr-ghead"><h3 class="wr-sub">' + esc(r.group) + '</h3>' +
            (n === 0 ? '<span aria-hidden="true">Revenue</span><span aria-hidden="true">Due</span><span aria-hidden="true">Priority</span>' + pager(pages) : '') +
            '</div><ul class="wr-list" role="list">';
          last = r.group;
        }
        html += addRow(info(r.id), n);
      });
      suggList.innerHTML = html + (last !== null ? '</ul></section>' : '');
    }
    function drawResults() {
      var q = P.q.trim().toLowerCase();
      results.hidden = !q;
      if (!q) { results.innerHTML = ''; return; }
      var hits = TASKS.filter(function (x) { return x._sid && x.col !== 4 && P.picks.indexOf(x._sid) < 0 && (x.t + ' ' + (x.proj || '')).toLowerCase().indexOf(q) >= 0; }).slice(0, 6);
      P.shown = hits.map(function (x) { return x._sid; });
      if (P.cur > P.shown.length - 1) P.cur = Math.max(0, P.shown.length - 1);
      if (P.create) P.shown.push('new');
      if (P.cur > P.shown.length - 1) P.cur = Math.max(0, P.shown.length - 1);
      results.innerHTML = hits.map(function (x, n) { return addRow(info(x._sid), n); }).join('') +
        (P.create ? newRow(P.q.trim(), hits.length) : hits.length ? '' : '<li class="wr-empty">No open task matches that.</li>');
    }
    function newRow(text, n) {                                        // the last result: make the task you typed and put it on the board
      var p = window.parseTask ? window.parseTask(text) : { t: text }, t = p.t || text;
      return '<li class="wr-row wr-new' + (n === P.cur ? ' is-cur' : '') + '"><div class="wr-t">' + icon('plus', 'wr-ni') +
        '<span>New task <b>' + esc(t) + '</b></span></div>' +
        '<button class="btn sm wr-add" data-act="new" aria-label="Create the task ' + esc(t) + (P.picks.length < MAX ? ' and add it to ' + esc(P.label) : '') + '"' +
        (P.making ? ' disabled' : '') + '>' + (P.making ? '…' : icon('plus')) + '</button></li>';
    }
    function create() {                                               // POST at once: the slots hold server ids, so the task needs one now
      var text = P.q.trim(); if (!text || P.making) return;
      var p = window.parseTask ? window.parseTask(text) : { t: text }, b = { title: p.t || text };
      if (/@(GL[1-4]|DL1|OL1)\b/i.test(text)) b.loop = p.l;                // only what you typed; the rest stays the server's default
      var tags = (text.match(/#[\w-]+/g) || []).map(function (g) { return g.slice(1).toLowerCase().replace('-', ''); });
      if (p.ch && p.ch.some(function (c) { return tags.indexOf(c.toLowerCase().replace(' ', '')) >= 0; })) b.channels = p.ch;
      P.making = true; drawResults(); P.onError('');
      api('POST', '/tasks', b).then(function (t) {
        P.making = false;
        P.cands.unshift({ id: t.id, title: t.title, channels: t.channels || [], project: t.project || '', campaign_id: t.campaign_id || null,
          priority: t.priority || '', due_date: t.due_date || '', revenue_linked: !!t.revenue_linked });
        input.value = ''; P.q = ''; P.cur = 0; P.pg = 0;
        if (P.picks.length < MAX) add(t.id); else { refresh(); announce(root, 'Created ' + t.title + '. Top 3 is full, so it is first in the list.'); }
        input.focus();
        L.pull(true).catch(function () { });                          // Projects and Today pick it up behind the scene
      }, function (e) { P.making = false; drawResults(); P.onError(plainErr(e, 'The new task')); });
    }
    function drawAll() { drawSlots(); drawSugg(); drawResults(); }
    function refresh() { drawSugg(); drawResults(); }                 // typing swaps the suggestions for matches in the same place
    function change(msg) { drawAll(); announce(root, msg + ' ' + P.picks.length + ' of ' + MAX + ' chosen.'); P.onChange(P.picks.slice()); }
    function add(id) {
      if (P.picks.length >= MAX || P.picks.indexOf(id) >= 0) return;
      P.picks.push(id); P.fresh = id; P.cur = 0; change('Added ' + info(id).title + '.');
    }
    function page(by) {
      P.pg = Math.max(0, P.pg + by); P.cur = 0; drawSugg();
      var b = root.querySelector('[data-act="' + (by < 0 ? 'pg-prev' : 'pg-next') + '"]:not([disabled])') || root.querySelector('.wr-car:not([disabled])');
      if (b) b.focus();
    }

    root.addEventListener('click', function (e) {
      var b = e.target.closest('[data-act]'); if (!b || b.disabled) return;
      var id = +b.dataset.id, i = P.picks.indexOf(id), act = b.dataset.act;
      if (act === 'new') create();
      else if (act === 'add') { add(id); if (input.value) { input.value = ''; P.q = ''; refresh(); } }
      else if (act === 'pg-prev') page(-1);
      else if (act === 'pg-next') page(1);
      else if (act === 'remove' && i >= 0) { P.picks.splice(i, 1); change('Removed.'); }
      else if (act === 'up' && i > 0) { P.picks.splice(i - 1, 0, P.picks.splice(i, 1)[0]); change('Moved up.'); focusCtl(id, 'up'); }
      else if (act === 'down' && i >= 0 && i < P.picks.length - 1) { P.picks.splice(i + 1, 0, P.picks.splice(i, 1)[0]); change('Moved down.'); focusCtl(id, 'down'); }
    });
    function focusCtl(id, which) {                                    // keep the keyboard on the control you just used
      var b = slots.querySelector('[data-id="' + id + '"].' + which);
      if (b && !b.disabled) b.focus(); else { b = slots.querySelector('[data-id="' + id + '"][data-act="remove"]'); if (b) b.focus(); }
    }
    input.addEventListener('input', function () { P.q = input.value; P.cur = 0; refresh(); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && input.value) { e.stopPropagation(); input.value = ''; P.q = ''; P.cur = 0; refresh(); }   // first Esc clears the search; with it empty, Esc closes the panel as elsewhere
      else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        var down = e.key === 'ArrowDown', all = flat(), pages = Math.max(1, Math.ceil(all.length / PS));
        if (down && P.cur < P.shown.length - 1) P.cur++;
        else if (down && !P.q.trim() && P.pg < pages - 1) { P.pg++; P.cur = 0; }
        else if (!down && P.cur > 0) P.cur--;
        else if (!down && !P.q.trim() && P.pg > 0) { P.pg--; P.cur = PS - 1; }
        refresh();
      }
      else if (e.key === 'Enter') { e.preventDefault(); var id = P.shown[P.cur]; if (id === 'new') create(); else if (id != null && P.picks.length < MAX) { add(id); input.value = ''; P.q = ''; P.cur = 0; refresh(); } }
    });
    drawAll();
    return {
      picks: function () { return P.picks.slice(); },
      set: function (ids, cands) { P.picks = ids.slice(0, MAX); if (cands) P.cands = cands; drawAll(); },
      useSuggestions: function () { P.picks = P.cands.slice(0, MAX).map(function (c) { return c.id; }); change('Used the suggestions.'); }
    };
  }

  /* ======================================================== wrap-up screen
     Two steps, then liftoff. Pre-Flight Checks = pick the next working day's top 3 (saved as you go).
     Taxi For Liftoff = what departed today, a note, Finish the day. Finishing plays liftoff.js, once, the first time. */
  var W = { facts: null, picker: null, saveT: null, planT: null, busy: false, step: 1, picks: [], note: '', sealing: false,
    lifting: false, enter: false, t2: 0, timers: [] };
  var view;

  function mountView() {
    if (document.getElementById('v-wrapup')) return;
    view = el('<section class="view" id="v-wrapup" data-view="wrapup" aria-label="Wrap up"></section>');
    document.getElementById('main').appendChild(view);
    var nav = document.getElementById('nav'), today = nav.querySelector('a[href="#today"]');
    var a = el('<a href="#wrapup">' + icon('clock') + 'Wrap up</a>');
    var wk = nav.querySelector('a[href="#weekly"]');                    // sits right below Weekly update
    nav.insertBefore(a, wk ? wk.nextSibling : null);
    view.addEventListener('click', onViewClick);
    view.addEventListener('input', onViewInput);
  }

  function loadFacts() {
    return api('GET', '/wrapup/facts').then(function (f) { W.facts = f; return f; });
  }
  function reduced() { return !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); }
  function clearTimers() { W.timers.forEach(clearTimeout); W.timers = []; }
  function later(fn, ms) { W.timers.push(setTimeout(fn, ms)); }
  function hms(s) { s = Math.max(0, Math.round(s || 0)); return [Math.floor(s / 3600), Math.floor(s % 3600 / 60), s % 60].map(function (n) { return ('0' + n).slice(-2); }).join(':'); }
  function isFinished() { return !!(W.facts && W.facts.wrapup && W.facts.wrapup.finished_at); }

  /* ---- the step bar: Pre-Flight Checks, Taxi For Liftoff, Liftoff. Its fills are real progress (picks, then departures). ---- */
  function trk(cls, label, max, now, frac) {
    var ticks = max === 3 ? [1, 2, 3].map(function (n) { return '<b class="wr-tk' + (now >= n ? ' on' : '') + '" style="left:' + (n * 33.333) + '%"></b>'; }).join('') : '';
    return '<span class="wr-trk ' + cls + (frac <= 0 ? ' idle' : '') + (frac >= 1 ? ' fullp' : '') + (max === 3 && now >= 3 ? ' full' : '') + '" role="progressbar" aria-label="' + label +
      '" aria-valuemin="0" aria-valuemax="' + max + '" aria-valuenow="' + now + '"><i class="wr-fill" style="transform:scaleX(' + frac + ')"></i><i class="wr-head" style="left:' + (frac * 100) + '%"></i>' + ticks + '</span>';
  }
  function barHTML() {
    var f = W.facts, fin = isFinished(), n = W.picks.length, s2 = W.step === 2;
    var gated = !n && f.candidates.length > 0, nd = f.next_day_label;
    var t2 = fin ? 1 : s2 ? W.t2 : 0, done3 = fin && !W.lifting;
    return '<div class="wr-bar" id="wuBar">' +
      '<button class="wr-step' + (s2 || fin ? ' done' : ' on') + '" data-act="step1"><b>' + (s2 || fin ? icon('check') : '1') + '</b>Pre-Flight Checks</button>' +
      trk('', esc(nd) + "'s top 3", 3, s2 || fin ? 3 : n, s2 || fin ? 1 : n / 3) +
      '<button class="wr-step' + (s2 && !fin ? ' on' : '') + (fin ? ' done' : '') + '" data-act="step2"' + (gated && !s2 ? ' disabled' : '') + '><b>' + (fin ? icon('check') : '2') + '</b>Taxi For Liftoff</button>' +
      trk('wr-short', 'Tasks departed', f.completed.tasks.length || 1, Math.round(t2 * (f.completed.tasks.length || 1)), t2) +
      '<span class="wr-step' + (fin && W.lifting ? ' on' : '') + (done3 ? ' done' : '') + '"><b>' + (done3 ? icon('check') : '3') + '</b>Liftoff</span></div>';
  }
  function refreshBar() { var b = view.querySelector('#wuBar'); if (b) b.outerHTML = barHTML(); }

  function fmtShort(ts) { return fmtTime(ts); }
  function doneRows(f) {                                              // [time, title, project, focus time] per row, so long days can be capped
    var out = [];
    f.completed.tasks.forEach(function (t) { out.push([fmtShort(t.completed_at), t.title, t.project || '—', hms(t.focus_seconds)]); });
    f.completed.subtasks.forEach(function (s) { out.push([fmtShort(s.completed_at), s.title, 'Step of ' + s.parent_title, '—']); });
    f.completed.tests_closed.forEach(function (t) { out.push([fmtShort(t.closed_at), t.title, 'Test ' + t.status, '—']); });
    f.completed.tests_started.forEach(function (t) { out.push(['—', t.title, 'Test started', '—']); });
    return out;
  }
  var CAP = 8;                                                       // rows shown before "Show N more"

  /* plain recovery wording; the server's own messages are already written for people */
  function plainErr(e, what) {
    if (e && e.network) return "Can't reach the app right now. " + what + " isn't saved yet; try again in a moment.";
    return (e && e.message) || ("Couldn't save " + what.toLowerCase() + '. Try again.');
  }

  function step1HTML(f) {
    return '<div class="wr-flow wr-one"><div class="wr-main"><div id="wuPicker"></div>' +
      '<p class="wr-err" id="wuPickErr" role="alert" hidden></p></div>' +
      '<div class="wr-side"><button class="btn primary wr-next" id="wuNext" data-act="step2"' + (!W.picks.length && f.candidates.length ? ' disabled' : '') + '>Next: Taxi For Liftoff</button></div></div>';
  }

  function step2HTML(f) {
    var fin = isFinished(), rows = doneRows(f), nd = f.next_day_label, anim = W.enter && !reduced();
    var shown = W.showAllDone ? rows : rows.slice(0, CAP), n = f.completed.tasks.length;
    var board = '';
    if (rows.length) {
      board = '<div class="wr-bd"><div class="wr-bh wr-bhd" aria-hidden="true"><span>Time</span><span>Task</span><span>Project</span><span>Focus Time</span></div>' +
        '<ul class="wr-bl" role="list">' + shown.map(function (r, i) {
          return '<li class="wr-br' + (anim ? ' wr-flip' : '') + '"' + (anim ? ' style="animation-delay:' + Math.min(i * 0.3, 2.4).toFixed(2) + 's"' : '') + '><span class="wr-dim">' + esc(r[0]) + '</span><span class="wr-c">' +
            esc(r[1]) + '</span><span class="wr-c wr-dim">' + esc(r[2]) + '</span><span>' + esc(r[3]) + '</span></li>';
        }).join('') +
        (rows.length > shown.length ? '<li><button class="wr-more" data-act="moredone">Show ' + (rows.length - shown.length) + ' more</button></li>' : '') + '</ul></div>';
    } else {
      board = '<p class="wr-empty">Nothing marked done yet today.</p>';
    }
    var mon = '<div class="wr-bd wr-mini"><div class="wr-bh wr-bhd" aria-hidden="true"><span>Slot</span><span>' + esc(nd) + '</span><span></span></div><ul class="wr-bl" role="list">' +
      (W.picks.length ? W.picks.map(function (id, i) { return '<li class="wr-br"><span class="wr-gate" aria-hidden="true">' + (i + 1) + '</span><span class="wr-c">' + esc(planTitle(id)) + '</span><span></span></li>'; }).join('')
        : '<li class="wr-br"><span class="wr-dim">No top 3 chosen</span></li>') + '</ul></div>';
    var note = W.sealing
      ? '<div class="wr-bd wr-sealed"><div class="wr-notebd wr-flip">' + esc(W.note) + '</div><div class="wr-br wr-end wr-flip" style="animation-delay:.4s"><span>DAY CLOSED</span><span>' + esc(fmtTime(nowStamp())) + '</span></div></div>'
      : '<textarea class="wr-note" id="wuNote" aria-labelledby="wuHNote" placeholder="Where you left off, what to check first">' + esc(W.note) + '</textarea>';
    return '<div class="wr-flow"><div class="wr-main">' +
      (rows.length ? '<div class="wr-count"><span class="wr-big" id="wuCount">' + (anim ? 0 : n) + '</span><span class="wr-bigl">' + (n === 1 ? 'task departing' : 'tasks departing') + '</span></div>' : '') +
      board + '</div><div class="wr-side">' + mon +
      '<div class="wr-noteblk"><p class="wr-lab" id="wuHNote">Note for ' + esc(nd) + '</p>' + note + '<div class="wr-saved" id="wuSaved" aria-live="polite"></div></div>' +
      '<button class="btn primary wr-fin" id="wuFinish" data-act="finish"' + (W.busy ? ' disabled' : '') + '>' + (W.busy ? 'Saving…' : fin ? 'Save changes' : 'Finish the day') + '</button>' +
      '<p class="wr-err" id="wuErr" role="alert" hidden></p></div></div>';
  }
  function nowStamp() { var d = new Date(); function p(n) { return ('0' + n).slice(-2); } return '0000-00-00 ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':00'; }
  function planTitle(id) { var c = W.facts.candidates.filter(function (x) { return x.id === id; })[0], p = (W.facts.next_plan || []).filter(function (x) { return x.task_id === id; })[0], t = taskBySid(id); return c ? c.title : p ? p.title : t ? t.t : 'Task ' + id; }

  function render(focus) {
    var f = W.facts;
    clearTimers();
    view.innerHTML =
      (S.weekly && S.weekly.ready ? '<div class="wr-nudge" role="status">' + icon('chart', 'lead') +
        '<span class="grow">This week\'s Growth Update hasn\'t been exported yet.</span><a class="btn sm" href="#weekly">Open it</a></div>' : '') +
      barHTML() + '<h1 class="sr" tabindex="-1">Wrap up, ' + esc(longDate(f.day)) + '</h1>' + (W.step === 1 ? step1HTML(f) : step2HTML(f));
    if (W.step === 1) {
      W.picker = makePicker(view.querySelector('#wuPicker'), {
        picks: W.picks, cands: f.candidates, label: f.next_day_label + "'s top 3", title: f.next_day_label, board: true, create: true, onError: setPickErr,
        onChange: function (ids) { W.picks = ids; schedulePlan(ids); refreshBar(); var nx = view.querySelector('#wuNext'); if (nx) nx.disabled = !ids.length && f.candidates.length > 0; }
      });
    } else {
      W.picker = null;
      if (W.enter) runEntry(f);
    }
    if (focus) {                                                      // a rebuild must not drop the keyboard onto the page body
      var target = focus === 'finish' ? view.querySelector('#wuFinish') : focus === 'heading' ? view.querySelector('h1') :
        focus === 'done' ? view.querySelectorAll('.wr-br')[CAP] : focus === 'input' ? view.querySelector('.wr-find input') : null;
      if (target) { if (!target.matches('button, input, textarea, a')) target.setAttribute('tabindex', '-1'); target.focus(); }
    }
  }

  /* the departures flip in one after another, the count and the second bar keep pace */
  function runEntry(f) {
    var n = f.completed.tasks.length, c = view.querySelector('#wuCount');
    W.enter = false;
    if (reduced() || !n) { W.t2 = 1; refreshBar(); return; }
    W.t2 = 0;
    for (var k = 1; k <= n; k++) (function (k) {
      later(function () {
        if (c) c.textContent = k;
        W.t2 = k / n; refreshBar();
      }, 250 + Math.min(k - 1, 8) * 300);
    })(k);
  }

  function setErr(msg) { var e = view.querySelector('#wuErr'); if (!e) return; e.hidden = !msg; e.textContent = msg || ''; }
  function setPickErr(msg) { var e = view.querySelector('#wuPickErr'); if (!e) return; e.hidden = !msg; e.textContent = msg || ''; }
  function setSaved(msg, bad) {
    var e = view.querySelector('#wuSaved'); if (!e) return;
    e.textContent = msg || ''; e.classList.toggle('wr-err', !!bad);
  }

  function savePlanNow() {                                            // resolves when the picks are saved (or there was nothing waiting)
    clearTimeout(W.planT);
    return api('PUT', '/wrapup', { day: W.facts.day, next_top3: W.picks });
  }
  function schedulePlan(ids) {                                        // save the picks a moment after the last change
    clearTimeout(W.planT);
    W.planT = setTimeout(function () {
      api('PUT', '/wrapup', { day: W.facts.day, next_top3: ids }).then(function () { setPickErr(''); },
        function (e) { setPickErr(plainErr(e, "Your picks")); });
    }, 600);
  }
  function scheduleNote(text) {
    setSaved('');
    clearTimeout(W.saveT);
    W.saveT = setTimeout(function () {
      api('PUT', '/wrapup', { day: W.facts.day, note: text }).then(function () { setSaved('Saved'); },
        function (e) { setSaved(plainErr(e, 'Your note'), true); });
    }, 900);
  }

  function onViewInput(e) { if (e.target.id === 'wuNote') { W.note = e.target.value; scheduleNote(e.target.value); } }

  function toStep2() {
    var f = W.facts;
    if (!W.picks.length && f.candidates.length) return;
    var nx = view.querySelector('#wuNext'); if (nx) nx.disabled = true;
    savePlanNow().then(function () { return loadFacts(); }).then(function () { W.step = 2; W.enter = !isFinished(); render('heading'); },
      function (e) { if (nx) nx.disabled = false; setPickErr(plainErr(e, 'Your picks')); });
  }

  function onViewClick(e) {
    var b = e.target.closest('[data-act]'); if (!b) return;
    var act = b.dataset.act;
    if (b.closest('.wr-pick')) return;                                 // the picker handles its own buttons
    if (act === 'moredone') { W.showAllDone = true; render('done'); }
    else if (act === 'step1') { if (W.step !== 1 && !W.busy) { W.step = 1; render('input'); } }
    else if (act === 'step2') { if (W.step === 2) return; toStep2(); }
    else if (act === 'retry') { enter(); }
    else if (act === 'finish') { finish(); }
  }

  function wait(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
  function finish() {
    if (W.busy) return;
    W.busy = true;
    var first = !isFinished(), btn = view.querySelector('#wuFinish'), t0 = Date.now(), fate = 'normal';
    var chancesP = first && window.__liftoff ? api('GET', '/liftoff/chances').catch(function () { return null; }) : null;   // Admin > Settings
    W.note = (view.querySelector('#wuNote') || { value: W.note }).value;
    btn.disabled = true; btn.textContent = 'Saving…'; setErr('');
    clearTimeout(W.saveT); clearTimeout(W.planT);
    if (first && !reduced()) {                                         // the note is set in print while it saves
      W.sealing = true;
      var nb = view.querySelector('.wr-noteblk');
      if (nb) nb.innerHTML = '<p class="wr-lab">Note for ' + esc(W.facts.next_day_label) + '</p><div class="wr-bd wr-sealed"><div class="wr-notebd wr-flip">' + esc(W.note) + '</div>' +
        '<div class="wr-br wr-end wr-flip" style="animation-delay:.4s"><span>DAY CLOSED</span><span>' + esc(fmtTime(nowStamp())) + '</span></div></div>';
    }
    api('PUT', '/wrapup', { day: W.facts.day, note: W.note, next_top3: W.picks,
      finish: true })
      .then(function () { L.pull(true).catch(function () { }); return loadFacts(); })   // Today refreshes behind the scene, so liftoff never waits on it
      .then(function () { return chancesP; })
      .then(function (ch) { if (chancesP) fate = window.__liftoff.pick(ch); })                 // one roll, the first time you finish a day
      .then(function () { return W.sealing ? wait(Math.max(0, 1000 - (Date.now() - t0))) : null; })
      .then(function () {
        W.sealing = false; W.busy = false; W.lifting = first;
        render('finish');
        if (window.track) window.track('action', { area: 'wrapup', action: first ? 'liftoff-' + fate : 'saved' });
        if (first && window.__liftoff) {
          window.__liftoff.play({
            fate: fate, bar: view.querySelector('#wuBar'), label: W.facts.next_day_label, time: fmtTime(W.facts.wrapup.finished_at),
            rows: (W.facts.next_plan || []).map(function (p) { return { title: p.title, status: p.status || '' }; }),
            onLift: function () { W.lifting = false; refreshBar(); },
            onClose: function () { W.lifting = false; refreshBar(); var fb = view.querySelector('#wuFinish'); if (fb) fb.focus(); }
          });
        } else toast('Saved. ' + W.facts.next_day_label + "'s top 3 will be ready when you open the app.");
        todayExtras();
      })
      .catch(function (e) {
        W.sealing = false; W.busy = false; W.lifting = false;
        render('finish'); setErr(plainErr(e, 'Your day'));
      });
  }

  function enter() {
    mountView();
    view.innerHTML = '<p class="wr-empty" role="status">Loading your day…</p>';
    L.pull(false).then(loadFacts).then(function (f) {
      W.showAllDone = false;
      W.picks = (f.next_plan || []).map(function (p) { return p.task_id; });
      W.note = f.note || '';
      W.step = isFinished() ? 2 : 1; W.enter = false; W.t2 = isFinished() ? 1 : 0; W.sealing = false; W.lifting = false;
      render();
    }).catch(function (e) {
      view.innerHTML = '<p class="wr-err" role="alert">' + esc(plainErr(e, 'The wrap-up')).replace("isn't saved yet", "didn't load") +
        ' <button class="btn sm" data-act="retry">Try again</button></p>';
    });
  }

  /* ================================================== additions to Today */
  var T = { picker: null, open: false };

  function dismissKey(kind) { return 'wr-dismiss-' + kind + '-' + today(); }
  function nowHM() { var d = new Date(); return ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2); }

  function todayExtras() {
    var tv = document.getElementById('v-today'); if (!tv) return;
    var wr = S.wrapup || {}, main = tv.querySelector('.today > div');
    if (!main) return;
    // gentle prompt and last night's note, above At A Glance
    var host = document.getElementById('wuTodayTop');
    if (!host) { host = el('<div id="wuTodayTop"></div>'); main.insertBefore(host, main.firstChild); host.addEventListener('click', onTodayTopClick); }
    var html = '', dow = new Date().getDay();
    if (wr.last_note && wr.last_note.note && !remember(dismissKey('note'))) {
      html += '<section class="wr-lastnote" aria-labelledby="wuLastH"><div class="wr-lastnote-h"><h2 id="wuLastH">Your note from ' + esc(dayName(wr.last_note.day)) +
        '</h2><button class="btn ghost sm" data-act="dismiss-note">Got it</button></div><p>' + esc(wr.last_note.note) + '</p></section>';
    }
    var due = wr.time && nowHM() >= wr.time && !wr.finished_at && dow > 0 && dow < 6 && !remember(dismissKey('nudge'));
    if (due) {
      html += '<div class="wr-nudge" role="status">' + icon('clock', 'lead') + '<span class="grow">Ready to wrap up the day? It takes a couple of minutes.</span>' +
        '<a class="btn sm" href="#wrapup">Wrap up</a><button class="btn ghost sm" data-act="dismiss-nudge" aria-label="Not now">' + icon('x') + '</button></div>';
    }
    var wk = S.weekly;
    if (wk && wk.ready && !remember(dismissKey('weekly'))) {
      html += '<div class="wr-nudge" role="status">' + icon('chart', 'lead') + '<span class="grow">This week\'s Growth Update is ready.</span>' +
        '<a class="btn sm" href="#weekly">Open it</a><button class="btn ghost sm" data-act="dismiss-weekly" aria-label="Not today">' + icon('x') + '</button></div>';
    }
    host.innerHTML = html;

    // the day ended chip
    var hs = tv.querySelector('.hello-sub'), chipEl = hs && hs.querySelector('.wr-endchip');
    if (hs) {
      if (wr.finished_at && !chipEl) hs.appendChild(el('<span class="sample wr-endchip">Day ended ' + fmtTime(wr.finished_at) + '</span>'));
      else if (wr.finished_at && chipEl) chipEl.textContent = 'Day ended ' + fmtTime(wr.finished_at);
      else if (!wr.finished_at && chipEl) chipEl.remove();
    }

    // "Choose your top 3" beside the section heading
    var sech = null;
    $$('#v-today .sec-h').forEach(function (h) { if (/top 3/i.test(h.textContent)) sech = h; });
    if (sech && !document.getElementById('wuChoose')) {
      var btn = el('<button class="btn sm" id="wuChoose" aria-expanded="false" aria-controls="wuPickToday">Choose your top 3</button>');
      sech.insertBefore(btn, sech.querySelector('.drill'));
      btn.addEventListener('click', toggleTodayPicker);
      var panel = el('<div class="wr-inline" id="wuPickToday" hidden></div>');
      sech.parentNode.insertBefore(panel, sech.nextSibling);
      panel.addEventListener('keydown', function (e) { if (e.key === 'Escape' && T.open) { closeTodayPicker(true); } });   // registered once
      panel.addEventListener('click', function (e) {
        var b = e.target.closest('button'); if (!b) return;
        if (b.id === 'wuPickSave') saveTodayPicker();
        else if (b.id === 'wuPickCancel') closeTodayPicker(true);
        else if (b.id === 'wuPickRetry') loadTodayPicker();
      });
    }
  }

  function onTodayTopClick(e) {
    var b = e.target.closest('[data-act]'); if (!b) return;
    if (b.dataset.act === 'dismiss-note') remember(dismissKey('note'), '1');
    if (b.dataset.act === 'dismiss-nudge') remember(dismissKey('nudge'), '1');
    if (b.dataset.act === 'dismiss-weekly') remember(dismissKey('weekly'), '1');      // back tomorrow until it's exported
    todayExtras();
  }

  function toggleTodayPicker() {
    var panel = document.getElementById('wuPickToday'), btn = document.getElementById('wuChoose');
    if (T.open) { closeTodayPicker(true); return; }
    T.open = true; btn.setAttribute('aria-expanded', 'true'); panel.hidden = false;
    loadTodayPicker();
  }
  function loadTodayPicker() {
    var panel = document.getElementById('wuPickToday');
    panel.innerHTML = '<p class="wr-empty" role="status">Loading suggestions…</p>';
    api('GET', '/top3/candidates?for=' + today() + '&limit=15').then(function (cands) {
      if (!T.open) return;
      var current = TASKS.filter(function (x) { return x._sid && x.top3 && x.col !== 4; }).sort(function (a, b) { return a.top3 - b.top3; }).map(function (x) { return x._sid; });
      panel.innerHTML = '<h3>Choose your top 3</h3><div id="wuPickTodayBody"></div>' +
        '<div class="wr-foot"><button class="btn primary sm" id="wuPickSave">Save top 3</button><button class="btn ghost sm" id="wuPickCancel">Cancel</button></div>';
      T.picker = makePicker(panel.querySelector('#wuPickTodayBody'), { picks: current, cands: cands, label: "Today's top 3" });
      var first = panel.querySelector('[data-act="add"]:not([disabled])') || panel.querySelector('input');
      if (first) first.focus();
    }, function (e) {
      if (!T.open) return;
      panel.innerHTML = '<p class="wr-err" role="alert">' + esc(e.network ? "Can't reach the app right now." : (e.message || "Couldn't load suggestions.")) +
        ' <button class="btn sm" id="wuPickRetry">Try again</button> <button class="btn ghost sm" id="wuPickCancel">Close</button></p>';
    });
  }
  function closeTodayPicker(restoreFocus) {
    T.open = false; T.picker = null;
    var panel = document.getElementById('wuPickToday'), btn = document.getElementById('wuChoose');
    if (panel) { panel.hidden = true; panel.innerHTML = ''; }
    if (btn) { btn.setAttribute('aria-expanded', 'false'); if (restoreFocus) btn.focus(); }   // the focused control just left the page
  }
  function saveTodayPicker() {
    var ids = T.picker.picks();
    TASKS.forEach(function (x) {                                       // the connector saves this within a moment
      if (!x._sid || x.col === 4) return;
      var i = ids.indexOf(x._sid); x.top3 = i >= 0 ? i + 1 : 0;
    });
    closeTodayPicker(true); commit();
    toast(ids.length ? 'Top ' + ids.length + ' saved.' : 'Top 3 cleared.');
  }

  /* ============================================ suggestions in Today's Top 3
     Empty Top 3 slots fill with the best candidates (wrapup_candidates for today). Add puts one in,
     Add all takes every one shown, Skip hides one for the rest of the day and the next takes its place. */
  var G = { cands: null, at: 0, loading: false };
  var SUGG_TTL = 60000;

  function skipped() { try { return JSON.parse(remember(dismissKey('skip')) || '[]'); } catch (e) { return []; } }
  function inTop3() { return TASKS.filter(function (x) { return x.top3; }); }       // done today still holds its slot
  function openTop3() { return inTop3().filter(function (x) { return x.col !== 4; }); }
  function suggestions() {
    var room = MAX - inTop3().length, skip = skipped();
    if (room <= 0 || !G.cands) return [];
    return G.cands.filter(function (c) {
      var t = taskBySid(c.id);
      return t && t.col !== 4 && !t.top3 && skip.indexOf(c.id) < 0;
    }).slice(0, room);
  }
  function loadSuggestions(force) {
    if (G.loading || (!force && G.cands && Date.now() - G.at < SUGG_TTL)) return;
    G.loading = true;
    api('GET', '/top3/candidates?for=' + today() + '&limit=12').then(function (c) { G.cands = c; G.at = Date.now(); drawSuggestions(); },
      function () { G.at = Date.now(); }).then(function () { G.loading = false; });
  }
  function drawSuggestions() {
    var box = document.getElementById('top3'); if (!box) return;
    var host = document.getElementById('wuSugg');
    if (!host) {
      host = el('<div class="wr-t3s" id="wuSugg" role="list" aria-label="Suggested for your top 3"></div>');
      box.parentNode.insertBefore(host, box.nextSibling);
      host.addEventListener('click', onSuggClick);
    }
    var list = suggestions(), start = inTop3().length;
    var empty = box.querySelector('.live-empty');
    if (empty) empty.hidden = !!list.length;
    host.hidden = !list.length;
    host.innerHTML = list.map(function (c, n) {
      var t = esc(c.title), why = (c.reasons || []).slice(0, 3);
      return '<div class="wr-t3s-row" role="listitem"><span class="wr-rank" aria-hidden="true">' + (start + n + 1) + '</span>' +
        '<div><div class="wr-t">' + t + '</div>' + (why.length ? '<div class="wr-meta">' + esc(why.join(' · ')) + '</div>' : '') + '</div>' +
        '<span class="wr-t3s-ctl"><button class="btn sm" data-sact="add" data-id="' + c.id + '" aria-label="Add ' + t + ' to your top 3">' + icon('plus') + 'Add</button>' +
        '<button class="btn ghost sm" data-sact="skip" data-id="' + c.id + '" aria-label="Skip ' + t + ' today">Skip</button></span></div>';
    }).join('') + (list.length > 1 ? '<div class="wr-t3s-all"><button class="btn primary sm" data-sact="all">Add all ' + list.length + '</button></div>' : '');
  }
  function addToTop3(ids) {
    var rank = openTop3().reduce(function (m, x) { return Math.max(m, x.top3); }, 0);
    ids.forEach(function (id) { var t = taskBySid(id); if (t && !t.top3 && t.col !== 4) t.top3 = ++rank; });
    commit();                                                          // the connector saves the new ranks within a moment
  }
  function onSuggClick(e) {
    var b = e.target.closest('[data-sact]'); if (!b) return;
    var act = b.dataset.sact, id = +b.dataset.id, list = suggestions();
    if (act === 'add') { addToTop3([id]); toast('Added to your top 3.'); }
    else if (act === 'all') { addToTop3(list.map(function (c) { return c.id; })); toast('Top 3 set.'); }
    else if (act === 'skip') { var s = skipped(); s.push(id); remember(dismissKey('skip'), JSON.stringify(s)); drawSuggestions(); }
    var next = document.querySelector('#wuSugg [data-sact="add"]');   // keep the keyboard in the list
    if (next) next.focus();
  }
  window.renderTop3 = (function (orig) {
    return function () { orig.apply(this, arguments); drawSuggestions(); };
  })(window.renderTop3);

  /* ================================================================ start */
  function onHash() { if (/^#wrapup/.test(location.hash) && S.ready) enter(); }
  window.addEventListener('hashchange', onHash);
  document.addEventListener('live:ready', function () {
    mountView(); todayExtras(); loadSuggestions(true);
    if (/^#wrapup/.test(location.hash)) route();          // the router ran before this view existed (a reload on #wrapup)
    onHash();
  });
  document.addEventListener('live:render', function () { todayExtras(); drawSuggestions(); loadSuggestions(); });
  setInterval(function () { if (S.ready) todayExtras(); }, 60000);        // the prompt appears on its own at the set time
  if (S.ready) { mountView(); todayExtras(); onHash(); loadSuggestions(true); }
})();
