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
    adding: false, addQ: '', editM: null, addKD: false, calOff: 0, detOpen: false, dayOpen: null, popFocus: false, focusTask: null };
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
      h.ws.push({ name: n, total: g.length, done: g.filter(function (x) { return x.col === 4; }).length, lead: (c.leads || {})[n] });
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
    var m = /^#campaigns(?:\/(\d+))?(?:\/([a-z]+))?(?:\/([A-Za-z0-9._-]+))?/.exec(location.hash || '');
    if (!m) return false;
    if (m[1]) C.sel = +m[1];
    if (m[1]) C.tab = (m[2] && TABS.some(function (t) { return t[0] === m[2]; })) ? m[2] : 'overview';   // #campaigns/3 is Overview; the old /calendar link lands there too
    if (m[1] && C.tab === 'tasks' && m[3]) C.focusTask = m[3];       // #campaigns/3/tasks/K12 opens the board on that task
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
    if (!active()) { projLeave(); nbLeave(); return; }
    pickDefault();
    var c = cur();
    if (C.exp && (!c || C.exp.cid !== c.id)) C.exp = null;                // the export panel belongs to the campaign it was opened on
    if (c) remember('cmp.sel', String(c.id));
    var inner = '<div class="vhead"><div><h1>Campaigns</h1></div></div>';
    if (C.creating) inner += newFormHTML();
    inner += toolbarHTML(c);
    if (!camps().length) {
      if (!C.creating) inner += '<p class="cmp-empty">No campaigns yet. A campaign groups the tasks, key dates and notes for something like Black Friday.</p>';
    } else if (c) inner += panelHTML(c);
    projPark(); nbPark();
    view.innerHTML = inner;
    body = view.querySelector('.cmp-body');
    if (c && C.tab === 'tasks') projEnter(c); else projLeave();
    if (c && C.tab === 'notes') nbEnter(c); else nbLeave();
    var n = view.querySelector('[data-focus]'); if (n) { n.focus(); n.removeAttribute('data-focus'); }
    if (C.popFocus) { var pp = view.querySelector('.cmp-pop'); if (pp) pp.focus({ preventScroll: true }); C.popFocus = false; }
    if (C.focusTask && c && C.tab === 'tasks') { var ft = C.focusTask; C.focusTask = null; revealTask(ft); }
  }

  function chromeBits() {
    var openN = camps().filter(function (c) { return c.status !== 'Closed'; }).length;
    var cnt = document.querySelector('#nav a[href="#campaigns"] .count');
    if (cnt) cnt.textContent = openN || '';
    drawToday();
  }

  /* A toolbar row built like Projects' (the campaign menu, its status, then the actions), and the three sections on their own row under it. */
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
    var tabs = '<div class="cmp-tabs" role="tablist" aria-label="Campaign sections">' + TABS.map(function (t) {
      var on = C.tab === t[0];
      return '<button role="tab" id="cmp-t-' + t[0] + '" data-tab="' + t[0] + '" aria-selected="' + on + '" aria-controls="cmp-panel" tabindex="' + (on ? 0 : -1) + '">' + t[1] + '</button>';
    }).join('') + '</div>';
    var state = c.status === 'Closed' ? '<button class="tb view" data-act="reopen">Reopen</button>'
      : c.status === 'Open' ? '<button class="tb" data-act="closing">Close campaign</button>'
        : '<button class="tb view" data-act="open">Open campaign</button>';
    return '<div class="ptb cmp-pick">' + menu + pill + '<span class="cmp-right"><button class="tb" data-act="export" aria-expanded="' + !!C.exp + '">Export</button>' + state +
      (C.tab === 'tasks' ? '' : '<button class="btn primary" data-act="add-task">' + icon('plus') + 'Add task</button>') + '</span></div>' + tabs;
  }

  function newFormHTML() {
    return '<form class="cmp-newrow" data-form="new"><input name="name" autocomplete="off" required data-focus placeholder="Campaign name" aria-label="Campaign name">' +
      '<button class="btn primary" type="submit">Create</button><button class="btn" type="button" data-act="new-cancel">Cancel</button></form>';
  }

  function panelHTML(c) {                                            // the campaign's own name lives in Details; this heading is for screen readers
    return '<h2 class="sr">' + esc(c.name) + '</h2><div class="cmp-body cmp-' + C.tab + '" id="cmp-panel" role="tabpanel" aria-labelledby="cmp-t-' + C.tab + '">' +
      (C.exp ? exportHTML(c) : '') + (C.tab === 'tasks' ? tasksHTML(c) : C.tab === 'notes' ? notesHTML(c) : overviewHTML(c)) + '</div>';
  }

  /* ---------------------------------------------------------------- export: the campaign as one file to send */
  /* The panel above the tab shows what would go in and how big the file is, with one choice (leave out Notes); Export saves it
     (app/snapshot.py builds it, snapshot.js runs it). It stays up while you look around the tabs. */
  function sizeText(n) { return n < 1048576 ? Math.max(1, Math.round(n / 1024)) + ' KB' : (n / 1048576).toFixed(1) + ' MB'; }
  function exportHTML(c) {
    var x = C.exp, s = x.sum, out = '<div class="cmp-export" role="group" aria-label="Export this campaign">';
    if (x.err) out += '<p class="cmp-xe" role="alert">' + esc(x.err) + '</p>';
    else if (!s) out += '<p class="cmp-xn">Counting…</p>';
    else {
      out += '<p class="cmp-xs">' + [[s.tasks, 'task'], [s.comments, 'comment'], [s.attachments, 'attachment'], [s.pages, 'page'], [s.files, 'file']]
        .filter(function (p, i) { return i === 0 || p[0]; }).map(function (p) { return '<span><b>' + p[0] + '</b> ' + (p[0] === 1 ? p[1] : p[1] + 's') + '</span>'; }).join('') +
        '<span class="cmp-xz">' + sizeText(x.bytes) + '</span></p>';
      if (s.boards_left_out) out += '<p class="cmp-xn">' + plural(s.boards_left_out, 'whiteboard') + ' left out</p>';
      (x.warnings || []).forEach(function (w) { out += '<p class="cmp-xn">' + esc(w) + '</p>'; });
    }
    return out + '<label class="cmp-xc"><input type="checkbox" data-x-notes' + (x.notes ? '' : ' checked') + '> Leave out Notes</label>' +
      '<div class="cmp-act"><button class="btn primary" data-act="export-go"' + (x.busy || !s ? ' disabled' : '') + '>' + (x.busy ? 'Exporting…' : 'Export') + '</button>' +
      '<button class="btn" data-act="export-cancel">Cancel</button></div></div>';
  }
  function paintExport() { var p = view.querySelector('.cmp-export'), c = cur(); if (p && C.exp && c) p.replaceWith(el(exportHTML(c))); }
  function exportCount() {
    var c = cur(), x = C.exp; if (!c || !x) return;
    var seq = x.seq = (x.seq || 0) + 1; x.sum = null; x.err = null;
    api('GET', '/campaigns/' + c.id + '/snapshot/summary?notes=' + (x.notes ? 1 : 0)).then(function (r) {
      if (C.exp !== x || x.seq !== seq) return;
      x.sum = r.summary; x.bytes = r.bytes; x.warnings = r.warnings; paintExport();
    }, function (e) {
      if (C.exp !== x || x.seq !== seq) return;
      x.err = e && e.network ? 'Can’t reach the server. Try again in a moment.' : (e && e.message) || 'Could not count what is in it.'; paintExport();
    });
  }
  function exportGo() {
    var c = cur(), x = C.exp; if (!c || !x || x.busy || !x.sum) return;
    x.busy = true; paintExport();
    fetch('/api/campaigns/' + c.id + '/snapshot.html?notes=' + (x.notes ? 1 : 0), { cache: 'no-store' }).then(function (r) {
      if (!r.ok) return r.json().then(function (j) { throw new Error((j && j.error) || 'Could not export.'); }, function () { throw new Error('Could not export.'); });
      var m = /filename\*=UTF-8''([^;]+)/i.exec(r.headers.get('Content-Disposition') || ''), name = m ? decodeURIComponent(m[1]) : 'campaign.html';
      return r.blob().then(function (b) {
        var u = URL.createObjectURL(b), a = document.createElement('a');
        a.href = u; a.download = name; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(u); }, 5000);
      });
    }).then(function () { C.exp = null; toast('Campaign exported.'); draw(); },
      function (e) { x.busy = false; x.err = e && e.name === 'TypeError' ? 'Can’t reach the server. Try again in a moment.' : (e && e.message) || 'Could not export.'; paintExport(); });
  }

  /* ---------------------------------------------------------------- overview */
  /* Laid out like Today: At A Glance and the calendar on the left, then key dates, workstreams and what is in
     progress down the right. White and grey carry the progress; orange is kept for the buttons and for a task due
     tomorrow or sooner, the one thing on this page that needs you. */
  function kv(label, f, v, o) {
    o = o || {};
    return '<div class="cmp-kv"><label for="cmpf-' + f + '"' + (o.tip ? ' title="' + esc(o.tip) + '"' : '') + '>' + label + '</label>' +
      '<input id="cmpf-' + f + '"' + (o.type ? ' type="' + o.type + '"' : '') + (o.list ? ' list="cmpl-' + f + '"' : '') + ' data-f="' + f + '" value="' + esc(v || '') + '" placeholder="' + esc(o.ph || 'Not set') + '" autocomplete="off">' +
      (o.list ? '<datalist id="cmpl-' + f + '">' + o.list.map(function (n) { return '<option value="' + esc(n) + '">'; }).join('') + '</datalist>' : '') + '</div>';
  }
  function projectNames() { return GROUPS.map(function (g) { return g.name; }).filter(function (n) { return n !== 'Unsorted'; }); }
  function secHead(title, extra) { return '<div class="sec-h"><h2>' + title + '</h2>' + (extra ? '<span>' + extra + '</span>' : '') + '</div>'; }
  function isoOfDone(x) { return x.col === 4 && x.dd ? md2iso(x.dd) : ''; }
  function sunday(iso) { return addDays(iso, -new Date(iso + 'T00:00:00Z').getUTCDay()); }
  function untilText(iso) { var n = daysTo(iso); return n < 0 ? 'Passed' : n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : n + ' days'; }
  function soon(x) { var d = isoOfDue(x); return x.col !== 4 && !!d && daysTo(d) <= 1; }
  function tip(title, sub, html) { return '<span class="cmp-tip" role="tooltip"><b>' + esc(title) + '</b>' + (html ? '<span class="cmp-tm">' + sub + '</span>' : sub ? esc(sub) : '') + '</span>'; }
  function stIc(col) { return '<span class="cmp-sb s' + col + '" title="' + esc(STATUS_OF[col]) + '">' + statusIcon(col) + '</span>'; }   // the same status icon as the task pills
  function whoIcons(x) { return ownsOf(x).slice(0, 3).map(avatar).join(''); }                                                        // owners as initials, not names
  function tipLine(parts) { return parts.filter(Boolean).join(''); }   // the flex gap spaces them

  var COLORS = ['blue', 'sky', 'teal', 'mint', 'green', 'lime', 'yellow', 'sand', 'rose', 'red', 'pink', 'violet', 'indigo', 'grey'];                  // same names as db.CAL_COLORS
  function cc(color) { return COLORS.indexOf(color) >= 0 ? ' cmp-c cmp-c-' + color : ''; }     // an unknown name (an older or newer build) stays white
  function swatchesHTML(sel) {
    sel = COLORS.indexOf(sel) >= 0 ? sel : '';
    return '<span class="cmp-sw" role="radiogroup" aria-label="Color" data-color="' + sel + '">' + [''].concat(COLORS).map(function (n) {
      var label = n ? n.charAt(0).toUpperCase() + n.slice(1) : 'Default';
      return '<button type="button" class="cmp-swb' + (n ? ' cmp-c-' + n : ' none') + '" role="radio" data-sw="' + n + '" aria-checked="' + (sel === n) + '" aria-label="' + label + '" title="' + label + '"></button>';
    }).join('') + '</span>';
  }

  function ownChip(x) {                                              // the owner's initials at the end of a calendar chip (+n when there are more)
    var o = ownsOf(x); if (!o.length) return '';
    return '<span class="cmp-own" aria-hidden="true">' + esc(o[0]) + (o.length > 1 ? '<small>+' + (o.length - 1) + '</small>' : '') + '</span>';
  }

  /* Everything on one day, by owner and then workstream. A task with two owners is listed under each (like Group by Owner on
     the board); no owner goes last, so does "No workstream". Rows jump to the task on the board. */
  function dayPanel(c, day, right) {
    var ts = tasksOf(c.id).filter(function (x) { return isoOfDone(x) === day || (x.col !== 4 && isoOfDue(x) === day); });
    var ks = keyDates(c).filter(function (m) { return m.start <= day && m.end >= day; });
    var wsn = c.workstreams || [], by = {}, who = [];
    ts.forEach(function (x) {
      var o = ownsOf(x); if (!o.length) o = [''];
      o.forEach(function (k) { if (!by[k]) { by[k] = []; who.push(k); } by[k].push(x); });
    });
    who.sort(function (a, b) { return !a ? 1 : !b ? -1 : personName(a).localeCompare(personName(b)); });
    function wsAt(x) { var i = wsn.indexOf(x.ws); return i < 0 ? 999 : i; }
    var out = '<div class="cmp-pop' + (right ? ' r' : '') + '" role="dialog" aria-label="' + esc(md(day)) + '" tabindex="-1"><div class="cmp-ph"><b>' + esc(md(day)) + '</b><span>' + plural(ts.length, 'task') + '</span>' +
      '<button class="btn ghost sm" data-act="day-close" aria-label="Close">' + icon('x') + '</button></div><div class="cmp-pb">';
    if (ks.length) out += '<div class="cmp-pk">' + ks.map(function (m) {
      return '<span class="cmp-ev ms' + cc(m.color) + '">' + esc(m.title) + '</span>';
    }).join('') + '</div>';
    who.forEach(function (k) {
      var list = by[k].slice().sort(function (a, b) { return wsAt(a) - wsAt(b) || (a.col === 4) - (b.col === 4); }), last = null;
      out += '<section class="cmp-pg"><h3>' + (k ? avatar(k) + esc(firstName(k)) : '<span class="av none">·</span>Unassigned') + '<span>' + list.length + '</span></h3>';
      list.forEach(function (x) {
        var name = wsAt(x) === 999 ? 'No workstream' : x.ws;
        if (name !== last) { out += (last === null ? '' : '</ul>') + '<p class="cmp-pw">' + esc(name) + '</p><ul>'; last = name; }
        out += '<li><button class="cmp-pr" data-task="' + esc(x.id) + '" title="' + esc(x.t) + '">' + stIc(x.col) + '<span>' + esc(x.t) + '</span></button></li>';
      });
      out += '</ul></section>';
    });
    if (!ts.length && !ks.length) out += '<p class="cmp-pe">Nothing on this day.</p>';
    return out + '</div></div>';
  }

  /* Key dates: Ready by (set in Details) and the campaign's own calendar items, in date order. */
  function keyDates(c) {
    var ks = milestones(c).map(function (m) { return { id: m.id, title: m.title, start: m.start_date, end: m.end_date, color: m.color || '' }; });
    if (c.ready_by) ks.push({ id: 0, title: 'Ready by', start: c.ready_by, end: c.ready_by });
    return ks.sort(function (a, b) { return a.start.localeCompare(b.start) || a.id - b.id; });
  }

  /* A bar per day, drawn like the charts under Today's cards: grey, with today's in white. */
  function dayBars(from, n, count, nowIdx) {
    var vals = [], max = 0, k;
    for (k = 0; k < n; k++) { vals.push(count(addDays(from, k))); max = Math.max(max, vals[k]); }
    return '<div class="cmp-bars">' + vals.map(function (v, i) {
      return '<span class="cmp-bx' + (i === nowIdx ? ' now' : '') + (v ? '' : ' zero') + '"><b style="height:' + (v ? Math.max(8, v / max * 100) : 0) + '%"></b>' +
        tip(md(addDays(from, i)), plural(v, 'task')) + '</span>';
    }).join('') + '</div>';
  }

  function glanceHTML(c, h) {
    var ts = tasksOf(c.id), t0 = today(), n = { done: 0, prog: 0, plan: 0 };
    ts.forEach(function (x) { if (x.col === 4) n.done++; else if (x.col >= 1) n.prog++; else n.plan++; });
    var from = addDays(t0, -13), next = addDays(t0, 6);
    var fin = ts.filter(function (x) { var d = isoOfDone(x); return d && d >= from && d <= t0; });
    var due = ts.filter(function (x) { var d = isoOfDue(x); return x.col !== 4 && d && d >= t0 && d <= next; });
    var bar = h.total ? '<i class="w" style="width:' + (n.done / h.total * 100) + '%"></i><i class="g" style="width:' + (n.prog / h.total * 100) + '%"></i>' : '';
    var one = '<div class="sc"><p class="sc-l">Task completion</p><p class="sc-v">' + (h.total ? Math.round(h.done / h.total * 100) + '%' : '—') + '</p>' +
      '<div class="cmp-pbar" role="img" aria-label="' + n.done + ' done, ' + n.prog + ' in progress, ' + n.plan + ' to do">' + bar + '</div>' +
      '<p class="cmp-cnts"><span title="Done"><i class="cmp-d dn"></i>' + n.done + '</span><span title="In progress"><i class="cmp-d ip"></i>' + n.prog + '</span>' +
      '<span title="To do"><i class="cmp-d pl"></i>' + n.plan + '</span></p></div>';
    var two = '<div class="sc"><p class="sc-l">Finished, last 14 days</p><p class="sc-v">' + fin.length + '</p>' +
      dayBars(from, 14, function (d) { return fin.filter(function (x) { return isoOfDone(x) === d; }).length; }, 13) + '</div>';
    var three = '<div class="sc"><p class="sc-l">Due next 7 days</p><p class="sc-v">' + due.length + '</p>' +
      dayBars(t0, 7, function (d) { return due.filter(function (x) { return isoOfDue(x) === d; }).length; }, -1) + '</div>';
    return '<section class="score cmp-glance" aria-label="At a glance"><div class="score-h"><h2>At A Glance</h2></div><div class="score-b">' + one + two + three + '</div></section>';
  }

  /* ---------------------------------------------------------------- calendar */
  /* Whole weeks (Sunday first) around everything the campaign has a date for, every day drawn the same. Key dates are
     white chips, open tasks sit on their due day, finished tasks are dots on the day they were done; hovering any of
     them says what it is. Over 12 weeks it starts two weeks before today; the arrows move it 4 weeks at a time. */
  function calRange(c) {
    var t0 = today(), d = [t0];
    [c.start_date, c.end_date, c.ready_by, c.opened_at && c.opened_at.slice(0, 10)].forEach(function (v) { if (v) d.push(v); });
    milestones(c).forEach(function (m) { d.push(m.start_date, m.end_date); });
    tasksOf(c.id).forEach(function (x) { var a = isoOfDue(x), b = isoOfDone(x); if (a) d.push(a); if (b) d.push(b); });
    d.sort();
    var s = sunday(d[0]), weeks = daysBetween(s, sunday(d[d.length - 1])) / 7 + 1;
    if (weeks > 12) { s = sunday(addDays(t0, -14)); weeks = 12; }
    return { s: addDays(s, C.calOff * 7), weeks: Math.max(4, weeks) };
  }

  function calendarHTML(c) {
    var r = calRange(c), t0 = today(), ev = {}, dots = {}, k, w;
    function put(day, e) { (ev[day] = ev[day] || []).push(e); }
    var ranges = [];
    if (c.opened_at) put(c.opened_at.slice(0, 10), { cls: 'mute', t: 'Opened', tt: 'Campaign opened', ts: md(c.opened_at) });
    keyDates(c).forEach(function (m) {
      if (m.end > m.start) { ranges.push(m); return; }                 // a range is drawn as a bar across its days, not a chip
      put(m.start, { cls: 'ms' + cc(m.color), km: m.id, t: m.title, tt: m.title, ts: md(m.start) + ' · ' + untilText(m.start) });
    });
    tasksOf(c.id).forEach(function (x) {
      var done = isoOfDone(x), due = isoOfDue(x), where = x.ws ? ' · ' + x.ws : '';
      if (done) (dots[done] = dots[done] || []).push({ id: x.id, tt: x.t, tsh: tipLine([whoIcons(x) && '<span class="cmp-ow">' + whoIcons(x) + '</span>', stIc(4) + esc(md(done)), where && '<span>' + esc(x.ws) + '</span>']) });
      else if (due) put(due, { cls: 'tk' + (soon(x) ? ' att' : ''), id: x.id, dot: x.col ? 'ip' : 'pl', own: ownChip(x), t: x.t, tt: x.t,
        tsh: tipLine([whoIcons(x) && '<span class="cmp-ow">' + whoIcons(x) + '</span>', stIc(x.col) + esc(STATUS_OF[x.col]), where && '<span>' + esc(x.ws) + '</span>', '<span>Due ' + esc(whenText(daysTo(due))) + '</span>']) });
    });
    function chip(e) {
      var go = e.id ? ' data-task="' + esc(e.id) + '" role="link" tabindex="0"' : e.km ? ' data-km="' + e.km + '" role="button" tabindex="0"' : '';
      return '<span class="cmp-tp' + (go ? ' cmp-go' : '') + '"' + go + '><span class="cmp-ev ' + e.cls + '">' + (e.dot ? '<i class="cmp-d ' + e.dot + '"></i>' : '') +
        '<span class="cmp-et">' + esc(e.t) + '</span>' + (e.own || '') + '</span>' + tip(e.tt, e.tsh || e.ts, !!e.tsh) + '</span>';
    }
    /* Ranges: one bar per week row, in lanes so two ranges never overlap. The bar hangs in the first cell it covers and is
       as wide as the cells it spans (19px = a cell's side padding plus the 1px line); a piece that carries on over the
       week's edge reaches the cell edge and gets a square end and an arrow. */
    var lanes = [], segAt = {};
    for (w = 0; w < r.weeks; w++) {
      var w0 = addDays(r.s, w * 7), w1 = addDays(w0, 6), segs = [], laneEnd = [];
      ranges.forEach(function (m) {
        if (m.end < w0 || m.start > w1) return;
        segs.push({ m: m, a: Math.max(0, daysBetween(w0, m.start)), b: Math.min(6, daysBetween(w0, m.end)), pv: m.start < w0, nx: m.end > w1 });
      });
      segs.sort(function (p, q) { return p.a - q.a || (q.b - q.a) - (p.b - p.a) || p.m.id - q.m.id; });
      segs.forEach(function (s) {
        var l = 0; while (laneEnd[l] !== undefined && laneEnd[l] >= s.a) l++;
        laneEnd[l] = s.b; s.lane = l; (segAt[w * 7 + s.a] = segAt[w * 7 + s.a] || []).push(s);
      });
      lanes[w] = laneEnd.length;
    }
    function bar(s) {
      var n = s.b - s.a + 1, l = s.pv ? 9 : 0, rr = s.nx ? 9 : 0, m = s.m;
      return '<span class="cmp-tp cmp-rg cmp-go' + (s.pv ? ' pv' : '') + (s.nx ? ' nx' : '') + '" data-km="' + m.id + '" role="button" tabindex="0" style="top:' + s.lane * 26 + 'px;left:' + -l + 'px;width:calc(' + n + ' * 100% + ' + ((n - 1) * 19 + l + rr) + 'px)">' +
        '<span class="cmp-ev ms' + cc(m.color) + '"><span class="cmp-et">' + esc(m.title) + '</span></span>' +
        tip(m.title, md(m.start) + ' – ' + md(m.end) + ' · ' + (m.start <= t0 && m.end >= t0 ? 'Now' : untilText(m.start))) + '</span>';
    }
    var end = addDays(r.s, r.weeks * 7 - 1);
    var out = '<section class="cmp-cal-s" aria-label="Calendar"><div class="sec-h"><h2>Calendar</h2><span class="cmp-nv">' +
      '<button class="btn ghost sm cmp-prev" data-act="cal-prev" aria-label="Earlier weeks">' + icon('chev') + '</button>' +
      (C.calOff ? '<button class="cmp-rng" data-act="cal-reset" title="Back to the campaign">' : '<span class="cmp-rng">') + esc(md(r.s) + ' – ' + md(end)) + (C.calOff ? '</button>' : '</span>') +
      '<button class="btn ghost sm" data-act="cal-next" aria-label="Later weeks">' + icon('chev') + '</button></span></div>';
    out += '<div class="cmp-calbox"><div class="cmp-cal">' + ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].map(function (w) { return '<span class="cmp-dw">' + w + '</span>'; }).join('');
    for (k = 0; k < r.weeks * 7; k++) {
      var day = addDays(r.s, k), dn = +day.slice(8), es = ev[day] || [], ds = dots[day] || [], wi = Math.floor(k / 7), sg = segAt[k] || [];
      var shown = es.length > 3 ? es.slice(0, 2) : es, rest = es.slice(shown.length);
      var busy = es.length || ds.length || ranges.some(function (m) { return m.start <= day && m.end >= day; }), open = C.dayOpen === day;
      out += '<div class="cmp-cd' + (day === t0 ? ' td' : '') + (k < 7 ? ' top' : '') + (k === r.weeks * 7 - 7 ? ' bl' : k === r.weeks * 7 - 1 ? ' br' : '') + '"><span class="cmp-num">' +
        (busy ? '<b class="cmp-dn" data-act="day-open" data-day="' + day + '" role="button" tabindex="0" aria-expanded="' + open + '" title="Everything on ' + esc(md(day)) + '">' + dn + '</b>' : '<b>' + dn + '</b>') +
        (dn === 1 || k === 0 ? '<em>' + esc(md(day).split(' ')[0]) + '</em>' : '') + '</span>' +
        (lanes[wi] ? '<span class="cmp-lane" style="height:' + lanes[wi] * 26 + 'px">' + sg.map(bar).join('') + '</span>' : '') + shown.map(chip).join('') +
        (rest.length ? '<button class="cmp-ev mute cmp-more" data-act="day-open" data-day="' + day + '" aria-expanded="' + open + '" aria-haspopup="dialog">+' + rest.length + ' more</button>' : '') +
        (ds.length ? '<div class="cmp-dots">' + ds.map(function (x) { return '<span class="cmp-tp cmp-go" data-task="' + esc(x.id) + '" role="link" tabindex="0"><i></i>' + tip(x.tt, x.tsh, true) + '</span>'; }).join('') + '</div>' : '') +
        (open ? dayPanel(c, day, k % 7 >= 4) : '') + '</div>';
    }
    return out + '</div></div></section>';
  }

  /* ---------------------------------------------------------------- the right-hand column */
  function keyDatesHTML(c) {
    var ks = keyDates(c);
    var out = '<section class="live cmp-card" aria-label="Key dates"><div class="live-h"><h2>Key dates</h2>' + (ks.length ? '<span class="live-n">' + ks.length + '</span>' : '') +
      '<button class="btn ghost sm cmp-add" data-act="kd-add" aria-expanded="' + !!C.addKD + '">' + icon('plus') + 'Add</button></div>';
    if (C.addKD) out += '<form class="cmp-kdf" data-form="milestone"><input name="title" placeholder="Key date" aria-label="Key date name" autocomplete="off" data-focus>' +
      '<input type="date" name="start_date" aria-label="Date"><label class="cmp-kdr"><span>to</span><input type="date" name="end_date" aria-label="Last day, if it runs over several days"></label>' + swatchesHTML('') + '<span class="cmp-kdb"><button class="btn sm" type="button" data-act="kd-cancel">Cancel</button>' +
      '<button class="btn sm cmp-wh" type="submit">Add</button></span></form>';
    out += ks.map(function (m) {
      if (m.id && C.editM === m.id) {
        return '<div class="cmp-kdf" data-mid="' + m.id + '"><input data-m="title" value="' + esc(m.title) + '" aria-label="Key date name" autocomplete="off">' +
          '<input type="date" data-m="start" value="' + esc(m.start) + '" aria-label="Date"><label class="cmp-kdr"><span>to</span><input type="date" data-m="end" value="' + (m.end > m.start ? esc(m.end) : '') + '" aria-label="Last day, if it runs over several days"></label>' + swatchesHTML(m.color) + '<span class="cmp-kdb"><button class="btn sm" data-act="m-cancel">Cancel</button>' +
          '<button class="btn sm cmp-wh" data-act="m-save">Save</button></span></div>';
      }
      var p = md(m.start).split(' ');
      return '<div class="cmp-kd' + (m.end < today() ? ' past' : '') + cc(m.color) + '"' + (m.id ? ' data-mid="' + m.id + '"' : '') + '>' +
        '<span class="cmp-kdd"><small>' + esc(p[0].toUpperCase()) + '</small><b>' + esc(p[1]) + '</b></span><span class="cmp-kdt">' + esc(m.title) + (m.end > m.start ? '<small>' + esc(md(m.start) + ' – ' + md(m.end)) + '</small>' : '') + '</span><em>' + (m.end > m.start && m.start <= today() && m.end >= today() ? 'Now' : untilText(m.start)) + '</em>' +
        '<span class="cmp-wa">' + (m.id ? '<button class="btn ghost sm" data-act="m-edit" aria-label="Edit ' + esc(m.title) + '">' + icon('pen') + '</button>' +
          '<button class="btn ghost sm" data-act="m-del" aria-label="Remove ' + esc(m.title) + '">' + icon('x') + '</button>' : '') + '</span></div>';
    }).join('');
    if (!ks.length && !C.addKD) out += '<p class="live-empty">No key dates yet.</p>';
    return out + '</section>';
  }

  /* who leads a workstream: their initials (a dashed person when nobody does, shown on hover), a menu of the people list */
  function personById(id) { var i; for (i = 0; i < PEOPLE.length; i++) if (PEOPLE[i][2] === id) return PEOPLE[i]; return null; }
  /* the menu hangs off the lead's button; when that leaves the window, nudge it back inside */
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.cmp-ldb'); if (!b) return;
    setTimeout(function () {
      var pop = b.parentNode.querySelector('.cmp-lpop'); if (!pop || pop.hidden) return;
      pop.style.left = ''; pop.style.right = ''; pop.style.top = ''; pop.style.bottom = '';
      var r = pop.getBoundingClientRect(), w = document.documentElement.clientWidth, h = document.documentElement.clientHeight;
      if (r.left < 8) { pop.style.left = 'auto'; pop.style.right = (r.left - 8) + 'px'; }
      else if (r.right > w - 8) { pop.style.left = 'auto'; pop.style.right = (r.right - w + 8) + 'px'; }
      var q = pop.getBoundingClientRect();
      if (q.bottom > h - 8) { var up = b.getBoundingClientRect().top - q.height - 8; if (up > 8) { pop.style.top = 'auto'; pop.style.bottom = 'calc(100% + 8px)'; } }
    }, 0);
  });
  function leadHTML(w) {
    if (!w.name) return '';
    var p = w.lead != null ? personById(w.lead) : null, who = p ? personName(p[0]).replace(/ \(.*/, '') : '';
    var list = PEOPLE.filter(function (q) { return q[2] != null && !PEOPLE_OFF[q[0]]; })
      .sort(function (a, b) { return personName(a[0]).localeCompare(personName(b[0])); });
    return '<span class="tbw cmp-ld' + (p ? '' : ' empty') + '"><button class="dBtn cmp-ldb" aria-haspopup="listbox" aria-expanded="false" aria-label="' +
      (p ? 'Lead of ' + esc(w.name) + ': ' + esc(who) : 'Choose a lead for ' + esc(w.name)) + '" title="' + esc(p ? who : 'Lead') + '">' +
      (p ? avatar(p[0]) : '<span class="av none">' + icon('user') + '</span>') + '</button>' +
      '<div class="dpop tpop cmp-lpop" role="listbox" aria-label="Lead of ' + esc(w.name) + '" hidden>' + list.map(function (q) {
        var on = q[2] === w.lead;
        return '<button class="opt" role="option" data-lead="' + q[2] + '" data-ws="' + esc(w.name) + '" aria-selected="' + on + '">' + avatar(q[0]) +
          '<span>' + esc(personName(q[0]).replace(/ \(.*/, '')) + '</span>' + (on ? icon('check', 'tick') : '') + '</button>';
      }).join('') + (p ? '<button class="opt clear" data-lead="" data-ws="' + esc(w.name) + '"><span>No lead</span></button>' : '') + '</div></span>';
  }

  function workstreamsHTML(c, h) {
    var out = '<section class="live cmp-card cmp-wscard" aria-label="Workstreams"><div class="live-h"><h2>Workstreams</h2>' + (h.ws.length ? '<span class="live-n">' + h.ws.length + '</span>' : '') + '</div>';
    out += h.ws.map(function (w) {
      var pct = w.total ? Math.round(w.done / w.total * 100) : 0;
      return '<div class="lt cmp-wsr' + (w.done ? '' : ' z') + '"><div class="lt-m"><span class="cmp-wn">' + esc(w.name || 'Unassigned') + '</span>' + (w.name ? leadHTML(w) : '<span class="cmp-ld"></span>') +
        (w.name ? '<span class="cmp-wa"><button class="btn ghost sm" data-act="ws-rename" data-name="' + esc(w.name) + '" aria-label="Rename ' + esc(w.name) + '">' + icon('pen') + '</button>' +
          '<button class="btn ghost sm" data-act="ws-remove" data-name="' + esc(w.name) + '" aria-label="Remove ' + esc(w.name) + '">' + icon('x') + '</button></span>' : '') +
        '<span class="cmp-wc"><b>' + w.done + '</b>/' + w.total + '</span></div><div class="lt-p"><i style="--p:' + pct + '%"></i></div></div>';
    }).join('');
    return out + '<form class="cmp-addrow cmp-wsadd" data-form="ws">' + icon('plus') + '<input name="name" placeholder="Add workstream" aria-label="Add workstream" autocomplete="off"></form></section>';
  }

  function inProgressHTML(c) {                                       // soonest due first; a task due tomorrow or sooner says so in orange
    var rows = tasksOf(c.id).filter(function (x) { return x.col >= 1 && x.col <= 3; })
      .sort(function (a, b) { return (isoOfDue(a) || '9999').localeCompare(isoOfDue(b) || '9999'); });
    var out = '<section class="live cmp-card" aria-label="In progress"><div class="live-h"><h2>In progress</h2>' + (rows.length ? '<span class="live-n">' + rows.length + '</span>' : '') +
      '<a class="drill" href="#campaigns/' + c.id + '/tasks">All tasks' + icon('chev') + '</a></div>';
    out += rows.slice(0, 6).map(function (x) {
      var d = isoOfDue(x), n = d ? daysTo(d) : null;
      var when = !d ? 'No date' : n < 0 ? 'Overdue' : n === 0 ? 'Today' : n === 1 ? 'Tomorrow' : md(d);
      return '<div class="lt cmp-ipr"><p class="lt-n">' + esc(x.t) + '</p><div class="lt-m">' + avatars(x) + '<span class="cmp-ipw">' + esc(x.ws || '') + '</span>' +
        '<span' + (soon(x) ? ' class="cmp-att"' : '') + '>' + when + '</span></div></div>';
    }).join('');
    if (rows.length > 6) out += '<p class="live-empty">+ ' + (rows.length - 6) + ' more</p>';
    if (!rows.length) out += '<p class="live-empty">Nothing in progress.</p>';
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
    out += '<div class="cmp-ovg"><div class="cmp-main">' + glanceHTML(c, h);
    if (c.status === 'Closed') out += '<section class="cmp-sec">' + secHead('Close-out') +
      '<textarea class="cmp-ta" data-f="close_note" rows="3" placeholder="What happened, and what would you change next time?" aria-label="Close-out note">' + esc(c.close_note || '') + '</textarea></section>';
    out += calendarHTML(c);
    out += '<details class="cmp-det"' + (C.detOpen ? ' open' : '') + '><summary>Details</summary>' +
      kv('Name', 'name', c.name, { ph: 'Campaign name' }) +
      kv('Project', 'project', c.project, { ph: c.name, list: projectNames(), tip: 'Where its tasks sit on Projects' }) +
      kv('Objective', 'objective', c.objective, { ph: 'What is this campaign for?' }) +
      kv('Success metric', 'success_metric', c.success_metric, { ph: 'e.g. Full Journey Pass sales' }) +
      kv('Target', 'target', c.target) + kv('Why it matters', 'why', c.why, { ph: 'How this moves revenue' }) +
      kv('Starts', 'start_date', c.start_date, { type: 'date', tip: 'First day it is live to customers' }) +
      kv('Ends', 'end_date', c.end_date, { type: 'date', tip: 'Last day it is live' }) +
      kv('Ready by', 'ready_by', c.ready_by, { type: 'date', tip: 'Everything built and scheduled by this date' }) + '</details>';
    out += '<p class="cmp-foot"><button class="btn ghost sm" data-act="delete">Delete campaign</button></p></div>';
    out += '<aside class="cmp-side">' + keyDatesHTML(c) + workstreamsHTML(c, h) + inProgressHTML(c) + '</aside></div>';
    return out;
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

  /* ---------------------------------------------------------------- notes */
  function notesHTML(c) {
    var cms = (S.campComments && S.campComments[String(c.id)]) || [];
    var out = '<section class="cmp-nbhost" id="cmp-nbhost" aria-label="Campaign notes"></section>';
    if (c.status === 'Closed') out += '<section class="cmp-sec">' + secHead('Close-out') +
      '<textarea class="cmp-ta" data-f="close_note" rows="3" placeholder="What happened, and what would you change next time?" aria-label="Close-out note">' + esc(c.close_note || '') + '</textarea></section>';
    out += '<section class="cmp-sec">' + secHead('Decisions');
    out += cms.length ? '<ul class="cmp-rows cmp-log">' + cms.map(function (m) {
      var when = '<span class="cmp-ld">' + esc(window.stampOf ? stampOf(m.created_at) : md(m.created_at)) + '</span>';
      if (C.cmEdit === m.id) return '<li>' + when + '<form class="cmp-lt cmp-cmed" data-form="comment-edit" data-id="' + m.id + '">' +
        '<textarea name="body" rows="2" data-focus aria-label="Edit this entry">' + esc(m.body) + '</textarea>' +
        '<span><button class="btn ghost sm" type="button" data-act="cm-cancel">Cancel</button><button class="btn primary sm" type="submit">Save</button></span></form></li>';
      return '<li>' + when + '<span class="cmp-lt">' + esc(m.body).replace(/\n/g, '<br>') +
        (m.edited_at ? ' <em class="cmp-edited" title="Edited ' + esc(stampOf(m.edited_at)) + '">edited ' + esc(stampOf(m.edited_at)) + '</em>' : '') + '</span>' +
        '<span class="cmp-lb"><button class="btn ghost sm" data-act="cm-edit" data-id="' + m.id + '" aria-label="Edit this entry">' + icon('pen') + '</button>' +
        '<button class="btn ghost sm" data-act="cm-del" data-id="' + m.id + '" aria-label="Delete this entry">' + icon('x') + '</button></span></li>';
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
          '<div class="lt-m"><span>' + pct + '%</span><span>' + right + '</span></div></a>';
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
    if (f === 'project' && !v.trim()) { toast('A campaign needs a project.'); draw(); return; }
    if (String(c[f] || '') === v) return;
    var o = {}; o[f] = v;
    if (f === 'project' || f === 'name') {                           // its tasks may move to another project: save the board first, then reload it
      settle().then(function () { return patch(c.id, o); }).then(function () { chromeBits(); return refresh(); }, fail);
      return;
    }
    patch(c.id, o).then(function () { chromeBits(); if (/_date$|ready_by/.test(f)) draw(); }, fail);
  }

  /* ---- the main Calendar page shows an event's colour too ---- */
  function paintEvents() {
    document.querySelectorAll('#v-calendar [data-ev]').forEach(function (n) {
      var e = EVENTS.filter(function (z) { return z.id === n.dataset.ev; })[0], k = e && e.col;
      if (COLORS.indexOf(k) >= 0) n.classList.add('cmp-c', 'cmp-c-' + k);
    });
  }
  window.renderCalendar = (function (orig) { return function () { var r = orig.apply(this, arguments); paintEvents(); return r; }; })(window.renderCalendar);

  /* ---- from the calendar to the board ---- */
  function findRow(id) {
    var n = view.querySelectorAll('#ptable .mrow[data-id="' + id + '"], #pboard .card[data-id="' + id + '"]'), i;
    for (i = 0; i < n.length; i++) if (n[i].getClientRects().length) return n[i];
    return null;
  }
  function jumpTo(id) {
    var c = cur(), x = c && taskById(id);
    if (!c) return;
    if (!x || x.cid !== c.id) { C.dayOpen = null; toast('That task is no longer in this campaign.'); draw(); return; }
    C.dayOpen = null; C.tab = 'tasks'; C.focusTask = id;
    var h = '#campaigns/' + c.id + '/tasks/' + encodeURIComponent(id);
    if (location.hash === h) draw(); else location.hash = h;
  }
  /* Show the row, and undo whatever hides it (Hide completed, a filter or search, a closed group, the Timeline view),
     only when it isn't already there. */
  function revealTask(id) {
    var x = taskById(id), row = findRow(id), why = '';
    if (!row && x) {
      if (x.col === 4 && P.hideDone) { P.hideDone = false; why = 'Showing completed tasks.'; }
      if (P.q || loopFilter || [P.who, P.st, P.pr, P.lp, P.ch].some(function (o) { return o && Object.keys(o).length; })) {
        P.q = ''; P.who = {}; P.st = {}; P.pr = {}; P.lp = {}; P.ch = {}; loopFilter = null; why = 'Filters cleared to show it.';
      }
      groupsFor(scopeTasks()).forEach(function (g) { if (g.items.some(function (i) { return i.id === id; })) gSet(0, g.key, true); });   // open its group
      applyState(pstate()); renderProjects(); renderGantt();
      row = findRow(id);
      if (!row && pMode !== 'table') { setPMode('table'); renderProjects(); row = findRow(id); }
      if (row && why) toast(why);
    }
    if (!row) { toast('Couldn’t find that task on the board.'); return; }
    row.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
    row.classList.remove('cmp-hl'); void row.offsetWidth; row.classList.add('cmp-hl');
    setTimeout(function () { row.classList.remove('cmp-hl'); }, 2600);
  }

  function inNotes(t) { return !!(t && t.closest && t.closest('#cmp-nbhost')); }                  // the Notebook page has its own data-act buttons and keys
  function onClick(e) {
    var t = e.target;
    if (inNotes(t)) return;
    if (C.dayOpen && !t.closest('.cmp-pop') && !t.closest('[data-act=day-open]')) {      // a click anywhere else puts the day panel away
      C.dayOpen = null; var pp = view.querySelector('.cmp-pop'); if (pp) pp.remove();
    }
    var sw = t.closest('[data-sw]');
    if (sw) { var grp = sw.parentNode; grp.dataset.color = sw.dataset.sw; grp.querySelectorAll('[data-sw]').forEach(function (b) { b.setAttribute('aria-checked', String(b === sw)); }); return; }
    var tk = t.closest('[data-task]'); if (tk) { jumpTo(tk.dataset.task); return; }
    var km = t.closest('[data-km]');
    if (km) {
      C.editM = +km.dataset.km; C.addKD = false; C.dayOpen = null; draw();
      var ef = view.querySelector('.cmp-kdf[data-mid]'); if (ef) { var kc = ef.closest('.cmp-card'); (kc || ef).scrollIntoView({ block: 'start', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' }); var fi = ef.querySelector('input'); if (fi) fi.focus({ preventScroll: true }); }
      return;
    }
    var ld = t.closest('[data-lead]');
    if (ld) {
      var lc = cur(); closePop(); if (!lc) return;
      settle().then(function () { return api('POST', '/campaigns/' + lc.id + '/workstreams/lead', { workstream: ld.dataset.ws, person: ld.dataset.lead ? +ld.dataset.lead : null }); })
        .then(function (r) { replaceCamp(r); draw(); }, fail);
      return;
    }
    var sel =t.closest('[data-sel]'); if (sel) { closePop(); C.closing = false; C.editM = null; C.addKD = false; C.dayOpen = null; C.calOff = 0; go(+sel.dataset.sel, C.tab); return; }
    var tb = t.closest('[data-tab]'); if (tb) { C.closing = false; C.tab = tb.dataset.tab; var c0 = cur(); if (c0) go(c0.id, C.tab); return; }
    var gt = t.closest('[data-go-tab]'); if (gt) { C.tab = gt.dataset.goTab; var c2 = cur(); if (c2) go(c2.id, C.tab); return; }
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
    if (act === 'export') { if (C.exp) { C.exp = null; draw(); return; } C.exp = { notes: true, cid: c.id }; draw(); exportCount(); return; }
    if (act === 'export-cancel') { C.exp = null; draw(); return; }
    if (act === 'export-go') { exportGo(); return; }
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
    if (act === 'kd-add') { C.addKD = !C.addKD; C.editM = null; draw(); return; }
    if (act === 'kd-cancel') { C.addKD = false; draw(); return; }
    if (act === 'day-open') { C.dayOpen = C.dayOpen === b.dataset.day ? null : b.dataset.day; C.popFocus = !!C.dayOpen; draw(); return; }
    if (act === 'day-close') { C.dayOpen = null; draw(); return; }
    if (act === 'cal-prev' || act === 'cal-next') { C.dayOpen = null; C.calOff += act === 'cal-next' ? 4 : -4; draw(); return; }
    if (act === 'cal-reset') { C.dayOpen = null; C.calOff = 0; draw(); return; }
    if (act === 'm-edit') { C.editM = +b.closest('[data-mid]').dataset.mid; C.addKD = false; draw(); return; }
    if (act === 'm-cancel') { C.editM = null; draw(); return; }
    if (act === 'm-save') {
      var li = b.closest('[data-mid]'), title = li.querySelector('[data-m=title]').value.trim(), start = li.querySelector('[data-m=start]').value;
      if (!title || !start) { toast('A key date needs a name and a date.'); return; }
      var endv = li.querySelector('[data-m=end]').value || start, colv = li.querySelector('.cmp-sw').dataset.color || '';
      if (endv < start) { toast('The last day is before the first day.'); return; }
      api('PATCH', '/calendar/items/' + li.dataset.mid, { title: title, start_date: start, end_date: endv, color: colv })
        .then(function () { C.editM = null; return refresh(); }, fail);
      return;
    }
    if (act === 'm-del') {
      var mid = b.closest('[data-mid]').dataset.mid;
      api('DELETE', '/calendar/items/' + mid).then(refresh, fail); return;
    }
    if (act === 'adding') { C.adding = !C.adding; C.addQ = ''; draw(); return; }
    if (act === 'attach') {
      var y = taskById(b.dataset.id); if (!y) return;
      y.cid = c.id; y.ws = ''; commit(); toast('Added to ' + c.name + '.'); draw(); return;
    }
    if (act === 'cm-edit') { C.cmEdit = +b.dataset.id; draw(); return; }
    if (act === 'cm-cancel') { C.cmEdit = null; draw(); return; }
    if (act === 'cm-del') {
      api('DELETE', '/comments/' + b.dataset.id).then(function () { return loadComments(c); }, fail); return;
    }
  }

  function loadComments(c) {
    return api('GET', '/campaigns/' + c.id + '/comments').then(function (r) { S.campComments[String(c.id)] = r; draw(); });
  }

  function onChange(e) {
    var t = e.target;
    if (inNotes(t)) return;
    if (t.matches('[data-x-notes]') && C.exp) { C.exp.notes = !t.checked; paintExport(); exportCount(); paintExport(); return; }
    if (t.matches('[data-f]')) {
      saveField(t.dataset.f, t.value); return;
    }
  }

  function onInput(e) {
    var t = e.target;
    if (inNotes(t)) return;
    if (t.matches('[data-add-q]')) {
      C.addQ = t.value;
      var p = view.querySelector('.cmp-existing');
      if (p) { var n = el(addExistingHTML(cur())); p.replaceWith(n); var i = n.querySelector('[data-add-q]'); i.focus(); i.setSelectionRange(i.value.length, i.value.length); }
      return;
    }
  }

  function onKey(e) {
    var t = e.target;
    if (inNotes(t)) return;
    if (e.key === 'Enter' && t.matches('#cmpf-name')) { e.preventDefault(); t.blur(); }
    if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && t.matches('[role=tab][data-tab]')) {           // arrow keys move between the tabs
      var ids = TABS.map(function (x) { return x[0]; }), i = ids.indexOf(t.dataset.tab), n = ids[(i + (e.key === 'ArrowRight' ? 1 : ids.length - 1)) % ids.length], c3 = cur();
      e.preventDefault(); C.tab = n; if (c3) go(c3.id, n);
      setTimeout(function () { var b = view.querySelector('[data-tab=' + n + ']'); if (b) b.focus(); }, 80);
    }
    if ((e.key === 'Enter' || e.key === ' ') && t.matches('[role=link][data-task], [role=button][data-km], [role=button][data-act=day-open]')) { e.preventDefault(); t.click(); return; }
    if (e.key === 'Enter' && !e.shiftKey && t.matches('[data-form=comment-edit] textarea')) { e.preventDefault(); t.form.requestSubmit(); return; }
    if (e.key === 'Escape') {
      if (C.cmEdit) { C.cmEdit = null; draw(); }
      else if (C.dayOpen) { C.dayOpen = null; draw(); }
      else if (C.exp) { C.exp = null; draw(); }
      else if (C.closing) { C.closing = false; draw(); }
      else if (C.creating) { C.creating = false; draw(); }
      else if (C.adding) { C.adding = false; draw(); }
      else if (C.addKD || C.editM) { C.addKD = false; C.editM = null; draw(); }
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
      if (fd.end_date && fd.end_date < fd.start_date) { toast('The last day is before the first day.'); return; }
      api('POST', '/calendar/items', { title: fd.title, start_date: fd.start_date, end_date: fd.end_date || fd.start_date, kind: 'event', campaign_id: c.id, color: f.querySelector('.cmp-sw').dataset.color || '' })
        .then(function () { C.addKD = false; return refresh(); }, fail);
    } else if (kind === 'comment-edit') {
      if (!fd.body) return;
      api('PATCH', '/comments/' + f.dataset.id, { body: fd.body }).then(function () { C.cmEdit = null; return loadComments(c); }, fail);
    } else if (kind === 'comment') {
      if (!fd.body) return;
      api('POST', '/campaigns/' + c.id + '/comments', { author: 'Jack', body: fd.body }).then(function () { return loadComments(c); }, fail);
    }
  });

  /* ============================================================ the Notes tab IS the Notebook page, scoped to this campaign
     notebook.js's whole page (page tree, editor, Trash, search) is moved into #cmp-nbhost and given this campaign's id
     (__notebook.attach), so the pages, folders and sub-pages work exactly as they do in the Notebook but belong to the
     campaign only and never show there. Before this view redraws the page is parked in #cmp-hold; leaving the tab hands it back. */
  var NBF = { el: null, sel: null };
  function nbState() { return window.__notebook && window.__notebook.state; }
  function nbPark() {
    var st = nbState(); if (!st || !st.nb || !st.scope || !view.contains(st.nb)) return;
    var a = document.activeElement;
    NBF.el = a && st.nb.contains(a) ? a : null; NBF.sel = NBF.el && 'selectionStart' in NBF.el ? [NBF.el.selectionStart, NBF.el.selectionEnd] : null;
    holder.appendChild(st.nb);
  }
  function nbEnter(c) {
    var nb = window.__notebook, host = view.querySelector('#cmp-nbhost');
    if (!nb || !host) { if (host) setTimeout(function () { if (active() && C.tab === 'notes') draw(); }, 400); return; }      // notebook.js loads after this file
    nb.attach(c.id, host);
    var a = NBF.el, st = nbState(); NBF.el = null;                                                  // put the cursor back where it was
    if (!a || !a.isConnected) return;
    if (a.closest('.ProseMirror') && st.editor) st.editor.view.focus();
    else { a.focus({ preventScroll: true }); if (NBF.sel) { try { a.setSelectionRange(NBF.sel[0], NBF.sel[1]); } catch (e) { } } }
  }
  function nbLeave() { var nb = window.__notebook, st = nbState(); if (nb && st && st.scope) nb.detach(); }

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
      var root = document.getElementById('ptable');
      if (!window.CMP_SCOPE) {                                       // on Projects, a campaign's project says whose it is
        root.querySelectorAll('.mgroup b.gname[data-g]').forEach(function (b) {
          var g = GROUPS.filter(function (z) { return z.id === b.dataset.g; })[0];
          var c = g && camps().filter(function (z) { return z.project === g.name; })[0];
          if (c) b.insertAdjacentHTML('afterend', '<a class="tag cmp-tag cmp-gtag" href="#campaigns/' + c.id + '/tasks" title="Campaign: ' + esc(c.name) + '">' + esc(c.name) + '</a>');
        });
        return;
      }
      if (P.group !== 'ws') return;
      root.querySelectorAll('.mgroup[data-g^="w"]').forEach(function (sec) {
        if (sec.dataset.g === 'w-') sec.querySelectorAll('.gmenu [data-ga="up"], .gmenu [data-ga="down"], .gmenu [data-ga="del"]').forEach(function (n) { n.remove(); });
      });
      if (!root.querySelector('#addWs')) root.insertAdjacentHTML('beforeend', '<button class="addgrp" id="addWs">' + icon('plus') + 'New workstream</button>');
    };
  })(window.renderTable);

  window.addTask = (function (orig) {                                // a task added from the table joins the campaign (and the workstream it was typed under)
    return function (text, gid) {
      var c = scoped();
      if (!c) {                                                      // on Projects, a task typed into a campaign's own project joins that campaign
        var n0 = TASKS.length; orig(text, gid);
        var y = TASKS[TASKS.length - 1], oc = TASKS.length > n0 && y ? ownerOf(y.g) : null;
        if (oc) { y.cid = oc.id; y.ws = ''; commit(); }
        return;
      }
      var ws = '', isWs = /^w(\d+|-)$/.test(gid || '');
      if (isWs) { ws = wsName(gid) || ''; gid = campGroup(c); }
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
  function campGroup(c) {                                            // new campaign tasks are filed under the campaign's project on Projects
    var name = c.project || c.name, g = GROUPS.filter(function (z) { return z.name === name; })[0];
    if (!g) { window.newG = (window.newG || 1000) + 1; g = { id: 'g' + window.newG, name: name }; GROUPS.push(g); }
    return g.id;
  }
  function ownerOf(gid) {                                            // the open campaign whose own project this Projects group is
    var g = GROUPS.filter(function (z) { return z.id === gid; })[0];
    return g ? camps().filter(function (c) { return c.project_own && c.project === g.name && c.status !== 'Closed'; })[0] || null : null;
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
  function onRoute() { if (parseHash()) { C.closing = false; C.editM = null; C.addKD = false; C.dayOpen = null; } draw(); }
  window.addEventListener('hashchange', onRoute);
  document.addEventListener('live:ready', function () { parseHash(); draw(); });
  document.addEventListener('live:render', function () { if (!L.editing()) draw(); else chromeBits(); });
  if (S.ready) { parseHash(); draw(); }
})();
