/* liftoff.js: the lift-off that plays once, the first time you finish a day on the Wrap up screen.
   wrapup.js calls window.__liftoff.play({bar, label, time, rows, onLift, onClose}) after the day is saved.
     bar     the step bar element (the scene fills the space under it, so the bar stays in view)
     label   the next working day's name, e.g. "Monday"
     time    when the day ended, e.g. "5:12 PM"
     rows    [{title, status}]: the picks for that day with each task's own status
     onLift  the plane leaves the runway (the third step turns to a check)
     onClose the scene was closed (Back, Esc)
   The scene is drawn on a fixed 1440 x 828 stage that is scaled to fit. Nothing here touches the server.
   With reduced motion it skips straight to the arrivals board. */
(function () {
  'use strict';
  var W = 1440, H = 828;
  var PATH = 'M120 716 L700 716 C880 716 980 690 1100 590 C1240 474 1340 330 1600 130';
  var O = null;

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function reduced() { return !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); }

  function ring(n, r, color) {
    var out = [];
    for (var i = 0; i < n; i++) {
      var a = i / n * Math.PI * 2;
      out.push(Math.round(Math.cos(a) * r) + 'px ' + Math.round(Math.sin(a) * r) + 'px 0 ' + color);
    }
    return out.join(',');
  }
  function fireworks() {
    var cream = '#f3f1ea', gold = '#f0c77d';
    return [[250, 190, 0, 2.8], [1150, 150, 0.5, 3.1], [690, 100, 1.1, 2.6], [1290, 330, 1.6, 3.3], [120, 340, 0.8, 3.0], [520, 300, 2.0, 2.7]].map(function (b, i) {
      return '<i class="lo-fw" style="left:' + b[0] + 'px;top:' + b[1] + 'px;animation-duration:' + b[3] + 's;animation-delay:' + b[2] +
        's;box-shadow:' + ring(14, 96, i % 2 ? gold : cream) + ',' + ring(8, 52, i % 2 ? cream : gold) + '"></i>';
    }).join('');
  }
  var PLANE = '<svg width="150" height="56" viewBox="0 0 150 56" aria-hidden="true">' +
    '<path d="M62 20 L40 3 L58 3 L92 20Z" fill="#a3a097"/>' +
    '<path d="M8 30 C8 22 20 18 40 18 L112 18 C132 18 146 24 146 30 C146 36 132 40 112 40 L40 40 C20 40 8 38 8 30Z" fill="#f3f1ea"/>' +
    '<path d="M10 28 L3 4 L22 4 L42 22Z" fill="#bcb9ae"/><path d="M66 34 L38 53 L58 53 L98 36Z" fill="#d8d5cb"/>' +
    [50, 62, 74, 86, 98].map(function (x) { return '<circle cx="' + x + '" cy="29" r="2.4" fill="#1f1e1c" opacity=".65"/>'; }).join('') +
    '<path d="M118 22 C128 22 138 25 142 29 L118 29Z" fill="#1f1e1c" opacity=".7"/></svg>';

  function markup(o) {
    var rows = (o.rows || []).map(function (r, n) {
      return '<div class="lo-r lo-flip" style="animation-delay:' + (0.3 + n * 0.2).toFixed(2) + 's"><span class="lo-g">' + (n + 1) + '</span><span class="lo-c">' + esc(r.title) +
        '</span><span class="lo-d">' + esc(r.status) + '</span></div>';
    }).join('');
    return '<button class="btn lo-back" data-lo="back">Back</button>' +
      '<div class="lo-stage"><div class="lo-stars"></div><div class="lo-cloud c1"></div><div class="lo-cloud c2"></div><div class="lo-cloud c3"></div>' +
      '<svg class="lo-svg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true"><path class="lo-trail" pathLength="100" stroke-width="3" opacity=".55" d="' + PATH + '"/></svg>' +
      '<div class="lo-run" aria-hidden="true"><div class="lo-lights"></div><div class="lo-center"></div><div class="lo-lights b"></div></div>' +
      '<div class="lo-plane" aria-hidden="true">' + PLANE + '</div>' +
      '<div class="lo-after">' + fireworks() + '<h2 class="lo-cong">Congratulations, you\'re off!</h2>' +
      '<div class="lo-board"><div class="lo-r lo-flip lo-dep"><span>DEPARTED</span><span></span><span class="lo-d">' + esc(o.time || '') + '</span></div>' +
      '<div class="lo-h"><span>Slot</span><span>' + esc(o.label || '') + ' Arrivals</span><span>Status</span></div>' + rows + '</div></div></div>' +
      '<div class="sr" id="loLive" aria-live="polite"></div>';
  }

  function place() {
    if (!O) return;
    var m = document.getElementById('main'), bar = document.getElementById('wuBar') || O.o.bar;
    var mr = m ? m.getBoundingClientRect() : { left: 0 }, br = bar && bar.getBoundingClientRect ? bar.getBoundingClientRect() : { bottom: 0 };
    var left = Math.max(0, mr.left), top = Math.max(0, br.bottom);
    O.el.style.left = left + 'px'; O.el.style.top = top + 'px';
    var s = Math.min((innerWidth - left) / W, (innerHeight - top) / H);
    O.el.querySelector('.lo-stage').style.transform = 'translateX(-50%) scale(' + s + ')';
  }
  function after() {
    if (!O) return;
    O.el.classList.add('landed');
    var live = O.el.querySelector('#loLive');
    if (live) live.textContent = 'Day closed at ' + (O.o.time || '') + '. ' + (O.o.label || '') + "'s top 3 is set.";
  }
  function at(fn, ms) { O.timers.push(setTimeout(fn, ms)); }

  function close(silent) {
    if (!O) return;
    var o = O.o;
    O.timers.forEach(clearTimeout);
    window.removeEventListener('resize', O.onResize);
    document.removeEventListener('keydown', O.onKey, true);
    O.el.remove(); O = null;
    if (!silent && o.onClose) o.onClose();
  }

  function play(o) {
    close(true);
    var el = document.createElement('div');
    el.className = 'lo-sky'; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', 'Day closed');
    el.innerHTML = markup(o);
    document.body.appendChild(el);
    O = { el: el, o: o, timers: [] };
    O.onResize = place;
    O.onKey = function (e) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'Tab') { e.preventDefault(); var b = el.querySelector('.lo-back'); if (b) b.focus(); }
    };
    window.addEventListener('resize', O.onResize);
    document.addEventListener('keydown', O.onKey, true);
    el.addEventListener('click', function (e) { if (e.target.closest('[data-lo="back"]')) close(); });
    place();
    var back = el.querySelector('.lo-back'); if (back) back.focus();
    if (reduced()) { if (o.onLift) o.onLift(); after(); }
    else {
      at(function () { el.classList.add('go'); if (o.onLift) o.onLift(); }, 700);
      at(after, 700 + 3900);
    }
  }

  window.__liftoff = { play: play, close: function () { close(true); }, isOpen: function () { return !!O; } };
})();
