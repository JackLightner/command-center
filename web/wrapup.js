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
     Ids are the server's task ids. It never saves anything itself: it reports changes. */
  function makePicker(root, o) {
    var P = { picks: (o.picks || []).slice(), cands: o.cands || [], q: '', onChange: o.onChange || function () { }, label: o.label || 'Top 3' };
    root.classList.add('wr-pick');
    root.innerHTML =
      '<div class="wr-desk"><div class="wr-panel"><ol class="wr-slots" aria-label="' + esc(P.label) + '"></ol>' +
      '<p class="wr-full" hidden>Top 3 is full. Remove one to swap it for another.</p></div>' +
      '<div class="wr-sugg">' +
      '<label class="wr-find">' + icon('search') + '<input type="search" placeholder="Find another task" autocomplete="off" aria-label="Find another task"></label>' +
      '<div class="wr-cols" aria-hidden="true"><span></span><span>Revenue</span><span>Due</span><span>Priority</span><span></span></div>' +
      '<div class="wr-groups"></div>' +
      '<ul class="wr-list wr-results" role="list" hidden></ul></div></div><div class="sr" aria-live="polite"></div>';
    var slots = root.querySelector('.wr-slots'), full = root.querySelector('.wr-full'), sugg = root.querySelector('.wr-sugg'),
      suggList = sugg.querySelector('.wr-groups'), input = root.querySelector('input'), results = root.querySelector('.wr-results'),
      cols = sugg.querySelector('.wr-cols');

    function info(id) {
      var c = P.cands.filter(function (x) { return x.id === id; })[0];
      var t = taskBySid(id), due = c ? c.due_date : (t && t.due && t.due !== '—' && window.md2iso ? window.md2iso(t.due) : '');
      return { id: id, title: c ? c.title : t ? t.t : 'Task ' + id, cats: c ? c.channels : t ? t.ch : [],
        pr: c ? c.priority : t ? t.pr : '', due: due || '', rev: c ? !!c.revenue_linked : !!(t && t.link) };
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
    function addRow(i) {
      return '<li class="wr-row"><div class="wr-t">' + esc(i.title) + '</div>' +
        (i.rev ? '<span class="wr-rev" role="img" aria-label="Tied to revenue"></span>' : '<span class="wr-rev"></span>') +
        dueCell(i.due) + priCell(i.pr) +
        '<button class="btn sm wr-add" data-act="add" data-id="' + i.id + '" aria-label="Add ' + esc(i.title) + ' to ' + esc(P.label) + '"' +
        (P.picks.length >= MAX ? ' disabled' : '') + '>' + icon('plus') + '</button></li>';
    }
    function drawSlots() {
      var out = '', next = true;
      for (var n = 0; n < MAX; n++) {
        var id = P.picks[n];
        if (id == null) { out += '<li class="wr-slot empty' + (next ? ' next' : '') + '"><span class="wr-rank" aria-hidden="true">' + (n + 1) + '</span><span></span><span></span></li>'; next = false; continue; }
        var i = info(id), t = esc(i.title);
        out += '<li class="wr-slot"><span class="wr-rank" aria-hidden="true">' + (n + 1) + '</span><div><div class="wr-t">' + t + '</div>' +
          (i.due || i.pr ? '<div class="wr-sm">' + dueCell(i.due) + priCell(i.pr) + '</div>' : '') + '</div>' +
          '<span class="wr-ctl"><button class="btn ghost up" data-act="up" data-id="' + id + '" aria-label="Move ' + t + ' up"' + (n === 0 ? ' disabled' : '') + '>' + icon('chev') + '</button>' +
          '<button class="btn ghost down" data-act="down" data-id="' + id + '" aria-label="Move ' + t + ' down"' + (n === P.picks.length - 1 ? ' disabled' : '') + '>' + icon('chev') + '</button>' +
          '<button class="btn ghost" data-act="remove" data-id="' + id + '" aria-label="Remove ' + t + '">' + icon('x') + '</button></span></li>';
      }
      slots.innerHTML = out;
      full.hidden = P.picks.length < MAX;
    }
    function drawSugg() {
      var list = P.cands.filter(function (c) { return P.picks.indexOf(c.id) < 0; }).slice(0, 8), groups = [], by = {};
      suggList.hidden = cols.hidden = !list.length || !!P.q.trim();
      list.forEach(function (c) {                                     // grouped by channel, the best-scored channel first; a picked task leaves the list
        var i = info(c.id), name = (i.cats || []).filter(Boolean).join(', ') || 'No channel';
        if (!by[name]) { by[name] = { name: name, rows: [] }; groups.push(by[name]); }
        by[name].rows.push(addRow(i));
      });
      function pin(g) { return g.name === 'Campaigns' ? 0 : /\bCampaigns\b/.test(g.name) ? 1 : 2; }   // Campaigns always lead
      groups = groups.map(function (g, n) { return { g: g, n: n }; }).sort(function (a, b) { return pin(a.g) - pin(b.g) || a.n - b.n; }).map(function (x) { return x.g; });
      suggList.innerHTML = groups.map(function (g) {
        return '<section class="wr-group"><h3 class="wr-sub">' + esc(g.name) + '</h3><ul class="wr-list" role="list">' + g.rows.join('') + '</ul></section>';
      }).join('');
    }
    function drawResults() {
      var q = P.q.trim().toLowerCase();
      results.hidden = !q;
      if (!q) { results.innerHTML = ''; return; }
      var hits = TASKS.filter(function (x) { return x._sid && x.col !== 4 && P.picks.indexOf(x._sid) < 0 && (x.t + ' ' + (x.proj || '')).toLowerCase().indexOf(q) >= 0; }).slice(0, 6);
      results.innerHTML = hits.length ? hits.map(function (x) { return addRow(info(x._sid)); }).join('')
        : '<li class="wr-empty">No open task matches that.</li>';
    }
    function drawAll() { drawSlots(); drawSugg(); drawResults(); }
    function refresh() { drawSugg(); drawResults(); }                 // typing swaps the suggestions for matches in the same place
    function change(msg) { drawAll(); announce(root, msg + ' ' + P.picks.length + ' of ' + MAX + ' chosen.'); P.onChange(P.picks.slice()); }
    function add(id) {
      if (P.picks.length >= MAX || P.picks.indexOf(id) >= 0) return;
      P.picks.push(id); change('Added ' + info(id).title + '.');
    }

    root.addEventListener('click', function (e) {
      var b = e.target.closest('[data-act]'); if (!b || b.disabled) return;
      var id = +b.dataset.id, i = P.picks.indexOf(id), act = b.dataset.act;
      if (act === 'add') { add(id); if (input.value) { input.value = ''; P.q = ''; refresh(); } }
      else if (act === 'remove' && i >= 0) { P.picks.splice(i, 1); change('Removed.'); }
      else if (act === 'up' && i > 0) { P.picks.splice(i - 1, 0, P.picks.splice(i, 1)[0]); change('Moved up.'); focusCtl(id, 'up'); }
      else if (act === 'down' && i >= 0 && i < P.picks.length - 1) { P.picks.splice(i + 1, 0, P.picks.splice(i, 1)[0]); change('Moved down.'); focusCtl(id, 'down'); }
    });
    function focusCtl(id, which) {                                    // keep the keyboard on the control you just used
      var b = slots.querySelector('[data-id="' + id + '"].' + which);
      if (b && !b.disabled) b.focus(); else { b = slots.querySelector('[data-id="' + id + '"][data-act="remove"]'); if (b) b.focus(); }
    }
    input.addEventListener('input', function () { P.q = input.value; refresh(); });
    input.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && input.value) { e.stopPropagation(); input.value = ''; P.q = ''; refresh(); }   // first Esc clears the search; with it empty, Esc closes the panel as elsewhere
      else if (e.key === 'Enter') { e.preventDefault(); var first = results.querySelector('[data-act="add"]'); if (first && !first.disabled) { add(+first.dataset.id); input.value = ''; P.q = ''; refresh(); } }
    });
    drawAll();
    return {
      picks: function () { return P.picks.slice(); },
      set: function (ids, cands) { P.picks = ids.slice(0, MAX); if (cands) P.cands = cands; drawAll(); },
      useSuggestions: function () { P.picks = P.cands.slice(0, MAX).map(function (c) { return c.id; }); change('Used the suggestions.'); }
    };
  }

  /* ======================================================== wrap-up screen */
  var W = { facts: null, picker: null, ticks: {}, saveT: null, planT: null, busy: false };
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

  function doneRows(f) {                                              // one string per row, so long days can be capped
    var out = [];
    f.completed.tasks.forEach(function (t) {
      out.push('<li class="wr-row"><span class="chk on" aria-hidden="true">' + icon('check') + '</span><div><div class="wr-t">' + esc(t.title) + '</div></div>' +
        catTag(t) + '</li>');
    });
    f.completed.subtasks.forEach(function (s) {
      out.push('<li class="wr-row"><span class="chk on" aria-hidden="true">' + icon('check') + '</span><div><div class="wr-t">' + esc(s.title) + '</div>' +
        '</div><span class="wr-cat">Step of ' + esc(s.parent_title) + '</span></li>');
    });
    f.completed.tests_closed.forEach(function (t) {
      out.push('<li class="wr-row"><span aria-hidden="true">' + icon('flask') + '</span><div><div class="wr-t">' + esc(t.title) + '</div>' +
        '</div><span class="wr-cat">Test ' + esc(t.status) + '</span></li>');
    });
    f.completed.tests_started.forEach(function (t) {
      out.push('<li class="wr-row"><span aria-hidden="true">' + icon('flask') + '</span><div><div class="wr-t">' + esc(t.title) + '</div>' +
        '</div><span class="wr-cat">Test started</span></li>');
    });
    return out;
  }
  function catTag(t) {                                                // the task's category (channels) where the time used to be
    var ch = (t.channels || []).filter(Boolean);
    return ch.length ? '<span class="wr-cat">' + esc(ch.join(', ')) + '</span>' : '<span></span>';
  }
  var CAP = 5;                                                       // rows shown before "Show N more"

  /* plain recovery wording; the server's own messages are already written for people */
  function plainErr(e, what) {
    if (e && e.network) return "Can't reach the app right now. " + what + " isn't saved yet; try again in a moment.";
    return (e && e.message) || ("Couldn't save " + what.toLowerCase() + '. Try again.');
  }

  function render(focus) {
    var f = W.facts, fin = f.wrapup && f.wrapup.finished_at, ticks = W.ticks;
    var rows = doneRows(f), pending = f.in_progress.filter(function (t) { return !f.completed.tasks.some(function (d) { return d.id === t.id; }); });
    var shownRows = W.showAllDone ? rows : rows.slice(0, CAP);
    var doneHtml = '';                                                // one list: finished work first, then open tasks you can tick
    if (rows.length) {
      doneHtml = shownRows.join('') +
        (rows.length > shownRows.length ? '<li><button class="wr-more" data-act="moredone">Show ' + (rows.length - shownRows.length) + ' more</button></li>' : '');
    } else if (!pending.length) {
      doneHtml = '<li class="wr-empty">Nothing marked done yet today.</li>';
    }
    if (pending.length) {
      var show = W.showAllTicks ? pending : pending.slice(0, CAP);
      doneHtml += '<li class="wr-split"><h3>Still open</h3><span>Tick anything you finished and it is marked done when you finish the day.</span></li>' +
        show.map(function (t) {
          var on = !!ticks[t.id];
          var why = t.due_date && t.due_date < f.day ? 'Overdue' : t.due_date === f.day ? 'Due today' : t.is_top3 ? 'Top 3' : t.status;
          return '<li class="wr-row is-pick' + (on ? ' is-ticked' : '') + '" data-act="tick" data-id="' + t.id + '"><button class="chk" role="checkbox" aria-checked="' + on + '" aria-label="Mark ' + esc(t.title) + ' as done">' + icon('check') + '</button>' +
            '<div><div class="wr-t">' + esc(t.title) + '</div></div><span class="wr-cat' + (why === 'Overdue' || why === 'Due today' ? ' is-due' : '') + '">' + esc(why) + '</span></li>';
        }).join('') + (pending.length > show.length ? '<li><button class="wr-more" data-act="more">Show ' + (pending.length - show.length) + ' more</button></li>' : '');
    }
    doneHtml = '<ul class="wr-list" role="list">' + doneHtml + '</ul>';
    var tickHtml = '';
    var nd = f.next_day_label;
    view.innerHTML =
      '<div class="vhead"><div><h1 tabindex="-1">Wrap up</h1><p>' + esc(longDate(f.day)) + '</p></div></div>' +
      (S.weekly && S.weekly.ready ? '<div class="wr-nudge" role="status">' + icon('chart', 'lead') +
        '<span class="grow">This week\'s Growth Update hasn\'t been exported yet.</span><a class="btn sm" href="#weekly">Open it</a></div>' : '') +
      '<div class="wr-grid"><div class="wr-main">' +
      '<section class="wr-sec" aria-labelledby="wuHDone"><div class="sec-h"><h2 id="wuHDone">What got done today</h2></div>' +
      doneHtml + tickHtml + '</section>' +
      '<section class="wr-sec" aria-labelledby="wuHTop"><div class="sec-h"><h2 id="wuHTop">' + esc(nd) + "'s top 3</h2>" +
      '<button class="btn sm ghost" data-act="suggest">Use the suggestions</button></div>' +
      '<div id="wuPicker"></div>' +
      '<p class="wr-err" id="wuPickErr" role="alert" hidden></p></section>' +
      '<section class="wr-sec" aria-labelledby="wuHNote"><div class="sec-h"><h2 id="wuHNote">A note to yourself</h2></div>' +
      '<textarea class="wr-note" id="wuNote" aria-labelledby="wuHNote" placeholder="Anything future-you should know?">' + esc(f.note || '') + '</textarea>' +
      '<div class="wr-saved" id="wuSaved" aria-live="polite"></div></section>' +
      '<div class="wr-foot wr-sticky"><button class="btn primary" id="wuFinish" data-act="finish">' + (fin ? 'Save changes' : 'Finish the day') + '</button>' +
      '<span class="wr-after" id="wuAfter">' + (fin ? esc(nd) + "'s top 3 will be ready when you open the app." : '') + '</span>' +
      '<p class="wr-err" id="wuErr" role="alert" hidden></p></div></div></div>';
    var planned = (f.next_plan || []).map(function (p) { return p.task_id; });
    W.picker = makePicker(view.querySelector('#wuPicker'), {
      picks: planned, cands: f.candidates, label: nd + "'s top 3",
      onChange: function (ids) { schedulePlan(ids); }
    });
    if (focus) {                                                      // a rebuild must not drop the keyboard onto the page body
      var target = focus === 'finish' ? view.querySelector('#wuFinish') : focus === 'heading' ? view.querySelector('h1') :
        focus === 'tick' ? view.querySelectorAll('.wr-row.is-pick .chk')[CAP] : focus === 'done' ? view.querySelectorAll('.wr-row:not(.is-pick)')[CAP] : null;
      if (target) { if (!target.matches('button, input, textarea, a')) target.setAttribute('tabindex', '-1'); target.focus(); }
    }
  }

  /* A task you tick as done can't also be tomorrow's priority: take it out of the picks and the suggestions. */
  function syncPickerWithTicks(justTicked) {
    if (!W.picker) return;
    var keep = W.picker.picks().filter(function (id) { return !W.ticks[id]; });
    var removed = W.picker.picks().length - keep.length;
    W.picker.set(keep, W.facts.candidates.filter(function (c) { return !W.ticks[c.id]; }));
    if (removed && justTicked) { toast('Marked done, so it was taken out of ' + W.facts.next_day_label + "'s top 3."); schedulePlan(keep); }
  }

  /* errors show next to the thing that failed, not below the fold */
  function setErr(msg) { var e = view.querySelector('#wuErr'); if (!e) return; e.hidden = !msg; e.textContent = msg || ''; }
  function setPickErr(msg) { var e = view.querySelector('#wuPickErr'); if (!e) return; e.hidden = !msg; e.textContent = msg || ''; }
  function setSaved(msg, bad) {
    var e = view.querySelector('#wuSaved'); if (!e) return;
    e.textContent = msg || ''; e.classList.toggle('wr-err', !!bad);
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

  function onViewInput(e) { if (e.target.id === 'wuNote') scheduleNote(e.target.value); }

  function onViewClick(e) {
    var b = e.target.closest('[data-act]'); if (!b) return;
    var act = b.dataset.act;
    if (act === 'tick') {
      var id = +b.dataset.id; if (W.ticks[id]) delete W.ticks[id]; else W.ticks[id] = true;
      var on = !!W.ticks[id], row = b.closest('.wr-row') || b;
      row.classList.toggle('is-ticked', on);
      var c = row.querySelector('.chk'); if (c) c.setAttribute('aria-checked', on);
      syncPickerWithTicks(on ? id : null);
    } else if (act === 'more') { W.showAllTicks = true; render('tick'); }
    else if (act === 'moredone') { W.showAllDone = true; render('done'); }
    else if (act === 'suggest') { W.picker.useSuggestions(); }
    else if (act === 'retry') { enter(); }
    else if (act === 'finish') { finish(); }
  }

  function finish() {
    if (W.busy) return;
    W.busy = true;
    var btn = view.querySelector('#wuFinish'), note = view.querySelector('#wuNote').value;
    btn.disabled = true; btn.textContent = 'Saving…'; setErr('');
    clearTimeout(W.saveT); clearTimeout(W.planT);
    api('PUT', '/wrapup', { day: W.facts.day, note: note, next_top3: W.picker.picks(),
      complete_task_ids: Object.keys(W.ticks).map(Number), finish: true })
      .then(function () { W.ticks = {}; return L.pull(true); })
      .then(loadFacts).then(function () { render('finish'); })
      .then(function () { toast('Day ended at ' + fmtTime(W.facts.wrapup.finished_at) + '. See you ' + W.facts.next_day_label + '.'); todayExtras(); })
      .catch(function (e) { btn.disabled = false; btn.textContent = 'Finish the day'; setErr(plainErr(e, 'Your day')); btn.focus(); })
      .then(function () { W.busy = false; });
  }

  function enter() {
    mountView();
    view.innerHTML = '<p class="wr-empty" role="status">Loading your day…</p>';
    L.pull(false).then(loadFacts).then(function () { W.showAllDone = false; W.showAllTicks = false; render(); }).catch(function (e) {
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
    api('GET', '/top3/candidates?for=' + today() + '&limit=8').then(function (cands) {
      if (!T.open) return;
      var current = TASKS.filter(function (x) { return x._sid && x.top3 && x.col !== 4; }).sort(function (a, b) { return a.top3 - b.top3; }).map(function (x) { return x._sid; });
      panel.innerHTML = '<h3>Choose your top 3</h3><p class="wr-help">Up to three, in the order you want to tackle them.</p><div id="wuPickTodayBody"></div>' +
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
