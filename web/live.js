/* live.js: connects the generated dashboard page to the local backend.

   How it works
   - The mockup keeps its data in globals (TASKS, TESTS, GROUPS, ...) and edits them in place.
     This file loads real data into those same globals, then watches them: every half second it
     compares each tracked field with what the server last confirmed and sends only the
     differences. New rows are POSTed, changed fields PATCHed, removed rows DELETEd (after the
     mockup's 7 second Undo window). So new design work in the mockup needs no re-wiring.
   - Translation between the mockup's shapes and the API lives in the "adapters" below, in one
     place. Change the backend or the mockup, and only these functions need to follow.
   - Ids stay stable during a session (a new task keeps its local id), so nothing re-renders
     under your cursor when a save completes. The next full load uses the server's ids.
*/
(function () {
  'use strict';
  if (typeof TASKS === 'undefined' || typeof renderProjects !== 'function') {
    document.body.classList.remove('live-loading');
    console.error('live.js: mockup globals not found; page left as the mockup.');
    return;
  }

  /* =============================================================== state */
  var S = {
    ready: false, busy: false, again: false, lastBoot: null, lastKpi: null,
    tasks: {}, tests: {}, events: {}, subs: {}, // server ids we know about -> true
    groups: { task: [], test: [] },            // last group lists the server confirmed [{id,name}]
    order: { task: {}, test: {}, sub: {} },    // last item order the server confirmed, per group / per parent task
    delAt: {}, settings: {}, daily: {}, hasKpi: false, win: {}, offline: false, rendering: false, feeds: [], bars: {},
    campaigns: [], campComments: {}                 // read-only here; campaigns.js owns the Campaigns page
  };
  var FT = ['t', 'l', 'ch', 'pr', 'tl', 'due', 'est', 'col', 'link', 'g', 'owns', 'cid', 'ws'];   // tracked task fields (cid = campaign id, ws = workstream)
  var FT_ALL = FT.concat(['top3']);
  var FS = ['n', 'l', 'm', 's', 'h', 'ch', 'tl', 'owns', 'g', 'r', 'w'];            // tracked test fields
  var FE = ['t', 's', 'e'];                                                         // tracked calendar events
  var FSUB = ['t', 'col', 'pr', 'due', 'owns'];                                      // tracked subtask fields
  var UNSORTED = 'Unsorted';
  var UNDO_MS = 7800;                                                                // mockup Undo toast is 7s

  /* ============================================================ utilities */
  function pad(n) { return ('0' + n).slice(-2); }
  function isoOf(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function parseIso(s) { var p = s.split('-'); return new Date(+p[0], +p[1] - 1, +p[2], 12); }
  function addD(d, n) { var x = new Date(d.getTime()); x.setDate(x.getDate() + n); return x; }
  function diffDays(a, b) { return Math.round((parseIso(typeof b === 'string' ? b : isoOf(b)) - (typeof a === 'string' ? parseIso(a) : a)) / 864e5); }
  function mondayOf(d) { return addD(d, -((d.getDay() + 6) % 7)); }
  function hid(o, k, v) { Object.defineProperty(o, k, { value: v, writable: true, configurable: true, enumerable: false }); }
  function jstr(v) { return JSON.stringify(v === undefined ? null : v); }
  function snapshot(o, fields) { var s = {}; fields.forEach(function (f) { s[f] = jstr(o[f]); }); return s; }
  function changed(o, fields) { var s = o._o || {}; return fields.filter(function (f) { return jstr(o[f]) !== s[f]; }); }
  function mdOf(iso) { return iso ? iso2md(iso.slice(0, 10)) : ''; }
  /* Comment stamp: "Oct 20, 3:42 PM" (adds the year when it is not this year). Server stamps are local "YYYY-MM-DD HH:MM:SS". */
  function stampOf(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/.exec(iso || ''); if (!m) return '';
    var out = iso2md(m[1] + '-' + m[2] + '-' + m[3]);
    if (+m[1] !== new Date().getFullYear()) out += ', ' + m[1];
    if (m[4] == null) return out;
    var h = +m[4];
    return out + ', ' + (h % 12 || 12) + ':' + m[5] + ' ' + (h < 12 ? 'AM' : 'PM');
  }
  window.stampOf = stampOf;
  window.nowStamp = function () { var d = new Date(); return stampOf(isoOf(d) + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())); };
  function reqEl(sel) { return document.querySelector(sel); }

  var realNow = new Date();
  window.TODAY = isoOf(realNow);

  /* The mockup's md2iso assumed 2026. Pick the year nearest to today instead. */
  window.md2iso = function (s) {
    var m = /([A-Z][a-z]{2}) (\d+)/.exec(s || ''); if (!m) return '';
    var i = MON.indexOf(m[1]); if (i < 0) return '';
    var ty = realNow.getFullYear(), tm = realNow.getMonth(), y = ty;
    if (i - tm > 6) y = ty - 1; else if (tm - i > 6) y = ty + 1;
    return y + '-' + pad(i + 1) + '-' + pad(+m[2]);
  };

  function api(method, path, body) {
    return fetch('/api' + path, {
      method: method, headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
      body: body !== undefined ? JSON.stringify(body) : undefined, cache: 'no-store'
    }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (j) {
        if (!r.ok) { var e = new Error((j && j.error) || ('Request failed (' + r.status + ')')); e.status = r.status; throw e; }
        return j;
      });
    }, function (err) { var e = new Error('Network error'); e.network = true; e.cause = err; throw e; });
  }

  /* ---------- people: owner is plain text on the server, initials in the UI ---------- */
  function ownerName(k) { return k ? personName(k).replace(/ \(.*/, '') : ''; }
  /* the people list comes from the server: PEOPLE = [initials, "Name (Role)", id]; archived people go in PEOPLE_OFF */
  function setPeople(list) {
    PEOPLE.length = 0;
    Object.keys(PEOPLE_OFF).forEach(function (k) { delete PEOPLE_OFF[k]; });
    (list || []).forEach(function (p) {
      PEOPLE.push([p.initials, p.role ? p.name + ' (' + p.role + ')' : p.name, p.id]);
      if (!p.active) PEOPLE_OFF[p.initials] = true;
    });
  }
  /* comment authors are free text, not people: they get initials for their avatar but are never offered as owners */
  function initialFor(name) {
    if (!name) return '';
    var n = String(name).trim(), low = n.toLowerCase(), i;
    for (i = 0; i < PEOPLE.length; i++) if (PEOPLE[i][1].replace(/ \(.*/, '').toLowerCase() === low) return PEOPLE[i][0];
    var len = 1, ini = n.slice(0, 1).toUpperCase();
    while (PEOPLE.some(function (p) { return p[0] === ini; })) { len++; ini = len <= n.length ? n.slice(0, len) : n.slice(0, 1).toUpperCase() + len; }
    PEOPLE.push([ini, n]);
    PEOPLE_OFF[ini] = true;
    return ini;
  }
  function ownersOf(a) { return (a.owners || []).map(function (o) { return o.initials; }); }
  function applyOwners(x, a) { var o = ownersOf(a); x.owns = o; x.own = o[0] || ''; }
  /* what to send: person ids (a name could un-archive someone); initials with no matching person are dropped */
  function ownerIds(x) {
    return ownsOf(x).map(function (k) { var p = PEOPLE.filter(function (q) { return q[0] === k; })[0]; return p && p[2]; })
      .filter(function (id) { return id != null; });
  }

  /* ---------- groups: names on the server, ids in the UI ---------- */
  function gidFor(arr, name) { var n = name || UNSORTED, g = arr.filter(function (z) { return z.name === n; })[0]; return g ? g.id : undefined; }
  function gname(arr, id) { var g = arr.filter(function (z) { return z.id === id; })[0]; return g ? g.name : ''; }
  function setGroups(arr, prefix, list, needUnsorted) {
    arr.length = 0;
    list.forEach(function (g, i) { arr.push({ id: prefix + (i + 1), name: g.name }); });
    if ((needUnsorted || !arr.length) && !arr.some(function (g) { return g.name === UNSORTED; })) arr.push({ id: prefix + (arr.length + 1), name: UNSORTED });
  }

  /* ============================================================ adapters */
  function mkCm(c) { return { w: initialFor(c.author), t: c.body, d: stampOf(c.created_at), _id: c.id }; }
  /* attached links: the mockup keeps them in x.at = [{t: title, u: url, n: note, d: stamp}] */
  function mkAt(a) { return { t: a.title, u: a.url, n: a.note || '', d: stampOf(a.created_at), _id: a.id }; }
  function atsFor(boot, type, id) { return ((boot.attachments || {})[type] || {})[String(id)] || []; }
  function withAts(x, boot, type, id) {
    x.at = atsFor(boot, type, id).map(mkAt); hid(x, '_atIds', x.at.map(function (a) { return a._id; }));
    return x;
  }

  function mkTask(a, cms) {
    var x = {
      id: 'K' + a.id, t: a.title, l: a.loop || '', ch: a.channels.slice(), proj: a.project || '',
      pr: a.priority, tl: tlFmt(a.start_date || '', a.end_date || ''), due: a.due_date ? iso2md(a.due_date) : '—',
      est: a.est || '—', col: STATUS_OF.indexOf(a.status), link: !!a.revenue_linked, c: '',
      top3: a.top3_rank || 0, why: a.revenue_note || '', g: gidFor(GROUPS, a.project), own: ownersOf(a)[0] || '', owns: ownersOf(a),
      dd: a.completed_at ? mdOf(a.completed_at) : '', cm: cms.map(mkCm),
      cid: a.campaign_id || 0, ws: a.workstream || ''
    };
    hid(x, '_sid', a.id); hid(x, '_o', snapshot(x, FT_ALL)); hid(x, '_cmIds', x.cm.map(function (c) { return c._id; }));
    return x;
  }

  function taskBody(x, fields) {
    var b = {};
    fields.forEach(function (f) {
      if (f === 't') b.title = x.t;
      else if (f === 'l') b.loop = x.l || null;
      else if (f === 'ch') b.channels = x.ch;
      else if (f === 'pr') b.priority = x.pr;
      else if (f === 'tl') { var p = tlParse(x.tl); b.start_date = p[0] || null; b.end_date = p[1] || p[0] || null; }
      else if (f === 'due') b.due_date = md2iso(x.due) || null;
      else if (f === 'est') b.est = (x.est && x.est !== '—') ? x.est : null;
      else if (f === 'col') b.status = STATUS_OF[x.col];
      else if (f === 'link') b.revenue_linked = !!x.link;
      else if (f === 'g') b.project = gname(GROUPS, x.g) || null;
      else if (f === 'owns') b.owners = ownerIds(x);
      else if (f === 'cid') b.campaign_id = x.cid || null;
      else if (f === 'ws') b.workstream = x.ws || null;
    });
    return b;
  }

  function mkTest(a, cms) {
    var w = Object.assign({ summary: '', bg: [], variants: [['Control', ''], ['Variant', '']], results: [], log: [],
      aud: '', split: '', sample: '', guard: '' }, a.writeup || {});
    w.resultNote = a.result_note || ''; w.next = a.next_step || '';
    var closed = TEST_CLOSED_LABELS.indexOf(a.status) >= 0;
    var t = {
      id: 'T-' + a.id, n: a.title, l: a.loop || '', m: a.primary_metric || '',
      s: TST.filter(function (s) { return s[1] === a.status; })[0][0], sl: a.status, h: a.hypothesis || '',
      ch: a.channels.slice(), tl: tlFmt(a.start_date || '', a.end_date || ''), own: ownersOf(a)[0] || '', owns: ownersOf(a),
      g: gidFor(TG, a.project), r: a.result || '—', w: w, cm: cms.map(mkCm),
      closedOn: closed && a.closed_at ? mdOf(a.closed_at) : '', open: !closed, closed: closed
    };
    tAlias(t);
    hid(t, '_sid', a.id); hid(t, '_o', snapshot(t, FS)); hid(t, '_cmIds', t.cm.map(function (c) { return c._id; }));
    return t;
  }
  var TEST_CLOSED_LABELS = ['Won', 'Lost', 'Inconclusive'];

  function testBody(t, fields) {
    var b = {};
    fields.forEach(function (f) {
      if (f === 'n') b.title = t.n;
      else if (f === 'l') b.loop = t.l || null;
      else if (f === 'm') b.primary_metric = t.m || null;
      else if (f === 's') b.status = tLabel(t.s);
      else if (f === 'h') b.hypothesis = t.h || null;
      else if (f === 'ch') b.channels = t.ch;
      else if (f === 'tl') { var p = tlParse(t.tl); b.start_date = p[0] || null; b.end_date = p[1] || p[0] || null; }
      else if (f === 'owns') b.owners = ownerIds(t);
      else if (f === 'g') b.project = gname(TG, t.g) || null;
      else if (f === 'r') b.result = t.r === '—' ? null : (t.r || null);
      else if (f === 'w') {
        var w = Object.assign({}, t.w); delete w.resultNote; delete w.next; delete w.start; delete w.end; delete w.ch;
        b.writeup = w; b.result_note = t.w.resultNote || null; b.next_step = t.w.next || null;
      }
    });
    return b;
  }

  /* subtasks: the mockup keeps them in SUBS[parentId] = [ {id,t,col,pr,due,own,...} ] */
  function mkSub(a, parentId, cms) {
    var s = {
      id: parentId + '.s' + a.id, t: a.title, col: STATUS_OF.indexOf(a.status), pr: a.priority,
      due: a.due_date ? iso2md(a.due_date) : '—', own: ownersOf(a)[0] || '', owns: ownersOf(a), c: '', tl: '—', ch: [], l: '',
      link: true, dd: a.completed_at ? mdOf(a.completed_at) : '', cm: cms.map(mkCm)
    };
    hid(s, '_sid', a.id); hid(s, '_o', snapshot(s, FSUB)); hid(s, '_cmIds', s.cm.map(function (c) { return c._id; }));
    return s;
  }
  function subBody(s, fields) {
    var b = {};
    fields.forEach(function (f) {
      if (f === 't') b.title = s.t;
      else if (f === 'col') b.status = STATUS_OF[s.col];
      else if (f === 'pr') b.priority = s.pr;
      else if (f === 'due') b.due_date = md2iso(s.due) || null;
      else if (f === 'owns') b.owners = ownerIds(s);
    });
    return b;
  }
  function subList() {                                           // every subtask, flat, each knowing its parent
    var out = [];
    Object.keys(SUBS).forEach(function (pid) { SUBS[pid].forEach(function (s) { hid(s, '_pid', pid); out.push(s); }); });
    return out;
  }
  function parentSid(s) { var p = taskById(s._pid); return p && p._sid; }

  function mkEvent(a) {
    var e = { id: 'E' + a.id, t: a.title, s: a.start, e: a.end };
    hid(e, '_sid', a.id); hid(e, '_o', snapshot(e, FE));
    return e;
  }

  /* =============================================================== load */
  function loadBoard(boot) {
    setPeople(boot.people);
    S.settings = boot.settings || {};
    S.feeds = boot.feeds || [];                      // freshness of the automated feeds (the morning trials pull)
    S.campaigns = boot.campaigns || [];
    S.campComments = (boot.comments && boot.comments.campaign) || {};
    S.wrapup = boot.wrapup || null;                  // prompt time, last night's note, tomorrow's plan
    var needT = boot.tasks.some(function (t) { return !t.project; }), needS = boot.tests.some(function (t) { return !t.project; });
    setGroups(GROUPS, 'g', boot.groups.task, needT);
    setGroups(TG, 'tg', boot.groups.test, needS);
    S.groups.task = boot.groups.task.map(function (g, i) { return { id: 'g' + (i + 1), name: g.name }; });
    S.groups.test = boot.groups.test.map(function (g, i) { return { id: 'tg' + (i + 1), name: g.name }; });

    TASKS.length = 0; S.tasks = {};
    boot.tasks.forEach(function (a) { TASKS.push(withAts(mkTask(a, boot.comments.task[String(a.id)] || []), boot, 'task', a.id)); S.tasks[a.id] = true; });
    Object.keys(SUBS).forEach(function (k) { delete SUBS[k]; });
    S.subs = {};
    Object.keys(boot.subtasks || {}).forEach(function (tid) {
      var pid = 'K' + tid;
      if (!TASKS.some(function (x) { return x.id === pid; })) return;
      SUBS[pid] = boot.subtasks[tid].map(function (a) { S.subs[a.id] = true; return withAts(mkSub(a, pid, (boot.comments.subtask || {})[String(a.id)] || []), boot, 'subtask', a.id); });
    });
    TESTS.length = 0; S.tests = {};
    var maxT = 0;
    boot.tests.forEach(function (a) { TESTS.push(withAts(mkTest(a, boot.comments.test[String(a.id)] || []), boot, 'test', a.id)); S.tests[a.id] = true; maxT = Math.max(maxT, a.id); });
    S.order = orderNow();
    window.newT = maxT;                     // next local test id 'T-(max+1)' matches the server's next id
    window.newG = 1000; window.newTG = 1000;
    S.delAt = {};
  }

  /* the order of saved items on screen: tasks and tests per group (blank = no project), subtasks per parent task.
     Dragging rearranges TASKS / TESTS / SUBS in place; syncOrder sends any group whose order differs from this. */
  function orderNow() {
    var o = { task: {}, test: {}, sub: {} };
    function put(kind, arr, groups, x, key) {
      if (!x._sid) return;
      var name = gname(groups, x.g); if (name === UNSORTED) name = '';
      (o[kind][name] = o[kind][name] || []).push(x._sid);
    }
    TASKS.forEach(function (x) { put('task', TASKS, GROUPS, x); });
    TESTS.forEach(function (x) { put('test', TESTS, TG, x); });
    Object.keys(SUBS).forEach(function (pid) {
      var p = taskById(pid), ids = SUBS[pid].filter(function (s) { return s._sid; }).map(function (s) { return s._sid; });
      if (p && p._sid && ids.length > 1) o.sub[p._sid] = ids;
    });
    return o;
  }
  function orderDiffs() {                                        // [[kind, key, ids]] that differ from what the server has
    var now = orderNow(), out = [];
    ['task', 'test', 'sub'].forEach(function (kind) {
      Object.keys(now[kind]).forEach(function (key) {
        if (kind !== 'sub' && now[kind][key].length < 2 && !(S.order[kind][key] || []).length) return;
        if (jstr(now[kind][key]) !== jstr(S.order[kind][key])) out.push([kind, key, now[kind][key]]);
      });
    });
    return out;
  }
  function syncOrder() {
    var diffs = orderDiffs(), chain = Promise.resolve();
    diffs.forEach(function (d) {
      chain = chain.then(function () {
        return d[0] === 'sub' ? api('PUT', '/tasks/' + d[1] + '/subtasks/order', { ids: d[2] })
          : api('PUT', '/groups/' + d[0] + '/items', { project: d[1] || null, ids: d[2] });
      }).then(function () { S.order[d[0]][d[1]] = d[2]; });
    });
    return chain;
  }

  function loadEvents(items) {
    EVENTS.length = 0; S.events = {};
    items.filter(function (i) { return i.source === 'manual' && i.kind === 'event'; })
      .forEach(function (i) { EVENTS.push(mkEvent(i)); S.events[i.id] = true; });
    window.newE = 1000;
  }

  /* ----- KPIs: the "At a glance" block and the metric pages ----- */
  function rangeLabel(w) {
    if (!w) return '—';
    return w[0] === w[1] ? iso2md(w[1]) + ', ' + w[1].slice(0, 4) : iso2md(w[0]) + ' – ' + iso2md(w[1]) + ', ' + w[1].slice(0, 4);
  }
  function rangeShort(w) {
    if (!w) return '';
    if (w[0] === w[1]) return iso2md(w[1]);
    return iso2md(w[0]) + ' – ' + (w[0].slice(0, 7) === w[1].slice(0, 7) ? +w[1].slice(8) : iso2md(w[1]));
  }
  var PERIODS = ['7d', '28d', '30d', '90d', 'ytd'];                 // the At A Glance date menu, in order
  var PERIOD_NAMES = { '7d': 'Last 7 days', '28d': 'Last 28 days', '30d': 'Last 30 days', '90d': 'Last 90 days', ytd: 'This year' };
  var CARD_KEYS = { trials: 'free_trial_starts', paid: 'trial_to_paid', sales: 'sales_usd' };
  function loadKpis() {
    var out = {}, jobs = [], bars = {};
    PERIODS.forEach(function (p) {
      ['yoy', 'sem', 'prev'].forEach(function (c) {
        jobs.push(api('GET', '/kpis/summary?period=' + p + '&compare=' + c + '&headline=true')
          .then(function (r) { (out[p] = out[p] || {})[c] = r; }, function () { }));
      });
      // the bars under each card cover the same days as the card's number
      Object.keys(CARD_KEYS).forEach(function (n) {
        jobs.push(api('GET', '/kpis/' + CARD_KEYS[n] + '/bars?period=' + p)
          .then(function (r) { (bars[p] = bars[p] || {})[n] = r; }, function () { }));
      });
    });
    var trends = ['free_trial_starts', 'trial_to_paid', 'sales_usd'], tr = { weekly: {}, daily: {} };
    trends.forEach(function (k) {
      ['weekly', 'daily'].forEach(function (g) {
        jobs.push(api('GET', '/kpis/' + k + '/trend?grain=' + g + '&buckets=' + (g === 'weekly' ? 12 : 28))
          .then(function (r) { tr[g][k] = r.points; }, function () { tr[g][k] = []; }));
      });
    });
    var ai = { pred: null, rev: null, bd: null };   // AI search report: weekly series + how well the proxies predict, and its tables
    jobs.push(api('GET', '/ai/predictiveness?weeks=26').then(function (r) { ai.pred = r; }, function () { }));
    jobs.push(api('GET', '/ai/revenue-link?weeks=26').then(function (r) { ai.rev = r; }, function () { }));
    jobs.push(api('GET', '/breakdowns/ai').then(function (r) { ai.bd = r; }, function () { }));
    return Promise.all(jobs).then(function () { return { out: out, tr: tr, ai: ai, bars: bars }; });
  }

  /* AI search report (aiModel / aiBodyHTML in the mockup read these): real weekly series once the sync has
     written at least two weeks of AI referral sessions, otherwise the mockup's labeled sample. */
  function setAi(ai) {
    var p = ai && ai.pred, n = p ? (p.series.ai_referral_sessions || []).filter(function (x) { return x != null; }).length : 0;
    window.AI_LIVE = n >= 2 ? p : null;
    window.AI_REV = window.AI_LIVE && ai.rev ? ai.rev : null;
    window.AI_PAGES = window.AI_BOTS = null;
    if (!window.AI_LIVE || !ai.bd) return;
    ai.bd.tables.forEach(function (t) {
      if (!t.rows.length || (t.table_key !== 'ai_pages' && t.table_key !== 'crawler_bots')) return;
      var rows = t.rows.map(function (r) {
        return t.columns.map(function (c) { return c.key === 'label' ? r.label : (r[c.key] == null ? null : r[c.key]); });
      });
      var panel = { t: t.title, h: t.columns.map(function (c) { return c.label; }), c: t.columns.map(function (c) { return c.type; }), rows: rows };
      if (t.table_key === 'ai_pages') { panel.w = 1; window.AI_PAGES = panel; } else window.AI_BOTS = panel;
    });
  }

  function buildGlance(k) {
    var out = k.out, any = false;
    function metric(p, c, key) { var r = out[p] && out[p][c]; return r ? r.metrics.filter(function (m) { return m.metric_key === key; })[0] : null; }
    // 'x' = nothing to compare (shown as a dash); 'n' = still maturing (a cohort that hasn't had time to convert)
    function dPct(cur, pri) { return (cur == null || pri == null || pri === 0) ? 'x' : pctD(cur, pri); }
    S.bars = k.bars || {};
    PERIODS.forEach(function (p) {
      var yo = out[p] && out[p].yoy;
      S.win[p] = yo ? yo.window : null;
      var t = metric(p, 'yoy', 'free_trial_starts'), s = metric(p, 'yoy', 'sales_usd'), r = metric(p, 'yoy', 'trial_to_paid');
      var tS = metric(p, 'sem', 'free_trial_starts'), sS = metric(p, 'sem', 'sales_usd'), rS = metric(p, 'sem', 'trial_to_paid');
      var tP = metric(p, 'prev', 'free_trial_starts'), sP = metric(p, 'prev', 'sales_usd'), rP = metric(p, 'prev', 'trial_to_paid');
      var tc = t && t.current, sc = s && s.current, rc = r && r.current;
      if (tc != null || sc != null || rc != null) any = true;
      GLANCE[p] = {
        l: PERIOD_NAMES[p],
        m: {
          trials: [tc == null ? '—' : Math.round(tc).toLocaleString('en-US'), dPct(tc, t && t.prior), dPct(tc, tS && tS.prior), dPct(tc, tP && tP.prior)],
          // the change in the rate is shown like the others: percent change vs the comparison rate
          paid: [rc == null ? '—' : rc.toFixed(1) + '%', dPct(rc, r && r.prior), dPct(rc, rS && rS.prior), dPct(rc, rP && rP.prior)],
          sales: [sc == null ? '—' : usd(sc), dPct(sc, s && s.prior), dPct(sc, sS && sS.prior), dPct(sc, sP && sP.prior)]
        }
      };
    });
    S.hasKpi = any;
    setAi(k.ai);

    var wk = k.tr.weekly, dl = k.tr.daily, first = wk.free_trial_starts || [];
    WEEKS.length = 0; first.forEach(function (p) { WEEKS.push(iso2md(p.start)); });
    var val = function (pts, div) { return pts.map(function (p) { return p.value == null ? null : p.value / (div || 1); }); };
    WEEKLY.trials = val(wk.free_trial_starts || []); WEEKLY.paid = val(wk.trial_to_paid || []); WEEKLY.sales = val(wk.sales_usd || [], 1000);
    var dm = { trials: ['free_trial_starts', 1], paid: ['trial_to_paid', 1], sales: ['sales_usd', 1000] };
    Object.keys(dm).forEach(function (n) {
      var pts = dl[dm[n][0]] || [];
      S.daily[n] = { v: val(pts, dm[n][1]), l: pts.map(function (p) { return iso2md(p.start); }) };
    });
  }

  /* Under each At A Glance card: a warning only when its feed is stale or the last pull failed
     (data_feeds, written by the morning routine's files). */
  var FEED_OF = { trials: 'trials', paid: 'trials' };
  function feedNote(n) {
    var f = S.feeds.filter(function (x) { return x.feed === FEED_OF[n]; })[0];
    if (!f || f.status === 'ok') return null;
    if (f.status === 'never') return { cls: 'warn', txt: 'Waiting for the first automatic pull', tip: f.last_error || '' };
    if (f.status === 'stale') return { cls: 'bad', txt: 'Stale: data is ' + f.days_behind + ' days old', tip: f.last_error || 'No pull has arrived recently' };
    return { cls: 'warn', txt: 'Last pull failed; showing ' + iso2md(f.data_through), tip: f.last_error || '' };
  }
  function cardNotes() {
    $$('.sc[data-m]').forEach(function (el) {
      var n = el.dataset.m, note = el.querySelector('.live-asof'), fn = feedNote(n);
      if (!note) { note = document.createElement('div'); note.className = 'live-asof'; el.insertBefore(note, el.querySelector('.yb')); }
      note.innerHTML = fn ? '<span class="live-feed ' + fn.cls + '" title="' + esc(fn.tip) + '">' + esc(fn.txt) + '</span>' : '';
      note.hidden = !fn;
    });
  }
  window.renderGlance = (function (orig) { return function () { var r = orig.apply(this, arguments); cardNotes(); drawToday(); return r; }; })(window.renderGlance);
  /* The bars under each card: the same days as the card's number (kpi_bars), so they change with the period.
     A day per bar up to a month, then weeks, then months; counts are per day so a short bar isn't a partial one. */
  window.drawToday = function () {
    var per = S.bars[curP] || {};
    $$('.sc[data-m]').forEach(function (el) {
      var n = el.dataset.m, b = per[n], box = el.querySelector('.yb');
      if (!box) return;
      if (!b) { drawBars(box, [], [], FMT[n], 60, n === 'paid', false); return; }
      var div = n === 'sales' ? 1000 : 1;
      var vals = b.bars.map(function (x) { return x.value == null ? null : x.value / div; });
      var labels = b.bars.map(function (x) { return b.grain === 'day' ? iso2md(x.start) : rangeShort([x.start, x.end]); });
      var fmt = b.per_day ? function (x) { return FMT[n](x) + ' a day'; } : FMT[n];
      drawBars(box, vals, labels, fmt, 60, n === 'paid', false);
    });
  };

  window.dailySeries = function (k) { return S.daily[k] || { v: [], l: [] }; };
  window.deltaOf = (function (orig) { return function (c) { return c === 'x' ? { up: null, txt: 'No comparison' } : orig(c); }; })(window.deltaOf);
  window.scaleF = (function (orig) { return function () { var v = orig(); return isFinite(v) && v > 0 ? v : 1; }; })(window.scaleF);
  window.parseNum = (function (orig) { return function (s) { var n = orig(s); return isNaN(n) ? 0 : n; }; })(window.parseNum);
  window.drawBars = (function (orig) {
    return function (el, vals) {
      if (!vals.some(function (x) { return x != null; })) { el.style.height = ''; el.innerHTML = '<span class="live-empty">No data yet</span>'; return; }
      return orig.apply(null, arguments);
    };
  })(window.drawBars);
  window.ctlHTML = function () {
    var w = S.win, lab = function (p) { return w[p] ? rangeShort(w[p]) : ''; };
    return '<div class="dsel"><button class="btn dBtn" aria-haspopup="listbox" aria-expanded="false"><svg class="ic"><use href="#i-cal"/></svg><span class="dLabel"></span><svg class="ic"><use href="#i-chd"/></svg></button>' +
      '<div class="dpop dPop" role="listbox" aria-label="Date range" hidden>' +
      PERIODS.map(function (p) { return '<button role="option" data-p="' + p + '"><span>' + PERIOD_NAMES[p] + '</span><small>' + lab(p) + '</small></button>'; }).join('') +
      '</div></div>' +
      '<div class="dsel"><button class="btn cBtn" aria-haspopup="listbox" aria-expanded="false"><span class="cLabel"></span><svg class="ic"><use href="#i-chd"/></svg></button>' +
      '<div class="dpop cpop cPop" role="listbox" aria-label="Compare to" hidden>' +
      '<button role="option" data-c="yoy"><span>Last year</span><small>same weekdays</small></button>' +
      '<button role="option" data-c="sem"><span>Last year, by semester week</span></button>' +
      '<button role="option" data-c="prev"><span>Previous period</span></button></div></div>';
  };

  /* ============================================================ rendering */
  function editing() {
    var a = document.activeElement;
    if (a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA' || a.isContentEditable)) return true;
    // every .cpop counts: the Compare dropdown shares the class with the task/test popup, which comes later in the page
    var open = $$('.cpop').some(function (p) { return !p.hidden; }), m = document.querySelector('.smenu');
    return open || !!(m && !m.hidden);
  }

  function chrome() {
    var open = TASKS.filter(function (x) { return x.col !== 4; }).length;
    var live = TESTS.filter(function (x) { return x.s === 'run'; }).length;
    var np = reqEl('#nav a[href="#projects"] .count'), nt = reqEl('#nav a[href="#tests"] .count');
    if (np) np.textContent = open;
    if (nt) nt.textContent = live + ' live';
    var h = realNow.getHours(), hello = reqEl('#v-today .hello');   // scoped: the gallery tiles hold clones
    if (hello) hello.textContent = (h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening') + ', Jack.';
    var hs = reqEl('#v-today .hello-sub');
    if (hs) {
      var badge = hs.querySelector('.sample');
      hs.firstChild.nodeValue = realNow.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' }) + ' ';
      if (badge) {
        badge.textContent = S.hasKpi ? 'Live' : 'No data yet';
        badge.title = S.hasKpi ? 'At A Glance reads the daily sync (Power BI Free Trial Waterfall and Simple Nursing Performance models)'
          : 'Run the daily sync to fill in At A Glance';
      }
    }
  }

  function renderKpiParts() {
    $$('.ctl').forEach(function (x) { x.innerHTML = ctlHTML(); });
    if (!GLANCE[curP]) curP = '30d';
    window.curLabel = GLANCE[curP].l;
    drawToday(); renderGlance();
    if ($('#v-metric').classList.contains('is-active')) renderMetric(curM);
  }

  function renderBoards() {
    commit();                                // projects, top 3, tests, calendar, loops, open thread
    renderGantt();
    chrome();
    document.dispatchEvent(new Event('live:render'));      // other modules (wrap-up) redraw their parts
  }

  /* ---------- usage record: when you open the app and how long you are actually using it ---------- */
  var lastInput = Date.now();
  ['mousemove', 'keydown', 'pointerdown', 'scroll', 'touchstart'].forEach(function (ev) {
    window.addEventListener(ev, function () { lastInput = Date.now(); }, { passive: true, capture: true });
  });
  function ping(force) {
    if (!S.ready && !force) return Promise.resolve();
    if (!force && (document.hidden || Date.now() - lastInput > 5 * 60 * 1000)) return Promise.resolve();   // idle or in the background
    return api('POST', '/sessions/ping', { session_id: S.sessionId || null }).then(function (r) {
      S.sessionId = r.id; S.session = r;
    }, function () { });
  }
  setInterval(ping, 60000);

  var pendingRender = false;
  function render(force) {
    if (!force && editing()) { pendingRender = true; return; }
    pendingRender = false;
    renderBoards();
  }
  function flushRender() { setTimeout(function () { if (pendingRender && !editing()) render(true); }, 60); }
  document.addEventListener('focusout', flushRender, true);
  document.addEventListener('cp:close', flushRender);      // hiding the popup does not always fire focusout

  window.renderTop3 = (function (orig) {
    return function () {
      orig();
      var box = $('#top3');
      if (box && !box.children.length) box.innerHTML = '<p class="live-empty">No Top 3 yet. Ask Claude to set it, or pick tasks in Projects.</p>';
    };
  })(window.renderTop3);

  /* the Timeline view of Projects, built from real task dates instead of sample bars */
  window.renderGantt = function () {
    var box = $('#pgantt'); if (!box) return;
    var start = mondayOf(realNow), span = 28, i;
    var wk = [0, 1, 2, 3].map(function (n) { return iso2md(isoOf(addD(start, 7 * n))); });
    var out = '<div class="g-head"><div>Project</div>' + wk.map(function (w) { return '<div>' + w + '</div>'; }).join('') + '</div>', rows = 0;
    GROUPS.forEach(function (g) {
      var bars = [], loops = {};
      TASKS.filter(function (x) { return x.g === g.id && x.col !== 4; }).forEach(function (x) {
        var p = tlParse(x.tl), s = p[0] || md2iso(x.due), e = p[1] || md2iso(x.due);
        if (!s) return;
        var a = diffDays(start, s), b = diffDays(start, e || s);
        if (b < 0 || a > span - 1) return;
        bars.push([Math.max(a, 0), Math.min(b, span - 1), x.t]);
        if (x.l) loops[x.l] = (loops[x.l] || 0) + 1;
      });
      if (!bars.length) return;
      rows++;
      var loop = Object.keys(loops).sort(function (p, q) { return loops[q] - loops[p]; })[0] || '';
      out += '<div class="g-row"><div class="g-name"><span>' + esc(g.name) + '</span><small>' + (loop ? chip(loop) : '') + '</small></div><div class="g-lane" data-l="' + loop + '">';
      bars.forEach(function (b) { out += '<div class="g-bar" style="left:' + (b[0] / span * 100) + '%;width:' + ((b[1] - b[0] + 1) / span * 100) + '%">' + esc(b[2]) + '</div>'; });
      out += '</div></div>';
    });
    if (!rows) out += '<p class="live-empty">No dated tasks in the next four weeks. Add a timeline to a task and it shows up here.</p>';
    box.innerHTML = out;
    if (rows) {
      var td = (diffDays(start, window.TODAY) + 0.5) / span * 100;
      $$('#pgantt .g-lane').forEach(function (r) { var m = document.createElement('div'); m.className = 'g-today'; m.style.left = td + '%'; r.appendChild(m); });
    }
  };

  /* completion dates: the mockup hardcodes "Oct 9"; use the real day right away */
  window.setStatus = (function (orig) {
    return function (id, col) {
      var x = taskById(id), was = x && x.col;
      orig(id, col);
      if (x && col === 4 && was !== 4) { x.dd = iso2md(window.TODAY); renderProjects(); renderTop3(); }
    };
  })(window.setStatus);

  /* sample-data banners on the parts that have no real source yet */
  function banner(host, text) {
    if (!host || host.querySelector(':scope > .live-banner')) return;
    var b = document.createElement('div');
    b.className = 'live-banner';
    b.innerHTML = '<span class="sample">Sample data</span><span>' + text + '</span>';
    host.insertBefore(b, host.firstChild);
  }
  window.renderReporting = (function (orig) {
    return function (tab) {
      orig(tab);
      if (tab === 'ai' && window.AI_LIVE) {
        var fake = [!window.AI_PAGES && 'page', !window.AI_BOTS && 'crawler'].filter(Boolean);
        if (fake.length) banner(reqEl('#v-reporting'), 'The AI traffic, proxy signals and predictions are <b>real</b>. The ' + fake.join(' and ') + (fake.length > 1 ? ' tables are' : ' table is') + ' <b>sample data</b> until the sync writes ' + (fake.length > 1 ? 'them' : 'it') + '.');
        return;
      }
      banner(reqEl('#v-reporting'), 'These Reporting numbers are <b>sample data</b>. Search Console, AI search and Klaviyo are not connected to the dashboard yet.');
    };
  })(window.renderReporting);
  window.renderLoop = (function (orig) {
    return function (l) {
      orig(l);
      banner(reqEl('#v-loops'), 'Loop funnels and trends are <b>sample data</b> until their sources are connected.');
    };
  })(window.renderLoop);
  function markChannels() {
    $$('.sec-h h2').forEach(function (h) {
      if (h.textContent.trim().indexOf('Channels') === 0 && !h.querySelector('.sample')) h.insertAdjacentHTML('beforeend', ' <span class="sample" style="margin-left:8px">Sample data</span>');
    });
  }

  /* ============================================================== syncing */
  function dirty() {
    if (!S.ready) return false;
    var i, x, now = Date.now();
    for (i = 0; i < TASKS.length; i++) {
      x = TASKS[i];
      if (!x._sid) { if (x.t && String(x.t).trim()) return true; continue; }
      if (changed(x, FT).length || changed(x, ['top3']).length && x.col !== 4) return true;
      if (cmDirty(x) || atDirty(x)) return true;
    }
    for (i = 0; i < TESTS.length; i++) {
      x = TESTS[i];
      if (!x._sid) return true;
      if (changed(x, FS).length || cmDirty(x) || atDirty(x)) return true;
    }
    for (i = 0; i < EVENTS.length; i++) { x = EVENTS[i]; if (!x._sid || changed(x, FE).length) return true; }
    var subs = subList();
    for (i = 0; i < subs.length; i++) {
      x = subs[i];
      if (!x._sid) { if (x.t && String(x.t).trim()) return true; continue; }
      if (changed(x, FSUB).length || cmDirty(x) || atDirty(x)) return true;
    }
    if (missing(TASKS, S.tasks) || missing(TESTS, S.tests) || missing(EVENTS, S.events) || missing(subs, S.subs)) return true;
    return groupsDirty('task') || groupsDirty('test') || orderDiffs().length > 0;
  }
  function cmDirty(x) {
    var cm = x.cm || [], ids = cm.map(function (c) { return c._id; });
    return cm.some(function (c) { return !c._id; }) || (x._cmIds || []).some(function (id) { return ids.indexOf(id) < 0; });
  }
  function atDirty(x) {
    var at = x.at || [], ids = at.map(function (a) { return a._id; });
    return at.some(function (a) { return !a._id; }) || (x._atIds || []).some(function (id) { return ids.indexOf(id) < 0; });
  }
  function missing(list, known) {
    var present = {}; list.forEach(function (x) { if (x._sid) present[x._sid] = 1; });
    return Object.keys(known).some(function (sid) { return !present[sid]; });
  }
  function groupsDirty(kind) {
    var arr = kind === 'task' ? GROUPS : TG, last = S.groups[kind];
    if (arr.length !== last.length) return true;
    return arr.some(function (g, i) { return !last[i] || last[i].id !== g.id || last[i].name !== g.name; });
  }

  function syncGroups(kind) {
    var arr = kind === 'task' ? GROUPS : TG, last = S.groups[kind], chain = Promise.resolve();
    arr.forEach(function (g) {                                   // renames first
      var l = last.filter(function (z) { return z.id === g.id; })[0];
      if (l && l.name !== g.name) chain = chain.then(function () { return api('POST', '/groups/' + kind + '/rename', { from: l.name, to: g.name }); }).then(function () { l.name = g.name; });
    });
    return chain.then(function () {                              // then new groups and order
      var gone = last.filter(function (l) { return !arr.some(function (g) { return g.id === l.id; }); });
      var have = last.filter(function (l) { return arr.some(function (g) { return g.id === l.id; }); }).map(function (l) { return l.name; });
      var names = arr.map(function (g) { return g.name; });
      if (jstr(have) !== jstr(names)) return api('PUT', '/groups/' + kind, { names: names });
    }).then(function () {
      var gone = last.filter(function (l) { return !arr.some(function (g) { return g.id === l.id; }); });
      S.groups[kind] = arr.map(function (g) { return { id: g.id, name: g.name }; }).concat(gone);
    });
  }
  function syncGroupDeletes(kind) {
    var arr = kind === 'task' ? GROUPS : TG, last = S.groups[kind];
    var gone = last.filter(function (l) { return !arr.some(function (g) { return g.id === l.id; }); });
    var chain = Promise.resolve();
    gone.forEach(function (l) {
      chain = chain.then(function () { return api('POST', '/groups/' + kind + '/delete', { name: l.name, move_to: arr[0] ? arr[0].name : null }); });
    });
    return chain.then(function () { S.groups[kind] = arr.map(function (g) { return { id: g.id, name: g.name }; }); });
  }

  function syncRows(list, known, delKey, o) {
    var chain = Promise.resolve();
    list.slice().forEach(function (x) {
      if (!x._sid) {
        if (o.skip && o.skip(x)) return;
        var snap = snapshot(x, o.snapFields);
        chain = chain.then(function () { return api('POST', o.createPath ? o.createPath(x) : o.path, o.body(x, o.fields)); }).then(function (r) {
          hid(x, '_sid', r.id); hid(x, '_o', snap); known[r.id] = true; if (o.adopt) o.adopt(x, r);
        });
      } else {
        var ch = changed(x, o.fields);
        if (!ch.length) return;
        var snap2 = snapshot(x, ch);
        chain = chain.then(function () { return api('PATCH', o.path + '/' + x._sid, o.body(x, ch)); }).then(function (r) {
          Object.assign(x._o, snap2); if (o.adopt) o.adopt(x, r);
        });
      }
    });
    return chain.then(function () {                              // removals wait out the Undo window
      var present = {}, now = Date.now(), c2 = Promise.resolve();
      list.forEach(function (x) { if (x._sid) present[x._sid] = 1; });
      Object.keys(known).forEach(function (sid) {
        var k = delKey + sid;
        if (present[sid]) { delete S.delAt[k]; return; }
        if (!S.delAt[k]) S.delAt[k] = now;
        if (now - S.delAt[k] > UNDO_MS) {
          c2 = c2.then(function () {
            // already gone is fine: deleting a task removes its subtasks on the server
            return api('DELETE', o.path + '/' + sid).catch(function (e) { if (!/not found/.test(e.message)) throw e; });
          }).then(function () { delete known[sid]; delete S.delAt[k]; });
        }
      });
      return c2;
    });
  }

  function adoptOwners(x, r) {                                   // the server's answer for owners (a new task gets 'J' locally)
    if (!r.owners) return;
    var o = ownersOf(r);
    if (jstr(x.owns) === x._o.owns) { x.owns = o; x.own = o[0] || ''; x._o.owns = jstr(x.owns); }
  }
  function adoptTask(x, r) {
    adoptOwners(x, r);
    x.dd = r.completed_at ? mdOf(r.completed_at) : '';
    if (jstr(x.top3) === x._o.top3) { x.top3 = r.top3_rank || 0; x._o.top3 = jstr(x.top3); }
  }
  function syncTasks() {
    return syncRows(TASKS, S.tasks, 't', {
      path: '/tasks', fields: FT, snapFields: FT_ALL, body: taskBody, adopt: adoptTask,
      skip: function (x) { return !(x.t && String(x.t).trim()); }
    });
  }
  function syncTests() { return syncRows(TESTS, S.tests, 's', { path: '/tests', fields: FS, snapFields: FS, body: testBody, adopt: adoptOwners }); }
  function adoptSub(s, r) { adoptOwners(s, r); s.dd = r.completed_at ? mdOf(r.completed_at) : ''; }
  function syncSubs() {
    return syncRows(subList(), S.subs, 'u', {
      path: '/subtasks', fields: FSUB, snapFields: FSUB, body: subBody, adopt: adoptSub,
      createPath: function (s) { return '/tasks/' + parentSid(s) + '/subtasks'; },
      skip: function (s) { return !(s.t && String(s.t).trim()) || !parentSid(s); }    // wait until the parent exists
    });
  }
  function syncEvents() {
    return syncRows(EVENTS, S.events, 'e', {
      path: '/calendar/items', fields: FE, snapFields: FE,
      body: function (e, f) { var b = { title: e.t, start_date: e.s, end_date: e.e || e.s }; if (f === FE) b.kind = 'event'; return b; }
    });
  }
  function syncTop3() {
    var moved = TASKS.filter(function (x) { return x._sid && x.col !== 4 && changed(x, ['top3']).length; });
    if (!moved.length) return Promise.resolve();
    var want = TASKS.filter(function (x) { return x._sid && x.top3 && x.col !== 4; })
      .sort(function (a, b) { return a.top3 - b.top3; });
    return api('PUT', '/top3', { task_ids: want.map(function (x) { return x._sid; }) }).then(function () {
      var set = {}; want.forEach(function (x, i) { x.top3 = i + 1; set[x._sid] = 1; });
      TASKS.forEach(function (x) { if (x._sid && x.col !== 4 && !set[x._sid]) x.top3 = 0; if (x._o) x._o.top3 = jstr(x.top3); });
    });
  }
  function syncComments(list, type) {
    var chain = Promise.resolve();
    list.forEach(function (x) {
      if (!x._sid || !cmDirty(x)) return;
      (x.cm || []).slice().forEach(function (c) {
        if (c._id) return;
        chain = chain.then(function () { return api('POST', '/' + type + 's/' + x._sid + '/comments', { author: ownerName(c.w) || 'Jack', body: c.t }); })
          .then(function (r) { c._id = r.id; });
      });
      chain = chain.then(function () {
        var ids = (x.cm || []).map(function (c) { return c._id; }), c2 = Promise.resolve();
        (x._cmIds || []).forEach(function (id) { if (ids.indexOf(id) < 0) c2 = c2.then(function () { return api('DELETE', '/comments/' + id); }); });
        return c2.then(function () { hid(x, '_cmIds', (x.cm || []).map(function (c) { return c._id; }).filter(Boolean)); });
      });
    });
    return chain;
  }

  /* links: new ones are created at once; a removed one waits out the mockup's 7 s Undo, then is deleted */
  function syncAttachments(list, type) {
    var chain = Promise.resolve();
    list.forEach(function (x) {
      if (!x._sid || !atDirty(x)) return;
      (x.at || []).slice().forEach(function (a) {
        if (a._id) return;
        chain = chain.then(function () { return api('POST', '/' + type + 's/' + x._sid + '/attachments', { url: a.u, title: a.t, note: a.n || null }); })
          .then(function (r) { a._id = r.id; a.t = r.title; a.u = r.url; });
      });
      chain = chain.then(function () {
        var ids = (x.at || []).map(function (a) { return a._id; }), c2 = Promise.resolve(), now = Date.now(), keep = [];
        (x._atIds || []).forEach(function (id) {
          var k = 'a' + id;
          if (ids.indexOf(id) >= 0) { delete S.delAt[k]; keep.push(id); return; }
          if (!S.delAt[k]) S.delAt[k] = now;
          if (now - S.delAt[k] <= UNDO_MS) { keep.push(id); return; }
          c2 = c2.then(function () { return api('DELETE', '/attachments/' + id).catch(function (e) { if (!/not found/.test(e.message)) throw e; }); })
            .then(function () { delete S.delAt[k]; });
        });
        return c2.then(function () { hid(x, '_atIds', keep.concat(ids.filter(function (id) { return id && keep.indexOf(id) < 0; }))); });
      });
    });
    return chain;
  }

  function setOffline(on) {
    S.offline = on;
    var el = reqEl('#live-offline'); if (el) el.classList.toggle('show', on);
  }

  function syncAll() {
    if (!S.ready) return Promise.resolve();
    if (S.busy) { S.again = true; return Promise.resolve(); }
    S.busy = true;
    var run = function () {
      S.again = false;
      return syncGroups('task').then(function () { return syncGroups('test'); })
        .then(syncTasks).then(syncSubs).then(syncTests).then(function () { return syncGroupDeletes('task'); })
        .then(function () { return syncGroupDeletes('test'); }).then(syncEvents)
        .then(function () { return syncComments(TASKS, 'task'); }).then(function () { return syncComments(subList(), 'subtask'); })
        .then(function () { return syncComments(TESTS, 'test'); })
        .then(function () { return syncAttachments(TASKS, 'task'); }).then(function () { return syncAttachments(subList(), 'subtask'); })
        .then(function () { return syncAttachments(TESTS, 'test'); })
        .then(syncOrder)
        .then(syncTop3)
        .then(function () { if (S.again) return run(); });
    };
    return run().then(function () { setOffline(false); S.lastBoot = null; }, function (e) {
      if (e.network) { setOffline(true); return; }
      toast(e.message || 'Could not save that change.');
      return pull(true);                                         // put the screen back to what the server holds
    }).then(function () { S.busy = false; chrome(); });
  }

  /* ========================================================= pulling updates */
  /* ================================================================ people
     The mockup's Manage people dialog and "Add a person" box call these. Each saves to the server, waits for any
     unsaved board edits first, then reloads the board so names, initials and owners are what the server holds. */
  function settle() {                                            // wait for unsaved board edits to reach the server
    return new Promise(function (resolve) {
      var n = 0;
      (function tick() {
        if ((!dirty() && !S.busy) || ++n > 25) return resolve();
        syncAll(); setTimeout(tick, 160);
      })();
    });
  }
  function afterPeople() { return settle().then(function () { return pull(true); }); }
  function personRow(id) { return PEOPLE.filter(function (p) { return p[2] === id; })[0] || null; }
  window.livePeople = {
    add: function (name) {
      return settle().then(function () { return api('POST', '/people', { name: name }); })
        .then(function (p) { return afterPeople().then(function () { return personRow(p.id); }); });
    },
    update: function (p, fields) {
      var b = {}; if (fields.name != null) b.name = fields.name; if (fields.role != null) b.role = fields.role;
      return settle().then(function () { return api('PATCH', '/people/' + p[2], b); }).then(afterPeople);
    },
    archive: function (p) { return settle().then(function () { return api('POST', '/people/' + p[2] + '/archive'); }).then(afterPeople); },
    restore: function (p) { return settle().then(function () { return api('POST', '/people/' + p[2] + '/restore'); }).then(afterPeople); },
    remove: function (p, o) {
      return settle().then(function () { return api('DELETE', '/people/' + p[2] + (o && o.unassign ? '?unassign=1' : '')); }).then(afterPeople);
    }
  };

  function pull(force) {
    if (!force && (S.busy || dirty() || editing())) return Promise.resolve();
    return Promise.all([api('GET', '/bootstrap'), api('GET', '/calendar?start=2000-01-01&end=2100-01-01')]).then(function (res) {
      var h = JSON.stringify(res);
      if (!force && h === S.lastBoot) return;
      // the answer may have arrived while you started typing: never swap data under an edit
      if (!force && (S.busy || dirty() || editing())) return;
      S.lastBoot = h;
      loadBoard(res[0]); loadEvents(res[1]);
      return loadKpis().then(function (k) { buildGlance(k); renderKpiParts(); render(force); setOffline(false); });
    }, function (e) { if (e.network) setOffline(true); else throw e; });
  }

  /* ================================================================ weekly */
  var WK = { week: null, saveT: null, length: 'Short', dirty: false };
  /* Monday and Tuesday you are reporting the week that just ended, not the one that just began. */
  function weekBase() { var d = realNow, back = (d.getDay() + 6) % 7 <= 1 ? 7 : 0; return addD(mondayOf(d), -back); }
  function weekIso() { return isoOf(weekBase()); }
  function fmtVal(m, v) {
    if (v == null) return '—';
    if (m.fmt === 'pct') return v.toFixed(1) + '%';
    if (m.fmt === 'usd') return v >= 1000 ? '$' + (v / 1000).toFixed(1) + 'k' : '$' + Math.round(v).toLocaleString('en-US');
    if (m.fmt === 'k') return v >= 1000 ? (v / 1000).toFixed(1) + 'k' : Math.round(v).toLocaleString('en-US');
    if (m.fmt === 'score') return String(Math.round(v));
    return Math.round(v).toLocaleString('en-US');
  }
  function fmtDelta(m) {
    if (m.delta == null) return '—';
    var s = m.delta >= 0 ? '+' : '−', a = Math.abs(m.delta);
    return s + (m.delta_kind === 'pt' ? a.toFixed(1) + ' pt' : a.toFixed(1) + '%');
  }
  function weeklyOpts() {
    var inc = {}, labels = $$('#v-weekly .src label');
    labels.forEach(function (l) { inc[l.textContent.replace(/\d+$|Balto$/, '').trim()] = l.querySelector('input').checked; });
    var seg = $$('#v-weekly .seg-ctl button').filter(function (b) { return b.getAttribute('aria-pressed') === 'true'; })[0];
    return { length: seg ? seg.textContent.trim() : 'Short', included: inc };
  }
  /* links attached to a finished task or closed test: " Links: <a>Final deck</a>, <a>Readout</a>" (http(s) only) */
  function mailLinks(x) {
    var ls = (x.attachments || []).filter(function (a) { return /^https?:\/\//i.test(a.url); });
    if (!ls.length) return '';
    return ' Links: ' + ls.map(function (a) { return '<a href="' + esc(a.url) + '">' + esc(a.title) + '</a>'; }).join(', ');
  }
  function buildMail(f, opt) {
    var n = { Short: 3, Standard: 5, Detailed: 10 }[opt.length] || 3, inc = opt.included || {};
    var on = function (k) { return inc[k] !== false; };
    var ms = f.kpis.metrics.filter(function (m) { return m.current != null; });
    var by = function (k) { return ms.filter(function (m) { return m.metric_key === k; })[0]; };
    var t = by('free_trial_starts'), p = by('trial_to_paid'), parts = [];
    var win = f.kpis.window, span = win[0] + ' to ' + win[1];
    if (t) parts.push('Free trial starts were <b>' + fmtVal(t, t.current) + ' (' + fmtDelta(t) + ' vs last year)</b>.');
    if (p) parts.push('Trial to paid is <b>' + fmtVal(p, p.current) + ' (' + fmtDelta(p) + ')</b>.');
    if (parts.length) parts.push('That is the 7 days from ' + iso2md(win[0]) + ' to ' + iso2md(win[1]) + ', compared with the same weekdays last year.');
    var html = '<h2>Headline</h2><p contenteditable="true" spellcheck="false">' + (parts.join(' ') || 'No KPI data has synced for this week yet.') + '</p>';
    var E = ' contenteditable="true" spellcheck="false"';

    // every task finished this week, grouped by growth loop (an accounting, never trimmed)
    if (on('Finished tasks')) {
      var u = f.usage || {}, tasks = f.completed_tasks, groups = {}, order = [], loopOrder = ['GL1', 'GL2', 'GL3', 'GL4', 'DL1', 'OL1'];
      tasks.forEach(function (x) { var k = x.loop || 'No loop'; if (!groups[k]) { groups[k] = []; order.push(k); } groups[k].push(x); });
      order.sort(function (a, b) { var ia = loopOrder.indexOf(a), ib = loopOrder.indexOf(b); return (ia < 0 ? 9 : ia) - (ib < 0 ? 9 : ib); });
      var nums = [];
      if (tasks.length) nums.push('<b>' + tasks.length + (tasks.length === 1 ? ' task' : ' tasks') + '</b> finished');
      if (f.completed_subtasks.length) nums.push(f.completed_subtasks.length + (f.completed_subtasks.length === 1 ? ' step' : ' steps'));
      if (u.top3_total) nums.push('Top 3: <b>' + u.top3_done + ' of ' + u.top3_total + '</b> done');
      if (u.wrapups) nums.push('wrapped up ' + u.wrapups + (u.wrapups === 1 ? ' day' : ' days'));
      html += '<h2>What got done</h2><p' + E + '>' + (nums.length ? nums.join(', ') + '.' : 'Nothing finished yet this week.') + '</p>';
      order.forEach(function (k) {
        var label = k === 'No loop' ? 'No loop' : k + (LOOPS[k] ? ' ' + LOOPS[k].n : '');
        html += '<p style="margin-top:14px"><b>' + esc(label) + '</b></p><ul' + E + '>' + groups[k].map(function (x) {
          var steps = (opt.length !== 'Short' && x.subtask_count) ? ' (' + x.subtasks_done + ' of ' + x.subtask_count + ' steps)' : '';
          return '<li>' + esc(x.title) + steps + mailLinks(x) + '</li>';
        }).join('') + '</ul>';
      });
    }

    // tests running now, started or planned this week, and closed this week
    if (on('Tests')) {
      var lines = [], startedIds = {}, seen = {};
      f.started_tests.forEach(function (t) { startedIds[t.id] = true; });
      // sentences joined with single full stops, even when a note already ends in one
      var sent = function (parts) { return parts.filter(Boolean).map(function (s) { return String(s).replace(/[.\s]+$/, ''); }).join('. ') + '.'; };
      f.running_tests.forEach(function (t) {
        seen[t.id] = true;
        lines.push(sent([(startedIds[t.id] ? 'Started this week: ' : 'Still running: ') + '<b>' + esc(t.title) + '</b>' + (t.progress ? ', ' + esc(t.progress.toLowerCase()) : ''),
          t.result ? 'So far: ' + esc(t.result) : '', t.result_note ? esc(t.result_note) : '']));
      });
      f.new_tests.forEach(function (t) { if (!seen[t.id] && t.status === 'Planned') { seen[t.id] = true; lines.push(sent(['New, planned: <b>' + esc(t.title) + '</b>' + (t.start_date ? ', starts ' + iso2md(t.start_date) : '')])); } });
      f.closed_tests.forEach(function (t) {
        lines.push(sent(['Closed: <b>' + esc(t.title) + '</b>: ' + t.status + (t.result ? ', ' + esc(t.result) : ''), t.next_step ? 'Next: ' + esc(t.next_step) : '']) + mailLinks(t));
      });
      html += '<h2>Tests</h2><ul' + E + '>' + (lines.map(function (l) { return '<li>' + l + '</li>'; }).join('') || '<li>No tests running or closed this week.</li>') + '</ul>';
    }

    // campaigns: progress on the ones still running, and the close-out note of any closed this week
    if (on('Campaigns') && f.campaigns && (f.campaigns.active.length || f.campaigns.closed_this_week.length)) {
      var cl = function (c) {
        var nx = c.next_milestone ? ', next: ' + esc(c.next_milestone.title) + ' (' + iso2md(c.next_milestone.date) + ')' : '';
        return '<li><b>' + esc(c.name) + '</b>: ' + c.done + ' of ' + c.total + ' tasks done' + (c.overdue ? ', ' + c.overdue + ' overdue' : '') + nx + '</li>';
      };
      html += '<h2>Campaigns</h2>';
      if (f.campaigns.active.length) html += '<ul' + E + '>' + f.campaigns.active.map(cl).join('') + '</ul>';
      f.campaigns.closed_this_week.forEach(function (c) {
        html += '<p' + E + '><b>Closed this week: ' + esc(c.name) + '.</b> ' + c.done + ' of ' + c.total + ' tasks done.' +
          (c.close_note ? ' ' + esc(c.close_note).replace(/\n/g, '<br>') : '') + '</p>';
      });
    }

    // the notes left in each wrap-up, as context
    if (on('Wrap-up notes') && f.wrapup_notes.length) {
      html += '<h2>Notes from the week</h2>' + f.wrapup_notes.map(function (w) {
        return '<p' + E + '><b>' + new Date(w.day + 'T12:00:00').toLocaleDateString('en-US', { weekday: 'short' }) + ':</b> ' + esc(w.note).replace(/\n/g, '<br>') + '</p>';
      }).join('');
    }
    if (on('KPI snapshot') && ms.length) {
      html += '<h2>KPI movement</h2><table class="mt"><thead><tr><th>Metric</th><th class="n">Last 7 days</th><th class="n">vs last year</th></tr></thead><tbody>' +
        ms.slice(0, n + 3).map(function (m) { return '<tr><td>' + esc(m.label) + '</td><td class="n">' + fmtVal(m, m.current) + '</td><td class="n">' + fmtDelta(m) + '</td></tr>'; }).join('') + '</tbody></table>';
    }
    if (on("Next week's priorities")) {
      html += '<h2>Priorities for next week</h2><ul contenteditable="true" spellcheck="false">' +
        (f.open_tasks.slice(0, n).map(function (x) { return '<li>' + (x.loop ? '<b>' + x.loop + ':</b> ' : '') + esc(x.title) + '</li>'; }).join('') || '<li>No open tasks.</li>') + '</ul>';
    }
    html += '<h2>Risks and asks</h2><p contenteditable="true" spellcheck="false">Add anything you need Chad to know.</p>';
    return html;
  }
  function weeklySubject() {
    var m = weekBase();
    return 'Growth update: week of ' + iso2md(isoOf(m)) + ', and priorities for ' + iso2md(isoOf(addD(m, 7)));
  }
  function mailParts() {
    var b = reqEl('#v-weekly .mail-b'), subj = reqEl('#v-weekly .mail-h div:nth-child(2) span');
    return { body: b, subject: subj };
  }
  function weeklySave() {
    var mp = mailParts(); if (!mp.body) return;
    var pri = '';
    $$('#v-weekly .mail-b h2').forEach(function (h) { if (/^Priorities/.test(h.textContent) && h.nextElementSibling) pri = h.nextElementSibling.innerText.trim(); });
    var o = weeklyOpts(); o.html = mp.body.innerHTML; o.subject = mp.subject.textContent.trim();
    api('PUT', '/weekly', { week_start: weekIso(), summary: mp.body.innerText.trim(), priorities: pri, options: o })
      .then(function () { WK.dirty = false; setOffline(false); }, function (e) { if (e.network) setOffline(true); else toast(e.message); });
  }
  function weeklyQueueSave() { WK.dirty = true; clearTimeout(WK.saveT); WK.saveT = setTimeout(weeklySave, 900); }
  function weeklyPaint(html, subject) {
    var mp = mailParts(); if (!mp.body) return;
    mp.body.innerHTML = html; mp.subject.textContent = subject || weeklySubject();
  }
  function weeklyCounts(f) {
    var tids = {};
    f.running_tests.concat(f.closed_tests, f.started_tests, f.new_tests).forEach(function (t) { tids[t.id] = 1; });
    var c = { 'Finished tasks': f.completed_tasks.length, 'KPI snapshot': f.kpis.metrics.filter(function (m) { return m.current != null; }).length,
      'Tests': Object.keys(tids).length, "Next week's priorities": Math.min(f.open_tasks.length, 3), 'Wrap-up notes': f.wrapup_notes.length,
      'Campaigns': f.campaigns ? f.campaigns.active.length + f.campaigns.closed_this_week.length : 0 };
    $$('#v-weekly .src label').forEach(function (l) {
      var k = l.textContent.replace(/\d+$|Balto$/, '').trim(), sm = l.querySelector('small');
      if (sm && c[k] != null) sm.textContent = c[k];
    });
  }
  function loadWeekly(force) {
    var ws = weekIso();
    return Promise.all([api('GET', '/weekly?week_start=' + ws), api('GET', '/weekly/facts?week_start=' + ws)]).then(function (res) {
      var saved = res[0], f = res[1], o = saved && saved.options;
      weeklyCounts(f);
      if (o && o.length) $$('#v-weekly .seg-ctl button').forEach(function (b) { b.setAttribute('aria-pressed', b.textContent.trim() === o.length); });
      if (!force && o && o.html) { weeklyPaint(o.html, o.subject); return; }
      if (!force && saved && (saved.summary || saved.priorities)) {          // a draft written by Claude, as plain text
        var h = '<h2>Update</h2><p contenteditable="true" spellcheck="false">' + esc(saved.summary || '').replace(/\n/g, '<br>') + '</p>';
        if (saved.priorities) h += '<h2>Priorities for next week</h2><ul contenteditable="true" spellcheck="false">' +
          saved.priorities.split('\n').filter(Boolean).map(function (l) { return '<li>' + esc(l.replace(/^[-*]\s*/, '')) + '</li>'; }).join('') + '</ul>';
        weeklyPaint(h, o && o.subject); return;
      }
      weeklyPaint(buildMail(f, weeklyOpts()), null);
      if (force) weeklySave();
    });
  }
  function plainMail() {
    var mp = mailParts(); return mp.subject.textContent.trim() + '\n\n' + mp.body.innerText.trim();
  }
  function wireWeekly() {
    var v = reqEl('#v-weekly'); if (!v) return;
    // the mockup's "Included" list: "Test results" now covers running, new and closed tests, and notes join the list
    var src = reqEl('#v-weekly .src');
    if (src) {
      $$('label', src).forEach(function (l) {
        Array.prototype.forEach.call(l.childNodes, function (n) { if (n.nodeType === 3 && /Test results/.test(n.nodeValue)) n.nodeValue = 'Tests'; });
      });
      var churn = $$('label', src).filter(function (l) { return /Churn call themes/.test(l.textContent); })[0];
      var campLabel = document.createElement('label');
      campLabel.innerHTML = '<input type="checkbox" checked>Campaigns<small>0</small>';
      src.insertBefore(campLabel, churn || null);
      var notesLabel = document.createElement('label');
      notesLabel.innerHTML = '<input type="checkbox" checked>Wrap-up notes<small>0</small>';
      src.insertBefore(notesLabel, churn || null);
    }
    v.addEventListener('input', function (e) { if (e.target.closest('.mail')) weeklyQueueSave(); });
    var btns = $$('.vhead .acts .btn', v);
    if (btns[0]) btns[0].addEventListener('click', function () {
      if (WK.dirty && !confirm('Rebuild the draft from this week? Your edits will be replaced.')) return;
      loadWeekly(true).then(function () { toast('Draft rebuilt from this week.'); });
    });
    if (btns[1]) btns[1].addEventListener('click', function () {
      (navigator.clipboard ? navigator.clipboard.writeText(plainMail()) : Promise.reject()).then(function () { toast('Copied.'); }, function () { toast('Could not copy. Select the text and copy it.'); });
    });
    if (btns[2]) {
      btns[2].addEventListener('click', function () {
        var mp = mailParts(), body = mp.body.innerText.trim(), subj = mp.subject.textContent.trim();
        if (body.length > 1500) {
          (navigator.clipboard ? navigator.clipboard.writeText(plainMail()) : Promise.resolve()).then(function () {
            toast('Long draft copied. Paste it into the new email.');
          });
          location.href = 'mailto:?subject=' + encodeURIComponent(subj);
        } else location.href = 'mailto:?subject=' + encodeURIComponent(subj) + '&body=' + encodeURIComponent(body);
      });
    }
    v.addEventListener('click', function (e) {
      var sb = e.target.closest('.seg-ctl button'); if (!sb) return;
      $$('.seg-ctl button', v).forEach(function (b) { b.setAttribute('aria-pressed', b === sb); });
      weeklyQueueSave();
      toast('Length applies the next time you rebuild the draft.');
    });
    v.addEventListener('change', function (e) { if (e.target.closest('.src')) weeklyQueueSave(); });
    var note = reqEl('#v-weekly .note');
    if (note) note.insertAdjacentHTML('afterend', '<p class="live-note">Edits save automatically. Claude can also write this draft for you.</p>');
  }

  /* ============================================================== start up */
  function showFatal(msg) {
    document.body.classList.remove('live-loading');
    var f = reqEl('#live-fatal'), m = reqEl('#live-fatal-msg');
    if (m) m.textContent = msg || 'Start it with start.bat, then try again.';
    if (f) f.classList.add('show');
  }

  function start() {
    var splash = document.body.classList.contains('live-loading');
    return Promise.all([api('GET', '/bootstrap'), api('GET', '/calendar?start=2000-01-01&end=2100-01-01')]).then(function (res) {
      loadBoard(res[0]); loadEvents(res[1]); S.lastBoot = JSON.stringify(res);
      return loadKpis().then(function (k) {
        buildGlance(k);
        if (curP === '28d') curP = '30d';          // rolling 30 days is the default view
        window.TODAY = isoOf(new Date());
        renderKpiParts(); markChannels();
        renderBoards(); renderLive();
        buildTiles();                              // the gallery tiles clone the screens, so build them last
        if (!location.hash) {                      // a fresh open: return to the last page (saved by the mockup's route())
          var last = '#today';
          try { var u = JSON.parse(localStorage.getItem('dash.ui')); if (u && /^#[a-z]+(\/[\w.-]+)*$/i.test(u.page || '') && !/^#wrapup/.test(u.page)) last = u.page; } catch (e) { }
          location.replace(last);
        } else route();
        wireWeekly();
        if (/^#weekly/.test(location.hash)) loadWeekly();
        document.body.classList.remove('live-loading');
        var f = reqEl('#live-fatal'); if (f) f.classList.remove('show');
        S.ready = true;
        ping(true);
        document.dispatchEvent(new Event('live:ready'));
      });
    }).catch(function (e) {
      console.error(e);
      showFatal(e.network ? 'Start it with start.bat, then try again.' : (e.message || 'Something went wrong loading your data.'));
      if (!splash) document.body.classList.remove('live-loading');
    });
  }

  window.addEventListener('hashchange', function () { if (S.ready && /^#weekly/.test(location.hash)) loadWeekly(); });
  setInterval(function () { if (S.ready && dirty()) syncAll(); }, 500);                 // push edits
  setInterval(function () { if (S.ready && !document.hidden) pull(false); }, 20000);     // pull changes made elsewhere (Claude)
  document.addEventListener('visibilitychange', function () { if (S.ready && !document.hidden) pull(false); });
  window.addEventListener('focus', function () { if (S.ready) pull(false); });
  window.addEventListener('beforeunload', function (e) { if (S.ready && dirty()) { e.preventDefault(); e.returnValue = ''; } });
  var retry = reqEl('#live-retry'); if (retry) retry.addEventListener('click', function () { start(); });
  window.__live = { sync: syncAll, pull: pull, dirty: dirty, state: S, api: api, isoOf: isoOf, ping: ping,
                    editing: editing, render: render,
                    weekly: { build: buildMail, opts: weeklyOpts } };                    // shared with wrapup.js; handy in the console

  start();
})();
