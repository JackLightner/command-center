/* Admin › Settings (#admin/settings). Injected by build_web.py after usage.js; it adds its own `.adm-page[data-page="settings"]`
   to #v-admin. Today it holds one section: how often finishing the day ends with a rare liftoff ending instead of the
   normal takeoff (missile, kaiju, UFO abduction), as a percent each; the normal takeoff gets what is left.
   The numbers are the `liftoff_chances` setting: GET /api/liftoff/chances, PUT /api/settings/liftoff_chances (null = defaults).
   Each Preview plays that ending with liftoff.js. Classes all start st-. */
(function () {
  'use strict';
  var view = document.getElementById('v-admin'), L = window.__live;
  if (!view || !window.__admin || !L) { console.error('settings.js: Admin view not found; Settings left out.'); return; }

  var ENDS = [['missile', 'Missile'], ['kaiju', 'Kaiju'], ['ufo', 'UFO abduction']];
  var ST = { cur: null, def: null, saveT: null, loading: false };

  var page = document.createElement('div');
  page.className = 'adm-page st-page'; page.dataset.page = 'settings'; page.hidden = true;
  page.innerHTML = '<div class="vhead"><div><h1>Settings</h1></div></div><div class="st-body">' +
    '<section class="st-card" aria-labelledby="stLoH"><h2 id="stLoH">Liftoff</h2><p class="st-sub">Chance of each ending when you finish the day</p>' +
    '<div class="st-rows" role="group" aria-labelledby="stLoH">' +
    ENDS.map(function (e) {
      return '<div class="st-row"><label for="stLo-' + e[0] + '">' + e[1] + '</label>' +
        '<span class="st-num"><input id="stLo-' + e[0] + '" type="number" inputmode="numeric" min="0" max="100" step="1" data-end="' + e[0] + '"><span aria-hidden="true">%</span></span>' +
        '<button class="btn ghost sm" data-st="preview" data-end="' + e[0] + '" aria-label="Preview the ' + e[1] + ' ending">Preview</button></div>';
    }).join('') +
    '<div class="st-row st-normal"><span>Normal takeoff</span><span class="st-num"><b id="stNormal">–</b><span aria-hidden="true">%</span></span>' +
    '<button class="btn ghost sm" data-st="preview" data-end="normal" aria-label="Preview the normal takeoff">Preview</button></div></div>' +
    '<div class="st-foot"><button class="btn ghost sm" data-st="reset" id="stReset">Reset</button><span class="st-saved" id="stSaved" aria-live="polite"></span></div>' +
    '<p class="st-err" id="stErr" role="alert" hidden></p></section></div>';
  view.appendChild(page);

  function $(sel) { return page.querySelector(sel); }
  function setErr(msg) { var e = $('#stErr'); e.hidden = !msg; e.textContent = msg || ''; }
  function setSaved(msg) { $('#stSaved').textContent = msg || ''; }

  function values() {                                                  // each box as a whole number 0-100, or null while it isn't one
    var out = {}, ok = true;
    ENDS.forEach(function (e) {
      var raw = $('#stLo-' + e[0]).value.trim(), n = Number(raw);
      if (raw === '' || !isFinite(n) || n !== Math.floor(n) || n < 0 || n > 100) ok = false; else out[e[0]] = n;
    });
    return ok ? out : null;
  }
  function recompute() {
    var v = values(), total = 0;
    if (!v) { setErr('Each chance is a whole number from 0 to 100.'); $('#stNormal').textContent = '–'; return null; }
    ENDS.forEach(function (e) { total += v[e[0]]; });
    $('#stNormal').textContent = Math.max(0, 100 - total);
    if (total > 100) { setErr('The three add up to ' + total + '%; they can\'t go over 100%.'); return null; }
    setErr(''); return v;
  }
  function fill() {
    if (!ST.cur) return;
    ENDS.forEach(function (e) { $('#stLo-' + e[0]).value = ST.cur[e[0]]; });
    var d = ST.def || {};
    $('#stReset').textContent = 'Reset to ' + ENDS.map(function (e) { return d[e[0]]; }).join(' / ') + '%';
    recompute();
  }
  function load() {
    if (ST.loading) return;
    ST.loading = true;
    L.api('GET', '/liftoff/chances').then(function (d) { ST.cur = d.chances; ST.def = d.defaults; fill(); setSaved(''); },
      function (e) { setErr(e && e.network ? "Can't reach the app right now." : ((e && e.message) || "Couldn't load the settings.")); })
      .then(function () { ST.loading = false; });
  }
  function save() {
    var v = recompute(); if (!v) return;
    setSaved('');
    L.api('PUT', '/settings/liftoff_chances', { value: v }).then(function () { ST.cur = v; setSaved('Saved'); },
      function (e) { setErr(e && e.network ? "Can't reach the app right now. Your change isn't saved yet." : ((e && e.message) || "Couldn't save that.")); });
  }

  page.addEventListener('input', function (e) {
    if (!e.target.matches('input[data-end]')) return;
    clearTimeout(ST.saveT); setSaved('');
    if (recompute()) ST.saveT = setTimeout(save, 600);
  });
  page.addEventListener('click', function (e) {
    var b = e.target.closest('[data-st]'); if (!b) return;
    if (b.dataset.st === 'reset') {
      clearTimeout(ST.saveT);
      L.api('PUT', '/settings/liftoff_chances', { value: null }).then(function () { return L.api('GET', '/liftoff/chances'); })
        .then(function (d) { ST.cur = d.chances; ST.def = d.defaults; fill(); setSaved('Saved'); },
          function (er) { setErr((er && er.message) || "Couldn't reset."); });
    } else if (b.dataset.st === 'preview' && window.__liftoff) {
      var d = new Date(), t = ((d.getHours() + 11) % 12 + 1) + ':' + ('0' + d.getMinutes()).slice(-2) + ' ' + (d.getHours() < 12 ? 'AM' : 'PM');
      window.__liftoff.play({
        fate: b.dataset.end, cta: false, bar: page.querySelector('.vhead'), label: 'Tomorrow', time: t,
        rows: [{ title: 'Preview: your top 3 would be listed here', status: 'Planned' }],
        onClose: function () { b.focus(); }
      });
    }
  });
  document.addEventListener('admin:page', function (e) { if (e.detail === 'settings') load(); });
  window.addEventListener('focus', function () { if (!page.hidden && !ST.saveT) load(); });

  window.__admin.route();                                              // the address may already name this page
  window.__settings = { load: load };
})();
