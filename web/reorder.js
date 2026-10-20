/* reorder.js: drag to reorder projects, tasks, subtasks and tests (and test groups).

   Loads after live.js. It adds a grip (two columns of three dots) to rows and group headers, and drags
   with the pointer (mouse or touch) or the Up / Down arrow keys on a focused grip. It only rearranges the
   mockup's own arrays (TASKS, TESTS, SUBS, GROUPS, TG) and redraws; live.js notices the new order and
   saves it, the same way it saves every other edit. Nothing here talks to the server. */
(function () {
  'use strict';
  var L = window.__live;
  if (!L || typeof TASKS === 'undefined' || typeof renderTable !== 'function') return;

  var DOTS = '<svg viewBox="0 0 10 16" aria-hidden="true"><circle cx="2.5" cy="3" r="1.4"/><circle cx="7.5" cy="3" r="1.4"/>' +
    '<circle cx="2.5" cy="8" r="1.4"/><circle cx="7.5" cy="8" r="1.4"/><circle cx="2.5" cy="13" r="1.4"/><circle cx="7.5" cy="13" r="1.4"/></svg>';

  /* Inside a campaign's Tasks tab the groups are the campaign's workstreams (campaigns.js provides window.RD_WS).
     The drag, the grips, the drop line and the keyboard are exactly the same; only "which group is this task in"
     (its workstream, not its project) and "how are groups reordered" (the campaign's workstream list) differ. */
  function WS() { return !!window.CMP_SCOPE && !!window.RD_WS && typeof P !== 'undefined' && P.group === 'ws'; }
  function gof(kind, x) { return kind === 'task' && WS() ? window.RD_WS.keyOf(x) : x.g; }
  function setg(kind, x, gid) { if (kind === 'task' && WS()) window.RD_WS.set(x, gid); else x.g = gid; }
  function sectionsSel(kind) { return kind === 'task' && WS() ? '.mgroup[data-g^="w"]' : '.mgroup.cg'; }

  /* one description per table: where it lives, when reordering makes sense, and where its data is */
  var SURF = {
    task: {
      root: '#ptable', arr: function () { return TASKS; }, groups: function () { return WS() ? window.RD_WS.groups() : GROUPS; }, byId: function (id) { return taskById(id); },
      title: function (x) { return x.t; }, redraw: function () { renderProjects(); },
      gate: function () { return (P.group === 'custom' || WS()) && P.sort === 'none' && !filtersActive() && !(typeof loopFilter !== 'undefined' && loopFilter); },
      what: 'tasks'
    },
    test: {
      root: '#ttable', arr: function () { return TESTS; }, groups: function () { return TG; }, byId: function (id) { return testById(id); },
      title: function (x) { return x.n; }, redraw: function () { refreshTests(); },
      gate: function () { return TP.group === 'custom' && TP.sort === 'none' && !tFiltersActive(); },
      what: 'tests'
    }
  };
  var TOP_ROWS = ':scope > .mrow[data-id]:not(.mhead):not(.sub)';

  function esc2(s) { return String(s == null ? '' : s).replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;'); }
  function live() {
    var r = document.getElementById('rdLive');
    if (!r) { r = document.createElement('div'); r.id = 'rdLive'; r.className = 'sr'; r.setAttribute('aria-live', 'polite'); document.body.appendChild(r); }
    return r;
  }
  function say(msg) { live().textContent = ''; setTimeout(function () { live().textContent = msg; }, 30); }
  function grip(type, id, label) {
    return '<button type="button" class="rd-grip" data-rd="' + type + '" data-rid="' + esc2(id) + '" title="Drag to reorder" ' +
      'aria-label="Reorder ' + esc2(label) + '. Drag, or press Up and Down arrows.">' + DOTS + '</button>';
  }

  /* ---------------------------------------------------------------- put the grips on the page */
  function decorate(kind) {
    var S = SURF[kind], root = document.querySelector(S.root);
    if (!root) return;
    var old = root.querySelector(':scope > .rd-hint'); if (old) old.remove();
    root.classList.remove('rd-on');
    if (!S.gate()) {
      if (root.querySelector('.mgroup') && !root.querySelector('.live-empty'))
        root.insertAdjacentHTML('afterbegin', '<p class="rd-hint">To drag things into a new order, group by ' + (kind === 'task' && window.CMP_SCOPE ? 'Workstream or Project' : 'Project') + ' and clear any sort or filter.</p>');
      return;
    }
    root.classList.add('rd-on');
    root.querySelectorAll(sectionsSel(kind)).forEach(function (sec) {
      var bar = sec.querySelector(':scope > .mg-bar'), g = S.groups().filter(function (z) { return z.id === sec.dataset.g; })[0];
      if (bar && g && !g.fixed && !bar.querySelector('.rd-grip')) bar.insertAdjacentHTML('afterbegin', grip('group', g.id, g.name));
      sec.querySelectorAll(':scope > .mrow[data-id]:not(.mhead)').forEach(function (row) {
        row.removeAttribute('draggable');                          // the old whole-row drag is replaced by the grip
        var cell = row.firstElementChild, id = row.dataset.id, sub = row.classList.contains('sub');
        var obj = sub ? subById(id) : S.byId(id);
        if (cell && obj && !cell.querySelector('.rd-grip')) cell.insertAdjacentHTML('afterbegin', grip(sub ? 'sub' : 'item', id, sub ? obj.t : S.title(obj)));
      });
    });
  }
  function subById(id) {
    var pid = id.split('.s')[0], list = SUBS[pid] || [];
    return list.filter(function (s) { return s.id === id; })[0];
  }

  ['renderTable', 'renderTestsTable'].forEach(function (fn) {      // redraw hooks: add the grips after every draw
    if (typeof window[fn] !== 'function') return;
    var orig = window[fn], kind = fn === 'renderTable' ? 'task' : 'test';
    window[fn] = function () { var r = orig.apply(this, arguments); decorate(kind); return r; };
  });
  document.addEventListener('live:render', function () { decorate('task'); decorate('test'); });
  document.addEventListener('live:ready', function () { decorate('task'); decorate('test'); });

  /* a background refresh redraws the table; keep the keyboard on the grip you were using */
  var lastGrip = null;
  document.addEventListener('focusin', function (e) {
    var g = e.target.closest && e.target.closest('.rd-grip');
    lastGrip = g ? { rid: g.dataset.rid, at: Date.now() } : null;
  });
  document.addEventListener('live:render', function () {
    if (!lastGrip || Date.now() - lastGrip.at > 60000 || (document.activeElement && document.activeElement !== document.body)) return;
    var g = document.querySelector('.rd-grip[data-rid="' + lastGrip.rid.replace(/"/g, '') + '"]');
    if (g) g.focus({ preventScroll: true });
  });

  /* the old drag-the-whole-row behaviour is replaced: stop the browser's native drag on table rows */
  document.addEventListener('dragstart', function (e) {
    var t = e.target; if (!t || !t.closest) return;
    if (t.closest('#ptable .mrow[draggable], #ttable .mrow[draggable]')) { e.preventDefault(); e.stopImmediatePropagation(); }
  }, true);

  /* ----------------------------------------------------------------------- moving the data */
  function placeItem(kind, x, gid, before) {
    var arr = SURF[kind].arr(), i = arr.indexOf(x);
    arr.splice(i, 1);
    if (before && arr.indexOf(before) >= 0) arr.splice(arr.indexOf(before), 0, x);
    else {
      var last = -1; arr.forEach(function (y, k) { if (gof(kind, y) === gid) last = k; });
      arr.splice(last + 1, 0, x);
    }
    setg(kind, x, gid);
  }
  function placeSub(pid, sub, before) {
    var list = SUBS[pid]; list.splice(list.indexOf(sub), 1);
    if (before && list.indexOf(before) >= 0) list.splice(list.indexOf(before), 0, sub); else list.push(sub);
  }
  function placeGroup(kind, g, before) {
    var arr = SURF[kind].groups(); arr.splice(arr.indexOf(g), 1);
    if (before && arr.indexOf(before) >= 0) arr.splice(arr.indexOf(before), 0, g); else arr.push(g);
  }
  function groupName(kind, gid) { var g = SURF[kind].groups().filter(function (z) { return z.id === gid; })[0]; return g ? g.name : ''; }

  /* ------------------------------------------------------------------------- dragging */
  var D = null;
  function kindOf(root) { return root.id === 'ptable' ? 'task' : 'test'; }

  document.addEventListener('pointerdown', function (e) {
    var g = e.target.closest && e.target.closest('.rd-grip');
    if (!g || (e.pointerType === 'mouse' && e.button !== 0)) return;
    var root = g.closest('#ptable, #ttable'); if (!root) return;
    var type = g.dataset.rd, src = type === 'group' ? g.closest('.mgroup') : g.closest('.mrow');
    if (!src) return;
    e.preventDefault();
    D = { kind: kindOf(root), type: type, root: root, grip: g, src: src, x0: e.clientX, y0: e.clientY, y: e.clientY, active: false, id: e.pointerId, plan: null };
    try { g.setPointerCapture(e.pointerId); } catch (err) { }
    document.addEventListener('pointermove', onMove);
    document.addEventListener('pointerup', onUp);
    document.addEventListener('pointercancel', onCancel);
    document.addEventListener('keydown', onEsc, true);
  });

  function onMove(e) {
    if (!D || e.pointerId !== D.id) return;
    D.y = e.clientY;
    if (!D.active) {
      if (Math.abs(e.clientY - D.y0) < 4 && Math.abs(e.clientX - D.x0) < 4) return;
      start();
    }
    update();
  }
  function start() {
    D.active = true;
    var r = D.src.getBoundingClientRect(), ghost;
    if (D.type === 'group') {
      var bar = D.src.querySelector(':scope > .mg-bar'), br = bar.getBoundingClientRect();
      ghost = bar.cloneNode(true); ghost.classList.add('rd-ghost', 'rd-bar');
      ghost.querySelectorAll('.gmw, .rd-grip').forEach(function (n) { n.remove(); });
      ghost.style.width = Math.min(br.width, 560) + 'px'; D.top0 = br.top; D.left0 = br.left;
    } else {
      ghost = D.src.cloneNode(true); ghost.classList.add('rd-ghost'); ghost.removeAttribute('draggable');
      ghost.querySelectorAll('.rd-grip').forEach(function (n) { n.remove(); });
      ghost.style.gridTemplateColumns = getComputedStyle(D.src).gridTemplateColumns;
      ghost.style.width = r.width + 'px'; D.top0 = r.top; D.left0 = r.left;
    }
    ghost.style.left = D.left0 + 'px'; ghost.style.top = D.top0 + 'px';
    document.body.appendChild(ghost);
    D.ghost = ghost;
    D.line = document.createElement('div'); D.line.className = 'rd-line'; document.body.appendChild(D.line);
    D.src.classList.add('rd-src'); document.body.classList.add('rd-dragging');
    D.scroller = scrollParent(D.root);
    D.raf = requestAnimationFrame(tick);
  }
  function scrollParent(el) {
    for (var n = el.parentElement; n && n !== document.body; n = n.parentElement) {
      var oy = getComputedStyle(n).overflowY;
      if ((oy === 'auto' || oy === 'scroll') && n.scrollHeight > n.clientHeight + 1) return n;
    }
    return document.scrollingElement || document.documentElement;
  }
  function tick() {                                               // keep scrolling while the pointer sits near an edge
    if (!D || !D.active) return;
    var sc = D.scroller, isDoc = sc === document.scrollingElement || sc === document.documentElement;
    var top = isDoc ? 0 : sc.getBoundingClientRect().top, bot = isDoc ? window.innerHeight : sc.getBoundingClientRect().bottom, zone = 64, v = 0;
    if (D.y < top + zone) v = -Math.ceil((top + zone - D.y) / 4); else if (D.y > bot - zone) v = Math.ceil((D.y - (bot - zone)) / 4);
    if (v) { sc.scrollTop += Math.max(-24, Math.min(24, v)); update(); }
    D.raf = requestAnimationFrame(tick);
  }

  function rectOf(el) { return el.getBoundingClientRect(); }
  function lastBottom(sec, row) {                                // bottom of a row including any subtask rows under it
    var n = row, b = rectOf(row).bottom;
    while (n.nextElementSibling && n.nextElementSibling.classList.contains('sub')) { n = n.nextElementSibling; b = rectOf(n).bottom; }
    return b;
  }

  /* work out where the item would land, draw the line, return the plan */
  function update() {
    if (!D || !D.active) return;
    D.ghost.style.transform = 'translateY(' + (D.y - D.y0) + 'px)';
    var y = D.y, root = D.root, plan = null;
    root.querySelectorAll('.mgroup.drop').forEach(function (n) { n.classList.remove('drop'); });
    var secs = [].slice.call(root.querySelectorAll(sectionsSel(D.kind)));
    if (!secs.length) return;

    if (D.type === 'group') {
      var others = secs.filter(function (s) { return s !== D.src; }), idx = others.length;
      for (var i = 0; i < others.length; i++) { var r = rectOf(others[i]); if (y < r.top + Math.min(r.height, 160) / 2) { idx = i; break; } }
      var fixedAt = others.map(function (n) { return n.dataset.g; }).indexOf('w-');          // "No workstream" stays last
      if (D.kind === 'task' && WS() && fixedAt >= 0 && idx > fixedAt) idx = fixedAt;
      var ly = idx < others.length ? rectOf(others[idx]).top - 8 : rectOf(others[others.length - 1] || D.src).bottom + 4;
      var sr = rectOf(D.src);
      line(sr.left, sr.width, ly);
      plan = { before: others[idx] ? others[idx].dataset.g : null, gid: D.src.dataset.g };
    } else if (D.type === 'sub') {
      var pid = D.src.dataset.id.split('.s')[0], sibs = [].slice.call(D.src.parentElement.querySelectorAll(':scope > .mrow.sub'))
        .filter(function (n) { return n !== D.src && n.dataset.id.split('.s')[0] === pid; });
      var k = sibs.length;
      for (var j = 0; j < sibs.length; j++) { var b = rectOf(sibs[j]); if (y < b.top + b.height / 2) { k = j; break; } }
      var anchor = sibs[k] || sibs[sibs.length - 1] || D.src, ar = rectOf(anchor), rr = rectOf(D.src);
      line(rr.left, rr.width, sibs[k] ? ar.top : ar.bottom);
      plan = { pid: pid, before: sibs[k] ? sibs[k].dataset.id : null };
    } else {
      var sec = null;
      for (var s = 0; s < secs.length; s++) { var q = rectOf(secs[s]); if (y >= q.top - 14 && y < q.bottom + 14) { sec = secs[s]; break; } }
      if (!sec) sec = y < rectOf(secs[0]).top ? secs[0] : secs[secs.length - 1];
      var rows = [].slice.call(sec.querySelectorAll(TOP_ROWS)).filter(function (n) { return n !== D.src; }), at = rows.length;
      for (var m = 0; m < rows.length; m++) { var c = rectOf(rows[m]); if (y < c.top + c.height / 2) { at = m; break; } }
      var sr2 = rectOf(sec), yy;
      if (at < rows.length) yy = rectOf(rows[at]).top;
      else if (rows.length) yy = lastBottom(sec, rows[rows.length - 1]);
      else { var head = sec.querySelector(':scope > .mhead') || sec.querySelector(':scope > .mg-bar'); yy = rectOf(head).bottom; }
      if (sec !== D.src.closest('.mgroup')) sec.classList.add('drop');
      line(sr2.left, sr2.width, yy);
      plan = { gid: sec.dataset.g, before: rows[at] ? rows[at].dataset.id : null };
    }
    D.plan = plan;
  }
  function line(left, width, y) { D.line.style.left = left + 'px'; D.line.style.width = width + 'px'; D.line.style.top = (y - 1) + 'px'; }

  function finish() {
    document.removeEventListener('pointermove', onMove); document.removeEventListener('pointerup', onUp);
    document.removeEventListener('pointercancel', onCancel); document.removeEventListener('keydown', onEsc, true);
    if (D) {
      if (D.raf) cancelAnimationFrame(D.raf);
      if (D.ghost) D.ghost.remove();
      if (D.line) D.line.remove();
      if (D.src) D.src.classList.remove('rd-src');
      D.root.querySelectorAll('.mgroup.drop').forEach(function (n) { n.classList.remove('drop'); });
      try { D.grip.releasePointerCapture(D.id); } catch (err) { }
    }
    document.body.classList.remove('rd-dragging');
  }
  function onCancel() { finish(); D = null; }
  function onEsc(e) { if (e.key === 'Escape' && D && D.active) { e.preventDefault(); e.stopPropagation(); finish(); D = null; } }
  function onUp(e) {
    if (!D || e.pointerId !== D.id) return;
    var d = D, plan = d.plan, was = d.active;
    finish(); D = null;
    if (was && plan) commitMove(d.kind, d.type, d.src.dataset.id || d.src.dataset.g, plan, true);
  }

  /* apply a plan to the data and redraw. Returns true if anything moved. */
  function commitMove(kind, type, id, plan, byMouse) {
    var S = SURF[kind], before, moved = false, msg = '';
    if (type === 'group' && kind === 'task' && WS()) {                // workstreams: the order lives on the campaign; "No workstream" stays last
      var ids = S.groups().map(function (z) { return z.id; }), was0 = ids.join('|'), bi;
      ids.splice(ids.indexOf(id), 1);
      bi = plan.before ? ids.indexOf(plan.before) : -1;
      if (bi >= 0) ids.splice(bi, 0, id); else ids.push(id);
      var fx = ids.indexOf('w-'); if (fx >= 0 && fx !== ids.length - 1) { ids.splice(fx, 1); ids.push('w-'); }
      if (ids.join('|') === was0) return false;
      window.RD_WS.reorder(ids.filter(function (k) { return k !== 'w-'; }));       // the campaign redraws itself once the new order is saved
      say(groupName(kind, id) + ' moved to position ' + (ids.indexOf(id) + 1) + ' of ' + ids.length + '.');
      return true;
    }
    if (type === 'group') {
      var g = S.groups().filter(function (z) { return z.id === id; })[0];
      before = plan.before ? S.groups().filter(function (z) { return z.id === plan.before; })[0] : null;
      var arr = S.groups(), now = arr.indexOf(g);
      placeGroup(kind, g, before);
      moved = arr.indexOf(g) !== now; msg = g.name + ' moved to position ' + (arr.indexOf(g) + 1) + ' of ' + arr.length + '.';
    } else if (type === 'sub') {
      var sub = subById(id), list = SUBS[plan.pid] || [], was = list.indexOf(sub);
      before = plan.before ? subById(plan.before) : null;
      placeSub(plan.pid, sub, before);
      moved = list.indexOf(sub) !== was; msg = 'Moved to position ' + (list.indexOf(sub) + 1) + ' of ' + list.length + '.';
    } else {
      var x = S.byId(id), groupBefore = gof(kind, x), orderBefore = S.arr().indexOf(x);
      before = plan.before ? S.byId(plan.before) : null;
      var peers = S.arr().filter(function (y) { return gof(kind, y) === groupBefore; }), posBefore = peers.indexOf(x);
      placeItem(kind, x, plan.gid, before);
      var gNow = gof(kind, x), peersNow = S.arr().filter(function (y) { return gof(kind, y) === gNow; });
      moved = gNow !== groupBefore || peersNow.indexOf(x) !== posBefore;
      msg = (gNow !== groupBefore ? 'Moved to ' + groupName(kind, gNow) + ', ' : 'Moved ') + 'position ' + (peersNow.indexOf(x) + 1) + ' of ' + peersNow.length + '.';
      if (moved && gNow !== groupBefore && byMouse && typeof toast === 'function') toast('Moved to ' + groupName(kind, gNow) + '.');
    }
    if (!moved) return false;
    S.redraw();
    say(msg);
    return true;
  }

  /* ----------------------------------------------------------------------------- keyboard */
  document.addEventListener('keydown', function (e) {
    var g = e.target.closest && e.target.closest('.rd-grip');
    if (!g || (e.key !== 'ArrowUp' && e.key !== 'ArrowDown')) return;
    var root = g.closest('#ptable, #ttable'); if (!root) return;
    e.preventDefault();
    var kind = kindOf(root), S = SURF[kind], dir = e.key === 'ArrowUp' ? -1 : 1, type = g.dataset.rd, id = g.dataset.rid, plan = null;
    if (type === 'group') {
      var arr = S.groups(), i = arr.map(function (z) { return z.id; }).indexOf(id), j = i + dir;
      if (j < 0 || j >= arr.length || arr[j].fixed) return;
      plan = { before: dir < 0 ? arr[j].id : (arr[j + 1] ? arr[j + 1].id : null) };
    } else if (type === 'sub') {
      var pid = id.split('.s')[0], list = SUBS[pid] || [], a = list.map(function (s) { return s.id; }).indexOf(id), b = a + dir;
      if (b < 0 || b >= list.length) return;
      plan = { pid: pid, before: dir < 0 ? list[b].id : (list[b + 1] ? list[b + 1].id : null) };
    } else {
      var x = S.byId(id), xg = gof(kind, x), peers = S.arr().filter(function (y) { return gof(kind, y) === xg; }), p = peers.indexOf(x), q = p + dir;
      if (q >= 0 && q < peers.length) plan = { gid: xg, before: dir < 0 ? peers[q].id : (peers[q + 1] ? peers[q + 1].id : null) };
      else {                                                       // past the edge: into the next group over
        var gs = S.groups(), gi = gs.map(function (z) { return z.id; }).indexOf(xg), ng = gs[gi + dir];
        if (!ng) return;
        var theirs = S.arr().filter(function (y) { return gof(kind, y) === ng.id; });
        plan = { gid: ng.id, before: dir < 0 ? null : (theirs[0] ? theirs[0].id : null) };
      }
    }
    if (commitMove(kind, type, id, plan, false)) {
      var again = root.querySelector('.rd-grip[data-rid="' + id.replace(/"/g, '') + '"]');
      if (again) again.focus();
    }
  });
})();
