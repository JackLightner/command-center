/* Collapsible panels (web/collapse.css): the main sidebar shrinks to an icon strip, the Notebook's Pages panel hides.
   Saved in the browser: cc.rail, and cc.pages.page / cc.pages.board (a board opens with Pages hidden unless you
   opened it there). Ctrl+\ toggles both; hovering the strip, or the left edge of the page, slides a panel over. */
(function () {
  'use strict';
  var root = document.documentElement;
  var KEY = { rail: 'cc.rail', page: 'cc.pages.page', board: 'cc.pages.board' };
  var ICON = '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="4.5" width="17" height="15" rx="2.5"/><path d="M9.5 4.5v15"/></svg>';

  function get(k, dflt) { try { var v = localStorage.getItem(k); return v === null ? dflt : v === '1'; } catch (e) { return dflt; } }
  function put(k, on) { try { localStorage.setItem(k, on ? '1' : '0'); } catch (e) { /* private window: stays for this visit only */ } }

  var railOff = get(KEY.rail, false);
  var pagesOff = { page: get(KEY.page, false), board: get(KEY.board, true) };
  var kind = 'page';

  function apply() {
    root.classList.toggle('col-rail-off', railOff);
    root.classList.toggle('col-pages-off', pagesOff[kind]);
    var rail = document.querySelector('.rail');
    root.style.setProperty('--col-rail-w', (railOff ? 64 : 252) + 'px');
    if (rail && !railOff) rail.classList.remove('col-peek');
    var side = document.querySelector('.nb-side');
    if (side && !pagesOff[kind]) side.classList.remove('col-peek');
    ensure();
    document.querySelectorAll('.col-tog').forEach(label);
    edgeState();
  }

  function label(b) {
    var isRail = b.dataset.col === 'rail';
    var off = isRail ? railOff : pagesOff[kind];
    var what = isRail ? 'sidebar' : 'pages panel';
    b.title = (off ? 'Show ' : 'Hide ') + what + '  (Ctrl+\\)';
    b.setAttribute('aria-label', (off ? 'Show ' : 'Hide ') + what);
    b.setAttribute('aria-expanded', String(!off));
  }

  function toggle(which) {
    if (which === 'rail') { railOff = !railOff; put(KEY.rail, railOff); }
    else { pagesOff[kind] = !pagesOff[kind]; put(KEY[kind], pagesOff[kind]); }
    apply();
  }

  function button(which) {
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'col-tog'; b.dataset.col = which; b.innerHTML = ICON;
    b.addEventListener('click', function () { toggle(which); });
    label(b);
    return b;
  }

  // The notebook bar is redrawn on every page change, so put the toggle back whenever it is missing.
  function ensure() {
    var brand = document.querySelector('.rail .brand');
    if (brand && !brand.querySelector('.col-tog')) brand.appendChild(button('rail'));
    var sd = document.querySelector('.nb-side');                         // hide button lives on the panel it closes
    if (sd && !sd.querySelector('.col-tog')) sd.insertBefore(button('pages'), sd.firstChild);
    var bar = document.querySelector('.nb-bar');                         // the bar's button only brings a hidden panel back
    var bt = bar && bar.querySelector('.col-tog');
    if (bar && pagesOff[kind] && !bt) bar.insertBefore(button('pages'), bar.firstChild);
    else if (bt && !pagesOff[kind]) bt.remove();
    var k = document.querySelector('.nb-main .bd-title, .nb-main .bd-chip, .nb-main .bd-host') ? 'board' : 'page';
    if (k !== kind) { kind = k; apply(); }
    var side = document.querySelector('.nb-side');
    if (side && !document.querySelector('.col-edge')) {
      var e = document.createElement('div'); e.className = 'col-edge'; document.body.appendChild(e);
      e.addEventListener('mouseenter', function () { peek(side, true, 120); });
      side.addEventListener('mouseleave', function () { peek(side, false, 300); });
      side.addEventListener('mouseenter', function () { clearTimeout(side._t); });
    }
  }

  function edgeState() {
    var e = document.querySelector('.col-edge');
    var inNb = !!document.querySelector('#v-notebook.is-active');
    if (e) e.classList.toggle('col-on', inNb && pagesOff[kind]);
  }

  function peek(el, on, delay) {
    clearTimeout(el._t);
    el._t = setTimeout(function () {
      el.classList.toggle('col-peek', on);
      if (on && el.classList.contains('nb-side')) {                      // the pages list wins over the sidebar's own peek
        var rail = document.querySelector('.rail'); if (rail) { clearTimeout(rail._t); rail.classList.remove('col-peek'); }
      }
    }, delay);
  }

  function wireRail() {
    var rail = document.querySelector('.rail');
    if (!rail || rail._cc) return;
    rail._cc = true;
    rail.addEventListener('mouseenter', function () { if (railOff) peek(rail, true, 350); });
    rail.addEventListener('mouseleave', function () { peek(rail, false, 250); });
    rail.addEventListener('focusin', function () { if (railOff) peek(rail, true, 0); });
    rail.addEventListener('focusout', function () { peek(rail, false, 250); });
  }

  document.addEventListener('keydown', function (ev) {
    if (!(ev.ctrlKey || ev.metaKey) || ev.altKey || ev.key !== '\\') return;
    ev.preventDefault();
    var inNb = !!document.querySelector('#v-notebook.is-active');
    var anyOpen = !railOff || (inNb && !pagesOff[kind]);
    railOff = anyOpen; put(KEY.rail, railOff);
    if (inNb) { pagesOff[kind] = anyOpen; put(KEY[kind], anyOpen); }
    apply();
  });

  function boot() {
    ensure(); wireRail(); apply();
    new MutationObserver(function () { ensure(); wireRail(); edgeState(); })
      .observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['class'] });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
