/* liftoff.js: the lift-off that plays once, the first time you finish a day on the Wrap up screen.
   wrapup.js calls window.__liftoff.play({bar, label, time, rows, fate, onLift, onClose}) after the day is saved.
     bar     the step bar element (the scene fills the space under it, so the bar stays in view)
     label   the next working day's name, e.g. "Monday"
     time    when the day ended, e.g. "5:12 PM"
     rows    [{title, status}]: the picks for that day with each task's own status
     fate    which ending: normal, or one of the rare ones (missile, kaiju, ufo); see FATES
     onLift  the plane leaves the runway (the third step turns to a check)
     cta     false leaves out the "Back to Today" button under the board (Settings > Preview)
     onClose the scene was closed (Back, Esc, the button, or going to another page)
   window.__liftoff.pick(chances) chooses the ending: one roll, each rare ending at its percent from Admin > Settings
   (GET /api/liftoff/chances), never a rare one twice in a row. localStorage lo.ending (missile, kaiju, ufo or normal) forces one.
   The scene is drawn on a fixed 1440 x 828 stage that is scaled to fit. Nothing here touches the server.
   With reduced motion it skips straight to the arrivals board, always with the normal ending.
   The rare endings' markup is in FATES (made from the design board's scenes); their styles are the end of liftoff.css. */
