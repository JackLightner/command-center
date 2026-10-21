/* Admin menu (bottom of the sidebar) and its pages, starting with the Changelog (#admin/changelog).
   Injected by build_web.py after campaigns.js. Reads /api/changelog, which comes from CHANGELOG.md.
   Classes all start `adm-`. Later this menu grows into the user section (#me/...). */
(function () {
  'use strict';
  var ADM = { data: null, filter: 'all', loading: null };
  var MENU = [['Changelog', '#admin/changelog']];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

  function h(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function ic(id) { return '<svg class="ic" aria-hidden="true"><use href="#i-' + id + '"/></svg>'; }
  function day(s) { var p = s.split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function short(s) { var d = day(s); return MONTHS[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear(); }
  function long(s) { var d = day(s); return DAYS[d.getDay()] + ', ' + MONTHS[d.getMonth()] + ' ' + d.getDate(); }
  function clock(s) {                                   // "2026-10-21 09:30:12" -> "9:30 AM" today, else the date too
    var m = /^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})/.exec(s || ''); if (!m) return '';
    var hr = +m[2], t = ((hr + 11) % 12 + 1) + ':' + m[3] + (hr < 12 ? ' AM' : ' PM');
    var now = new Date(), today = now.getFullYear() + '-' + ('0' + (now.getMonth() + 1)).slice(-2) + '-' + ('0' + now.getDate()).slice(-2);
    return m[1] === today ? t : short(m[1]) + ', ' + t;
  }
  function daysBetween(a, b) { return Math.round((day(b) - day(a)) / 864e5) + 1; }

  /* ---------------------------------------------------------------- sidebar footer and menu */
  var foot, btn, menu;
  function mountMenu() {
    var rail = document.querySelector('.rail');
    if (!rail || rail.querySelector('.adm-foot')) return;
    foot = document.createElement('div');
    foot.className = 'adm-foot';
    foot.innerHTML = '<button class="adm-btn" id="admBtn" aria-haspopup="menu" aria-expanded="false" aria-controls="admMenu">' +
      ic('user') + '<span>Admin</span>' + '<svg class="ic adm-chev" aria-hidden="true"><use href="#i-chev"/></svg></button>' +
      '<div class="adm-menu" id="admMenu" role="menu" aria-label="Admin" hidden>' +
      MENU.map(function (m) { return '<a role="menuitem" tabindex="-1" href="' + m[1] + '">' + h(m[0]) + '</a>'; }).join('') + '</div>';
    rail.appendChild(foot);
    btn = foot.querySelector('#admBtn'); menu = foot.querySelector('#admMenu');
    btn.addEventListener('click', function () { menu.hidden ? openMenu(false) : closeMenu(false); });
    btn.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); openMenu(true); }
    });
    menu.addEventListener('keydown', function (e) {
      var items = [].slice.call(menu.querySelectorAll('[role=menuitem]')), i = items.indexOf(document.activeElement);
      if (e.key === 'Escape') { e.preventDefault(); closeMenu(true); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); items[(i + 1) % items.length].focus(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); items[(i - 1 + items.length) % items.length].focus(); }
      else if (e.key === 'Tab') closeMenu(false);
    });
    menu.addEventListener('click', function (e) { if (e.target.closest('a')) closeMenu(false); });
    document.addEventListener('click', function (e) { if (!menu.hidden && !foot.contains(e.target)) closeMenu(false); });
  }
  function openMenu(focusFirst) {
    menu.hidden = false; btn.setAttribute('aria-expanded', 'true');
    if (focusFirst) menu.querySelector('[role=menuitem]').focus();
  }
  function closeMenu(refocus) {
    menu.hidden = true; btn.setAttribute('aria-expanded', 'false');
    if (refocus) btn.focus();
  }

  /* ---------------------------------------------------------------- the Changelog page */
  var view;
  function mountView() {
    if (document.getElementById('v-admin')) return;
    view = document.createElement('section');
    view.className = 'view'; view.id = 'v-admin'; view.setAttribute('data-view', 'admin'); view.setAttribute('aria-label', 'Admin');
    view.innerHTML = '<div class="vhead"><div><h1>Changelog</h1><p>How Command Center has grown, version by version.</p></div></div><div class="adm-body"></div>';
    document.getElementById('main').appendChild(view);
    view.addEventListener('click', function (e) {
      var f = e.target.closest('[data-adm-filter]');
      if (f) { ADM.filter = f.getAttribute('data-adm-filter'); render(); }
      var r = e.target.closest('[data-adm-retry]');
      if (r) load();
    });
  }

  function load() {
    if (ADM.loading) return ADM.loading;
    if (!ADM.data) body().innerHTML = '<p class="adm-note" role="status">Loading the changelog…</p>';
    ADM.loading = fetch('/api/changelog', { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) { ADM.data = d; render(); })
      .catch(function () {
        if (!ADM.data) body().innerHTML = '<div class="adm-err" role="alert"><b>Couldn’t load the changelog.</b><p>Is the dashboard server running?</p><button class="btn" data-adm-retry>Try again</button></div>';
      })
      .then(function () { ADM.loading = null; });
    return ADM.loading;
  }
  function body() { return view.querySelector('.adm-body'); }

  function render() {
    var d = ADM.data; if (!d) return;
    var rel = d.releases || [], ms = rel.filter(function (r) { return r.milestone; });
    var shown = ADM.filter === 'milestones' ? ms : rel, out = '';
    if (d.error) out += '<div class="adm-err" role="alert"><b>CHANGELOG.md has a problem.</b><p>' + h(d.error) + '</p></div>';
    if (d.running) {
      out += '<div class="adm-now"><div class="adm-now-v"><small>Running now</small><b>v' + h(d.running.version) + '</b>' +
        '<span>Released ' + h(short(d.running.date)) + '</span></div><dl class="adm-facts">' +
        '<div><dt>Started</dt><dd>' + h(clock(d.started_at)) + '</dd></div>' +
        '<div><dt>Database</dt><dd>Schema v' + h(d.schema_version) + '</dd></div>' +
        (d.first_date ? '<div><dt>Since ' + h(short(d.first_date).replace(/, \d{4}$/, '')) + '</dt><dd>' + rel.length + ' releases in ' + daysBetween(d.first_date, rel[0].date) + ' days</dd></div>' : '') +
        '</dl></div>';
      if (d.restart_needed)
        out += '<div class="adm-restart" role="status">' + ic('alert') + '<p><b>v' + h(d.latest) + ' is ready.</b> Restart the app to load it: run stop.bat, then start-hidden.bat.</p></div>';
    }
    out += '<div class="adm-seg" role="group" aria-label="Show">' +
      seg('all', 'All releases', rel.length) + seg('milestones', 'Milestones', ms.length) + '</div>';
    out += '<ol class="adm-tl">';
    var lastDay = null;
    shown.forEach(function (r) {
      var dayKey = (r.approx ? '~' : '') + r.date;
      if (dayKey !== lastDay) {
        out += '<li class="adm-day"><h2>' + (r.approx ? 'Around ' + h(short(r.date).replace(/, \d{4}$/, '')) : h(long(r.date))) + '</h2></li>';
        lastDay = dayKey;
      }
      var running = d.running && r.version === d.running.version;
      out += '<li class="adm-rel' + (r.milestone ? ' is-ms' : '') + '"><article aria-label="Version ' + h(r.version) + '">' +
        '<header><span class="adm-ver">v' + h(r.version) + '</span>' +
        (r.milestone ? '<span class="adm-tag ms">Milestone</span>' : '') +
        (running ? '<span class="adm-tag">Running</span>' : '') +
        (d.restart_needed && r.version === d.latest ? '<span class="adm-tag new">Needs a restart</span>' : '') +
        '<h3>' + h(r.title) + '</h3></header>' +
        (r.summary ? '<p class="adm-sum">' + h(r.summary) + '</p>' : '') +
        r.sections.map(function (s) {
          return '<div class="adm-sec"><h4>' + h(s.kind) + '</h4><ul>' + s.items.map(function (i) { return '<li>' + h(i) + '</li>'; }).join('') + '</ul></div>';
        }).join('') + '</article></li>';
    });
    out += '</ol>';
    if (rel.some(function (r) { return r.approx; })) out += '<p class="adm-note">“Around” dates are approximate, pieced together from the build chats.</p>';
    body().innerHTML = out;
  }
  function seg(key, label, n) {
    return '<button aria-pressed="' + (ADM.filter === key) + '" data-adm-filter="' + key + '">' + h(label) + '<small>' + n + '</small></button>';
  }

  /* ---------------------------------------------------------------- routing and search */
  function onRoute() {
    var hash = location.hash || '', on = /^#admin(\/|$)/.test(hash);
    if (btn) btn.classList.toggle('is-on', on);
    if (!on) return;
    if (hash === '#admin' || hash === '#admin/') { location.replace('#admin/changelog'); return; }
    load();
  }

  function hookSearch() {
    if (typeof window.searchIndex !== 'function' || window.searchIndex.admHooked) return;
    var base = window.searchIndex;
    window.searchIndex = function () {
      var idx = base.apply(this, arguments);
      idx.push(['Changelog', '#admin/changelog', 'Page']);
      return idx;
    };
    window.searchIndex.admHooked = true;
  }

  mountMenu();
  mountView();
  hookSearch();
  window.addEventListener('hashchange', onRoute);
  if (/^#admin/.test(location.hash) && typeof route === 'function') route();   // the mockup routed before this view existed
  onRoute();
  window.__admin = ADM;
})();
