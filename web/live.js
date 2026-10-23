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
    S.weekly = boot.weekly || null;                  // Chad's weekly update: schedule, period, ready to send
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
  var PERIODS = ['7d', '28d', '30d', '90d', 'mtd', 'ytd'];          // the At A Glance date menu, in order
  var PERIOD_NAMES = { '7d': 'Last 7 days', '28d': 'Last 28 days', '30d': 'Last 30 days', '90d': 'Last 90 days', mtd: 'Month to date', ytd: 'This year' };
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
    // Organic search (Reporting tab and Today's Channels block): totals per period, and the tables
    // and AI search (GA4) for the AI Search view of the Channels block
    var org = { sum: {}, tr: {}, bars: {}, bd: null }, aich = { sum: {}, tr: {}, bars: {} };
    PERIODS.forEach(function (p) {
      // the Channels chart: the headline metric over exactly the chosen period, like the At A Glance cards
      [[CH_LEAD.organic, org], [CH_LEAD.ai, aich]].forEach(function (g) {
        jobs.push(api('GET', '/kpis/' + g[0] + '/bars?period=' + p)
          .then(function (r) { (g[1].bars[g[0]] = g[1].bars[g[0]] || {})[p] = r; }, function () { }));
      });
      ['yoy', 'prev'].forEach(function (c) {
        jobs.push(api('GET', '/kpis/summary?period=' + p + '&compare=' + c + '&panel=organic')
          .then(function (r) { (org.sum[p] = org.sum[p] || {})[c] = r; }, function () { }));
        jobs.push(api('GET', '/kpis/summary?period=' + p + '&compare=' + c + '&panel=ai')
          .then(function (r) { (aich.sum[p] = aich.sum[p] || {})[c] = r; }, function () { }));
      });
    });
    jobs.push(api('GET', '/breakdowns/organic').then(function (r) { org.bd = r; }, function () { }));
    return Promise.all(jobs).then(function () {
      // the weekly line uses the same 12 weeks as the rest of the page (WEEKS comes from the trials trend)
      var wk = tr.weekly.free_trial_starts || [], end = wk.length ? '&end=' + wk[wk.length - 1].end : '', more = [];
      [[ORG_KEYS, org], [AICH_KEYS, aich]].forEach(function (g) {
        g[0].forEach(function (k) {
          ['yoy', 'prev'].forEach(function (c) {
            more.push(api('GET', '/kpis/' + k + '/trend?grain=weekly&buckets=12&compare=' + c + end)
              .then(function (r) { (g[1].tr[k] = g[1].tr[k] || {})[c] = r.points; }, function () { }));
          });
        });
      });
      return Promise.all(more);
    }).then(function () { return { out: out, tr: tr, ai: ai, bars: bars, org: org, aich: aich }; });
  }

  /* Organic search: the mockup's REPORT.organic metrics and RPAN.organic tables are sample data. Once the morning
     pull has written Search Console numbers, setOrganic marks those metrics live and gives them the real value and
     change for every period (applyOrganic picks the current one) and the real weekly line; the tables are replaced
     once the pull has written them. rVal / rSeries / cmpSeries / rDelta / rPanel below read the live values. */
  var ORG_KEYS = ['organic_impressions', 'organic_clicks', 'organic_ctr'];
  var ORG_MAP = { o_impr: 'organic_impressions', o_clicks: 'organic_clicks', o_ctr: 'organic_ctr' };
  // AI Search on Today: the GA4 metrics only (the rest of REPORT.ai stays sample; the Reporting tab draws from AI_LIVE)
  var AICH_KEYS = ['ai_referral_sessions', 'ai_key_events'];
  var AICH_MAP = { a_sess: 'ai_referral_sessions', a_keys: 'ai_key_events' };
  var CH_LEAD = { organic: 'organic_clicks', ai: 'ai_referral_sessions' };   // each channel's headline on Today
  // marks R's metrics named in map live, with each period's value / change and the real weekly line
  function setLivePanel(R, org, map) {
    var keys = Object.keys(map).map(function (k) { return map[k]; });
    var has = PERIODS.some(function (p) {
      var r = org.sum[p] && org.sum[p].yoy;
      return r && r.metrics.some(function (m) { return keys.indexOf(m.metric_key) >= 0 && m.days_with_data.current > 0; });
    });
    if (!has) return false;
    R.metrics.forEach(function (m) {
      var key = map[m.k];
      if (!key) return;
      var pick = function (p, c) { var r = org.sum[p] && org.sum[p][c]; return r ? r.metrics.filter(function (x) { return x.metric_key === key; })[0] : null; };
      m.live = true; m.byP = {};
      PERIODS.forEach(function (p) {
        var y = pick(p, 'yoy'), v = pick(p, 'prev');
        m.byP[p] = { v: y && y.current != null ? y.current : 0, d: [y && y.delta, y && y.delta, v && v.delta] };
      });
      var t = org.tr[key] || {}, vals = function (pts, f) { return (pts || []).map(function (x) { return x[f] == null ? 0 : x[f]; }); };
      m.series = vals(t.yoy, 'value');
      m.prior = { yoy: vals(t.yoy, 'prior'), prev: vals(t.prev, 'prior') };
      m.bars = org.bars && org.bars[key] || null;
      m.priorRaw = { yoy: (t.yoy || []).map(function (x) { return x.prior; }), prev: (t.prev || []).map(function (x) { return x.prior; }) };
      if (m.series.length !== 12) m.series = null;     // the chart needs 12 weeks; fall back to the sample line
    });
    return true;
  }
  function setAiChannel(aich) {
    S.aiChLive = !!(window.REPORT && REPORT.ai && aich) && setLivePanel(REPORT.ai, aich, AICH_MAP);
  }
  function setOrganic(org) {
    var R = window.REPORT && REPORT.organic;
    S.orgLive = S.orgTables = false;
    if (!R || !org || !setLivePanel(R, org, ORG_MAP)) return;
    S.orgLive = true;
    var bd = org.bd, panels = [];
    if (bd) bd.tables.forEach(function (t) {
      if (!t.rows.length) return;
      panels.push({ t: t.title, w: t.wide ? 1 : 0, live: 1, h: t.columns.map(function (c) { return c.label; }),
        c: t.columns.map(function (c) { return c.type; }),
        rows: t.rows.map(function (r) { return t.columns.map(function (c) { return c.key === 'label' ? r.label : (r[c.key] == null ? null : r[c.key]); }); }) });
    });
    if (bd && panels.length && panels.length === bd.tables.length) { RPAN.organic = panels; S.orgTables = true; }
  }
  function applyOrganic() {
    var put = function (m) { var b = m.live && m.byP[curP]; if (b) { m.v = b.v; m.d = b.d; } };
    if (S.aiChLive) REPORT.ai.metrics.forEach(put);
    if (S.orgLive) REPORT.organic.metrics.forEach(put);
  }
  window.rVal = (function (orig) { return function (m) { return m.live ? m.v : orig(m); }; })(window.rVal);
  window.rSeries = (function (orig) { return function (m) { return m.live && m.series ? m.series : orig(m); }; })(window.rSeries);
  window.cmpSeries = (function (orig) {
    return function (m, cur) { return m.live && m.series ? m.prior[curC === 'prev' ? 'prev' : 'yoy'] : orig(m, cur); };
  })(window.cmpSeries);
  window.rDelta = (function (orig) {
    return function (m) {
      if (m.live && m.d[CMP[curC][1] - 1] == null) return { up: true, txt: '—' };   // nothing to compare with
      return orig(m);
    };
  })(window.rDelta);
  // a comparison week with no data (GA4 AI history starts Oct 2025) is a gap in the dotted line, not a zero
  window.drawLine = (function (orig) {
    return function (box, m, Hh) {
      var b = m && m.live && m.bars && m.bars[curP];
      if (b && b.bars.length) return drawSpan(box, m, Hh, b);
      var r = orig.apply(this, arguments), raw = m && m.live && m.series && m.priorRaw && m.priorRaw[curC === 'prev' ? 'prev' : 'yoy'];
      if (!raw || raw.every(function (v) { return v != null; })) return r;
      var svg = box.querySelector('svg'), W = +svg.getAttribute('viewBox').split(' ')[2], H = +svg.getAttribute('height');
      var all = m.series.concat(raw.map(function (v) { return v || 0; })), lo = m.rate ? Math.min.apply(null, all) : 0;
      var ticks = niceTicks(lo, Math.max.apply(null, all)), y0 = ticks[0], y1 = ticks[ticks.length - 1];
      var X = function (i) { return 48 + i * (W - 58) / 11; }, Y = function (v) { return 10 + (1 - (v - y0) / (y1 - y0)) * (H - 38); };
      var pts = raw.map(function (v, i) { return v == null ? null : [X(i), Y(v)]; }).filter(Boolean);
      svg.querySelector('path.prev').setAttribute('d', pts.length > 1 ? smoothPath(pts) : '');
      var hit = svg.querySelector('.hit'), hp = svg.querySelector('.hp'), tip = box.querySelector('.ltip');
      function fix(e) {
        var b = svg.getBoundingClientRect(), px = (e.touches ? e.touches[0].clientX : e.clientX) - b.left;
        var i = Math.max(0, Math.min(11, Math.round((px - 48) / ((W - 58) / 11)))), ems = tip.querySelectorAll('em');
        if (raw[i] == null) { hp.hidden = true; if (ems.length) ems[ems.length - 1].textContent = '—'; }
      }
      hit.addEventListener('mousemove', fix); hit.addEventListener('touchstart', fix, { passive: true });
      return r;
    };
  })(window.drawLine);
  /* The mockup's drawLine for any number of points: the chosen period's bars (a day each up to a month, then weeks,
     then months, as per-day averages), the comparison dotted behind, a missing value a gap. */
  function drawSpan(box, m, Hh, b) {
    var cur = b.bars.map(function (x) { return x.value; }), n = cur.length;
    var prev = b.bars.map(function (x) { var v = x.prior && x.prior[curC]; return v == null ? null : v; });
    var labels = b.bars.map(function (x) { return b.grain === 'day' ? iso2md(x.start) : rangeShort([x.start, x.end]); });
    var fmt = function (v) { return v == null ? '—' : rFmt(m, v) + (b.per_day ? ' a day' : ''); };
    var svg = box.querySelector('svg'), W = Math.max(box.clientWidth || 420, 260), H = Hh || 176, L = 48, R = 10, T = 10, B = 28;
    var all = cur.concat(prev).filter(function (v) { return v != null; });
    if (!all.length) all = [0];
    var ticks = niceTicks(m.rate ? Math.min.apply(null, all) : 0, Math.max.apply(null, all)), y0 = ticks[0], y1 = ticks[ticks.length - 1];
    var X = function (i) { return n > 1 ? L + i * (W - L - R) / (n - 1) : (L + W - R) / 2; };
    var Y = function (v) { return T + (1 - (v - y0) / ((y1 - y0) || 1)) * (H - T - B); };
    function line(vs) {             // one smooth path per unbroken run
      var d = '', run = [];
      function flush() { if (run.length > 1) d += smoothPath(run); run = []; }
      vs.forEach(function (v, i) { if (v == null) flush(); else run.push([X(i), Y(v)]); });
      flush();
      return d;
    }
    var at = [0, Math.round((n - 1) / 3), Math.round(2 * (n - 1) / 3), n - 1].filter(function (v, i, a) { return a.indexOf(v) === i; });
    var last = -1; cur.forEach(function (v, i) { if (v != null) last = i; });
    var s = '';
    ticks.forEach(function (v) { s += '<line class="grid" x1="' + L + '" x2="' + (W - R) + '" y1="' + Y(v).toFixed(1) + '" y2="' + Y(v).toFixed(1) + '"/><text x="' + (L - 10) + '" y="' + (Y(v) + 4).toFixed(1) + '" text-anchor="end">' + tickFmt(m, v) + '</text>'; });
    at.forEach(function (i) { s += '<text x="' + X(i).toFixed(1) + '" y="' + (H - 6) + '" text-anchor="' + (n === 1 ? 'middle' : i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle') + '">' + labels[i] + '</text>'; });
    s += '<path class="prev" d="' + line(prev) + '"/><path class="cur" d="' + line(cur) + '"/>';
    if (last >= 0) s += '<circle class="end" cx="' + X(last).toFixed(1) + '" cy="' + Y(cur[last]).toFixed(1) + '" r="4"/>';
    s += '<line class="xh" y1="' + T + '" y2="' + (H - B) + '" hidden/><circle class="hc" r="4.5" hidden/><circle class="hp" r="3.5" hidden/><rect class="hit" x="' + L + '" y="0" width="' + (W - L - R) + '" height="' + H + '" fill="transparent"/>';
    svg.setAttribute('viewBox', '0 0 ' + W + ' ' + H); svg.setAttribute('height', H); svg.innerHTML = s;
    var tip = box.querySelector('.ltip'), xh = svg.querySelector('.xh'), hc = svg.querySelector('.hc'), hp = svg.querySelector('.hp'), hit = svg.querySelector('.hit');
    function show(e) {
      var r = svg.getBoundingClientRect(), px = (e.touches ? e.touches[0].clientX : e.clientX) - r.left;
      var i = n > 1 ? Math.max(0, Math.min(n - 1, Math.round((px - L) / ((W - L - R) / (n - 1))))) : 0;
      xh.setAttribute('x1', X(i)); xh.setAttribute('x2', X(i)); xh.hidden = false;
      hc.hidden = cur[i] == null; if (cur[i] != null) { hc.setAttribute('cx', X(i)); hc.setAttribute('cy', Y(cur[i])); }
      hp.hidden = prev[i] == null; if (prev[i] != null) { hp.setAttribute('cx', X(i)); hp.setAttribute('cy', Y(prev[i])); }
      tip.innerHTML = '<b>' + labels[i] + '</b><span>This year<em>' + fmt(cur[i]) + '</em></span><span>' + CMPNAME[curC].split(',')[0] + '<em>' + fmt(prev[i]) + '</em></span>';
      tip.hidden = false; var tw = tip.offsetWidth; tip.style.left = Math.max(0, Math.min(X(i) + 14, W - tw)) + 'px';
    }
    function hide() { xh.hidden = hc.hidden = hp.hidden = true; tip.hidden = true; }
    hit.addEventListener('mousemove', show); hit.addEventListener('mouseleave', hide); hit.addEventListener('touchstart', show, { passive: true });
  }
  window.rPanel = (function (orig) { return function (p, f) { return orig(p, p.live ? 1 : f); }; })(window.rPanel);
  window.rFmt = (function (orig) {          // real impressions run to millions: 15.3M, not 15267k
    return function (m, x) { return m.f === 'k' && x >= 1e6 ? (x / 1e6).toFixed(1) + 'M' : orig(m, x); };
  })(window.rFmt);
  window.renderKpis = (function (orig) {
    return function () {
      applyOrganic(); var r = orig.apply(this, arguments); markChannels();
      $$('#kpis .khead .dl').forEach(function (d) { if (d.textContent.trim() === '—') d.className = 'dl'; var i = d.textContent.trim() === '—' && d.querySelector('svg'); if (i) i.remove(); });
      return r;
    };
  })(window.renderKpis);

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
    setOrganic(k.org);
    setAiChannel(k.aich);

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
  var FEED_OF = { trials: 'trials', paid: 'trials', sales: 'sales' };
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
     A day per bar up to a month, then weeks, then months; counts are per day so a short bar isn't a partial one.
     With the trend switch on (the mockup's glLine) the same points are a line, the comparison's days dotted behind. */
  var PRIOR_NAMES = { yoy: 'last year', sem: 'last year', prev: 'previous period' };
  window.drawToday = function () {
    var per = S.bars[curP] || {};
    $$('.sc[data-m]').forEach(function (el) {
      var n = el.dataset.m, b = per[n], box = el.querySelector('.yb');
      if (!box) return;
      box.classList.remove('yl');
      if (!b) { (glLine ? drawTrend(box, [], null, [], FMT[n], 60, false, '') : drawBars(box, [], [], FMT[n], 60, n === 'paid', false)); return; }
      var div = n === 'sales' ? 1000 : 1;
      var vals = b.bars.map(function (x) { return x.value == null ? null : x.value / div; });
      var labels = b.bars.map(function (x) { return b.grain === 'day' ? iso2md(x.start) : rangeShort([x.start, x.end]); });
      var fmt = b.per_day ? function (x) { return FMT[n](x) + ' a day'; } : FMT[n];
      if (glLine) {
        var prior = b.bars.map(function (x) { var v = x.prior && x.prior[curC]; return v == null ? null : v / div; });
        drawTrend(box, vals, prior, labels, fmt, 60, false, PRIOR_NAMES[curC]);
        return;
      }
      drawBars(box, vals, labels, fmt, 60, n === 'paid', false);
      watchBars(box);
      snapBars(box);
    });
  };
  /* Size the bars whenever their chart changes size or is redrawn, not only when drawToday runs: on a fresh load
     the cards are drawn before Today is on screen (0 wide), and sizing then did nothing until the period changed. */
  var snapRO = window.ResizeObserver ? new ResizeObserver(function (es) { es.forEach(function (e) { snapBars(e.target); }); }) : null;
  var snapMO = window.MutationObserver ? new MutationObserver(function (ms) { ms.forEach(function (m) { snapBars(m.target); }); }) : null;
  function watchBars(box) {
    if (box.__snapWatched) return;
    box.__snapWatched = true;
    if (snapRO) snapRO.observe(box);
    if (snapMO) snapMO.observe(box, { childList: true });
  }
  /* Flexible widths leave 30 bars at ~5.4px each, which the browser rounds to 5 or 6: uneven. Every bar gets the
     same width in whole screen pixels (devicePixelRatio, so Windows display scaling counts), and the pixels left
     over are spread one at a time across the gaps, so the bars still run edge to edge under the number.
     Each bar is placed on its own (absolute, a whole number of screen pixels from the chart's left edge) rather
     than one after another, so rounding can't add up along the row, and nothing is nudged with a transform: the
     browser snaps a bar to whole pixels before a transform moves it, so a fractional nudge blurs every edge. */
  function snapBars(box) {
    var bars = box.querySelectorAll('.bar'), n = bars.length, r = box.getBoundingClientRect();
    if (!n || !r.width) { box.classList.remove('live-snap'); return; }      // not on screen yet: the observers call again
    // the chart itself may start part-way into a screen pixel (often exactly half): start the bars at the next whole
    // one, so every bar edge is a whole pixel and the browser's rounding can't go one way for some bars and not others
    var dpr = window.devicePixelRatio || 1, f = r.left * dpr - Math.floor(r.left * dpr), off = f > 0.001 ? 1 - f : 0;
    var W = Math.floor(r.width * dpr - off + 0.01);
    var gap = Math.round((n > 20 ? 2 : n > 10 ? 3 : 4) * dpr), bw = Math.max(1, Math.floor((W - gap * (n - 1)) / n));
    var spare = Math.max(0, W - bw * n - gap * (n - 1)), x = off;
    box.classList.add('live-snap');
    box.classList.toggle('live-thin', bw / dpr < 8);
    Array.prototype.forEach.call(bars, function (b, i) {
      if (i) x += gap + (Math.floor(i * spare / (n - 1)) - Math.floor((i - 1) * spare / (n - 1)));
      b.style.left = (x / dpr) + 'px';
      b.style.width = (bw / dpr) + 'px';
      x += bw;
    });
  }
  // also after a page switch (Today goes from hidden to shown) and on resize / display scaling changes: these don't
  // depend on the browser drawing a frame, which the size observer does
  function snapAll() { $$('.sc[data-m] .yb').forEach(snapBars); }
  window.addEventListener('resize', snapAll);
  window.addEventListener('hashchange', function () { setTimeout(snapAll, 0); });
  window.addEventListener('focus', snapAll);
  document.addEventListener('visibilitychange', snapAll);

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
      '<div class="dpop dPop" role="listbox" aria-label="Date range and comparison" hidden>' +
      PERIODS.map(function (p) { return '<button role="option" data-p="' + p + '"><span>' + PERIOD_NAMES[p] + '</span><small>' + lab(p) + '</small></button>'; }).join('') +
      cmpHTML() + '</div></div>';
  };
  // month to date compares calendar dates (Oct 1-21 last year), every other period the same weekdays
  window.syncControls = (function (orig) {
    return function () {
      var r = orig.apply(this, arguments);
      $$('.dPop>button[data-c="yoy"] small').forEach(function (x) { x.textContent = curP === 'mtd' ? 'same dates' : 'same weekdays'; });
      return r;
    };
  })(window.syncControls);

  /* ============================================================ rendering */
  function editing() {
    var a = document.activeElement;
    if (a && (a.tagName === 'INPUT' || a.tagName === 'TEXTAREA' || a.isContentEditable)) return true;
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
    var focusing = window.__focus && window.__focus.running();            // a running focus session is use, hands off or not
    if (!force && !focusing && (document.hidden || Date.now() - lastInput > 5 * 60 * 1000)) return Promise.resolve();   // idle or in the background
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
      applyOrganic();
      orig(tab);
      if ((tab || 'organic') === 'organic' && S.orgLive) {
        if (!S.orgTables) banner(reqEl('#v-reporting'), 'Impressions, clicks, click-through rate and the trend are <b>real</b>. The tables are <b>sample data</b> until the morning pull writes them.');
        return;
      }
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
  function markChannels() {      // Today's Channels block: only the channels without a real source say "Sample data"
    var sample = !(window.curK === 'organic' && S.orgLive || window.curK === 'ai' && S.aiChLive);
    $$('.sec-h h2').forEach(function (h) {
      if (h.textContent.trim().indexOf('Channels') !== 0) return;
      var chip = h.querySelector('.sample');
      if (sample && !chip) h.insertAdjacentHTML('beforeend', ' <span class="sample" style="margin-left:8px">Sample data</span>');
      if (!sample && chip) chip.remove();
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
  /* The email is built by the server (app/weekly.py): on its scheduled day and time, or when you press
     Regenerate or change what's included. This page shows it, saves your edits (once you edit it, the schedule
     leaves it alone) and tells the server when you take it to Outlook, which stops the reminders. */
  var WK = { week: null, st: null, saveT: null, dirty: false, edited: false, genAt: null };
  var WDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  var WDAY_LONG = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
  function hm12(t) { var p = String(t).split(':'), h = +p[0]; return (h % 12 || 12) + ':' + p[1] + ' ' + (h < 12 ? 'am' : 'pm'); }
  function whenOf(s) {        // 'YYYY-MM-DD HH:MM:SS' -> 'Fri Oct 16, 8:00 am'
    if (!s) return '';
    var d = new Date(s.slice(0, 10) + 'T12:00:00');
    return WDAYS[(d.getDay() + 6) % 7] + ' ' + iso2md(s.slice(0, 10)) + ', ' + hm12(s.slice(11, 16));
  }
  function weeklyOpts() {
    var inc = {}, labels = $$('#v-weekly .src label');
    labels.forEach(function (l) { inc[l.textContent.replace(/\d+$|Balto$/, '').trim()] = l.querySelector('input').checked; });
    var seg = $$('#v-weekly .seg-ctl button').filter(function (b) { return b.getAttribute('aria-pressed') === 'true'; })[0];
    return { length: seg ? seg.textContent.trim() : 'Short', included: inc };
  }
  function mailParts() {
    var b = reqEl('#v-weekly .mail-b'), subj = reqEl('#v-weekly .mail-h div:nth-child(2) span');
    return { body: b, subject: subj };
  }
  function weeklySave() {
    var mp = mailParts(); if (!mp.body || !WK.week) return Promise.resolve();
    clearTimeout(WK.saveT);
    var pri = '';
    $$('#v-weekly .mail-b h2').forEach(function (h) { if (/^Priorities/.test(h.textContent) && h.nextElementSibling) pri = h.nextElementSibling.innerText.trim(); });
    var o = weeklyOpts(); o.html = mp.body.innerHTML; o.subject = mp.subject.textContent.trim(); o.counts = WK.counts;
    return api('PUT', '/weekly', { week_start: WK.week, summary: mp.body.innerText.trim(), priorities: pri, options: o })
      .then(function (w) { WK.dirty = false; WK.edited = true; WK.row = w; weeklyMeta(); setOffline(false); },
            function (e) { if (e.network) setOffline(true); else toast(e.message); });
  }
  function weeklyQueueSave() { WK.dirty = true; clearTimeout(WK.saveT); WK.saveT = setTimeout(weeklySave, 900); }
  function weeklyCounts(c) {
    if (!c) return;
    WK.counts = c;
    $$('#v-weekly .src label').forEach(function (l) {
      var k = l.textContent.replace(/\d+$|Balto$/, '').trim(), sm = l.querySelector('small');
      if (sm && c[k] != null) sm.textContent = c[k];
    });
  }
  function weeklyPaint(w) {
    var mp = mailParts(); if (!mp.body || !w) return;
    var o = w.options || {};
    if (o.html) mp.body.innerHTML = o.html;
    else {                                                  // a draft Claude wrote as plain text
      var h = '<h2>Update</h2><p contenteditable="true" spellcheck="false">' + esc(w.summary || '').replace(/\n/g, '<br>') + '</p>';
      if (w.priorities) h += '<h2>Priorities for next week</h2><ul contenteditable="true" spellcheck="false">' +
        w.priorities.split('\n').filter(Boolean).map(function (l) { return '<li>' + esc(l.replace(/^[-*]\s*/, '')) + '</li>'; }).join('') + '</ul>';
      mp.body.innerHTML = h;
    }
    if (o.subject) mp.subject.textContent = o.subject;
    if (o.length) $$('#v-weekly .seg-ctl button').forEach(function (b) { b.setAttribute('aria-pressed', b.textContent.trim() === o.length); });
    if (o.included) $$('#v-weekly .src label').forEach(function (l) {
      var k = l.textContent.replace(/\d+$|Balto$/, '').trim(), inp = l.querySelector('input');
      if (inp && k in o.included) inp.checked = o.included[k] !== false;
    });
    weeklyCounts(w.counts || o.counts);
    WK.row = w; WK.edited = !!w.edited_at; WK.genAt = w.generated_at || null; WK.dirty = false;
    weeklyMeta();
  }
  /* "Covers Fri Oct 16, 8:00 am to Mon Oct 19, 8:00 am · Built by the schedule Mon 8:00 am" and the schedule line */
  function weeklyMeta() {
    var st = WK.st, w = WK.row || {}; if (!st) return;
    var cov = reqEl('#wkCovers');
    if (cov) {
      var bits = [], by = { schedule: 'Built by the schedule', ui: 'Rebuilt by you', claude: 'Built by Claude', system: 'Built by the schedule' };
      var span = whenOf(w.period_start || st.period_start) + ' to ' + (st.due ? whenOf(w.period_end || st.period_end) : 'now');
      if (w.generated_at) bits.push((by[w.generated_by] || 'Built') + ' ' + whenOf(w.generated_at));
      if (w.edited_at) bits.push('edited');
      if (w.drafted_at) bits.push('taken to Outlook ' + whenOf(w.drafted_at));
      if (!st.due && !w.edited_at) bits.push('builds itself ' + whenOf(st.period_end));
      cov.innerHTML = '<label>Covers</label><span>' + esc(span) + (bits.length ? ' <i>· ' + esc(bits.join(' · ')) + '</i>' : '') + '</span>';
    }
    var line = reqEl('#wkWhen');
    if (line && !line.classList.contains('editing')) {
      line.innerHTML = '<span>Builds every ' + WDAY_LONG[st.schedule.day] + ' at ' + hm12(st.schedule.time) + '.</span>' +
        '<button class="btn ghost sm" data-wk="sched" aria-expanded="false">Change</button>';
    }
  }
  function weeklySchedForm() {
    var line = reqEl('#wkWhen'), st = WK.st; if (!line || !st) return;
    line.classList.add('editing');
    line.innerHTML = '<label for="wkDay">Build it every</label><select id="wkDay">' +
      WDAYS.map(function (d) { return '<option value="' + d + '"' + (d === st.schedule.day ? ' selected' : '') + '>' + WDAY_LONG[d] + '</option>'; }).join('') +
      '</select><label for="wkTime">at</label><input id="wkTime" type="time" value="' + st.schedule.time + '" required>' +
      '<button class="btn sm primary" data-wk="sched-save">Save</button><button class="btn ghost sm" data-wk="sched-cancel">Cancel</button>' +
      '<span class="wk-err" role="alert" hidden></span>';
    reqEl('#wkDay').focus();
  }
  function weeklySchedSave() {
    var day = reqEl('#wkDay').value, tm = reqEl('#wkTime').value, err = reqEl('#wkWhen .wk-err');
    if (!/^\d\d:\d\d$/.test(tm)) { err.textContent = 'Pick a time.'; err.hidden = false; return; }
    api('PUT', '/weekly/schedule', { day: day, time: tm }).then(function (st) {
      var was = WK.week;
      S.weekly = st; WK.st = st;
      reqEl('#wkWhen').classList.remove('editing');
      toast('The update now builds every ' + WDAY_LONG[day] + ' at ' + hm12(tm) + '.');
      if (st.week !== was) loadWeekly(); else weeklyMeta();
    }, function (e) { err.textContent = e.message || 'That didn\'t save. Try again.'; err.hidden = false; });
  }
  function loadWeekly(force) {
    return api('GET', '/weekly/status').then(function (st) {
      WK.st = st; WK.week = st.week; S.weekly = st;
      return api('GET', '/weekly?week_start=' + st.week).then(function (saved) {
        if (!force && saved && (saved.edited_at || saved.generated_at)) { weeklyPaint(saved); return; }
        return api('POST', '/weekly/generate', { week_start: st.week, options: weeklyOpts(), force: !!force }).then(weeklyPaint);
      });
    }).catch(function (e) { if (e.network) setOffline(true); else toast(e.message); });
  }
  function weeklyDrafted(how) {
    if (!WK.week) return Promise.resolve();
    return (WK.dirty ? weeklySave() : Promise.resolve()).then(function () {
      return api('POST', '/weekly/' + WK.week + '/drafted', { how: how });
    }).then(function (w) {
      WK.row = w;
      return api('GET', '/weekly/status').then(function (st) { WK.st = st; S.weekly = st; weeklyMeta(); document.dispatchEvent(new Event('live:render')); });
    }, function (e) { if (e.network) setOffline(true); });
  }
  function plainMail() {
    var mp = mailParts(); return mp.subject.textContent.trim() + '\n\n' + mp.body.innerText.trim();
  }
  /* Length or sections changed: rebuild now (asking first if you've edited it) */
  function weeklyOptsChanged(undo) {
    if (WK.edited && !confirm('Rebuild the draft with this change? Your edits will be replaced.')) { undo(); return; }
    loadWeekly(true);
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
    var vh = v.querySelector('.vhead');
    if (vh) vh.insertAdjacentHTML('afterend', '<div class="wk-when" id="wkWhen"></div>');
    var mh = v.querySelector('.mail-h');
    if (mh) mh.insertAdjacentHTML('beforeend', '<div class="wk-covers" id="wkCovers"></div>');
    v.addEventListener('input', function (e) { if (e.target.closest('.mail-b, .mail-h')) weeklyQueueSave(); });
    var btns = $$('.vhead .acts .btn', v);
    if (btns[0]) btns[0].addEventListener('click', function () {
      if ((WK.edited || WK.dirty) && !confirm('Rebuild the draft from this week? Your edits will be replaced.')) return;
      clearTimeout(WK.saveT); WK.dirty = false;
      loadWeekly(true).then(function () { toast('Draft rebuilt from this week.'); });
    });
    if (btns[1]) btns[1].addEventListener('click', function () {
      (navigator.clipboard ? navigator.clipboard.writeText(plainMail()) : Promise.reject()).then(function () { toast('Copied.'); weeklyDrafted('copy'); },
        function () { toast('Could not copy. Select the text and copy it.'); });
    });
    if (btns[2]) {
      btns[2].addEventListener('click', function () {
        var mp = mailParts(), body = mp.body.innerText.trim(), subj = mp.subject.textContent.trim();
        weeklyDrafted('outlook');
        if (body.length > 1500) {
          (navigator.clipboard ? navigator.clipboard.writeText(plainMail()) : Promise.resolve()).then(function () {
            toast('Long draft copied. Paste it into the new email.');
          });
          location.href = 'mailto:?subject=' + encodeURIComponent(subj);
        } else location.href = 'mailto:?subject=' + encodeURIComponent(subj) + '&body=' + encodeURIComponent(body);
      });
    }
    v.addEventListener('click', function (e) {
      var wk = e.target.closest('[data-wk]');
      if (wk) {
        var a = wk.getAttribute('data-wk');
        if (a === 'sched') weeklySchedForm();
        else if (a === 'sched-save') weeklySchedSave();
        else if (a === 'sched-cancel') { reqEl('#wkWhen').classList.remove('editing'); weeklyMeta(); reqEl('#wkWhen [data-wk="sched"]').focus(); }
        return;
      }
      var sb = e.target.closest('.seg-ctl button'); if (!sb) return;
      var was = $$('.seg-ctl button', v).filter(function (b) { return b.getAttribute('aria-pressed') === 'true'; })[0];
      if (sb === was) return;
      $$('.seg-ctl button', v).forEach(function (b) { b.setAttribute('aria-pressed', b === sb); });
      weeklyOptsChanged(function () { $$('.seg-ctl button', v).forEach(function (b) { b.setAttribute('aria-pressed', b === was); }); });
    });
    v.addEventListener('keydown', function (e) {
      if (!e.target.closest('#wkWhen.editing')) return;
      if (e.key === 'Enter') { e.preventDefault(); weeklySchedSave(); }
      else if (e.key === 'Escape') { reqEl('#wkWhen').classList.remove('editing'); weeklyMeta(); }
    });
    v.addEventListener('change', function (e) {
      var inp = e.target.closest('.src input'); if (!inp) return;
      weeklyOptsChanged(function () { inp.checked = !inp.checked; });
    });
    // the schedule built (or refreshed) the update while this page was open: show it, unless you're in it
    document.addEventListener('live:render', function () {
      var st = S.weekly;
      if (!st || !/^#weekly/.test(location.hash) || WK.dirty || (document.activeElement && document.activeElement.closest('#v-weekly'))) return;
      if (st.week !== WK.week || (st.generated_at && st.generated_at !== WK.genAt && !WK.edited)) loadWeekly();
    });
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
                    weekly: { load: loadWeekly, opts: weeklyOpts, state: WK } };                    // shared with wrapup.js; handy in the console

  start();
})();
