/* Admin › Usage (#admin/usage): how a week went, from GET /api/usage?week= (db.usage_report).
   Injected by build_web.py after admin.js; it adds its own `.adm-page[data-page="usage"]` to #v-admin and asks
   admin.js to route again. Top: five cards in Today's At A Glance style (.score .sc .sc-l .sc-v .sc-d .dl). Then
   Focus (12-week bars, a weekday x hour heatmap, top tasks, timer habits; by loop / channel / project down the
   side), Work (the activity record), The app (page events) and Before and after a release (GET /api/usage/release,
   db.release_impact; the dots over the 12 weeks are releases and pick one). One neutral tone throughout: loops share
   one colour in this app, and orange is kept for actions. Re-pulls on focus while shown. Classes all start `us-`. */
(function () {
  'use strict';
  var view = document.getElementById('v-admin');
  if (!view || !window.__admin) { console.error('usage.js: Admin view not found; Usage left out.'); return; }
  var U = { week: null, data: null, loading: null, on: false, err: false, rel: null, impact: null, iload: null };
  var DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  var PAGES = {
    board: 'UI board', today: 'Today', projects: 'Projects', tests: 'Tests', test: 'A test', calendar: 'Calendar',
    campaigns: 'Campaigns', campaign: 'A campaign', 'campaign/tasks': 'Campaign tasks', 'campaign/notes': 'Campaign notes',
    notebook: 'Notebook', 'reporting/organic': 'Organic search', 'reporting/ai': 'AI search', 'reporting/klaviyo': 'Klaviyo',
    'reporting/loops': 'Loops', reporting: 'Reporting', metric: 'A metric', weekly: 'Weekly update', wrapup: 'Wrap up',
    'admin/usage': 'Usage', 'admin/changelog': 'Changelog'
  };
  var FIELDS = {
    title: 'Title', priority: 'Priority', prio: 'Priority', due_date: 'Due date', due: 'Due date', start_date: 'Start date',
    end_date: 'End date', tl: 'Timeline', loop: 'Loop', channels: 'Channels', lc: 'Loop and channels', project: 'Project',
    est: 'Estimate', top3_rank: 'Top 3', revenue_linked: 'Revenue link', revenue_note: 'Revenue note', comment: 'Status note',
    notes: 'Notes', workstream: 'Workstream', own: 'Owner', st: 'Status', status: 'Status', com: 'Comments',
    hypothesis: 'Hypothesis', informing_data: 'Informing data', primary_metric: 'Primary metric', design: 'Design',
    result: 'Result', result_note: 'Result note', next_step: 'Next step', writeup: 'Write-up', name: 'Name',
    objective: 'Objective', success_metric: 'Success metric', target: 'Target', why: 'Why', ready_by: 'Ready by',
    workstreams: 'Workstreams', close_note: 'Close-out note', kind: 'Kind', order: 'Order', dd: 'Done date'
  };
  var OUTCOMES = [['done', 'Done'], ['stopped', 'Stopped'], ['skipped', 'Skipped'], ['switched', 'Switched task'],
    ['respun', 'Spun again'], ['abandoned', 'Left open'], ['logged', 'Logged by hand'], ['running', 'Running']];
  var BOARD = { mode: 'View', sort: 'Sort', group: 'Group by', filter: 'Filters', hide_done: 'Hide completed', search: 'Board search' };
  var PICKS = { task: 'a task', test: 'a test', note: 'a note', campaign: 'a campaign', report: 'a report', page: 'a page' };

  function h(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function ic(id) { return '<svg class="ic" aria-hidden="true"><use href="#i-' + id + '"/></svg>'; }
  function dur(s) {
    s = Math.round(s || 0);
    if (s < 60) return s ? '<1m' : '0m';
    var m = Math.round(s / 60), hr = Math.floor(m / 60);
    return hr ? hr + 'h' + (m % 60 ? ' ' + (m % 60) + 'm' : '') : m + 'm';
  }
  function num(n) { return (n || 0).toLocaleString('en-US'); }
  function pct(a, b) { return b ? Math.round(a / b * 100) : null; }
  function delta(now, was) {                     // Today's change badge, as a percent change against last week
    if (!was) return '<span class="dl neu">' + (now ? 'New this week' : 'No change') + '</span>';
    var p = Math.round((now - was) / was * 100);
    if (!p) return '<span class="dl neu"><b>No change</b></span>';
    return '<span class="dl ' + (p > 0 ? 'up' : 'down') + '">' + ic(p > 0 ? 'up' : 'down') + '<b>' + Math.abs(p) + '%</b></span>';
  }
  function loopName(k) {
    if (!k) return 'No loop';
    var L = window.LOOPS && window.LOOPS[k];
    return L ? k + ' ' + L.n : k;
  }
  function pageName(v) { return PAGES[v] || (v || 'Other').replace(/[/_-]+/g, ' ').replace(/^./, function (c) { return c.toUpperCase(); }); }
  function fieldName(f) { return FIELDS[f] || String(f || '').replace(/_/g, ' ').replace(/^./, function (c) { return c.toUpperCase(); }); }
  function actName(a) {
    var p = String(a).split('/');
    return (p[0] === 'slash' ? '/' + p[1] : p[0].replace(/^./, function (c) { return c.toUpperCase(); }) + ' · ' + (p[1] || '').replace(/-/g, ' '));
  }

  /* ---------------------------------------------------------------- the page shell */
  var page = document.createElement('div');
  page.className = 'adm-page us'; page.dataset.page = 'usage'; page.hidden = true;
  page.innerHTML = '<div class="vhead"><div><h1>Usage</h1></div><div class="us-week" role="group" aria-label="Week">' +
    '<button class="btn ghost sm us-prev" data-us="prev" aria-label="Previous week" title="Previous week">' + ic('chev') + '</button>' +
    '<span class="us-wl"></span>' +
    '<button class="btn ghost sm" data-us="next" aria-label="Next week" title="Next week">' + ic('chev') + '</button>' +
    '<button class="btn sm" data-us="now" hidden>This week</button></div></div><div class="us-body"></div>';
  view.appendChild(page);
  var body = page.querySelector('.us-body');

  page.addEventListener('click', function (e) {
    var b = e.target.closest('[data-us]'); if (!b) return;
    var a = b.dataset.us, w = U.data && U.data.week;
    if (a === 'retry') return load();
    if (a === 'rel') { U.rel = b.dataset.v; loadImpact(true); return; }
    if (!w) return;
    if (a === 'prev') U.week = w.prev;
    else if (a === 'next' && w.next) U.week = w.next;
    else if (a === 'now') U.week = null;
    else return;
    load();
  });
  page.addEventListener('change', function (e) {
    if (e.target.matches('[data-us-rel]')) { U.rel = e.target.value; loadImpact(false); }
  });

  function load() {
    var want = U.week, me = {};
    U.loading = me;
    if (!U.data) body.innerHTML = '<p class="us-note" role="status">Loading…</p>';
    return fetch('/api/usage' + (want ? '?week=' + encodeURIComponent(want) : ''), { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) { if (U.loading !== me) return; U.data = d; U.err = false; draw(); if (!U.impact) loadImpact(false); })
      .catch(function () {
        if (U.loading !== me) return;
        U.err = true;
        if (!U.data) body.innerHTML = '<div class="adm-err" role="alert"><b>Couldn’t load your usage.</b><p>Is the dashboard server running?</p><button class="btn" data-us="retry">Try again</button></div>';
      });
  }

  function loadImpact(show) {                       // the before / after table for U.rel (null = the newest release)
    var me = {};
    U.iload = me;
    return fetch('/api/usage/release' + (U.rel ? '?version=' + encodeURIComponent(U.rel) : ''), { cache: 'no-store' })
      .then(function (r) { return r.json().then(function (j) { if (!r.ok) throw new Error(j && j.error); return j; }); })
      .then(function (d) {
        if (U.iload !== me) return;
        U.impact = d; U.rel = d.release.version; drawImpact();
        var el = page.querySelector('.us-impact');
        if (show && el) el.scrollIntoView({ behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' });
      }, function (err) {
        if (U.iload !== me) return;
        U.impact = { error: err.message || 'Couldn’t compare that release.' }; drawImpact();
      });
  }

  /* ---------------------------------------------------------------- pieces */
  function card(label, value, foot) {
    return '<div class="sc"><div class="sc-l">' + h(label) + '</div><div class="sc-v">' + value + '</div><div class="sc-d">' + (foot || '') + '</div></div>';
  }
  function bars(rows, label, val, fmt, empty) {     // horizontal bars: label, a track filled to the largest, the value
    if (!rows.length) return '<p class="us-empty">' + empty + '</p>';
    var max = Math.max.apply(null, rows.map(val)) || 1;
    return '<ul class="us-bars">' + rows.map(function (r) {
      var v = val(r);
      return '<li><span class="us-bl">' + label(r) + '</span><span class="us-bt" aria-hidden="true"><i style="width:' +
        Math.max(2, v / max * 100).toFixed(1) + '%"></i></span><span class="us-bv">' + fmt(v, r) + '</span></li>';
    }).join('') + '</ul>';
  }
  function trend(rows, current, releases) {         // 12 weekly columns in HTML (labels stay full size), the week shown in full ink
    var n = rows.length, max = Math.max.apply(null, rows.map(function (r) { return r.seconds; })) || 1, cols = '', axis = '', dots = '';
    rows.forEach(function (r, i) {
      var rs = (releases || []).filter(function (x) { return x.week_start === r.week_start; });
      dots += '<span>' + (rs.length ? '<button class="us-rm' + (rs.some(function (x) { return x.milestone; }) ? ' ms' : '') + '" data-us="rel" data-v="' + h(rs[0].version) +
        '" title="' + h(rs.slice(0, 6).map(function (x) { return 'v' + x.version + ' ' + x.title; }).join('\n') + (rs.length > 6 ? '\n+' + (rs.length - 6) + ' more' : '')) +
        '" aria-label="' + rs.length + (rs.length === 1 ? ' release' : ' releases') + ', newest v' + h(rs[0].version) + '"></button>' : '') + '</span>';
      var last = i === n - 1, d = new Date(r.week_start + 'T00:00:00'), lbl = d.toLocaleDateString('en-US', { month: 'short', day: 'numeric' });
      var tip = 'Week of ' + lbl + ': ' + dur(r.seconds);
      cols += '<div class="us-tc' + (last ? ' now' : '') + '" title="' + tip + '">' +
        (r.seconds ? '<i style="height:' + Math.max(2, r.seconds / max * 100).toFixed(1) + '%"></i>' : '') + '</div>';
      axis += '<span>' + (i % 3 === (n - 1) % 3 ? (last && current ? 'This week' : lbl) : '') + '</span>';
    });
    return '<div class="us-trend" role="img" aria-label="Focused time per week, last ' + n + ' weeks: ' +
      rows.map(function (r) { return dur(r.seconds); }).join(', ') + '"><div class="us-trm">' + dots + '</div><div class="us-tcs">' + cols + '</div><div class="us-tax" aria-hidden="true">' + axis + '</div></div>';
  }
  function heat(m) {                                // weekday x hour, the hours you ever focused in this week (8 to 18 at least)
    var lo = 8, hi = 18, max = 0;
    m.forEach(function (row) { row.forEach(function (v, hr) { if (v) { lo = Math.min(lo, hr); hi = Math.max(hi, hr); max = Math.max(max, v); } }); });
    var cols = hi - lo + 1, out = '<div class="us-heat" style="--cols:' + cols + '" role="table" aria-label="Focused time by weekday and hour"><span></span>';
    for (var hr = lo; hr <= hi; hr++) out += '<span class="us-hh" role="columnheader">' + (hr % 3 === 0 ? (hr % 12 || 12) + (hr < 12 ? 'a' : 'p') : '') + '</span>';
    m.forEach(function (row, d) {
      out += '<span class="us-hd" role="rowheader">' + DAYS[d] + '</span>';
      for (var hr2 = lo; hr2 <= hi; hr2++) {
        var v = row[hr2], a = v ? (.14 + .76 * v / max).toFixed(2) : 0;
        out += '<i role="cell" style="--a:' + a + '" title="' + DAYS[d] + ' ' + ((hr2 % 12) || 12) + (hr2 < 12 ? 'am' : 'pm') + ': ' + dur(v) + '"></i>';
      }
    });
    return out + '</div>';
  }
  function stat(label, value) { return '<div class="us-st"><dt>' + h(label) + '</dt><dd>' + value + '</dd></div>'; }
  function section(title, inner, cls) { return '<section class="us-card' + (cls ? ' ' + cls : '') + '"><h2>' + h(title) + '</h2>' + inner + '</section>'; }

  /* ---------------------------------------------------------------- the page */
  function draw() {
    var d = U.data, f = d.focus, w = d.work, a = d.app, hb = f.habits;
    page.querySelector('.us-wl').textContent = d.week.current ? 'This week · ' + d.week.label : d.week.label;
    page.querySelector('[data-us="next"]').disabled = !d.week.next;
    page.querySelector('[data-us="now"]').hidden = d.week.current;

    var out = '<section class="score us-score" aria-label="The week"><div class="score-b">' +
      card('Focused time', dur(f.seconds), delta(f.seconds, f.prior_seconds)) +
      card('Focus sessions', num(f.sessions), f.sessions ? '<span class="us-sub">' + dur(f.seconds / f.sessions) + ' each</span>' : '') +
      card('Revenue-linked', f.seconds ? pct(f.revenue_seconds, f.seconds) + '%' : '—', f.seconds ? '<span class="us-sub">' + dur(f.revenue_seconds) + ' of focus</span>' : '') +
      card('Tasks finished', num(w.completed), delta(w.completed, w.prior_completed)) +
      card('Time in the app', dur(a.active_seconds), delta(a.active_seconds, a.prior_active_seconds)) +
      '</div></section>';

    /* focus */
    var tasks = f.tasks.length ? '<table class="us-tbl"><thead><tr><th>Task</th><th>Loop</th><th class="n">Sessions</th><th class="n">Time</th></tr></thead><tbody>' +
      f.tasks.map(function (t) {
        return '<tr><td><span class="us-tt">' + (t.done ? '<span class="us-done" title="Done">' + ic('check') + '</span>' : '') + h(t.title || 'Deleted task') + '</span></td>' +
          '<td>' + (t.loop && window.chip ? chip(t.loop) : '<span class="us-mute">—</span>') + '</td><td class="n">' + t.sessions + '</td><td class="n">' + dur(t.seconds) + '</td></tr>';
      }).join('') + '</tbody></table>' : '<p class="us-empty">No focus sessions this week.</p>';
    var outc = OUTCOMES.filter(function (o) { return hb.outcomes[o[0]]; });
    var habits = f.sessions ? '<dl class="us-dl">' +
      (hb.timed ? stat('Planned → focused', Math.round(hb.planned_minutes) + 'm → ' + Math.round(hb.focused_minutes) + 'm') +
        stat('Time added', hb.added_sessions ? hb.added_sessions + ' of ' + hb.timed + ' · +' + hb.added_minutes + 'm' : 'None') +
        stat('Paused', hb.paused_sessions ? hb.paused_sessions + ' of ' + hb.timed + ' · ' + hb.pauses + (hb.pauses === 1 ? ' pause' : ' pauses') : 'Never') : '') +
      (hb.manual_sessions ? stat('Logged by hand', hb.manual_sessions + ' · ' + dur(hb.manual_seconds)) : '') +
      stat('Time’s up', hb.time_up ? hb.time_up + ' · kept going ' + hb.keep_going + ', +5 ' + hb.more : 'Never') +
      stat('Stepped away', hb.stepped_away ? num(hb.stepped_away) : 'Never') +
      '</dl>' + bars(outc, function (o) { return o[1]; }, function (o) { return hb.outcomes[o[0]]; }, function (v) { return num(v); }, '') : '<p class="us-empty">No focus sessions this week.</p>';
    out += '<div class="us-grid"><div class="us-main">' +
      section('Focused time', trend(f.trend, d.week.current, d.releases), 'us-wide') +
      section('When you focus', f.seconds ? '<div class="us-scroll">' + heat(f.heat) + '</div>' : '<p class="us-empty">No focus sessions this week.</p>') +
      section('Top tasks', tasks) +
      section('Timer habits', habits) +
      '</div><div class="us-side">' +
      section('By loop', bars(f.by_loop, function (r) { return h(loopName(r.loop)); }, function (r) { return r.seconds; }, dur, 'No focus sessions this week.')) +
      section('By channel', bars(f.by_channel, function (r) { return h(r.channel || 'No channel'); }, function (r) { return r.seconds; }, dur, 'No focus sessions this week.')) +
      section('By project', bars(f.by_project, function (r) { return h(r.project || 'No project'); }, function (r) { return r.seconds; }, dur, 'No focus sessions this week.')) +
      '</div></div>';

    /* work */
    var actors = (w.actors.ui || 0) + (w.actors.claude || 0);
    out += '<h2 class="us-h">Work</h2><div class="us-grid"><div class="us-main">' +
      section('The week', '<dl class="us-dl us-cols">' +
        stat('Tasks created', num(w.created)) + stat('Tasks finished', num(w.completed)) +
        stat('Subtasks finished', num(w.subtasks_completed)) + stat('Tests started', num(w.tests_started)) +
        stat('Tests closed', num(w.tests_closed)) + stat('Comments', num(w.comments)) + stat('Edits', num(w.edits)) +
        stat('Due dates moved', w.reschedules ? num(w.reschedules) + ' · ' + (w.rescheduled_days > 0 ? '+' : '') + w.rescheduled_days + ' days' : 'None') +
        '</dl>' + (actors ? '<div class="us-split" role="img" aria-label="You ' + pct(w.actors.ui || 0, actors) + '%, Claude ' + pct(w.actors.claude || 0, actors) + '%">' +
          '<span class="us-sp"><i style="width:' + pct(w.actors.ui || 0, actors) + '%"></i></span>' +
          '<span class="us-spl"><span>You ' + num(w.actors.ui || 0) + '</span><span>Claude ' + num(w.actors.claude || 0) + '</span></span></div>' : '')) +
      section('Slipping', w.slipping.length ? '<table class="us-tbl"><thead><tr><th>Task</th><th class="n">Moved</th><th class="n">Days</th></tr></thead><tbody>' +
        w.slipping.map(function (t) { return '<tr><td><span class="us-tt">' + h(t.title || 'Deleted task') + '</span></td><td class="n">' + t.times + '×</td><td class="n">' + (t.days > 0 ? '+' : '') + t.days + '</td></tr>'; }).join('') +
        '</tbody></table>' : '<p class="us-empty">No due dates moved this week.</p>') +
      '</div><div class="us-side">' +
      section('Most edited', bars(w.fields, function (r) { return h(fieldName(r.field)); }, function (r) { return r.n; }, num, 'No edits this week.')) +
      '</div></div>';

    /* the app */
    var missed = a.missed.length ? '<ul class="us-list">' + a.missed.map(function (m) { return '<li><span>' + h(m.query) + '</span><b>' + (m.n > 1 ? m.n + '×' : '') + '</b></li>'; }).join('') + '</ul>' : '';
    var picked = Object.keys(a.picked).filter(function (k) { return k !== 'none'; });
    out += '<h2 class="us-h">The app</h2><div class="us-grid"><div class="us-main">' +
      section('Time per page', bars(a.pages, function (p) { return h(pageName(p.page)); }, function (p) { return p.seconds; },
        function (v, p) { return dur(v) + '<small>' + p.visits + '×</small>'; }, 'No pages recorded this week.')) +
      section('Search', a.searches ? '<dl class="us-dl us-cols">' + stat('Searches', num(a.searches)) +
        stat('Opened a result', num(a.searches - (a.picked.none || 0))) + stat('Found nothing or left', num(a.picked.none || 0)) +
        picked.map(function (k) { return stat('Opened ' + (PICKS[k] || k), num(a.picked[k])); }).join('') + '</dl>' +
        (missed ? '<h3>No result opened</h3>' + missed : '') : '<p class="us-empty">No searches this week.</p>') +
      '</div><div class="us-side">' +
      section('Most used', bars(a.actions, function (r) { return h(actName(r.action)); }, function (r) { return r.n; }, num, 'No buttons recorded this week.')) +
      section('On the boards', '<dl class="us-dl">' +
        Object.keys(BOARD).map(function (k) { return a.board[k] ? stat(BOARD[k], num(a.board[k])) : ''; }).join('') +
        stat('Comment drawers', num(a.threads)) + stat('Undo', num(a.undo)) + '</dl>' +
        (a.fields.length ? '<h3>Fields opened</h3>' + bars(a.fields, function (r) { return h(fieldName(r.field)); }, function (r) { return r.n; }, num, '') : '')) +
      '</div></div>';
    out += '<section class="us-card us-impact" aria-label="Before and after a release"></section>';
    body.innerHTML = out;
    drawImpact();
  }

  function per(key, v) {                             // a per-day figure: minutes as time, counts to one decimal
    if (v == null) return '<span class="us-mute" title="Not recorded yet">—</span>';
    return /^(focus_minutes|app_minutes|page:)/.test(key) ? dur(v * 60) : String(Math.round(v * 10) / 10);
  }
  function change(f) {
    if (f.change == null) return '';
    var good = f.better == null || !f.change ? 'neu' : ((f.change > 0) === (f.better === 'up') ? 'up' : 'down');
    return '<span class="dl ' + good + '">' + (f.change ? ic(f.change > 0 ? 'up' : 'down') : '') + '<b>' + Math.abs(f.change) + '%</b></span>';
  }
  function range(a, b) {
    var f = function (x) { return new Date(x + 'T00:00:00').toLocaleDateString('en-US', { month: 'short', day: 'numeric' }); };
    return a === b ? f(a) : f(a) + ' – ' + f(b);
  }
  function drawImpact() {
    var el = page.querySelector('.us-impact'); if (!el) return;
    var d = U.impact;
    if (!d) { el.innerHTML = '<h2>Before and after a release</h2><p class="us-empty">Loading…</p>'; return; }
    if (d.error) { el.innerHTML = '<h2>Before and after a release</h2><p class="us-empty">' + h(d.error) + '</p>'; return; }
    var groups = [['', function (k) { return k.indexOf(':') < 0; }], ['Minutes per page', function (k) { return k.indexOf('page:') === 0; }],
      ['Buttons', function (k) { return k.indexOf('action:') === 0; }]];
    var rows = groups.map(function (g) {
      var fs = d.figures.filter(function (f) { return g[1](f.key); });
      if (!fs.length) return '';
      return (g[0] ? '<tr class="us-ig"><th colspan="4">' + g[0] + '</th></tr>' : '') + fs.map(function (f) {
        var label = f.key.indexOf('page:') === 0 ? pageName(f.label) : f.key.indexOf('action:') === 0 ? actName(f.label) : f.label;
        return '<tr><td>' + h(label) + '</td><td class="n">' + per(f.key, f.before) + '</td><td class="n">' + per(f.key, f.after) +
          '</td><td class="n">' + change(f) + '</td></tr>';
      }).join('');
    }).join('');
    var ov = d.overlaps.length ? '<p class="us-ov">Also released in these days: ' + d.overlaps.slice(0, 4).map(function (v) { return 'v' + h(v); }).join(', ') +
      (d.overlaps.length > 4 ? ' and ' + (d.overlaps.length - 4) + ' more' : '') + '</p>' : '';
    el.innerHTML = '<div class="us-ih"><h2>Before and after a release</h2><select class="us-sel" data-us-rel aria-label="Release">' +
      d.releases.map(function (r) {
        return '<option value="' + h(r.version) + '"' + (r.version === d.release.version ? ' selected' : '') + '>v' + h(r.version) + ' · ' + h(r.title) + '</option>';
      }).join('') + '</select></div>' +
      '<p class="us-iw">' + d.before.days + ' days before · ' + range(d.before.start, d.before.end) + '<span>' + d.after.days + (d.after.days === 1 ? ' day' : ' days') +
      ' after · ' + range(d.after.start, d.after.end) + '</span></p>' +
      '<table class="us-tbl us-itbl"><thead><tr><th>Per day</th><th class="n">Before</th><th class="n">After</th><th class="n"></th></tr></thead><tbody>' + rows + '</tbody></table>' + ov;
  }

  /* ---------------------------------------------------------------- routing */
  document.addEventListener('admin:page', function (e) {
    U.on = e.detail === 'usage';
    if (U.on) load();
  });
  window.addEventListener('focus', function () { if (U.on && !document.hidden) { load(); if (U.impact) loadImpact(false); } });
  window.__admin.route();                           // the address may already be #admin/usage
  window.__usage = U;
})();
