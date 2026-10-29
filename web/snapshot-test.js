/* Test builds only (app/snapshot.py selftest=True; a real file never has this). Walks the campaign page in headless Edge,
   checks what should work, lists every visible control that would do nothing, then clicks everything it can find and checks
   that no data changed and no write was attempted. The result goes into the page's #selftest element for app/test_snapshot_page.py. */
(function () {
  var wait = function (ms) { return new Promise(function (r) { setTimeout(r, ms); }); };
  /* the mockup keeps scaled-down copies of its screens (the UI board's tiles), so every lookup stays inside the real campaign view */
  var scope = function (s) { return s.split(',').map(function (p) { p = p.trim(); return /^(#|\.thread|\.dpop|body)/.test(p) ? p : '#v-campaigns ' + p; }).join(','); };
  var all = function (s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(r ? s : scope(s))); };
  var one = function (s, r) { return (r || document).querySelector(r ? s : scope(s)); };
  var out = { steps: {}, dead: {}, fuzz: {} };
  var HOME = '#campaigns/' + SNAPSHOT.campaign_id;
  function data() { try { return JSON.stringify([TASKS, GROUPS, SUBS, __live.state.campaigns, TESTS]); } catch (e) { return 'unreadable'; } }
  function shown(e) { return e.offsetParent !== null || getComputedStyle(e).position === 'fixed'; }
  function desc(e) { return e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.trim().split(/\s+/).join('.') : '') + (e.id ? '#' + e.id : '') +
    (e.dataset ? Object.keys(e.dataset).slice(0, 2).map(function (k) { return '[data-' + k + '=' + String(e.dataset[k]).slice(0, 16) + ']'; }).join('') : '') + ' "' + (e.textContent || e.getAttribute('aria-label') || '').trim().slice(0, 24) + '"'; }
  function go(tab) { location.hash = HOME + (tab ? '/' + tab : ''); return wait(900); }
  function click(e) { e.click(); return wait(60); }
  async function step(name, fn) { try { out.steps[name] = await fn(); } catch (e) { out.steps[name] = 'ERROR ' + (e && e.message || e); } }
  async function expandAll() { for (var i = 0; i < 12; i++) { var h = all('#ptable .mg-h').filter(function (x) { return x.getAttribute('aria-expanded') === 'false'; })[0]; if (!h) break; h.click(); await wait(80); } }
  function picsOk(root) { var im = all('img', root).filter(function (i) { return i.getAttribute('src'); }); return { total: im.length, loaded: im.filter(function (i) { return i.complete && i.naturalWidth > 0; }).length }; }
  function deadControls() {
    return all('a[href],button,input,select,textarea,summary,[role=button],[role=option],[role=tab],[role=treeitem],[tabindex],[data-ed],[data-act]')
      .filter(function (e) { return shown(e) && getComputedStyle(e).pointerEvents !== 'none' && !e.closest('[hidden]') && !(e.getAttribute('tabindex') === '-1' && getComputedStyle(e).cursor !== 'pointer') && !SNAPSHOT_GUARD.open(e) && !(e.tagName === 'A' && e.getAttribute('href') === '#'); })
      .map(desc).slice(0, 30);
  }
  var SNAPSHOT_GUARD = window.__snapshot;

  async function run() {
    await new Promise(function (r) { if (window.__live && __live.state.ready) r(); else document.addEventListener('live:ready', function () { r(); }); });
    await wait(1200);
    out.start = { hash: location.hash, today: window.TODAY, chip: (document.querySelector('.snap-chip') || {}).textContent, title: document.title, xss: !!window.__xss,
      storage: (function () { try { localStorage.setItem('t', '1'); return localStorage.getItem('t') === '1'; } catch (e) { return 'throws'; } })() };

    await step('overview', async function () {
      await go('');
      var label = function () { return (one('.cmp-rng') || {}).textContent; }, r0 = label();
      var res = { cells: all('.cmp-cd').length, chips: all('.cmp-ev').length, glance: all('.score .sc').length, keyDates: all('.cmp-kd').length,
        workstreams: all('.cmp-wsr').length, leads: all('.cmp-ldb .av').length, inProgress: all('.cmp-ipr').length };
      var next = one('[data-act="cal-next"]'); if (next) { await click(next); res.calMoved = label() !== r0; var rst = one('[data-act="cal-reset"]'); if (rst) await click(rst); }
      var day = one('[data-act="day-open"]'); if (day) { await click(day); res.dayPanel = all('.cmp-pop').length > 0; var cl = one('[data-act="day-close"]'); if (cl) await click(cl); }
      var det = one('.cmp-det > summary'); if (det) { await click(det); res.details = one('.cmp-det').open; await click(det); }
      res.dead = deadControls(); out.dead.overview = res.dead; delete res.dead;
      return res;
    });

    await step('tasks', async function () {
      await go('tasks');
      await expandAll();
      var res = { rows: all('#ptable .mrow').length, groups: all('#ptable .mgroup').length };
      var withAt = TASKS.filter(function (t) { return t.at && t.at.length; })[0];
      if (withAt) {
        openThread(withAt.id); await wait(500); var th = one('.thread');
        res.drawer = { open: !th.hidden, attachments: all('.lk', th).length, files: all('.lk-th img', th).length, pics: picsOk(th), composer: !!one('.th-c', th) && shown(one('.th-c', th)), addRow: !!one('.lk-add', th) && shown(one('.lk-add', th)) };
        var thumb = one('.lk-th', th);
        if (thumb) {                                                        // a picture opens over the page, and Esc closes it before the drawer
          await click(thumb); var box = document.querySelector('.snap-lb'), bim = box && box.querySelector('img');
          res.lightbox = { open: !!box, loaded: !!(bim && bim.complete && bim.naturalWidth > 0) };
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true })); await wait(100);
          res.lightbox.closed = !document.querySelector('.snap-lb'); res.lightbox.drawerStillOpen = !th.hidden;
        }
        out.dead.drawer = deadControls(); var x = one('.th-x', th); if (x) await click(x); res.drawerClosed = th.hidden;
      }
      var before = all('#ptable .mrow').length;
      await click(one('#tbFilter')); var hp = one('[data-f="pr"][data-v="High"]'); if (hp) { await click(hp); res.filtered = all('#ptable .mrow').length; await click(hp); }
      await click(one('#tbFilter'));
      var vb = one('#ptb .tbw > .dBtn'); await click(vb); var board = one('[data-pv="board"]');
      res.viewMenu = { opened: !one('#viewPop').hidden, optionAllowed: board ? SNAPSHOT_GUARD.open(board) : null, chain: board ? (function () { var c = [], n = board; while (n && n !== document.body) { c.push(n.tagName.toLowerCase() + (n.id ? '#' + n.id : '') + (n.className && typeof n.className === 'string' ? '.' + n.className.split(' ')[0] : '')); n = n.parentElement; } return c.join(' < '); })() : null, btnAllowed: SNAPSHOT_GUARD.open(vb), mode: typeof pMode !== 'undefined' ? pMode : null };
      if (board) { await click(board); res.board = { cards: all('#pboard [data-id]').length, shown: !one('#pboard').hidden, mode: typeof pMode !== 'undefined' ? pMode : null }; out.dead.board = deadControls(); }
      await click(one('#ptb .tbw > .dBtn')); var gantt = one('[data-pv="gantt"]'); if (gantt) { await click(gantt); res.gantt = { shown: !one('#pgantt').hidden, bars: all('#pgantt [data-id]').length }; out.dead.gantt = deadControls(); }
      await click(one('#ptb .tbw > .dBtn')); var table = one('[data-pv="table"]'); if (table) await click(table);
      res.backToTable = !one('#ptable').hidden && typeof pMode !== 'undefined' && pMode === 'table';
      await click(one('#tbSearchBtn')); var si = one('#tbSearch'); si.value = 'zzzz-no-match'; si.dispatchEvent(new Event('input', { bubbles: true })); await wait(200);
      res.searchHides = all('#ptable .mrow').length === 0; si.value = ''; si.dispatchEvent(new Event('input', { bubbles: true })); await wait(200);
      out.dead.tasks = deadControls();
      return res;
    });

    await step('notes', async function () {
      await go('notes'); await wait(600);
      var rows = all('.nb-row'), res = { rows: rows.length };
      var page = all('a.nb-rl').filter(function (r) { return /brief/i.test(r.textContent); })[0] || all('a.nb-rl')[0];
      if (page) {
        await click(page); await wait(900);
        var pm = one('.ProseMirror'), title = one('.nb-title');
        res.page = { editor: !!pm, editable: pm && pm.getAttribute('contenteditable'), text: pm ? pm.textContent.trim().slice(0, 40) : '', titleReadonly: title && title.readOnly, pics: picsOk(one('.nb-editor')) };
        res.decisions = all('.cmp-log li').length;
      }
      out.dead.notes = deadControls();
      return res;
    });

    /* click everything, in every tab and view, choosing menu options and typing into fields: nothing may change */
    async function fuzz(tab, prep) {
      await go(tab); if (prep) await prep();
      var before = data(), blocked0 = (window.__blocked || []).length, clicked = 0, seen = new Set(), moved = [];
      for (var pass = 0; pass < 3; pass++) {
        var els = all('#v-campaigns button, #v-campaigns [data-ed], #v-campaigns [tabindex], #v-campaigns a[href], #v-campaigns summary, #v-campaigns .opt, .thread button, .thread a, .dpop button, .nb button, .nb [data-note], .nb-row');
        for (var i = 0; i < els.length && clicked < 500; i++) {
          var e = els[i]; if (!e.isConnected || seen.has(e)) continue; seen.add(e);
          if (e.closest('[data-tab]') && tab !== 'overview') { /* tabs are walked above */ }
          clicked++; var d = desc(e);
          try { e.click(); e.dispatchEvent(new MouseEvent('dblclick', { bubbles: true })); } catch (x) { }
          await wait(25);
          var ae = document.activeElement;
          if (ae && (ae.tagName === 'INPUT' || ae.tagName === 'TEXTAREA' || ae.isContentEditable) && ae.id !== 'tbSearch') {
            try { if (ae.isContentEditable) ae.textContent = 'EDITED'; else ae.value = 'EDITED'; ae.dispatchEvent(new Event('input', { bubbles: true })); ae.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true })); ae.dispatchEvent(new Event('change', { bubbles: true })); } catch (x) { }
          }
          var opts = all('.opt, [role=option], .dpop button').filter(function (o) { return shown(o) && !o.closest('[data-tab]'); });
          if (opts.length) { try { opts[Math.min(1, opts.length - 1)].click(); } catch (x) { } await wait(25); }
          document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
          var now = data(); if (now !== before) { moved.push(d); before = now; }
          if (location.hash.indexOf(HOME) !== 0) { moved.push('NAV ' + location.hash + ' via ' + d); location.hash = HOME + (tab ? '/' + tab : ''); await wait(300); }
          else if (location.hash.split('/')[2] !== (tab || undefined) && !(tab === '' && !location.hash.split('/')[2])) { location.hash = HOME + (tab ? '/' + tab : ''); await wait(300); }
        }
      }
      return { clicked: clicked, changedData: moved, writesAttempted: (window.__blocked || []).length - blocked0 };
    }
    await step('fuzzOverview', function () { return fuzz('', null); });
    await step('fuzzTasks', function () { return fuzz('tasks', expandAll); });
    await step('fuzzBoard', function () { return fuzz('tasks', async function () { await click(one('#ptb .tbw > .dBtn')); var b = one('[data-pv="board"]'); if (b) await click(b); }); });
    await step('fuzzGantt', function () { return fuzz('tasks', async function () { await click(one('#ptb .tbw > .dBtn')); var b = one('[data-pv="gantt"]'); if (b) await click(b); }); });
    await step('fuzzNotes', function () { return fuzz('notes', async function () { var p = all('.nb-row[data-note]')[0]; if (p) await click(p); await wait(500); }); });

    out.errors = (window.__errors || []).slice(0, 12); out.blocked = (window.__blocked || []).slice(0, 12); out.unhandled = (window.__unhandled || []).slice(0, 12);
    var pre = document.createElement('pre'); pre.id = 'selftest'; pre.textContent = JSON.stringify(out); document.body.appendChild(pre);
  }
  run().catch(function (e) { var pre = document.createElement('pre'); pre.id = 'selftest'; pre.textContent = JSON.stringify({ crashed: String(e && e.stack || e), errors: window.__errors }); document.body.appendChild(pre); });
})();
