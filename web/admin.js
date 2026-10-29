/* Admin menu (bottom of the sidebar) and its pages: Usage (#admin/usage, drawn by usage.js) and the Changelog
   (#admin/changelog), plus Settings (#admin/settings, settings.js). Injected by build_web.py after campaigns.js. Reads /api/changelog, which comes from CHANGELOG.md.
   Each page is a `.adm-page[data-page]` inside #v-admin; onRoute shows the one the address names and fires
   `admin:page` (detail = its name). Another script adds a page by appending its own `.adm-page` and calling
   window.__admin.route(). Classes all start `adm-`. Later this menu grows into the user section (#me/...). */
(function () {
  'use strict';
  var ADM = { data: null, loading: null, q: '', type: 'all', pick: null, open: {}, shut: {}, all: false };
  var MENU = [['Usage', '#admin/usage', 'report'], ['Settings', '#admin/settings', 'sliders'], ['Changelog', '#admin/changelog', 'clock']];
  var MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DAYS = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];

  function h(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function ic(id) { return '<svg class="ic" aria-hidden="true"><use href="#i-' + id + '"/></svg>'; }
  function day(s) { var p = s.split('-'); return new Date(+p[0], +p[1] - 1, +p[2]); }
  function short(s) { var d = day(s); return MONTHS[d.getMonth()] + ' ' + d.getDate() + ', ' + d.getFullYear(); }
  function long(s) { var d = day(s); return DAYS[d.getDay()] + ', ' + MONTHS[d.getMonth()] + ' ' + d.getDate(); }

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
      MENU.map(function (m) { return '<a role="menuitem" tabindex="-1" href="' + m[1] + '">' + ic(m[2]) + '<span>' + h(m[0]) + '</span></a>'; }).join('') + '</div>';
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

  /* ---------------------------------------------------------------- the Changelog page
     A year of releases as a day grid (click a day to see just it), then search, a type switch and
     collapse-all over the list. The shell is drawn once so the search box keeps focus; paint() redraws
     the grid and the list. Days start open, releases start folded to one line. */
  var view;
  var TYPES = [['all', 'All'], ['milestone', 'Milestones'], ['feature', 'Features'], ['fix', 'Fixes']];
  function mountView() {
    if (document.getElementById('v-admin')) return;
    view = document.createElement('section');
    view.className = 'view'; view.id = 'v-admin'; view.setAttribute('data-view', 'admin'); view.setAttribute('aria-label', 'Admin');
    view.innerHTML = '<div class="adm-page" data-page="changelog"><div class="vhead"><div><h1>Changelog</h1></div><span class="adm-v"></span></div><div class="adm-body"></div></div>';
    document.getElementById('main').appendChild(view);
    view.addEventListener('click', function (e) {
      var t = e.target.closest('[data-adm]'); if (!t) return;
      var act = t.getAttribute('data-adm'), val = t.getAttribute('data-v');
      if (act === 'retry') return load();
      if (act === 'type') { ADM.type = val; ADM.pick = null; }
      else if (act === 'day') { ADM.pick = ADM.pick === val ? null : val; ADM.type = 'all'; ADM.q = ''; searchBox().value = ''; }
      else if (act === 'unpick') ADM.pick = null;
      else if (act === 'rel') ADM.open[val] = !isOpen(val);
      else if (act === 'group') ADM.shut[val] = !ADM.shut[val];
      else if (act === 'all') { ADM.all = !anyOpen(); ADM.open = {}; ADM.shut = {}; }
      paint();
    });
    view.addEventListener('input', function (e) {
      if (!e.target.matches('.adm-search input')) return;
      ADM.q = e.target.value; ADM.pick = null; paint();
    });
  }

  function load() {
    if (ADM.loading) return ADM.loading;
    if (!ADM.data) body().innerHTML = '<p class="adm-note" role="status">Loading…</p>';
    ADM.loading = fetch('/api/changelog', { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) { ADM.data = d; render(); })
      .catch(function () {
        if (!ADM.data) body().innerHTML = '<div class="adm-err" role="alert"><b>Couldn’t load the changelog.</b><p>Is the dashboard server running?</p><button class="btn" data-adm="retry">Try again</button></div>';
      })
      .then(function () { ADM.loading = null; });
    return ADM.loading;
  }
  function body() { return view.querySelector('.adm-body'); }
  function searchBox() { return view.querySelector('.adm-search input'); }
  function rels() { return (ADM.data && ADM.data.releases) || []; }
  function kindOf(r) { return r.milestone ? 'milestone' : (+r.version.split('.')[2] ? 'fix' : 'feature'); }
  function isOpen(v) { return ADM.open[v] !== undefined ? ADM.open[v] : ADM.all; }
  function anyOpen() { return rels().some(function (r) { return isOpen(r.version); }); }

  function render() {                                   // the shell; paint() fills it
    var d = ADM.data, out = '';
    view.querySelector('.adm-v').textContent = d.running ? 'v' + d.running.version : '';
    if (d.error) out += '<div class="adm-err" role="alert"><b>CHANGELOG.md has a problem.</b><p>' + h(d.error) + '</p></div>';
    if (d.restart_needed)
      out += '<div class="adm-restart" role="status">' + ic('alert') + '<p><b>v' + h(d.latest) + ' is ready.</b> Restart the app to load it: run stop.bat, then start-hidden.bat.</p></div>';
    out += '<section class="adm-cal" aria-label="Releases per day"><h2></h2><div class="adm-grid-wrap"></div>' +
      '<div class="adm-scale" aria-hidden="true"><span>Less</span><i></i><i class="l1"></i><i class="l2"></i><i class="l3"></i><i class="l4"></i><span>More</span></div></section>';
    out += '<div class="adm-bar"><label class="adm-search">' + ic('search') +
      '<input type="search" placeholder="Search" aria-label="Search releases" value="' + h(ADM.q) + '"></label>' +
      '<div class="adm-seg" role="group" aria-label="Show">' + TYPES.map(function (t) {
        return '<button data-adm="type" data-v="' + t[0] + '">' + t[1] + '</button>';
      }).join('') + '</div><span class="adm-pick"></span>' +
      '<button class="adm-all" data-adm="all"></button></div>';
    out += '<div class="adm-list"></div>';
    body().innerHTML = out;
    paint();
  }

  function paint() {
    var rel = rels(), q = ADM.q.trim().toLowerCase();
    var has = function (t) { return !!t && t.toLowerCase().indexOf(q) >= 0; };
    var matches = function (r) { return has(r.title) || has(r.summary) || r.sections.some(function (s) { return s.items.some(has); }); };
    var shown = rel.filter(function (r) {
      return (ADM.type === 'all' || kindOf(r) === ADM.type) && (!ADM.pick || r.date === ADM.pick) && (!q || matches(r));
    });

    view.querySelector('.adm-cal h2').textContent = rel.length + (rel.length === 1 ? ' release' : ' releases') + ' in the last year';
    var wrap = view.querySelector('.adm-grid-wrap');
    wrap.innerHTML = grid(rel);
    wrap.scrollLeft = wrap.scrollWidth;                 // narrow screens scroll it: start on this week
    [].forEach.call(view.querySelectorAll('.adm-seg button'), function (b) {
      b.setAttribute('aria-pressed', String(b.getAttribute('data-v') === ADM.type));
    });
    view.querySelector('.adm-pick').innerHTML = ADM.pick ? '<span class="adm-chip">' + h(short(ADM.pick).replace(/, \d{4}$/, '')) +
      '<button data-adm="unpick" aria-label="Show every day">' + ic('x') + '</button></span>' : '';
    var all = view.querySelector('.adm-all'), open = anyOpen(), lbl = open ? 'Collapse all' : 'Expand all';
    all.setAttribute('aria-label', lbl); all.title = lbl;
    all.innerHTML = '<svg class="ic" aria-hidden="true" viewBox="0 0 24 24"><path d="' + (open ? 'm7 20 5-5 5 5M7 4l5 5 5-5' : 'm7 15 5 5 5-5M7 9l5-5 5 5') + '"/></svg>';

    var out = '', lastKey = null;
    shown.forEach(function (r) {
      var key = (r.approx ? '~' : '') + r.date;
      if (key !== lastKey) {
        if (lastKey !== null) out += '</div></section>';
        var n = shown.filter(function (x) { return (x.approx ? '~' : '') + x.date === key; }).length;
        var gOpen = !!q || !!ADM.pick || !ADM.shut[key];
        out += '<section class="adm-day' + (gOpen ? '' : ' shut') + '"><button class="adm-day-h" data-adm="group" data-v="' + key + '" aria-expanded="' + gOpen + '">' +
          '<svg class="ic adm-dchev" aria-hidden="true"><use href="#i-chev"/></svg><h2>' + (r.approx ? '~' + h(short(r.date).replace(/, \d{4}$/, '')) : h(long(r.date))) +
          '</h2><small>' + n + '</small></button><div class="adm-rels"' + (gOpen ? '' : ' hidden') + '>';
        lastKey = key;
      }
      var k = kindOf(r), rOpen = !!q || isOpen(r.version);
      out += '<article class="adm-rel ' + k + (rOpen ? ' open' : '') + '" aria-label="Version ' + h(r.version) + '">' +
        '<button class="adm-rel-h" data-adm="rel" data-v="' + h(r.version) + '" aria-expanded="' + rOpen + '">' +
        '<span class="adm-pip" aria-hidden="true"></span><span class="adm-ver">v' + h(r.version) + '</span>' +
        '<span class="adm-ttl">' + h(r.title) + '</span>' +
        '<span class="adm-add">' + (r.added != null ? '+' + r.added.toLocaleString() : '') + '</span></button>';
      if (rOpen) {
        var whole = !q || has(r.title) || has(r.summary);
        out += '<div class="adm-rel-b">' + (r.summary ? '<p class="adm-sum">' + mark(r.summary, q) + '</p>' : '') +
          r.sections.map(function (s) {
            var items = whole ? s.items : s.items.filter(has);
            return items.length ? '<div class="adm-sec"><h4>' + h(s.kind) + '</h4><ul>' +
              items.map(function (i) { return '<li>' + mark(i, q) + '</li>'; }).join('') + '</ul></div>' : '';
          }).join('') + '</div>';
      }
      out += '</article>';
    });
    if (lastKey !== null) out += '</div></section>';
    if (!shown.length && rel.length) out = '<p class="adm-note">No matches.</p>';
    view.querySelector('.adm-list').innerHTML = out;
  }

  function mark(text, q) {                              // escape, then highlight every match of q
    if (!q) return h(text);
    var low = text.toLowerCase(), out = '', i = 0, j;
    while ((j = low.indexOf(q, i)) >= 0) { out += h(text.slice(i, j)) + '<mark>' + h(text.slice(j, j + q.length)) + '</mark>'; i = j + q.length; }
    return out + h(text.slice(i));
  }

  function iso(d) { return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2); }
  function grid(rel) {                                  // 53 week columns ending this week, Sunday on top
    var per = {}, max = 1;
    rel.forEach(function (r) { per[r.date] = (per[r.date] || 0) + 1; max = Math.max(max, per[r.date]); });
    var today = new Date(); today.setHours(0, 0, 0, 0);
    var d = new Date(today); d.setDate(d.getDate() - d.getDay() - 52 * 7);
    var months = '', weeks = '';
    for (var w = 0; w < 53; w++) {
      var col = '', label = '';
      for (var i = 0; i < 7; i++) {
        var k = iso(d), n = per[k] || 0;
        if (i === 0 && w > 0 && d.getDate() <= 7) label = MONTHS[d.getMonth()];
        if (d > today) col += '<i class="adm-c out"></i>';
        else {
          var tip = (n ? n + (n === 1 ? ' release' : ' releases') : 'No releases') + ' on ' + short(k).replace(/, \d{4}$/, '');
          var cls = 'adm-c' + (n ? ' l' + Math.max(1, Math.ceil(n / max * 4)) : '') + (ADM.pick === k ? ' on' : '');
          col += n ? '<button class="' + cls + '" data-adm="day" data-v="' + k + '" title="' + tip + '" aria-label="' + tip + '" aria-pressed="' + (ADM.pick === k) + '"></button>'
            : '<i class="' + cls + '" title="' + tip + '"></i>';
        }
        d.setDate(d.getDate() + 1);
      }
      months += '<span>' + label + '</span>';
      weeks += '<div class="adm-wk">' + col + '</div>';
    }
    return '<div class="adm-grid"><span></span><div class="adm-months" aria-hidden="true">' + months + '</div>' +
      '<div class="adm-wdays" aria-hidden="true"><span></span><span>Mon</span><span></span><span>Wed</span><span></span><span>Fri</span><span></span></div>' +
      '<div class="adm-weeks">' + weeks + '</div></div>';
  }
  /* ---------------------------------------------------------------- routing and search */
  function onRoute() {
    var hash = location.hash || '', on = /^#admin(\/|$)/.test(hash);
    if (btn) btn.classList.toggle('is-on', on);
    if (!on) return;
    if (hash === '#admin' || hash === '#admin/') { location.replace('#admin/usage'); return; }
    var page = hash.split('/')[1], pages = [].slice.call(view.querySelectorAll('.adm-page'));
    if (!pages.some(function (p) { return p.dataset.page === page; })) page = 'changelog';   // a page whose script hasn't loaded yet
    pages.forEach(function (p) { p.hidden = p.dataset.page !== page; });
    if (page === 'changelog') load();
    document.dispatchEvent(new CustomEvent('admin:page', { detail: page }));
  }

  function hookSearch() {
    if (typeof window.searchIndex !== 'function' || window.searchIndex.admHooked) return;
    var base = window.searchIndex;
    window.searchIndex = function () {
      var idx = base.apply(this, arguments);
      idx.push(['Usage', '#admin/usage', 'Page'], ['Settings', '#admin/settings', 'Page'], ['Changelog', '#admin/changelog', 'Page']);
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
  ADM.route = onRoute;
})();