(function () {
  'use strict';
  var W = 1440, H = 828;
  var PATH = 'M120 716 L700 716 C880 716 980 690 1100 590 C1240 474 1340 330 1600 130';
  var O = null;

  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function reduced() { return !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); }
  function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }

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

  /* The endings. before = drawn behind the runway, after = in front of it, settle = ms after liftoff until the board
     appears (the twist has to be over). The twists' art and timings were designed on the Claude Design board. */
  var FATES = {
    "normal": {
      "heading": "Congratulations, you're off!",
      "dep": "DEPARTED",
      "before": "",
      "after": "",
      "fireworks": true,
      "settle": 3900
    },
    "missile": {
      "heading": "Plane down. Your day is still saved.",
      "dep": "SHOT DOWN",
      "before": "",
      "after": "<div class=\"lo-fx\" aria-hidden=\"true\"><svg class=\"lo-svg\" viewBox=\"0 0 1440 828\"><path class=\"lo-mz-mtrail\" pathLength=\"100\" d=\"M1702 565 C1582 525 1442 430 1322 375\"/></svg><div class=\"lo-mz-mis\"><svg width=\"46\" height=\"14\" viewBox=\"0 0 46 14\"><path d=\"M2 7 L-8 2 L-8 12Z\" fill=\"#f0c77d\"/><path d=\"M6 3 L34 3 C40 3 44 5 46 7 C44 9 40 11 34 11 L6 11 Z\" fill=\"#f3f1ea\"/><path d=\"M6 3 L0 -2 L12 3Z M6 11 L0 16 L12 11Z\" fill=\"#bcb9ae\"/><rect x=\"26\" y=\"3\" width=\"4\" height=\"8\" fill=\"#a3a097\"/></svg></div><div class=\"lo-mz-boom\"><div class=\"lo-mz-flash\"></div><div class=\"lo-mz-ringb\"></div><i class=\"lo-mz-shard\"></i><i class=\"lo-mz-puff\" style=\"left:-50px;top:-40px;width:100px;height:100px\"></i><i class=\"lo-mz-puff\" style=\"left:-10px;top:-70px;width:80px;height:80px;animation-delay:2.85s\"></i><i class=\"lo-mz-puff\" style=\"left:-80px;top:-20px;width:70px;height:70px;animation-delay:3s\"></i></div><svg class=\"lo-mz-piece lo-w\" style=\"left:1292px;top:359px\" width=\"60\" height=\"22\" viewBox=\"0 0 60 22\"><path d=\"M2 20 L58 2 L46 20Z\" fill=\"#d8d5cb\"/></svg><svg class=\"lo-mz-piece lo-t\" style=\"left:1342px;top:355px\" width=\"30\" height=\"30\" viewBox=\"0 0 30 30\"><path d=\"M2 28 L8 2 L24 4 L14 28Z\" fill=\"#bcb9ae\"/></svg><div class=\"lo-mz-chute\"><svg width=\"40\" height=\"60\" viewBox=\"0 0 40 60\"><path d=\"M2 22 A18 18 0 0 1 38 22 Z\" fill=\"#f3f1ea\"/><path d=\"M20 4 L12 22 M20 4 L28 22\" stroke=\"#bcb9ae\" stroke-width=\"1\" fill=\"none\"/><path d=\"M2 22 L18 46 M38 22 L22 46 M20 22 L20 46\" stroke=\"#a3a097\" stroke-width=\"1\" fill=\"none\"/><circle cx=\"20\" cy=\"50\" r=\"4\" fill=\"#d8d5cb\"/><rect x=\"17\" y=\"53\" width=\"6\" height=\"7\" rx=\"2\" fill=\"#bcb9ae\"/></svg></div></div>",
      "fireworks": false,
      "settle": 4300
    },
    "kaiju": {
      "heading": "Plane eaten. Your day is still saved.",
      "dep": "EATEN",
      "before": "<div class=\"lo-fx\" aria-hidden=\"true\"><div class=\"lo-kh-plane\"><svg width=\"150\" height=\"56\" viewBox=\"0 0 150 56\" aria-hidden=\"true\"><path d=\"M62 20 L40 3 L58 3 L92 20Z\" fill=\"#a3a097\"/><path d=\"M8 30 C8 22 20 18 40 18 L112 18 C132 18 146 24 146 30 C146 36 132 40 112 40 L40 40 C20 40 8 38 8 30Z\" fill=\"#f3f1ea\"/><path d=\"M10 28 L3 4 L22 4 L42 22Z\" fill=\"#bcb9ae\"/><path d=\"M66 34 L38 53 L58 53 L98 36Z\" fill=\"#d8d5cb\"/><circle cx=\"50\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"62\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"74\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"86\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"98\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><path d=\"M118 22 C128 22 138 25 142 29 L118 29Z\" fill=\"#1f1e1c\" opacity=\".7\"/></svg></div><svg class=\"lo-kh\" width=\"1700\" height=\"260\" viewBox=\"0 0 1700 260\"><polygon points=\"0,20 1510,95 1510,165 0,240\" fill=\"#2c3a35\"/><path d=\"M260 36 L286 2 L312 38 Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.5)\" stroke-width=\"1.5\"/><path d=\"M510 49 L536 15 L562 51 Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.5)\" stroke-width=\"1.5\"/><path d=\"M760 61 L786 27 L812 63 Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.5)\" stroke-width=\"1.5\"/><path d=\"M1010 74 L1036 40 L1062 76 Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.5)\" stroke-width=\"1.5\"/><path d=\"M1260 86 L1286 52 L1312 88 Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.5)\" stroke-width=\"1.5\"/><polygon points=\"0,200 1510,150 1510,165 0,240\" fill=\"#25312d\"/><g class=\"lo-op\"><ellipse cx=\"1580\" cy=\"130\" rx=\"70\" ry=\"78\" fill=\"#2c3a35\"/><g transform=\"translate(1600 130) rotate(-54)\"><rect x=\"30\" y=\"-15\" width=\"95\" height=\"30\" rx=\"15\" fill=\"#2c3a35\"/><path d=\"M118 -9 L152 0 L118 9Z\" fill=\"#f3f1ea\"/></g><g transform=\"translate(1600 130) rotate(-20)\"><rect x=\"30\" y=\"-15\" width=\"95\" height=\"30\" rx=\"15\" fill=\"#2c3a35\"/><path d=\"M118 -9 L152 0 L118 9Z\" fill=\"#f3f1ea\"/></g><g transform=\"translate(1600 130) rotate(14)\"><rect x=\"30\" y=\"-15\" width=\"95\" height=\"30\" rx=\"15\" fill=\"#2c3a35\"/><path d=\"M118 -9 L152 0 L118 9Z\" fill=\"#f3f1ea\"/></g><g transform=\"translate(1600 130) rotate(48)\"><rect x=\"30\" y=\"-15\" width=\"95\" height=\"30\" rx=\"15\" fill=\"#2c3a35\"/><path d=\"M118 -9 L152 0 L118 9Z\" fill=\"#f3f1ea\"/></g><g transform=\"translate(1585 100) rotate(-112)\"><rect x=\"20\" y=\"-17\" width=\"72\" height=\"34\" rx=\"17\" fill=\"#2c3a35\"/><path d=\"M86 -10 L116 0 L86 10Z\" fill=\"#f3f1ea\"/></g></g><g class=\"lo-fi\"><circle cx=\"1590\" cy=\"130\" r=\"72\" fill=\"#2c3a35\"/><circle cx=\"1652\" cy=\"92\" r=\"26\" fill=\"#34453f\"/><path d=\"M1670 88 l22 4 l-22 8Z\" fill=\"#f3f1ea\"/><circle cx=\"1664\" cy=\"124\" r=\"26\" fill=\"#34453f\"/><path d=\"M1682 120 l22 4 l-22 8Z\" fill=\"#f3f1ea\"/><circle cx=\"1662\" cy=\"156\" r=\"26\" fill=\"#34453f\"/><path d=\"M1680 152 l22 4 l-22 8Z\" fill=\"#f3f1ea\"/><circle cx=\"1650\" cy=\"188\" r=\"26\" fill=\"#34453f\"/><path d=\"M1668 184 l22 4 l-22 8Z\" fill=\"#f3f1ea\"/><ellipse cx=\"1596\" cy=\"68\" rx=\"48\" ry=\"24\" fill=\"#34453f\" transform=\"rotate(8 1596 68)\"/></g></svg></div><div class=\"lo-kz\" aria-hidden=\"true\"><div class=\"lo-in\"><div class=\"lo-mir\"><svg width=\"520\" height=\"560\" viewBox=\"0 0 520 560\"><path d=\"M330 195 C395 205 450 270 452 360 L470 560 L214 560 C238 470 226 380 252 304 C268 250 296 214 330 195Z\" fill=\"#25312d\"/><path d=\"M262 330 C240 340 226 352 220 372 L234 380 C242 368 256 360 276 354Z\" fill=\"#2c3a35\"/><path d=\"M346 122 L372 88 L376 136Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.55)\" stroke-width=\"1.5\"/><path d=\"M378 146 L412 116 L412 172Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.55)\" stroke-width=\"1.5\"/><path d=\"M408 186 L446 164 L440 222Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.55)\" stroke-width=\"1.5\"/><path d=\"M432 244 L474 232 L460 290Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.55)\" stroke-width=\"1.5\"/><path d=\"M446 306 L488 304 L466 354Z\" fill=\"#3b4d46\" stroke=\"rgba(143,201,163,.55)\" stroke-width=\"1.5\"/><path d=\"M108 176 L336 198 L330 236 Z\" fill=\"#1c1011\"/><path d=\"M340 120 C290 60 180 70 112 140 L102 172 L336 196 Z\" fill=\"#2c3a35\"/><path d=\"M128 174 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M152 177 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M176 179 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M200 182 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M224 184 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M248 186 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M272 189 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M296 191 l10 0 l-5 14Z\" fill=\"#f3f1ea\"/><path d=\"M218 98 L264 108\" stroke=\"#1c2623\" stroke-width=\"6\" stroke-linecap=\"round\"/><circle class=\"lo-eye\" cx=\"240\" cy=\"116\" r=\"7\" fill=\"#f0c77d\"/><circle cx=\"122\" cy=\"148\" r=\"3\" fill=\"#1c2623\"/></svg><svg class=\"lo-jaw\" width=\"520\" height=\"560\" viewBox=\"0 0 520 560\"><path d=\"M336 196 L108 182 L122 226 C190 252 280 246 336 222 Z\" fill=\"#223029\"/><g class=\"\"><path d=\"M132 185 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M158 187 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M184 188 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M210 190 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M236 191 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M262 193 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M288 195 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/><path d=\"M314 196 l10 0 l-5 -14Z\" fill=\"#f3f1ea\"/></g></svg></div></div></div>",
      "after": "<div class=\"lo-fx\" aria-hidden=\"true\"><i class=\"lo-kz-burp\"></i></div>",
      "fireworks": false,
      "settle": 5300
    },
    "ufo": {
      "heading": "Plane abducted. Your day is still saved.",
      "dep": "ABDUCTED",
      "before": "",
      "after": "<div class=\"lo-fx\" aria-hidden=\"true\"><div class=\"lo-uf-beam\"></div><i class=\"lo-uf-spark\" style=\"left:1330px;top:318px\"></i><i class=\"lo-uf-spark\" style=\"left:1390px;top:318px;animation-delay:2.7s\"></i><i class=\"lo-uf-spark\" style=\"left:1430px;top:318px;animation-delay:3.05s\"></i><div class=\"lo-uf-plane\"><svg width=\"150\" height=\"56\" viewBox=\"0 0 150 56\" aria-hidden=\"true\"><path d=\"M62 20 L40 3 L58 3 L92 20Z\" fill=\"#a3a097\"/><path d=\"M8 30 C8 22 20 18 40 18 L112 18 C132 18 146 24 146 30 C146 36 132 40 112 40 L40 40 C20 40 8 38 8 30Z\" fill=\"#f3f1ea\"/><path d=\"M10 28 L3 4 L22 4 L42 22Z\" fill=\"#bcb9ae\"/><path d=\"M66 34 L38 53 L58 53 L98 36Z\" fill=\"#d8d5cb\"/><circle cx=\"50\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"62\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"74\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"86\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><circle cx=\"98\" cy=\"29\" r=\"2.4\" fill=\"#1f1e1c\" opacity=\".65\"/><path d=\"M118 22 C128 22 138 25 142 29 L118 29Z\" fill=\"#1f1e1c\" opacity=\".7\"/></svg></div><div class=\"lo-uf-saucer\"><svg width=\"260\" height=\"110\" viewBox=\"0 0 260 110\" aria-hidden=\"true\"><defs><linearGradient id=\"lo-ufb\" x1=\"0\" y1=\"0\" x2=\"0\" y2=\"1\"><stop offset=\"0\" stop-color=\"#d8d5cb\"/><stop offset=\".55\" stop-color=\"#8f8a7d\"/><stop offset=\"1\" stop-color=\"#4d4a44\"/></linearGradient><radialGradient id=\"lo-ufd\" cx=\".4\" cy=\".3\" r=\".8\"><stop offset=\"0\" stop-color=\"#f3f1ea\" stop-opacity=\".95\"/><stop offset=\"1\" stop-color=\"#8fc9a3\" stop-opacity=\".55\"/></radialGradient></defs><ellipse cx=\"130\" cy=\"52\" rx=\"124\" ry=\"30\" fill=\"url(#lo-ufb)\"/><path d=\"M70 50 C70 8 190 8 190 50Z\" fill=\"url(#lo-ufd)\"/><ellipse cx=\"130\" cy=\"62\" rx=\"124\" ry=\"12\" fill=\"#3a3733\" opacity=\".55\"/><ellipse cx=\"130\" cy=\"78\" rx=\"52\" ry=\"12\" fill=\"#5d5951\"/><circle class=\"lo-uf-light\" cx=\"40\" cy=\"62\" r=\"5\" fill=\"#f3f1ea\"/><circle class=\"lo-uf-light\" cx=\"65\" cy=\"61\" r=\"5\" fill=\"#f0c77d\"/><circle class=\"lo-uf-light\" cx=\"90\" cy=\"59\" r=\"5\" fill=\"#f3f1ea\"/><circle class=\"lo-uf-light\" cx=\"115\" cy=\"56\" r=\"5\" fill=\"#f0c77d\"/><circle class=\"lo-uf-light\" cx=\"140\" cy=\"56\" r=\"5\" fill=\"#f3f1ea\"/><circle class=\"lo-uf-light\" cx=\"165\" cy=\"59\" r=\"5\" fill=\"#f0c77d\"/><circle class=\"lo-uf-light\" cx=\"190\" cy=\"61\" r=\"5\" fill=\"#f3f1ea\"/><circle class=\"lo-uf-light\" cx=\"215\" cy=\"62\" r=\"5\" fill=\"#f0c77d\"/></svg></div><div class=\"lo-uf-glow\"></div></div>",
      "fireworks": false,
      "settle": 4600
    }
  };
  var ENDINGS = ['missile', 'kaiju', 'ufo'];

  function markup(o, F) {
    var rows = (o.rows || []).map(function (r, n) {
      return '<div class="lo-r lo-flip" style="animation-delay:' + (0.3 + n * 0.2).toFixed(2) + 's"><span class="lo-g">' + (n + 1) + '</span><span class="lo-c">' + esc(r.title) +
        '</span><span class="lo-d">' + esc(r.status) + '</span></div>';
    }).join('');
    return '<button class="btn lo-back" data-lo="back">Back</button>' +
      '<div class="lo-stage"><div class="lo-stars"></div><div class="lo-cloud c1"></div><div class="lo-cloud c2"></div><div class="lo-cloud c3"></div>' +
      '<svg class="lo-svg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true"><path class="lo-trail" pathLength="100" stroke-width="3" opacity=".55" d="' + PATH + '"/></svg>' +
      F.before +
      '<div class="lo-run" aria-hidden="true"><div class="lo-lights"></div><div class="lo-center"></div><div class="lo-lights b"></div></div>' +
      '<div class="lo-plane" aria-hidden="true">' + PLANE + '</div>' + F.after +
      '<div class="lo-after">' + (F.fireworks ? fireworks() : '') + '<h2 class="lo-cong">' + esc(F.heading) + '</h2>' +
      '<div class="lo-col"><div class="lo-board"><div class="lo-r lo-flip lo-dep"><span>' + esc(F.dep) + '</span><span class="lo-d">' + esc(o.time || '') + '</span></div>' +
      '<div class="lo-h"><span>Slot</span><span>' + esc(o.label || '') + ' Arrivals</span><span>Status</span></div>' + rows + '</div>' +
      (o.cta === false ? '' : '<div class="lo-cta"><button class="btn primary" data-lo="today">Back to Today</button></div>') + '</div></div></div>' +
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
    at(function () { var c = O && O.el.querySelector('.lo-cta .btn'); if (c) c.focus(); }, 1500);   // Enter goes to Today once it has faded in
    var live = O.el.querySelector('#loLive');
    if (live) live.textContent = 'Day closed at ' + (O.o.time || '') + '. ' + (O.o.label || '') + "'s top 3 is set.";
  }
  function at(fn, ms) { O.timers.push(setTimeout(fn, ms)); }

  function close(silent) {
    if (!O) return;
    var o = O.o;
    O.timers.forEach(clearTimeout);
    window.removeEventListener('resize', O.onResize);
    window.removeEventListener('hashchange', O.onHash);
    document.removeEventListener('click', O.onNav, true);
    document.removeEventListener('keydown', O.onKey, true);
    O.el.remove(); O = null;
    if (!silent && o.onClose) o.onClose();
  }

  function play(o) {
    close(true);
    var fate = FATES[o.fate] ? o.fate : 'normal';
    if (reduced()) fate = 'normal';                                    // no surprises for reduced motion
    var F = FATES[fate];
    var el = document.createElement('div');
    el.className = 'lo-sky lo-f-' + fate; el.setAttribute('role', 'dialog'); el.setAttribute('aria-modal', 'true'); el.setAttribute('aria-label', 'Day closed');
    el.innerHTML = markup(o, F);
    document.body.appendChild(el);
    O = { el: el, o: o, timers: [] };
    O.onResize = place;
    O.onKey = function (e) {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'Tab') {                                      // keep the keyboard in the scene: Back, then the button when it is showing
        e.preventDefault();
        var all = [].slice.call(el.querySelectorAll('.lo-back, .lo-cta .btn')).filter(function (x) { return x.offsetParent; }), i = all.indexOf(document.activeElement);
        var nx = all[(i + (e.shiftKey ? -1 : 1) + all.length) % all.length]; if (nx) nx.focus();
      }
    };
    O.onHash = function () { close(); };                              // another page ends the scene
    O.onNav = function (e) { if (e.target.closest && e.target.closest('.rail a, .rail button')) close(); };   // so does a click on the sidebar, even for this same page
    window.addEventListener('resize', O.onResize);
    window.addEventListener('hashchange', O.onHash);
    document.addEventListener('click', O.onNav, true);
    document.addEventListener('keydown', O.onKey, true);
    el.addEventListener('click', function (e) {
      if (e.target.closest('[data-lo="back"]')) close();
      else if (e.target.closest('[data-lo="today"]')) { close(true); location.hash = '#today'; }
    });
    place();
    var back = el.querySelector('.lo-back'); if (back) back.focus();
    if (reduced()) { if (o.onLift) o.onLift(); after(); }
    else {
      at(function () { el.classList.add('go'); if (o.onLift) o.onLift(); }, 700);
      at(after, 700 + F.settle);
    }
  }

  /* One roll per finished day: the three rare endings take their percent each, the normal liftoff the rest.
     A rare ending is never followed by another one, and localStorage lo.ending forces an ending (Settings > Preview plays one too). */
  function rand() {
    try { var a = new Uint32Array(1); crypto.getRandomValues(a); return a[0] / 4294967296; } catch (e) { return Math.random(); }
  }
  function pick(chances) {
    var forced = remember('lo.ending');
    if (forced && FATES[forced]) return forced;
    var ch = (chances && chances.chances) || { missile: 3, kaiju: 3, ufo: 3 }, out = 'normal';
    if (remember('lo.last') === 'normal' || !remember('lo.last')) {
      var r = rand() * 100, acc = 0;
      for (var i = 0; i < ENDINGS.length; i++) { acc += +ch[ENDINGS[i]] || 0; if (r < acc) { out = ENDINGS[i]; break; } }
    }
    remember('lo.last', out);
    return out;
  }

  window.__liftoff = { play: play, pick: pick, close: function () { close(true); }, isOpen: function () { return !!O; }, endings: ['normal'].concat(ENDINGS) };
})();
