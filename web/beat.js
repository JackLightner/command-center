/* The beat: when new numbers land on Today's At A Glance cards, each number rolls up the last stretch to its value,
   the line draws in from the left, and a card that is up on its comparison gets one more beat: a thin ring from the
   line's end dot and the arrow settling into place. A card that is down gets the same roll and draw, no ring.
   It plays only when the data itself changed (first load, a later pull), never when you change the period, the
   comparison or the trend switch, and never for reduced motion. Cards are tracked by metric; nothing is saved.
   Hooks the mockup's renderGlance (after live.js wrapped it), .sc[data-m], .sc-v, .sc-d .dl.up, .yb.yl .ln / .lpt. */
(function () {
  'use strict';
  var ROLL_MS = 800, STAGGER = 120, START = 0.88, CLEAN_MS = 2800;
  var reduced = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var seen = {}, rolls = {}, ready = false;

  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function cards() { return $$('#v-today .score[aria-label="At A Glance"] .sc[data-m]'); }
  function todayShown() { var v = document.getElementById('v-today'); return !!(v && v.getClientRects().length); }
  function sig() { return [window.curP, window.curC, window.glLine ? 1 : 0].join('|'); }

  // "21,991", "14.5%", "$650k": keep what comes before and after the number and its commas and decimals
  function parse(t) {
    var m = /^([^\d]*)(\d[\d,]*)(\.\d+)?(.*)$/.exec(t);
    if (!m) return null;
    return { pre: m[1], n: parseFloat(m[2].replace(/,/g, '') + (m[3] || '')), dec: m[3] ? m[3].length - 1 : 0, group: m[2].indexOf(',') > -1, post: m[4] };
  }
  function fmt(p, n) {
    var s = p.group ? n.toLocaleString('en-US', { minimumFractionDigits: p.dec, maximumFractionDigits: p.dec }) : n.toFixed(p.dec);
    return p.pre + s + p.post;
  }

  function roll(el, delay) {
    var v = el.querySelector('.sc-v'), id = el.dataset.m;
    if (!v) return;
    var final = v.textContent, p = parse(final);
    if (!p || !isFinite(p.n)) return;
    var tok = rolls[id] = (rolls[id] || 0) + 1, t0 = Date.now() + delay;
    v.textContent = fmt(p, p.n * START);
    var timer = setInterval(function () {
      if (rolls[id] !== tok) { clearInterval(timer); return; }       // the card was drawn again: its own text stands
      var x = Math.max(0, Math.min(1, (Date.now() - t0) / ROLL_MS));
      v.textContent = x >= 1 ? final : fmt(p, p.n * (START + (1 - START) * (1 - Math.pow(1 - x, 3))));
      if (x >= 1) clearInterval(timer);
    }, 30);
  }

  function playCard(el, i) {
    var delay = i * STAGGER;
    el.style.setProperty('--beat-d', delay + 'ms');
    if (el.querySelector('.yl .ln')) el.classList.add('beat-draw');
    roll(el, delay);
    if (el.querySelector('.sc-d .dl.up')) {
      el.classList.add('beat-up');
      var pt = el.querySelector('.yb.yl .lpt:last-of-type'), dot = pt && pt.querySelector('i');
      if (dot) {
        var ring = document.createElement('span');
        ring.className = 'beat-ring';
        ring.style.top = dot.style.top;
        pt.appendChild(ring);
      }
    }
    // the classes only start the animations; take them off so a later redraw of the chart doesn't replay them
    setTimeout(function () {
      el.classList.remove('beat-draw', 'beat-up');
      el.style.removeProperty('--beat-d');
      $$('.beat-ring', el).forEach(function (r) { r.remove(); });
    }, delay + CLEAN_MS);
  }

  function after() {
    if (!ready || document.hidden || !todayShown()) return;       // not seen yet: wait, and don't count it as shown
    var s = sig(), i = 0;
    cards().forEach(function (el) {
      var n = el.dataset.m, v = el.querySelector('.sc-v'), t = v ? v.textContent : '', prev = seen[n];
      var play = !prev || (prev.sig === s && prev.text !== t);
      seen[n] = { sig: s, text: t };
      if (play && !reduced.matches) playCard(el, i++);
    });
  }

  var orig = window.renderGlance;
  if (typeof orig === 'function') {
    window.renderGlance = function () {
      Object.keys(rolls).forEach(function (k) { rolls[k]++; });   // a redraw ends any roll in progress
      var r = orig.apply(this, arguments);
      after();
      return r;
    };
  }
  document.addEventListener('live:ready', function () { ready = true; setTimeout(after, 0); });
  window.addEventListener('hashchange', function () { setTimeout(after, 60); });
  document.addEventListener('visibilitychange', function () { if (!document.hidden) setTimeout(after, 60); });
  window.__beat = { seen: seen, after: after, ready: function () { return ready; } };
})();
