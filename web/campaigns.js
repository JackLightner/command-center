/* campaigns.js: the Campaigns page (e.g. Black Friday / Cyber Monday) and the small campaign touches
   elsewhere (a campaign tag on task rows and on Today's Top 3, a "Campaigns" strip on Today).

   A campaign is a record plus a tag. Tasks keep living in TASKS (the board's own list) and carry the
   campaign id in `cid` and the workstream in `ws`; live.js saves those like any other task field. So
   every edit made here (status, owner, due date, rename, add) is an edit to the real task and shows up
   in Projects, Today and the Friday update. Campaign details, key dates and notes go straight to the
   API. It loads after live.js and never opens a modal: forms open in place.

   Look: the same flat sheet as Projects and Wrap up. A serif title, one toolbar row, hairline rows. No panels. */
(function () {
  'use strict';
  var L = window.__live;
  if (!L || typeof TASKS === 'undefined') return;
  var S = L.state, api = L.api;

  var C = { sel: null, tab: 'overview', pstates: {}, closing: false, creating: false,
    adding: false, addQ: '', editM: null, tlAll: false, detOpen: false };
  var TABS = [['overview', 'Overview'], ['tasks', 'Tasks'], ['notes', 'Notes']];
  var view, body;

  /* ============================================================ helpers */
  function el(html) { var t = document.createElement('template'); t.innerHTML = html.trim(); return t.content.firstChild; }
  function icon(name, cls) { return '<svg class="ic' + (cls ? ' ' + cls : '') + '" aria-hidden="true"><use href="#i-' + name + '"/></svg>'; }
  function plural(n, one, many) { return n + ' ' + (n === 1 ? one : many || one + 's'); }
  function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }
  function today() { return window.TODAY || L.isoOf(new Date()); }
  function daysTo(iso) { return Math.round((Date.parse(iso) - Date.parse(today())) / 864e5); }
  function whenText(n) {
    return n === 0 ? 'today' : n === 1 ? 'tomorrow' : n === -1 ? 'yesterday' : n > 0 ? 'in ' + n + ' days' : -n + ' days ago';
  }
  function md(iso) { return iso ? iso2md(iso.slice(0, 10)) : ''; }
  function mdY(iso) { return iso ? iso2md(iso.slice(0, 10)) + ', ' + iso.slice(0, 4) : ''; }
  function camps() { return S.campaigns || []; }
  function byId(id) { var a = camps(), i; for (i = 0; i < a.length; i++) if (a[i].id === id) return a[i]; return null; }
  function cur() { return byId(C.sel); }
  function tasksOf(id) { return TASKS.filter(function (x) { return x.cid === id; }); }
  function isoOfDue(x) { return md2iso(x.due) || ''; }
  function active() { return view && view.classList.contains('is-active'); }
  function addDays(iso, n) { var d = new Date(iso + 'T00:00:00Z'); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); }
  function daysBetween(a, b) { return Math.round((Date.parse(b) - Date.parse(a)) / 864e5); }

  function replaceCamp(c) {
    var a = camps(), i;
    for (i = 0; i < a.length; i++) if (a[i].id === c.id) { a[i] = c; return; }
    a.push(c);
  }
  function fail(e) { if (e && e.network) toast('Can’t reach the server. Try again in a moment.'); else toast((e && e.message) || 'Could not save that.'); draw(); }

  /* wait for any unsaved board edits to reach the server, so a reload from the server can't undo them */
  function settle() {
    return new Promise(function (resolve) {
      var n = 0;
      (function tick() {
        if ((!L.dirty() && !S.busy) || ++n > 25) return resolve();
        L.sync(); setTimeout(tick, 160);
      })();
    });
  }
  function refresh() { return settle().then(function () { return L.pull(true); }).then(draw, fail); }

  /* ============================================================ health, worked out from the live board */
  function health(c) {
    var ts = tasksOf(c.id), t0 = today(), open = ts.filter(function (x) { return x.col !== 4; });
    var h = { total: ts.length, done: ts.length - open.length, open: open.length, ws: [] };
    h.overdue = open.filter(function (x) { var d = isoOfDue(x); return d && d < t0; }).length;
    h.noOwner = open.filter(function (x) { return !ownsOf(x).length; }).length;
    h.noDate = open.filter(function (x) { return !isoOfDue(x); }).length;
    h.late = c.ready_by ? open.filter(function (x) { var d = isoOfDue(x); return d && d > c.ready_by; }).length : 0;
    h.noRev = open.filter(function (x) { return !x.link; }).length;
    (c.workstreams || []).forEach(function (n) {
      var g = ts.filter(function (x) { return x.ws === n; });
      h.ws.push({ name: n, total: g.length, done: g.filter(function (x) { return x.col === 4; }).length });
    });
    var loose = ts.filter(function (x) { return !x.ws || (c.workstreams || []).indexOf(x.ws) < 0; });
    if (loose.length) h.ws.push({ name: '', total: loose.length, done: loose.filter(function (x) { return x.col === 4; }).length });
    return h;
  }
  function milestones(c) { return (c.health && c.health.milestones) || []; }
  function nextMilestone(c) {
    var t = today(), m = milestones(c).filter(function (x) { return x.end_date >= t; });
    return m[0] || null;
  }

  /* ============================================================ mount */
  function mount() {
    if (document.getElementById('v-campaigns')) return;
    view = el('<section class="view" id="v-campaigns" data-view="campaigns" aria-label="Campaigns"></section>');
    document.getElementById('main').appendChild(view);
    var nav = document.getElementById('nav'), cal = nav.querySelector('a[href="#calendar"]');
    var a = el('<a href="#campaigns">' + icon('target') + 'Campaigns<span class="count"></span></a>');
    nav.insertBefore(a, cal ? cal.nextSibling : null);
    view.addEventListener('click', onClick);
    view.addEventListener('change', onChange);
    view.addEventListener('keydown', onKey);
    view.addEventListener('input', onInput);
    view.addEventListener('toggle', function (e) { if (e.target.matches && e.target.matches('.cmp-det')) C.detOpen = e.target.open; }, true);
    var side = document.querySelector('#v-today .side');
    if (side) side.insertBefore(el('<section class="live cmp-today" aria-label="Campaigns"></section>'), side.firstChild);
  }

  /* ============================================================ routing */
  function parseHash() {
    var m = /^#campaigns(?:\/(\d+))?(?:\/([a-z]+))?/.exec(location.hash || '');
    if (!m) return false;
    if (m[1]) C.sel = +m[1];
    if (m[1]) C.tab = (m[2] && TABS.some(function (t) { return t[0] === m[2]; })) ? m[2] : 'overview';   // #campaigns/3 is Overview; the old /calendar link lands there too
    return true;
  }
  function go(id, tab) { location.hash = '#campaigns/' + id + (tab && tab !== 'overview' ? '/' + tab : ''); }
  function pickDefault() {
    var all = camps();
    if (C.sel && byId(C.sel)) return;
    var rem = +remember('cmp.sel'), live = all.filter(function (c) { return c.status !== 'Closed'; });
    C.sel = (byId(rem) && rem) || (live[0] && live[0].id) || (all[0] && all[0].id) || null;
  }

  /* ============================================================ drawing */
  function draw() {
    if (!view) return;
    chromeBits();
    if (!active()) { projLeave(); return; }
    pickDefault();
    var c = cur();
    if (c) remember('cmp.sel', String(c.id));
    var inner = '<div class="vhead"><div><h1>Campaigns</h1></div></div>';
    if (C.creating) inner += newFormHTML();
    inner += toolbarHTML(c);
    if (!camps().length) {
      if (!C.creating) inner += '<p class="cmp-empty">No campaigns yet. A campaign groups the tasks, key dates and notes for something like Black Friday.</p>';
    } else if (c) inner += panelHTML(c);
    projPark();
    view.innerHTML = inner;
    body = view.querySelector('.cmp-body');
    if (c && C.tab === 'tasks') projEnter(c); else projLeave();
    var n = view.querySelector('[data-focus]'); if (n) { n.focus(); n.removeAttribute('data-focus'); }
  }

  function chromeBits() {
    var openN = camps().filter(function (c) { return c.status !== 'Closed'; }).length;
    var cnt = document.querySelector('#nav a[href="#campaigns"] .count');
    if (cnt) cnt.textContent = openN || '';
    drawToday();
  }

  /* One toolbar row, built like Projects': the campaign menu, its status, the three sections, then the actions. */
  function toolbarHTML(c) {
    var all = camps();
    if (!all.length) return '<div class="ptb cmp-pick"><button class="btn primary" data-act="new">New campaign</button></div>';
    var menu = '<div class="tbw"><button class="tb view dBtn" aria-haspopup="listbox" aria-expanded="false" aria-label="Choose a campaign" title="' + esc(c ? c.name : 'Campaigns') + '">' + icon('target') +
      '<span>' + esc(c ? c.name : 'Campaigns') + '</span>' + icon('chd') + '</button>' +
      '<div class="dpop tpop" role="listbox" aria-label="Campaign" hidden>' + all.map(function (x) {
        var on = x.id === C.sel;
        return '<button class="opt' + (x.status === 'Closed' ? ' cmp-dim' : '') + '" role="option" data-sel="' + x.id + '" aria-selected="' + on + '"><span>' + esc(x.name) + '</span>' +
          '<small class="cmp-os">' + esc(x.status) + '</small>' + (on ? icon('check', 'tick') : '') + '</button>';
      }).join('') + '<button class="opt clear" data-act="new">' + icon('plus') + '<span>New campaign</span></button></div></div>';
    if (!c) return '<div class="ptb cmp-pick">' + menu + '</div>';
    var pill = '<span class="pill ' + (c.status === 'Open' ? 'run' : c.status === 'Planning' ? 'plan' : 'flat') + '">' + esc(c.status) + '</span>';
    var tabs = '<div class="seg-ctl cmp-tabs" role="tablist" aria-label="Campaign sections">' + TABS.map(function (t) {
      var on = C.tab === t[0];
      return '<button role="tab" id="cmp-t-' + t[0] + '" data-tab="' + t[0] + '" aria-selected="' + on + '" aria-controls="cmp-panel" tabindex="' + (on ? 0 : -1) + '">' + t[1] + '</button>';
    }).join('') + '</div>';
    var state = c.status === 'Closed' ? '<button class="tb view" data-act="reopen">Reopen</button>'
      : c.status === 'Open' ? '<button class="tb" data-act="closing">Close campaign</button>'
        : '<button class="tb view" data-act="open">Open campaign</button>';
    return '<div class="ptb cmp-pick">' + menu + pill + tabs + '<span class="cmp-right">' + state +
      (C.tab === 'tasks' ? '' : '<button class="btn primary" data-act="add-task">' + icon('plus') + 'Add task</button>') + '</span></div>';
  }

  function newFormHTML() {
    return '<form class="cmp-newrow" data-form="new"><input name="name" autocomplete="off" required data-focus placeholder="Campaign name" aria-label="Campaign name">' +
      '<button class="btn primary" type="submit">Create</button><button class="btn" type="button" data-act="new-cancel">Cancel</button></form>';
  }

  function panelHTML(c) {                                            // the campaign's own name lives in Details; this heading is for screen readers
    return '<h2 class="sr">' + esc(c.name) + '</h2><div class="cmp-body cmp-' + C.tab + '" id="cmp-panel" role="tabpanel" aria-labelledby="cmp-t-' + C.tab + '">' +
      (C.tab === 'tasks' ? tasksHTML(c) : C.tab === 'notes' ? notesHTML(c) : overviewHTML(c)) + '</div>';
  }

  /* ---------------------------------------------------------------- overview */
  function kv(label, f, v, o) {
    o = o || {};
    return '<div class="cmp-kv"><label for="cmpf-' + f + '"' + (o.tip ? ' title="' + esc(o.tip) + '"' : '') + '>' + label + '</label>' +
      '<input id="cmpf-' + f + '"' + (o.type ? ' type="' + o.type + '"' : '') + ' data-f="' + f + '" value="' + esc(v || '') + '" placeholder="' + esc(o.ph || 'Not set') + '" autocomplete="off"></div>';
  }
  function secHead(title, extra) { return '<div class="sec-h"><h2>' + title + '</h2>' + (extra ? '<span>' + extra + '</span>' : '') + '</div>'; }

  /* The headline: how far along, split by where the work is, and the three dates that matter. */
  function heroHTML(c, h) {
    var ts = tasksOf(c.id), n = { done: 0, review: 0, prog: 0, plan: 0 };
    ts.forEach(function (x) { if (x.col === 4) n.done++; else if (x.col === 2 || x.col === 3) n.review++; else if (x.col === 1) n.prog++; else n.plan++; });
    var pct = h.total ? Math.round(h.done / h.total * 100) : 0;
    var labels = [['done', 'Done'], ['review', 'In review'], ['prog', 'In progress'], ['plan', 'Planned']];
    var left;
    if (!h.total) left = '<div class="cmp-big"><span>No tasks yet. Add some in the Tasks tab.</span></div>';
    else left = '<div class="cmp-big"><b>' + pct + '%</b><span>' + h.done + ' of ' + h.total + ' tasks done</span></div>' +
      '<div class="cmp-seg" role="img" aria-label="' + labels.map(function (l) { return l[1] + ' ' + n[l[0]]; }).join(', ') + '">' +
      labels.map(function (l) { return n[l[0]] ? '<i class="s-' + l[0] + '" style="width:' + Math.max(2, n[l[0]] / h.total * 100) + '%"></i>' : ''; }).join('') + '</div>' +
      '<ul class="cmp-leg">' + labels.map(function (l) { return '<li><i class="s-' + l[0] + '" aria-hidden="true"></i>' + l[1] + ' <b>' + n[l[0]] + '</b></li>'; }).join('') + '</ul>';
    var f = [];
    if (c.status === 'Closed') {
      f.push(['Closed', esc(md(c.closed_at)), '']);
      if (h.open) f.push(['Left open', String(h.open), 'tasks']);
    } else {
      if (c.ready_by) { var r = daysTo(c.ready_by); f.push(['Ready by', esc(md(c.ready_by)), r === 0 ? 'today' : r > 0 ? plural(r, 'day') + ' left' : plural(-r, 'day') + ' past', r < 0 && h.open]); }
      if (c.start_date) { var s0 = daysTo(c.start_date); f.push([s0 > 0 ? 'Starts' : 'Started', esc(md(c.start_date)), whenText(s0)]); }
      var nm = nextMilestone(c);
      if (nm) f.push(['Next key date', esc(nm.title), esc(md(nm.start_date)) + ', ' + whenText(daysTo(nm.start_date))]);
    }
    var facts = f.length ? '<div class="cmp-facts">' + f.map(function (r) {
      return '<p><span>' + r[0] + '</span><b>' + r[1] + '</b>' + (r[2] ? '<em' + (r[3] ? ' class="warn"' : '') + '>' + r[2] + '</em>' : '') + '</p>';
    }).join('') + '</div>' : '';
    return '<div class="cmp-hero"><div class="cmp-hl">' + left + '</div>' + facts + '</div>';
  }

  function inFlightHTML(c) {                                         // what is moving right now, soonest due first
    var rows = tasksOf(c.id).filter(function (x) { return x.col >= 1 && x.col <= 3; })
      .sort(function (a, b) { return (isoOfDue(a) || '9999').localeCompare(isoOfDue(b) || '9999'); });
    var out = '<section class="cmp-sec"><div class="sec-h"><h2>In progress now</h2><button class="cmp-link" data-go-tab="tasks">All tasks</button></div>';
    out += rows.length ? '<ul class="cmp-rows">' + rows.slice(0, 5).map(function (x) {
      var d = isoOfDue(x);
      return '<li class="cmp-nw">' + avatars(x) + '<span class="cmp-nt">' + esc(x.t) + (x.ws ? '<small>' + esc(x.ws) + '</small>' : '') + '</span>' +
        '<span class="cmp-ns">' + esc(STATUS_OF[x.col]) + '</span><span class="cmp-nd' + (d && d < today() ? ' over' : '') + '">' + (d ? esc(md(d)) : '') + '</span></li>';
    }).join('') + '</ul>' + (rows.length > 5 ? '<p class="cmp-more">+ ' + (rows.length - 5) + ' more</p>' : '') : '<p class="cmp-none">Nothing in progress right now.</p>';
    return out + '</section>';
  }

  function needsLookHTML(c, h) {                                     // named tasks, worst first; nothing at all when all is well
    if (c.status === 'Closed') return '';
    var t0 = today(), items = [];
    tasksOf(c.id).filter(function (x) { return x.col !== 4; }).forEach(function (x) {
      var d = isoOfDue(x), why = '', k = 9;
      if (d && d < t0) { why = 'Due ' + md(d) + ', ' + plural(daysTo(t0) - daysTo(d), 'day') + ' overdue'; k = 0; }
      else if (c.ready_by && d && d > c.ready_by) { why = 'Due ' + md(d) + ', after ready-by'; k = 1; }
      else if (!ownsOf(x).length) { why = 'No owner'; k = 2; }
      if (k < 9) items.push({ x: x, why: why, k: k });
    });
    items.sort(function (a, b) { return a.k - b.k; });
    var more = [];
    if (h.noDate) more.push('<button class="cmp-link" data-go-filter="noDate">' + h.noDate + ' without a due date</button>');
    if (h.noRev) more.push('<button class="cmp-link" data-go-filter="noRev">' + h.noRev + ' without a revenue link</button>');
    if (!items.length && !more.length) return '';
    var out = '<section class="cmp-sec"><div class="sec-h"><h2>Needs a look</h2></div>';
    if (items.length) out += '<ul class="cmp-rows">' + items.slice(0, 5).map(function (i) {
      return '<li class="cmp-nw cmp-nd2"><span class="cmp-nt">' + esc(i.x.t) + '<small' + (i.k === 0 ? ' class="warn"' : '') + '>' + esc(i.why) + '</small></span></li>';
    }).join('') + '</ul>' + (items.length > 5 ? '<p class="cmp-more">+ ' + (items.length - 5) + ' more</p>' : '');
    if (more.length) out += '<p class="cmp-minor">' + more.join('<i aria-hidden="true">·</i>') + '</p>';
    return out + '</section>';
  }

  function overviewHTML(c) {
    var h = health(c), out = '';
    if (C.closing) {
      out += '<div class="cmp-closing" role="group" aria-label="Close this campaign"><label for="cmp-cn">What happened, and what would you change next time?</label>' +
        '<textarea id="cmp-cn" rows="4" data-close-note data-focus></textarea>' +
        '<div class="cmp-act"><button class="btn primary" data-act="close-confirm">Close campaign</button><button class="btn" data-act="close-cancel">Cancel</button>' +
        '<small>' + (h.open ? plural(h.open, 'task') + ' still open. They keep their tag.' : 'Every task is finished.') + '</small></div></div>';
    }
    out += '<textarea class="cmp-obj" data-f="objective" rows="2" placeholder="What is this campaign for?" aria-label="Objective">' + esc(c.objective || '') + '</textarea>';
    out += heroHTML(c, h);
    if (c.status === 'Closed') out += '<section class="cmp-sec">' + secHead('Close-out') +
      '<textarea class="cmp-ta" data-f="close_note" rows="3" placeholder="What happened, and what would you change next time?" aria-label="Close-out note">' + esc(c.close_note || '') + '</textarea></section>';
    if (h.total && c.status !== 'Closed') {
      var need = needsLookHTML(c, h);
      out += need ? '<div class="cmp-two">' + inFlightHTML(c) + need + '</div>' : inFlightHTML(c);
    }
    out += '<section class="cmp-sec">' + secHead('Workstreams') + workstreamRows(c, h) + '</section>';
    out += '<section class="cmp-sec">' + secHead('Timeline') + timelineHTML(c) + '</section>';
    out += '<details class="cmp-det"' + (C.detOpen ? ' open' : '') + '><summary>Details</summary>' +
      kv('Name', 'name', c.name, { ph: 'Campaign name' }) +
      kv('Success metric', 'success_metric', c.success_metric, { ph: 'e.g. Full Journey Pass sales' }) +
      kv('Target', 'target', c.target) + kv('Why it matters', 'why', c.why, { ph: 'How this moves revenue' }) +
      kv('Starts', 'start_date', c.start_date, { type: 'date', tip: 'First day it is live to customers' }) +
      kv('Ends', 'end_date', c.end_date, { type: 'date', tip: 'Last day it is live' }) +
      kv('Ready by', 'ready_by', c.ready_by, { type: 'date', tip: 'Everything built and scheduled by this date' }) +
      '<h3 class="cmp-dh">Key dates</h3>' + milestoneRows(c) + '</details>';
    out += '<p class="cmp-foot"><button class="btn ghost sm" data-act="delete">Delete campaign</button></p>';
    return out;
  }

  function workstreamRows(c, h) {
    var rows = h.ws.map(function (w) {
      var pct = w.total ? Math.round(w.done / w.total * 100) : 0, name = w.name || 'Unassigned';
      return '<li class="cmp-ws"><span class="cmp-wn">' + esc(name) + '</span><span class="cmp-bar-s"><i style="width:' + pct + '%"></i></span><span class="cmp-wc">' + w.done + ' of ' + w.total + '</span>' +
        (w.name ? '<span class="cmp-wa"><button class="btn ghost sm" data-act="ws-rename" data-name="' + esc(w.name) + '" aria-label="Rename ' + esc(w.name) + '">' + icon('pen') + '</button>' +
          '<button class="btn ghost sm" data-act="ws-remove" data-name="' + esc(w.name) + '" aria-label="Remove ' + esc(w.name) + '">' + icon('x') + '</button></span>' : '<span class="cmp-wa"></span>') + '</li>';
    }).join('');
    return (rows ? '<ul class="cmp-rows">' + rows + '</ul>' : '') +
      '<form class="cmp-addrow" data-form="ws">' + icon('plus') + '<input name="name" placeholder="Add workstream" aria-label="Add workstream" autocomplete="off"></form>';
  }

  function milestoneRows(c) {
    var t0 = today();
    var rows = milestones(c).map(function (m) {
      if (C.editM === m.id) {
        return '<li class="cmp-ms editing" data-mid="' + m.id + '"><input data-m="title" value="' + esc(m.title) + '" aria-label="Key date name" autocomplete="off">' +
          '<input type="date" data-m="start" value="' + esc(m.start_date) + '" aria-label="Date"><span class="cmp-wa"><button class="btn sm primary" data-act="m-save">Save</button><button class="btn sm" data-act="m-cancel">Cancel</button></span></li>';
      }
      var past = m.end_date < t0;
      return '<li class="cmp-ms' + (past ? ' past' : '') + '" data-mid="' + m.id + '"><span class="cmp-md">' + esc(md(m.start_date)) + (m.end_date !== m.start_date ? ' – ' + esc(md(m.end_date)) : '') +
        '</span><span class="cmp-mt">' + esc(m.title) + '</span><span class="cmp-mw">' + (past ? '' : whenText(daysTo(m.start_date))) + '</span>' +
        '<span class="cmp-wa"><button class="btn ghost sm" data-act="m-edit" aria-label="Edit ' + esc(m.title) + '">' + icon('pen') + '</button><button class="btn ghost sm" data-act="m-del" aria-label="Delete ' + esc(m.title) + '">' + icon('trash') + '</button></span></li>';
    }).join('');
    return (rows ? '<ul class="cmp-rows">' + rows + '</ul>' : '') +
      '<form class="cmp-addrow" data-form="milestone">' + icon('plus') + '<input name="title" placeholder="Add key date" aria-label="Add key date" autocomplete="off">' +
      '<input type="date" name="start_date" aria-label="Date"><button class="btn sm" type="submit">Add</button></form>';
  }

  /* ---------------------------------------------------------------- tasks */
  function tasksHTML(c) {                                            // the Projects toolbar and table are moved in by projEnter()
    return '<div id="cmp-existing-host">' + (C.adding ? addExistingHTML(c) : '') + '</div><div id="cmp-proj"></div>';
  }

  function addExistingHTML(c) {
    var q = C.addQ.trim().toLowerCase();
    var hits = TASKS.filter(function (x) { return !x.cid && x.col !== 4 && x._sid && (!q || x.t.toLowerCase().indexOf(q) >= 0); }).slice(0, 8);
    return '<div class="cmp-existing"><div class="cmp-ex-h"><b>Add existing task</b><button class="btn ghost sm" data-act="adding" aria-label="Close">Done</button></div>' +
      '<input type="search" data-add-q value="' + esc(C.addQ) + '" placeholder="Search your open tasks" aria-label="Search your open tasks" autocomplete="off" data-focus>' +
      '<ul class="cmp-rows">' + (hits.length ? hits.map(function (x) {
        return '<li><span>' + esc(x.t) + '</span><button class="btn sm" data-act="attach" data-id="' + esc(x.id) + '">Add</button></li>';
      }).join('') : '<li class="cmp-none">' + (q ? 'No open task matches.' : 'Every open task is already in a campaign.') + '</li>') + '</ul></div>';
  }

  /* ---------------------------------------------------------------- calendar */
  /* One date line for the whole campaign: its window, its key dates, and every task that has a date. */
  function timelineHTML(c) {
    var items = [], t0 = today();
    if (c.start_date || c.end_date) {
      var cs = c.start_date || c.end_date;
      items.push({ kind: 'camp', title: c.name, start: cs, end: c.end_date && c.end_date >= cs ? c.end_date : cs });
    }
    milestones(c).forEach(function (m) { items.push({ kind: 'event', title: m.title, start: m.start_date, end: m.end_date }); });
    var ts = [];
    tasksOf(c.id).forEach(function (x) {
      var p = tlParse(x.tl), d = isoOfDue(x), s0 = p[0] || d; if (!s0) return;
      var e0 = p[1] || d || s0;
      ts.push({ kind: 'task', title: x.t, start: s0, end: e0 < s0 ? s0 : e0, done: x.col === 4, workstream: x.ws });
    });
    ts.sort(function (a, b) { return (a.done - b.done) || a.start.localeCompare(b.start); });
    var hidden = C.tlAll ? 0 : Math.max(0, ts.length - 8);
    items = items.concat(hidden ? ts.slice(0, 8) : ts);
    if (!items.length) return '<p class="cmp-none">Nothing dated yet. Add a start date, key dates, or due dates on tasks.</p>';
    var s = items[0].start, e = items[0].end;
    items.forEach(function (i) { if (i.start < s) s = i.start; if (i.end > e) e = i.end; });
    if (t0 < s && daysBetween(t0, s) < 30) s = t0;
    if (t0 > e && daysBetween(e, t0) < 30) e = t0;
    s = addDays(s, -2); e = addDays(e, 2);
    var span = Math.min(180, Math.max(14, daysBetween(s, e) + 1));
    if (daysBetween(s, e) + 1 > span) e = addDays(s, span - 1);
    function pos(i) {
      var a = i.start < s ? s : i.start, b = i.end > e ? e : i.end;
      return { l: daysBetween(s, a) / span * 100, w: (daysBetween(a, b) + 1) / span * 100 };
    }
    var ticks = '', head = '', step = span > 70 ? 14 : 7;
    for (var k = 0; k < span; k += step) { head += '<span style="left:' + (k / span * 100) + '%">' + esc(md(addDays(s, k))) + '</span>'; ticks += '<i class="cmp-g" style="left:' + (k / span * 100) + '%"></i>'; }
    var out = '<div class="cmp-tl"><div class="cmp-tr cmp-th"><div class="cmp-tn"></div><div class="cmp-tz">' + head + '</div></div>';
    [['camp', ''], ['event', 'Key dates'], ['task', 'Tasks']].forEach(function (sc) {
      var rows = items.filter(function (i) { return i.kind === sc[0]; });
      if (!rows.length) return;
      if (sc[1]) out += '<h3 class="cmp-ts">' + sc[1] + '</h3>';
      rows.forEach(function (i) {
        var p = pos(i), single = i.start === i.end && i.kind === 'event', rng = md(i.start) + (i.end !== i.start ? ' – ' + md(i.end) : '');
        out += '<div class="cmp-tr"><div class="cmp-tn"><b>' + esc(i.title) + '</b><small>' + esc(rng) + (i.workstream ? ' · ' + esc(i.workstream) : '') + '</small></div><div class="cmp-tz">' +
          (single ? '<span class="cmp-dia" style="left:' + (p.l + p.w / 2) + '%" title="' + esc(i.title + ' · ' + rng) + '"></span>'
            : '<span class="cmp-b ' + i.kind + (i.done ? ' dim' : '') + '" style="left:' + p.l + '%;width:' + p.w + '%" title="' + esc(i.title + ' · ' + rng) + '"></span>') + '</div></div>';
      });
    });
    out += '<div class="cmp-ov" aria-hidden="true">' + ticks +
      (t0 >= s && t0 <= e ? '<i class="cmp-today-l" style="left:' + ((daysBetween(s, t0) + .5) / span * 100) + '%"><b>Today</b></i>' : '') + '</div>';
    out += '</div>';
    if (hidden) out += '<button class="cmp-link cmp-showall" data-act="tl-all">Show all ' + ts.length + ' dated tasks</button>';
    else if (C.tlAll && ts.length > 8) out += '<button class="cmp-link cmp-showall" data-act="tl-all">Show fewer</button>';
    return out;
  }

  /* ---------------------------------------------------------------- notes */
  function notesHTML(c) {
    var cms = (S.campComments && S.campComments[String(c.id)]) || [];
    var out = '<section class="cmp-sec">' + secHead('Notes') +
      '<textarea class="cmp-ta cmp-notes" data-f="notes" rows="10" placeholder="Plan, links, open questions" aria-label="Campaign notes">' + esc(c.notes || '') + '</textarea></section>';
    if (c.status === 'Closed') out += '<section class="cmp-sec">' + secHead('Close-out') +
      '<textarea class="cmp-ta" data-f="close_note" rows="3" placeholder="What happened, and what would you change next time?" aria-label="Close-out note">' + esc(c.close_note || '') + '</textarea></section>';
    out += '<section class="cmp-sec">' + secHead('Decisions');
    out += cms.length ? '<ul class="cmp-rows cmp-log">' + cms.map(function (m) {
      return '<li><span class="cmp-ld">' + esc(window.stampOf ? stampOf(m.created_at) : md(m.created_at)) + '</span><span class="cmp-lt">' + esc(m.body).replace(/\n/g, '<br>') + '</span>' +
        '<button class="btn ghost sm" data-act="cm-del" data-id="' + m.id + '" aria-label="Delete this entry">' + icon('x') + '</button></li>';
    }).join('') + '</ul>' : '';
    out += '<form class="cmp-addrow" data-form="comment">' + icon('plus') + '<input name="body" placeholder="Add a decision or update" aria-label="Add a decision or update" autocomplete="off"></form></section>';
    return out;
  }

  /* ============================================================ Today strip, tags on task rows */
  function drawToday() {                                             // built from the same pieces as the "Live tests" panel under it
    var box = document.querySelector('.cmp-today'); if (!box) return;
    var live = camps().filter(function (c) { return c.status !== 'Closed'; });
    if (!live.length) { box.innerHTML = ''; box.hidden = true; return; }
    box.hidden = false;
    box.innerHTML = '<div class="live-h"><h2>Campaigns</h2><span class="live-n">' + live.length + '</span><a class="drill" href="#campaigns">All campaigns' + icon('chev') + '</a></div>' +
      live.map(function (c) {
        var h = health(c), nm = nextMilestone(c), pct = h.total ? Math.round(h.done / h.total * 100) : 0;
        var right = c.ready_by && daysTo(c.ready_by) >= 0 ? plural(daysTo(c.ready_by), 'day') + ' left' : nm ? esc(nm.title) + ', ' + esc(whenText(daysTo(nm.start_date))) : (c.status === 'Planning' ? 'Planning' : '');
        return '<a class="lt" href="#campaigns/' + c.id + '"><div class="lt-n"><span>' + esc(c.name) + '</span>' + icon('chev', 'go') + '</div>' +
          '<div class="lt-p"><i style="--p:' + pct + '%"></i></div>' +
          '<div class="lt-m"><span>' + pct + '% · ' + h.done + ' of ' + h.total + ' tasks</span><span>' + right + '</span></div></a>';
      }).join('');
  }

  function tagHTML(x) {
    var c = x.cid && byId(x.cid); if (!c) return '';
    return '<span class="tag cmp-tag" title="Campaign: ' + esc(c.name) + (x.ws ? ' · ' + esc(x.ws) : '') + '">' + esc(c.name) + '</span>';
  }
  window.cellHTML = (function (orig) {                              // Projects table: the campaign shows beside the channel tags
    return function (k, x, subs) {
      var h = orig(k, x, subs);
      if (k !== 'lc' || !x.cid) return h;
      var t = tagHTML(x), i = h.lastIndexOf('</div>');
      return t && i >= 0 ? h.slice(0, i) + t + h.slice(i) : h;
    };
  })(window.cellHTML);
  window.renderTop3 = (function (orig) {                            // Today's Top 3: same tag under the task
    return function () {
      orig();
      $$('#top3 .t3').forEach(function (a) {
        var x = taskById(a.dataset.id), sub = a.querySelector('.t3-sub');
        if (x && x.cid && sub && !sub.querySelector('.cmp-tag')) sub.insertAdjacentHTML('beforeend', tagHTML(x));
      });
    };
  })(window.renderTop3);

  /* ============================================================ actions */
  function patch(id, fields) {
    return api('PATCH', '/campaigns/' + id, fields).then(function (r) { replaceCamp(r); return r; });
  }
  function saveField(f, v) {
    var c = cur(); if (!c) return;
    if (f === 'name' && !v.trim()) { toast('A campaign needs a name.'); draw(); return; }
    if (String(c[f] || '') === v) return;
    var o = {}; o[f] = v;
    patch(c.id, o).then(function () { chromeBits(); if (f === 'name' || /_date$|ready_by/.test(f)) draw(); }, fail);
  }

  function onClick(e) {
    var t = e.target;
    var sel = t.closest('[data-sel]'); if (sel) { closePop(); C.closing = false; C.editM = null; go(+sel.dataset.sel, C.tab); return; }
    var tb = t.closest('[data-tab]'); if (tb) { C.closing = false; C.tab = tb.dataset.tab; var c0 = cur(); if (c0) go(c0.id, C.tab); return; }
    var gt = t.closest('[data-go-tab]'); if (gt) { C.tab = gt.dataset.goTab; var c2 = cur(); if (c2) go(c2.id, C.tab); return; }
    var gf = t.closest('[data-go-filter]');                          // Overview's "needs a look" links open the board sorted to show those tasks first
    if (gf) {
      var c1 = cur(), how = { overdue: ['due', 1], late: ['due', 1], noDate: ['due', -1], noOwner: ['own', 1] }[gf.dataset.goFilter] || ['none', 1];
      if (c1) { C.pstates[c1.id] = freshState(how[0]); C.pstates[c1.id].dir = how[1]; C.tab = 'tasks'; go(c1.id, 'tasks'); }
      return;
    }
    var b = t.closest('[data-act]'); if (!b) return;
    var act = b.dataset.act, c = cur();
    if (act === 'new') { closePop(); C.creating = true; draw(); return; }
    if (act === 'new-cancel') { C.creating = false; draw(); return; }
    if (!c) return;
    if (act === 'add-task') {
      var was = C.tab; C.tab = 'tasks'; C.adding = false;
      if (was !== 'tasks') go(c.id, 'tasks');
      setTimeout(function () { var b = document.getElementById('tbNew'); if (b) b.click(); }, was !== 'tasks' ? 160 : 20);
      return;
    }
    if (act === 'open') { api('POST', '/campaigns/' + c.id + '/open').then(function (r) { replaceCamp(r); toast('Campaign opened.'); draw(); }, fail); return; }
    if (act === 'closing') { C.closing = true; C.tab = 'overview'; draw(); return; }
    if (act === 'close-cancel') { C.closing = false; draw(); return; }
    if (act === 'close-confirm') {
      var note = view.querySelector('[data-close-note]'), val = note ? note.value : '';
      settle().then(function () { return api('POST', '/campaigns/' + c.id + '/close', { close_note: val }); })
        .then(function (r) { replaceCamp(r); C.closing = false; toast('Campaign closed.'); draw(); }, fail);
      return;
    }
    if (act === 'reopen') { api('POST', '/campaigns/' + c.id + '/reopen').then(function (r) { replaceCamp(r); toast('Campaign reopened.'); draw(); }, fail); return; }
    if (act === 'delete') {
      var n = tasksOf(c.id).length;
      if (!confirm('Delete “' + c.name + '”?\n\n' + (n ? 'Its ' + plural(n, 'task') + ' stay on the board but lose the campaign tag. ' : '') + 'Its key dates and notes are deleted.')) return;
      settle().then(function () { return api('DELETE', '/campaigns/' + c.id); }).then(function () {
        C.sel = null; remember('cmp.sel', ''); toast('Campaign deleted.'); location.hash = '#campaigns'; return L.pull(true);
      }).then(draw, fail);
      return;
    }
    if (act === 'ws-rename') {
      var nn = prompt('Rename the workstream “' + b.dataset.name + '” to:', b.dataset.name);
      if (!nn || !nn.trim() || nn.trim() === b.dataset.name) return;
      settle().then(function () { return api('POST', '/campaigns/' + c.id + '/workstreams/rename', { from: b.dataset.name, to: nn.trim() }); }).then(refresh, fail);
      return;
    }
    if (act === 'ws-remove') {
      var cnt = tasksOf(c.id).filter(function (z) { return z.ws === b.dataset.name; }).length;
      if (!confirm('Remove the workstream “' + b.dataset.name + '”?' + (cnt ? '\n\nIts ' + plural(cnt, 'task') + ' stay in the campaign, unassigned.' : ''))) return;
      var keep = (c.workstreams || []).filter(function (z) { return z !== b.dataset.name; });
      settle().then(function () { return patch(c.id, { workstreams: keep }); }).then(refresh, fail);
      return;
    }
    if (act === 'm-edit') { C.editM = +b.closest('[data-mid]').dataset.mid; draw(); return; }
    if (act === 'm-cancel') { C.editM = null; draw(); return; }
    if (act === 'm-save') {
      var li = b.closest('[data-mid]'), title = li.querySelector('[data-m=title]').value.trim(), start = li.querySelector('[data-m=start]').value;
      if (!title || !start) { toast('A key date needs a name and a date.'); return; }
      var old = milestones(c).filter(function (m) { return m.id === +li.dataset.mid; })[0], len = old ? daysBetween(old.start_date, old.end_date) : 0;
      api('PATCH', '/calendar/items/' + li.dataset.mid, { title: title, start_date: start, end_date: addDays(start, len) })
        .then(function () { C.editM = null; return refresh(); }, fail);
      return;
    }
    if (act === 'm-del') {
      var mid = b.closest('[data-mid]').dataset.mid;
      api('DELETE', '/calendar/items/' + mid).then(refresh, fail); return;
    }
    if (act === 'tl-all') { C.tlAll = !C.tlAll; draw(); return; }
    if (act === 'adding') { C.adding = !C.adding; C.addQ = ''; draw(); return; }
    if (act === 'attach') {
      var y = taskById(b.dataset.id); if (!y) return;
      y.cid = c.id; y.ws = ''; commit(); toast('Added to ' + c.name + '.'); draw(); return;
    }
    if (act === 'cm-del') {
      api('DELETE', '/comments/' + b.dataset.id).then(function () { return loadComments(c); }, fail); return;
    }
  }

  function loadComments(c) {
    return api('GET', '/campaigns/' + c.id + '/comments').then(function (r) { S.campComments[String(c.id)] = r; draw(); });
  }

  function onChange(e) {
    var t = e.target;
    if (t.matches('[data-f]')) {
      if (t.dataset.f === 'notes') return;                           // notes save as you type
      saveField(t.dataset.f, t.value); return;
    }
  }

  var noteT;
  function onInput(e) {
    var t = e.target;
    if (t.matches('[data-add-q]')) {
      C.addQ = t.value;
      var p = view.querySelector('.cmp-existing');
      if (p) { var n = el(addExistingHTML(cur())); p.replaceWith(n); var i = n.querySelector('[data-add-q]'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
      return;
    }
    if (t.matches('[data-f=notes]')) {
      var c = cur(); if (!c) return;
      clearTimeout(noteT);
      noteT = setTimeout(function () { patch(c.id, { notes: t.value }).then(function () { }, fail); }, 900);
    }
  }

  function onKey(e) {
    var t = e.target;
    if (e.key === 'Enter' && t.matches('#cmpf-name')) { e.preventDefault(); t.blur(); }
    if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && t.matches('[role=tab][data-tab]')) {           // arrow keys move between the tabs
      var ids = TABS.map(function (x) { return x[0]; }), i = ids.indexOf(t.dataset.tab), n = ids[(i + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length], c3 = cur();
      e.preventDefault(); C.tab = n; if (c3) go(c3.id, n);
      setTimeout(function () { var b = view.querySelector('[data-tab=' + n + ']'); if (b) b.focus(); }, 80);
    }
    if (e.key === 'Escape') {
      if (C.closing) { C.closing = false; draw(); }
      else if (C.creating) { C.creating = false; draw(); }
      else if (C.adding) { C.adding = false; draw(); }
    }
  }

  document.addEventListener('submit', function (e) {
    var f = e.target.closest && e.target.closest('#v-campaigns [data-form]'); if (!f) return;
    e.preventDefault();
    var kind = f.dataset.form, c = cur(), fd = {};
    Array.prototype.forEach.call(f.elements, function (i) { if (i.name) fd[i.name] = i.value.trim(); });
    if (kind === 'new') {
      if (!fd.name) { toast('Give the campaign a name.'); return; }
      api('POST', '/campaigns', fd).then(function (r) { replaceCamp(r); C.creating = false; C.sel = r.id; C.tab = 'overview'; toast('Campaign created.'); return refresh().then(function () { go(r.id); }); }, fail);
    } else if (!c) return;
    else if (kind === 'ws') {
      if (!fd.name) return;
      if ((c.workstreams || []).indexOf(fd.name) >= 0) { toast('That workstream already exists.'); return; }
      patch(c.id, { workstreams: (c.workstreams || []).concat([fd.name]) }).then(function () { draw(); var i = view.querySelector('[data-form=ws] input'); if (i) i.focus(); }, fail);
    } else if (kind === 'milestone') {
      if (!fd.title || !fd.start_date) { toast('A key date needs a name and a date.'); return; }
      api('POST', '/calendar/items', { title: fd.title, start_date: fd.start_date, end_date: fd.start_date, kind: 'event', campaign_id: c.id }).then(refresh, fail);
    } else if (kind === 'comment') {
      if (!fd.body) return;
      api('POST', '/campaigns/' + c.id + '/comments', { author: 'Jack', body: fd.body }).then(function () { return loadComments(c); }, fail);
    }
  });

  /* ============================================================ the Tasks tab IS the Projects board
     The real Projects toolbar and table (#ptb, #ptable, #pboard, #pgantt) are moved into this tab and scoped to
     the campaign, so every feature works exactly as it does on Projects: the Main Table / Board / Timeline views,
     Search, Person, Filter, Sort, Hide, Group by, inline editing, subtasks, comments, delete with undo. The only
     differences are the ones a campaign needs: groups are the campaign's workstreams (Projects groups are still
     one click away under Group by), and a Workstream column appears when the table is grouped some other way.
     Leaving the tab moves everything back and restores the Projects page exactly as it was. */
  window.CMP_SCOPE = 0;
  var PROJ = { adopted: false, saved: null };
  var PNODES = ['ptb', 'ptable', 'pboard', 'pgantt'];
  var holder = el('<div id="cmp-hold" hidden></div>');
  document.body.appendChild(holder);

  function pstate() {
    return { q: P.q, who: P.who, st: P.st, pr: P.pr, lp: P.lp, ch: P.ch, sort: P.sort, dir: P.dir, hide: P.hide, group: P.group, hideDone: P.hideDone, mode: pMode, loop: loopFilter, collapsed: collapsed };
  }
  function freshState(sort) {
    return { q: '', who: {}, st: {}, pr: {}, lp: {}, ch: {}, sort: sort || 'none', dir: 1, hide: { dd: true }, group: 'ws', hideDone: true, mode: 'table', loop: null, collapsed: {} };
  }
  function applyState(s) {
    P.q = s.q; P.who = s.who; P.st = s.st; P.pr = s.pr; P.lp = s.lp; P.ch = s.ch; P.sort = s.sort; P.dir = s.dir; P.hide = s.hide; P.group = s.group; P.hideDone = s.hideDone !== false; window.LINGER = {};
    loopFilter = s.loop; collapsed = s.collapsed;
    var si = document.getElementById('tbSearch'), sb = document.getElementById('tbSearchBtn');
    if (si) { si.value = s.q; si.hidden = !s.q; }
    if (sb) sb.hidden = !!s.q;
    setPMode(s.mode);
  }
  function projPark() {                                              // before this view redraws itself: keep the board's nodes safe
    if (!PROJ.adopted) return;
    C.pstates[window.CMP_SCOPE] = pstate();
    PNODES.forEach(function (id) { holder.appendChild(document.getElementById(id)); });
  }
  function projEnter(c) {
    var host = view.querySelector('#cmp-proj'); if (!host) return;
    if (!PROJ.adopted) { PROJ.saved = pstate(); PROJ.adopted = true; }
    window.CMP_SCOPE = c.id;
    PNODES.forEach(function (id) { host.appendChild(document.getElementById(id)); });
    applyState(C.pstates[c.id] || freshState());
    renderProjects(); renderGantt();
  }
  function projLeave() {                                             // give Projects back its toolbar and table, with its own filters and view
    if (!PROJ.adopted) return;
    C.pstates[window.CMP_SCOPE] = pstate();
    var v = document.getElementById('v-projects');
    PNODES.forEach(function (id) { v.appendChild(document.getElementById(id)); });
    window.CMP_SCOPE = 0;
    applyState(PROJ.saved); PROJ.adopted = false;
    renderProjects(); renderGantt();
  }
  function scoped() { return window.CMP_SCOPE ? byId(window.CMP_SCOPE) : null; }
  window.RD_WS = {                                                   // what reorder.js needs to drag tasks between workstreams
    groups: function () {
      var c = scoped(); if (!c) return [];
      return (c.workstreams || []).map(function (n, i) { return { id: 'w' + i, name: n }; }).concat([{ id: 'w-', name: 'No workstream', fixed: true }]);
    },
    keyOf: function (x) {
      var c = scoped(); if (!c || x.cid !== c.id) return null;
      var i = (c.workstreams || []).indexOf(x.ws); return i >= 0 ? 'w' + i : 'w-';
    },
    set: function (x, key) { x.ws = key === 'w-' ? '' : (wsName(key) || ''); },
    reorder: function (keys) {
      var c = scoped(); if (!c) return;
      var names = keys.map(wsName).filter(Boolean);
      if (names.join('|') === (c.workstreams || []).join('|')) return;
      patch(c.id, { workstreams: names }).then(function () { draw(); }, fail);
    }
  };
  function wsName(key) { var c = scoped(), m = /^w(\d+)$/.exec(key || ''); return c && m ? (c.workstreams || [])[+m[1]] || null : null; }

  window.visibleTasks = (function (orig) {
    return function () { var l = orig(); return window.CMP_SCOPE ? l.filter(function (x) { return x.cid === window.CMP_SCOPE; }) : l; };
  })(window.visibleTasks);

  window.groupsFor = (function (orig) {
    return function (tasks) {
      var c = scoped();
      if (!c) return orig(tasks);
      if (P.group === 'ws') {
        var names = c.workstreams || [];
        var out = names.map(function (n, i) { return { key: 'w' + i, name: n, items: sortList(tasks.filter(function (x) { return x.ws === n; })), custom: true }; });
        var loose = tasks.filter(function (x) { return !x.ws || names.indexOf(x.ws) < 0; });
        if (loose.length || !names.length) out.push({ key: 'w-', name: 'No workstream', items: sortList(loose), custom: true });
        return out;
      }
      var g = orig(tasks);
      return P.group === 'custom' ? g.filter(function (x) { return x.items.length; }) : g;
    };
  })(window.groupsFor);

  var wsCol = { k: 'ws', w: '130px', px: 130, l: 'Workstream', dpx: 130, dw: '130px' };
  COLS.splice(Math.max(0, COLS.map(function (z) { return z.k; }).indexOf('lc')), 0, wsCol);
  window.visCols = (function (orig) {                                // the Workstream column only shows when rows aren't already grouped by it
    return function () { return orig().filter(function (c) { return c.k !== 'ws' || (window.CMP_SCOPE && P.group !== 'ws'); }); };
  })(window.visCols);

  window.cellHTML = (function (orig) {
    return function (k, x, subs) {
      if (k === 'ws') return '<div class="c-ws">' + (x.ws ? esc(x.ws) : '<span class="cmp-dash">—</span>') + '</div>';
      return orig(k, x, subs);
    };
  })(window.cellHTML);
  window.cpBody = (function (orig) {
    return function (k, x) {
      if (k !== 'ws') return orig(k, x);
      var c = byId(x.cid), names = (c && c.workstreams) || [];
      return '<div class="tps">Workstream</div>' + cpOptions([['none', 'No workstream', '']].concat(names.map(function (n, i) { return ['i' + i, esc(n), '']; })), x.ws ? 'i' + names.indexOf(x.ws) : 'none');
    };
  })(window.cpBody);
  cpop.addEventListener('click', function (e) {
    if (window.cpKey !== 'ws') return;
    var p = e.target.closest('[data-pick]'); if (!p) return;
    e.stopImmediatePropagation(); e.stopPropagation();
    var x = cpItem(), c = x && byId(x.cid), v = p.dataset.pick;
    if (x) x.ws = v === 'none' ? '' : ((c && c.workstreams) || [])[+v.slice(1)] || '';
    cpClose(); commit();
  }, true);

  window.renderToolbar = (function (orig) {
    return function () {
      orig.apply(this, arguments);
      var np = document.getElementById('newPop'), gp = document.getElementById('groupPop'), hp = document.getElementById('hidePop');
      if (np) np.innerHTML = window.CMP_SCOPE
        ? '<button class="opt" data-n="item">New item</button><button class="opt" data-n="group">New workstream</button><button class="opt" data-n="existing">Add existing task</button>'
        : '<button class="opt" data-n="item">New item</button><button class="opt" data-n="group">New group</button>';
      if (!window.CMP_SCOPE) { var h = hp && hp.querySelector('[data-hide="ws"]'); if (h) h.remove(); return; }
      if (gp) gp.innerHTML = [['ws', 'Workstream'], ['custom', 'Projects'], ['st', 'Status'], ['pr', 'Priority'], ['lp', 'Loop'], ['own', 'Owner'], ['none', 'No grouping']]
        .map(function (g) { return optBtn('data-group="' + g[0] + '"', g[1], P.group === g[0]); }).join('');
      var gb = document.getElementById('tbGroup'), badge = gb.querySelector('.tbn');
      if (P.group === 'ws') { if (badge) badge.remove(); gb.classList.remove('act'); }
      else { if (!badge) gb.insertAdjacentHTML('beforeend', '<span class="tbn">1</span>'); gb.classList.add('act'); }
    };
  })(window.renderToolbar);

  window.renderTable = (function (orig) {                            // workstream groups: "No workstream" can be renamed into a real workstream, plus a New workstream button
    return function () {
      orig.apply(this, arguments);
      if (!window.CMP_SCOPE || P.group !== 'ws') return;
      var root = document.getElementById('ptable');
      root.querySelectorAll('.mgroup[data-g^="w"]').forEach(function (sec) {
        if (sec.dataset.g === 'w-') sec.querySelectorAll('.gmenu [data-ga="up"], .gmenu [data-ga="down"], .gmenu [data-ga="del"]').forEach(function (n) { n.remove(); });
      });
      if (!root.querySelector('#addWs')) root.insertAdjacentHTML('beforeend', '<button class="addgrp" id="addWs">' + icon('plus') + 'New workstream</button>');
    };
  })(window.renderTable);

  window.addTask = (function (orig) {                                // a task added from the table joins the campaign (and the workstream it was typed under)
    return function (text, gid) {
      var c = scoped();
      if (!c) return orig(text, gid);
      var ws = '', isWs = /^w(\d+|-)$/.test(gid || '');
      if (isWs) { ws = wsName(gid) || ''; gid = campGroup(); }
      var before = TASKS.length;
      orig(text, gid);
      var x = TASKS[TASKS.length - 1];
      if (TASKS.length === before || !x) return;
      var loop = (text.match(/@(GL[1-4]|DL1|OL1)/i) || [])[1], tags = /#[\w-]+/.test(text);
      x.l = loop ? loop.toUpperCase() : '';
      if (!tags) x.ch = ['Campaigns'];
      x.cid = c.id; x.ws = ws; if (!ownsOf(x).length) setOwns(x, ['J']);
      commit();
    };
  })(window.addTask);
  function campGroup() {                                             // new campaign tasks land in "Unsorted" until you file them
    var g = GROUPS.filter(function (z) { return z.name === 'Unsorted'; })[0];
    if (!g) { window.newG = (window.newG || 1000) + 1; g = { id: 'g' + window.newG, name: 'Unsorted' }; GROUPS.push(g); }
    return g.id;
  }

  window.renderGantt = (function (orig) {                            // Timeline view: one row per workstream, as many weeks as the campaign needs
    return function () {
      var box = document.getElementById('pgantt'), c = scoped();
      if (box) { box.classList.toggle('cmp-wk', !!c); if (!c) box.style.removeProperty('--wk'); }
      if (!c) return orig.apply(this, arguments);
      var d0 = new Date(today() + 'T12:00:00'), start = addDays(today(), -((d0.getDay() + 6) % 7));
      var ts = tasksOf(c.id).filter(function (x) { return x.col !== 4; }), last = addDays(start, 27);
      ts.forEach(function (x) { var p = tlParse(x.tl), e = p[1] || md2iso(x.due) || p[0]; if (e && e > last) last = e; });
      var weeks = Math.min(12, Math.max(4, Math.ceil((daysBetween(start, last) + 1) / 7))), span = weeks * 7;
      box.style.setProperty('--wk', weeks);
      var out = '<div class="g-head"><div>Workstream</div>';
      for (var w = 0; w < weeks; w++) out += '<div>' + esc(iso2md(addDays(start, 7 * w))) + '</div>';
      out += '</div>';
      var names = c.workstreams || [], rows = 0;
      var groups = names.map(function (n) { return { name: n, items: ts.filter(function (x) { return x.ws === n; }) }; });
      var loose = ts.filter(function (x) { return !x.ws || names.indexOf(x.ws) < 0; });
      if (loose.length) groups.push({ name: 'No workstream', items: loose });
      groups.forEach(function (g) {
        var bars = [];
        g.items.forEach(function (x) {
          var p = tlParse(x.tl), s = p[0] || md2iso(x.due), e = p[1] || md2iso(x.due);
          if (!s) return;
          var a = daysBetween(start, s), b = daysBetween(start, e || s);
          if (b < 0 || a > span - 1) return;
          bars.push([Math.max(a, 0), Math.min(b, span - 1), x.t]);
        });
        if (!bars.length) return;
        rows++;
        out += '<div class="g-row"><div class="g-name"><span>' + esc(g.name) + '</span></div><div class="g-lane">' + bars.map(function (b) {
          return '<div class="g-bar" style="left:' + (b[0] / span * 100) + '%;width:' + ((b[1] - b[0] + 1) / span * 100) + '%">' + esc(b[2]) + '</div>';
        }).join('') + '</div></div>';
      });
      if (!rows) out += '<p class="live-empty">No dated open tasks. Add a timeline or due date to a task and it shows up here.</p>';
      box.innerHTML = out;
      if (rows) {
        var td = (daysBetween(start, today()) + 0.5) / span * 100;
        box.querySelectorAll('.g-lane').forEach(function (r) { var m = document.createElement('div'); m.className = 'g-today'; m.style.left = td + '%'; r.appendChild(m); });
      }
    };
  })(window.renderGantt);

  /* ----- workstream groups behave like Projects' own groups: rename, move, delete, new, drag ----- */
  function newWorkstream() {
    var c = scoped(); if (!c) return;
    var names = c.workstreams || [], n = 'New workstream', i = 2;
    while (names.indexOf(n) >= 0) n = 'New workstream ' + i++;
    var idx = names.length;
    patch(c.id, { workstreams: names.concat([n]) }).then(function () { draw(); editG = 'w' + idx; renderTable(); }, fail);
  }
  var renaming = false;
  function nameLoose(c, nv) {                                        // turn the "No workstream" group into a real workstream
    var names = (c.workstreams || []).slice(), loose = tasksOf(c.id).filter(function (x) { return !x.ws || names.indexOf(x.ws) < 0; });
    var step = names.indexOf(nv) >= 0 ? Promise.resolve() : patch(c.id, { workstreams: names.concat([nv]) });
    return step.then(function () { loose.forEach(function (x) { x.ws = nv; }); commit(); draw(); }, fail);
  }
  function commitRename(input) {
    var key = input.dataset.g, old = wsName(key), nv = input.value.trim(), c = scoped();
    if (c && key === 'w-' && nv && nv !== 'No workstream' && !renaming) {
      renaming = true; nameLoose(c, nv).then(function () { renaming = false; }); return;
    }
    if (!c || !old || !nv || nv === old || renaming) return;
    renaming = true;
    settle().then(function () { return api('POST', '/campaigns/' + c.id + '/workstreams/rename', { from: old, to: nv }); })
      .then(refresh, fail).then(function () { renaming = false; });
  }
  (function wireBoard() {
    var table = document.getElementById('ptable'), tb = document.getElementById('ptb');
    table.addEventListener('click', function (e) {
      var c = scoped(); if (!c || P.group !== 'ws') return;
      if (e.target.closest('#addWs')) { e.stopImmediatePropagation(); newWorkstream(); return; }
      var ga = e.target.closest('[data-ga]');
      if (!ga || ga.dataset.ga === 'rename') return;                   // rename uses Projects' own inline field; saved below
      var key = ga.dataset.g, name = wsName(key), names = (c.workstreams || []).slice(), i = names.indexOf(name);
      e.stopImmediatePropagation(); closePop();
      if (i < 0) return;
      if (ga.dataset.ga === 'up' || ga.dataset.ga === 'down') {
        var j = i + (ga.dataset.ga === 'up' ? -1 : 1); if (j < 0 || j >= names.length) return;
        names.splice(j, 0, names.splice(i, 1)[0]);
        patch(c.id, { workstreams: names }).then(function () { draw(); }, fail);
      } else if (ga.dataset.ga === 'del') {
        var cnt = tasksOf(c.id).filter(function (z) { return z.ws === name; }).length;
        if (!confirm('Delete the workstream “' + name + '”?' + (cnt ? '\n\nIts ' + plural(cnt, 'task') + ' stay in the campaign under “No workstream”.' : ''))) return;
        names.splice(i, 1);
        settle().then(function () { return patch(c.id, { workstreams: names }); }).then(refresh, fail);
      }
    }, true);
    table.addEventListener('dblclick', function (e) {
      var n = e.target.closest('.gname'); if (!n || !scoped() || P.group !== 'ws' || !(wsName(n.dataset.g) || n.dataset.g === 'w-')) return;
      e.stopImmediatePropagation(); editG = n.dataset.g; renderTable();
    }, true);
    table.addEventListener('keydown', function (e) {
      var ge = e.target.closest && e.target.closest('.gedit');
      if (ge && e.key === 'Enter' && scoped() && P.group === 'ws') commitRename(ge);
    }, true);
    table.addEventListener('focusout', function (e) {
      var ge = e.target.closest && e.target.closest('.gedit');
      if (ge && scoped() && P.group === 'ws') commitRename(ge);
    }, true);
    tb.addEventListener('click', function (e) {                       // the "New item" menu: workstreams instead of groups, and attach an existing task
      var n = e.target.closest('[data-n]'); if (!n || !scoped()) return;
      if (n.dataset.n === 'group') { e.stopImmediatePropagation(); closePop(); newWorkstream(); }
      else if (n.dataset.n === 'existing') { e.stopImmediatePropagation(); closePop(); C.adding = true; C.addQ = ''; draw(); }
    }, true);
  })();

  /* ============================================================ wire up */
  mount();
  function onRoute() { if (parseHash()) { C.closing = false; C.editM = null; } draw(); }
  window.addEventListener('hashchange', onRoute);
  document.addEventListener('live:ready', function () { parseHash(); draw(); });
  document.addEventListener('live:render', function () { if (!L.editing()) draw(); else chromeBits(); });
  if (S.ready) { parseHash(); draw(); }
})();
