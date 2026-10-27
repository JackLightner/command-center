/* Focus mode: Next action spins a wheel made of your open Top 3 tasks, the winning slice grows into a
   timer you can set, and the rest of the page dims until you finish, skip or step away.
   - Takes over the mockup's #nextBtn (cloned, so its old click handler is gone) and hides #focusbar.
   - The clock works from timestamps (endAt), so a hidden tab or a reload never loses time; the session
     lives in localStorage 'focus.session' (per browser, like the board views).
   - Every session that ends is recorded on the server (POST /api/focus -> activity_log 'focus_session').
   - window.__focus exposes state and the pick function (the fairness check in the browser uses it).
*/
(function () {
  'use strict';
  if (typeof TASKS === 'undefined' || typeof setStatus !== 'function' || !document.getElementById('nextBtn')) {
    console.error('focus.js: mockup globals not found; focus mode left out.');
    return;
  }
  var $ = function (s, r) { return (r || document).querySelector(s); };
  var KEY = 'focus.session', LEN_KEY = 'focus.len', SND_KEY = 'focus.sound';
  var MIN = 60000, SPIN_MS = 2600, GROW_MS = 650, RESPIN_MS = 15000, PRESETS = [15, 25, 45, 60];
  var R = 132, C = 150, GAP = 6;
  var reduced = function () { return !!(window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches); };
  var EASE = 'cubic-bezier(.16,1,.3,1)';

  function store(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch (e) { } }
  function load(k) { try { var v = localStorage.getItem(k); return v ? JSON.parse(v) : null; } catch (e) { return null; } }
  function lastLen() { var n = +load(LEN_KEY); return n >= 1 && n <= 240 ? n : 25; }

  /* a fair pick: crypto random with rejection sampling, so no task is favoured */
  function pick(n) {
    if (n <= 1) return 0;
    var a = new Uint32Array(1), lim = Math.floor(4294967296 / n) * n;
    do { (window.crypto || window.msCrypto).getRandomValues(a); } while (a[0] >= lim);
    return a[0] % n;
  }
  function openTasks() {
    return TASKS.filter(function (x) { return x.top3 && x.col !== 4; }).sort(function (a, b) { return a.top3 - b.top3; });
  }
  function fmt(ms) {
    var s = Math.max(0, Math.round(ms / 1000)), h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60, r = s % 60;
    return (h ? h + ':' + (m < 10 ? '0' : '') : '') + m + ':' + (r < 10 ? '0' : '') + r;
  }

  /* ---------- state ---------- */
  var F = null;          // the session: {id, title, picked, phase, setLen, endAt, pausedLeft, focusedMs, runStart, upAt, respin, respinUntil, skipped, min}
  var wheel = null;      // the spin in progress: {ids, idx, raf, from, to, t0, finish}
  var timer = 0, baseTitle = document.title, lastShown = '';
  function save() { store(KEY, F && F.phase !== 'choose' ? F : null); }
  function now() { return Date.now(); }
  function left() {
    if (!F) return 0;
    if (F.pausedLeft != null) return F.pausedLeft;
    return F.endAt ? F.endAt - now() : F.setLen;
  }
  function focusedMs() { return F ? F.focusedMs + (F.runStart ? now() - F.runStart : 0) : 0; }
  function task() { return F && taskById(F.id); }

  /* ---------- sound (off unless you switch it on; made on the fly, no files) ---------- */
  var actx = null;
  function soundOn() { return load(SND_KEY) === true; }
  function tone(freq, dur, gain, delay) {
    if (!soundOn()) return;
    try {
      actx = actx || new (window.AudioContext || window.webkitAudioContext)();
      var t = actx.currentTime + (delay || 0), o = actx.createOscillator(), g = actx.createGain();
      o.type = 'sine'; o.frequency.value = freq;
      g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(gain, t + .008); g.gain.exponentialRampToValueAtTime(.0001, t + dur);
      o.connect(g); g.connect(actx.destination); o.start(t); o.stop(t + dur + .02);
    } catch (e) { }
  }
  function tick() { tone(1700, .03, .035); }
  function chime() { tone(660, 1.1, .07); tone(990, 1.3, .055, .16); }

  /* ---------- markup ---------- */
  var ICON = {
    pause: '<svg class="ic" viewBox="0 0 24 24"><path d="M8 5v14M16 5v14"/></svg>',
    play: '<svg class="ic"><use href="#i-play"/></svg>',
    sndOn: '<svg class="ic" viewBox="0 0 24 24"><path d="M11 5 6 9H3v6h3l5 4zM15.5 8.5a5 5 0 0 1 0 7M18.5 5.5a9 9 0 0 1 0 13"/></svg>',
    sndOff: '<svg class="ic" viewBox="0 0 24 24"><path d="M11 5 6 9H3v6h3l5 4zM22 9l-6 6M16 9l6 6"/></svg>'
  };
  var veil = document.createElement('div');
  veil.className = 'fo-veil'; veil.hidden = true; veil.setAttribute('aria-hidden', 'true');
  var dlg = document.createElement('div');
  dlg.className = 'fo-dlg'; dlg.hidden = true; dlg.tabIndex = -1;
  dlg.setAttribute('role', 'dialog'); dlg.setAttribute('aria-modal', 'true'); dlg.setAttribute('aria-labelledby', 'foTitle');
  dlg.innerHTML =
    '<div class="fo-top"><span class="fo-chip"></span><span class="fo-sp"></span>' +
    '<button class="fo-ib" data-fo="sound" aria-pressed="false"></button>' +
    '<button class="fo-ib" data-fo="min" aria-label="Step away" title="Step away (Esc)"><svg class="ic"><use href="#i-chd"/></svg></button>' +
    '<button class="fo-ib" data-fo="end" aria-label="End session" title="End session"><svg class="ic"><use href="#i-x"/></svg></button></div>' +
    '<div class="fo-dial">' +
    '<svg class="fo-ring" viewBox="0 0 300 300" aria-hidden="true"><circle class="fo-track" cx="150" cy="150" r="' + R + '"/>' +
    '<g class="fo-slices"></g><circle class="fo-glow" cx="150" cy="150" r="' + R + '"/>' +
    '<g class="fo-mark"><circle cx="150" cy="' + (C - R) + '" r="8"/></g></svg>' +
    '<div class="fo-face"><button class="fo-time" data-fo="edit" aria-label="Set the time"></button>' +
    '<input class="fo-in" inputmode="numeric" maxlength="3" aria-label="Minutes" hidden><span class="fo-state" aria-live="polite"></span></div></div>' +
    '<div class="fo-reel" aria-live="polite"><h2 id="foTitle" class="fo-title"></h2><p class="fo-why"></p></div>' +
    '<div class="fo-choose" hidden></div>' +
    '<div class="fo-set" role="group" aria-label="Clock">' +
    PRESETS.map(function (p) { return '<button class="fo-pre" data-pre="' + p + '" aria-pressed="false">' + p + '</button>'; }).join('') +
    '<span class="fo-div"></span><button class="fo-pre" data-adj="-5" aria-label="5 minutes less">−5</button><button class="fo-pre" data-adj="5" aria-label="5 minutes more">+5</button></div>' +
    '<div class="fo-acts"></div>';
  var bar = document.createElement('div');
  bar.className = 'fo-bar'; bar.hidden = true; bar.setAttribute('role', 'region'); bar.setAttribute('aria-label', 'Focus session');
  bar.innerHTML = '<button class="fo-bopen" data-fo="open" aria-label="Back to focus"><svg class="fo-mini" viewBox="0 0 24 24" aria-hidden="true"><circle class="fo-track" cx="12" cy="12" r="9"/><circle class="fo-marc" cx="12" cy="12" r="9" pathLength="360"/></svg>' +
    '<b class="fo-btitle"></b><span class="fo-btime"></span></button><span class="fo-bacts"></span>';
  document.body.appendChild(veil); document.body.appendChild(dlg); document.body.appendChild(bar);
  var old = document.getElementById('focusbar'); if (old) old.remove();

  var nextBtn = document.getElementById('nextBtn'), fresh = nextBtn.cloneNode(true);   // the clone drops the mockup's 25-minute bar
  nextBtn.parentNode.replaceChild(fresh, nextBtn); nextBtn = fresh;

  var slices = $('.fo-slices', dlg), mark = $('.fo-mark', dlg), glow = $('.fo-glow', dlg);
  var tEl = $('.fo-time', dlg), inEl = $('.fo-in', dlg), stEl = $('.fo-state', dlg);
  var titleEl = $('.fo-title', dlg), whyEl = $('.fo-why', dlg), chipEl = $('.fo-chip', dlg), acts = $('.fo-acts', dlg), chooseEl = $('.fo-choose', dlg);

  function putTime(txt) {                 // the digits step down once they pass an hour, so they stay inside the ring
    tEl.textContent = lastShown = txt;
    dlg.dataset.tl = txt.length >= 8 ? '8' : txt.length >= 7 ? '7' : '';
  }
  function arc(el, start, len) {          // degrees, 0 = top, clockwise
    el.setAttribute('stroke-dasharray', Math.max(0, len) + ' 360');
    el.setAttribute('transform', 'rotate(' + (start - 90) + ' ' + C + ' ' + C + ')');
  }
  function drawSlices(ids) {
    var n = ids.length, w = 360 / n;
    slices.innerHTML = ids.map(function (id, i) {
      return '<circle class="fo-slice" data-i="' + i + '" cx="' + C + '" cy="' + C + '" r="' + R + '" pathLength="360"/>';
    }).join('');
    [].forEach.call(slices.children, function (el, i) { arc(el, i * w + (n > 1 ? GAP / 2 : 0), n > 1 ? w - GAP : 360); });
  }
  function showTask(x, bump) {
    titleEl.textContent = x ? x.t : '';
    whyEl.textContent = x && x.why ? x.why : '';
    chipEl.innerHTML = x && x.l ? chip(x.l) : '';
    if (bump && !reduced()) {
      titleEl.classList.remove('fo-roll'); void titleEl.offsetWidth; titleEl.classList.add('fo-roll');
    }
  }

  /* ---------- the dialog's buttons for each phase ---------- */
  function drawActs() {
    if (!F) return;
    var p = F.phase, paused = F.pausedLeft != null, h = '';
    if (p === 'spin' || p === 'choose') h = '';
    else if (p === 'up') h = '<button class="btn ghost" data-fo="skip">Skip</button><span class="fo-sp"></span>' +
      '<button class="btn" data-fo="more">+5 min</button><button class="btn" data-fo="keep">Keep going</button>' +
      '<button class="btn primary" data-fo="done"><svg class="ic"><use href="#i-check"/></svg>Done</button>';
    else h = '<button class="btn ghost" data-fo="skip">Skip</button>' +
      (F.respinUntil && now() < F.respinUntil ? '<button class="btn ghost" data-fo="respin">Spin again</button>' : '') +
      '<span class="fo-sp"></span>' +
      (p === 'run' ? '<button class="btn" data-fo="pause">' + (paused ? ICON.play + 'Resume' : ICON.pause + 'Pause') + '</button>' : '') +
      '<button class="btn primary" data-fo="done"><svg class="ic"><use href="#i-check"/></svg>Done</button>';
    acts.innerHTML = h;
    bar.querySelector('.fo-bacts').innerHTML = p === 'run' || p === 'over' || p === 'up' ?
      (p === 'run' ? '<button class="btn sm" data-fo="pause">' + (paused ? 'Resume' : 'Pause') + '</button>' : '') +
      '<button class="btn sm primary" data-fo="done"><svg class="ic"><use href="#i-check"/></svg>Done</button>' : '';
    var snd = soundOn();
    var sb = $('[data-fo="sound"]', dlg);
    sb.innerHTML = snd ? ICON.sndOn : ICON.sndOff; sb.setAttribute('aria-pressed', String(snd));
    sb.setAttribute('aria-label', 'Sound'); sb.title = snd ? 'Sound on' : 'Sound off';
    var setOn = p === 'run' || p === 'spin' || p === 'choose';
    $('.fo-set', dlg).classList.toggle('off', !setOn);
    [].forEach.call(dlg.querySelectorAll('.fo-set button'), function (b) { b.disabled = !setOn; });
    dlg.dataset.phase = p; dlg.classList.toggle('paused', paused);
  }

  /* ---------- painting the clock, every 250 ms while a session runs ---------- */
  function paint() {
    if (!F) return;
    var l = left(), p = F.phase;
    if (p === 'run' && F.pausedLeft == null && l <= 0) { timesUp(); return; }
    var txt, frac;
    if (p === 'over') { txt = '+' + fmt(now() - F.upAt); frac = 1; }
    else if (p === 'up') { txt = '0:00'; frac = 1; }
    else { txt = fmt(Math.max(0, l)); frac = Math.max(0, Math.min(1, l / F.setLen)); }
    if (txt !== lastShown) putTime(txt);
    var cur = slices.querySelector('.fo-slice.win');
    if (cur && (p === 'run' || p === 'over' || p === 'up')) arc(cur, 0, 360 * frac);
    stEl.textContent = p === 'up' ? 'Time’s up' : '';
    [].forEach.call(dlg.querySelectorAll('[data-pre]'), function (b) {
      b.setAttribute('aria-pressed', String(p === 'run' && Math.round(F.setLen / MIN) === +b.dataset.pre));
    });
    var x = task(), name = x ? x.t : F.title;
    if (p !== 'spin' && p !== 'choose') {
      document.title = (p === 'up' ? 'Time’s up' : txt) + ' · ' + name;
      bar.querySelector('.fo-btime').textContent = p === 'up' ? 'Time’s up' : txt;
      bar.querySelector('.fo-btitle').textContent = name;
      $('.fo-marc', bar).setAttribute('stroke-dasharray', 360 * frac + ' 360');
    }
    if (F.respinUntil && now() >= F.respinUntil && acts.querySelector('[data-fo="respin"]')) { F.respinUntil = 0; save(); drawActs(); }
  }
  function startTimer() { clearInterval(timer); timer = setInterval(paint, 250); paint(); }

  /* ---------- the page behind ---------- */
  function lightsDown(on) {
    var app = $('.app');
    if (on) {
      if (app) app.style.transformOrigin = '50% ' + (scrollY + innerHeight / 2) + 'px';
      document.documentElement.classList.add('fo-on');
      veil.hidden = false; void veil.offsetWidth; veil.classList.add('show');
    } else {
      document.documentElement.classList.remove('fo-on');
      veil.classList.remove('show');
      setTimeout(function () { if (!document.documentElement.classList.contains('fo-on')) veil.hidden = true; }, reduced() ? 0 : 420);
    }
  }
  function markRow() {
    [].forEach.call(document.querySelectorAll('#top3 .t3.is-focus'), function (r) { r.classList.remove('is-focus'); });
    if (F && F.phase !== 'spin' && F.phase !== 'choose') {
      var r = document.querySelector('#top3 .t3[data-id="' + F.id + '"]'); if (r) r.classList.add('is-focus');
    }
  }
  function rowRect(id) {
    var r = document.querySelector('#v-today #top3 .t3[data-id="' + id + '"]');
    var b = r && r.getClientRects().length ? r.getBoundingClientRect() : null;
    return b && b.bottom > 0 && b.top < innerHeight ? b : null;
  }
  function fly(el, to, reverse, ms) {      // grows el out of (or folds it into) the rect `to`
    if (reduced() || !to || !el.animate || document.hidden) return null;
    var b = el.getBoundingClientRect();
    var dx = (to.left + to.width / 2) - (b.left + b.width / 2), dy = (to.top + to.height / 2) - (b.top + b.height / 2);
    var s = Math.max(.08, Math.min(1, to.width / b.width)), sy = Math.max(.06, Math.min(1, to.height / b.height));
    var a = { transform: 'translate(' + dx + 'px,' + dy + 'px) scale(' + s + ',' + sy + ')', opacity: 0, filter: 'blur(6px)' };
    var z = { transform: 'none', opacity: 1, filter: 'blur(0)' };
    return el.animate(reverse ? [z, a] : [a, z], { duration: ms, easing: reverse ? 'cubic-bezier(.5,0,.75,0)' : EASE, fill: reverse ? 'forwards' : 'none' });
  }

  function after(anim, ms, fn) {           // runs fn once the animation ends, or on time if the tab is throttled
    var ran = false, go = function () { if (!ran) { ran = true; fn(); } };
    if (anim) anim.onfinish = go;
    setTimeout(go, anim ? ms + 80 : 0);
  }

  /* ---------- opening ---------- */
  function open() {
    if (F) { if (F.min) restore(); return; }
    var list = openTasks();
    if (!list.length) {
      if (TASKS.some(function (x) { return x.top3; })) { toast('All three are done. Rest counts too.'); return; }
      if (location.hash && location.hash !== '#today') location.hash = '#today';
      setTimeout(function () { var c = document.getElementById('wuChoose'); if (c) { c.click(); c.focus(); } else toast('Pick your top 3 first.'); }, 80);
      return;
    }
    F = { id: null, title: '', picked: 'spin', phase: list.length > 1 ? 'choose' : 'spin', setLen: lastLen() * MIN,
          endAt: 0, pausedLeft: null, focusedMs: 0, runStart: 0, upAt: 0, respin: false, respinUntil: 0, skipped: [], min: false };
    show(nextBtn.getBoundingClientRect());
    if (F.phase === 'choose') return chooseMode(list);
    spin(list.map(function (x) { return x.id; }));
  }
  function show(from) {
    lightsDown(true);
    dlg.hidden = false; bar.hidden = true;
    putTime(fmt(F.setLen));
    drawActs();
    var a = fly(dlg, from, false, 560);
    if (a) dlg.classList.add('flying');
    after(a, 560, function () { dlg.classList.remove('flying'); });
    dlg.focus({ preventScroll: true });
  }
  function chooseMode(list) {
    drawSlices(list.map(function (x) { return x.id; }));
    showTask(null);
    chooseEl.hidden = false; $('.fo-reel', dlg).hidden = true;
    chooseEl.innerHTML = list.map(function (x, i) {
      return '<button class="fo-opt' + (i ? '' : ' def') + '" data-pick="' + i + '"><span class="fo-n">' + (i + 1) + '</span><span class="fo-ot">' + esc(x.t) + '</span>' +
        (i ? '' : '<kbd class="fo-k">Enter</kbd>') + '</button>';
    }).join('') + '<div class="fo-or">or</div><button class="btn fo-spinbtn" data-fo="spinnow"><svg class="ic"><use href="#i-zap"/></svg>Surprise me<kbd class="fo-k">S</kbd></button>';
    chooseEl._ids = list.map(function (x) { return x.id; });
    mark.style.opacity = 0;
    drawActs();
    var first = chooseEl.querySelector('button'); if (first) first.focus();
  }
  function leaveChoose() { chooseEl.hidden = true; chooseEl.innerHTML = ''; $('.fo-reel', dlg).hidden = false; mark.style.opacity = ''; }

  /* ---------- the spin ---------- */
  function spin(ids, chosenIdx) {
    if (wheel) { cancelAnimationFrame(wheel.raf); clearTimeout(wheel.late); }
    leaveChoose();
    var n = ids.length, idx = chosenIdx != null ? chosenIdx : pick(n), w = 360 / n;
    F.phase = 'spin'; F.picked = chosenIdx != null ? 'chosen' : 'spin';
    F.id = ids[idx]; F.title = (taskById(F.id) || {}).t || '';
    save();                                         // a reload mid-spin lands on this result
    drawSlices(ids); glow.classList.remove('go');
    dlg.classList.remove('landed'); drawActs();
    var jitter = n > 1 ? (Math.random() - .5) * (w - GAP - 14) : 0;
    var target = idx * w + w / 2 + jitter;
    var instant = n === 1 || chosenIdx != null || reduced();
    wheel = { ids: ids, idx: idx, from: 0, to: (instant ? 0 : 360 * 4) + target, t0: performance.now(), last: -1, raf: 0 };
    if (instant) { setMark(wheel.to); land(); return; }
    var me = wheel;
    var step = function (t) {
      if (wheel !== me || !me.raf) return;
      var p = Math.min(1, (t - me.t0) / SPIN_MS), e = 1 - Math.pow(1 - p, 4);
      setMark(me.to * e);
      if (p < 1) me.raf = requestAnimationFrame(step); else { me.raf = 0; land(); }
    };
    wheel.raf = requestAnimationFrame(step);
    // a hidden tab stops animation frames: the wheel still lands on time
    wheel.late = setTimeout(function () { if (wheel === me && me.raf) skipSpin(); }, SPIN_MS + 120);
  }
  function setMark(deg) {
    mark.setAttribute('transform', 'rotate(' + (deg % 360) + ' ' + C + ' ' + C + ')');
    var n = wheel.ids.length, i = Math.floor(((deg % 360) + 360) % 360 / (360 / n)) % n;
    if (i !== wheel.last) {
      wheel.last = i;
      [].forEach.call(slices.children, function (el, k) { el.classList.toggle('lit', k === i); });
      showTask(taskById(wheel.ids[i]), true);
      if (wheel.raf) tick();
    }
  }
  function skipSpin() {
    if (!wheel || !wheel.raf) return;
    cancelAnimationFrame(wheel.raf); clearTimeout(wheel.late); wheel.raf = 0; setMark(wheel.to); land();
  }
  function land() {
    var w = wheel, n = w.ids.length, win = slices.children[w.idx];
    var x = taskById(F.id);
    showTask(x, false);
    [].forEach.call(slices.children, function (el, k) { el.classList.toggle('lit', false); el.classList.toggle('lose', k !== w.idx); });
    win.classList.add('win');
    dlg.classList.add('landed');
    var s0 = w.idx * 360 / n + (n > 1 ? GAP / 2 : 0), l0 = n > 1 ? 360 / n - GAP : 360;
    if (s0 > 180) s0 -= 360;                          // grow toward the top the short way round
    var started = false, me = wheel;
    var startRun = function () {
      if (started || wheel !== me || !F || F.phase !== 'spin') return;
      started = true; arc(win, 0, 360);
      F.phase = 'run'; F.runStart = now(); F.endAt = now() + F.setLen; F.pausedLeft = null;
      if (F.picked === 'spin' && n > 1 && !F.respin) F.respinUntil = now() + RESPIN_MS;
      save(); drawActs(); markRow(); startTimer();
    };
    if (reduced() || n === 1 && F.picked !== 'spin') { arc(win, 0, 360); startRun(); return; }
    glow.classList.remove('go'); void glow.getBoundingClientRect(); glow.classList.add('go');
    if (soundOn()) tone(880, .5, .05);
    var t0 = performance.now();
    var grow = function (t) {
      if (started) return;
      var p = Math.min(1, (t - t0) / GROW_MS), e = 1 - Math.pow(1 - p, 3);
      arc(win, s0 * (1 - e), l0 + (360 - l0) * e);
      if (p < 1) requestAnimationFrame(grow); else startRun();
    };
    requestAnimationFrame(grow);
    setTimeout(startRun, GROW_MS + 120);
  }

  /* ---------- the clock ---------- */
  function setLeft(ms, setLen) {
    ms = Math.max(MIN, Math.min(240 * MIN, ms));
    if (F.pausedLeft != null) F.pausedLeft = ms; else if (F.endAt) F.endAt = now() + ms;
    F.setLen = setLen ? ms : Math.max(F.setLen, ms);
    if (!F.endAt && F.pausedLeft == null) F.setLen = ms;
    lastShown = ''; save(); paint();
  }
  function preset(min) { store(LEN_KEY, min); setLeft(min * MIN, true); }
  function adjust(min) {
    if (F.phase === 'spin' || F.phase === 'choose') { var v = Math.max(1, Math.round(F.setLen / MIN) + min); store(LEN_KEY, v); return setLeft(v * MIN, true); }
    var l = left() + min * MIN; F.setLen += min * MIN; setLeft(l, false);
  }
  function togglePause() {
    if (!F || F.phase !== 'run') return;
    if (F.pausedLeft == null) { F.pausedLeft = Math.max(0, F.endAt - now()); F.focusedMs += now() - F.runStart; F.runStart = 0; }
    else { F.endAt = now() + F.pausedLeft; F.pausedLeft = null; F.runStart = now(); }
    save(); drawActs(); paint();
  }
  function timesUp() {
    F.phase = 'up'; F.upAt = F.endAt; F.focusedMs += Math.max(0, F.endAt - F.runStart); F.runStart = 0; F.respinUntil = 0;
    save(); drawActs(); chime();
    dlg.classList.remove('up'); void dlg.offsetWidth; dlg.classList.add('up');
    bar.classList.add('up');
    paint();
  }
  function more() { F.phase = 'run'; F.setLen = 5 * MIN; F.endAt = now() + F.setLen; F.runStart = now(); dlg.classList.remove('up'); bar.classList.remove('up'); save(); drawActs(); paint(); }
  function keepGoing() { F.phase = 'over'; F.runStart = F.upAt; dlg.classList.remove('up'); bar.classList.remove('up'); save(); drawActs(); paint(); }

  /* ---------- editing the digits ---------- */
  function editTime() {
    if (!F || (F.phase !== 'run' && F.phase !== 'spin' && F.phase !== 'choose')) return;
    inEl.value = String(Math.max(1, Math.round(left() / MIN)));
    tEl.hidden = true; inEl.hidden = false; inEl.focus(); inEl.select();
  }
  function endEdit(apply) {
    if (inEl.hidden) return;
    var v = parseInt(inEl.value, 10);
    inEl.hidden = true; tEl.hidden = false;
    if (apply && v >= 1 && v <= 240) preset(v);
    dlg.focus({ preventScroll: true });
  }
  inEl.addEventListener('blur', function () { endEdit(true); });
  inEl.addEventListener('input', function () { inEl.value = inEl.value.replace(/\D/g, ''); });

  /* ---------- ending ---------- */
  function record(outcome) {
    var x = task(); if (!x || !x._sid || !window.__live) return;
    var spent = focusedMs(), rest = F.phase === 'run' ? Math.max(0, left()) : 0;
    window.__live.api('POST', '/focus', {
      task_id: x._sid, planned_minutes: Math.max(1, Math.min(240, Math.round((spent + rest) / MIN))),
      focused_seconds: Math.max(0, Math.min(86400, Math.round(spent / 1000))), outcome: outcome, picked: F.picked
    }).catch(function () { });
  }
  function clear() {
    clearInterval(timer); timer = 0;
    if (wheel) { cancelAnimationFrame(wheel.raf); clearTimeout(wheel.late); } wheel = null;
    F = null; save(); document.title = baseTitle;
    dlg.classList.remove('up', 'landed', 'paused'); bar.classList.remove('up');
    markRow();
  }
  function close(to, then) {
    var wasMin = F && F.min;
    var anim = wasMin ? null : fly(dlg, to, true, 420);
    lightsDown(false);
    after(anim, 420, function () {
      if (!F || F.min) dlg.hidden = true;
      if (!F) bar.hidden = true;
      if (anim) anim.cancel();
      if (then) then();
    });
  }
  function done() {
    if (!F || F.phase === 'spin' || F.phase === 'choose') return;
    var id = F.id, to = F.min ? null : (rowRect(id) || nextBtn.getBoundingClientRect());
    record('done'); clear();
    close(to, function () {
      var x = taskById(id); if (!x) return;
      if (x.col !== 4) setStatus(id, 4);
      var r = rowRect(id);
      if (r && !reduced() && window.FW) FW.burst(r.left + Math.min(220, r.width / 3), r.top + r.height / 2);
    });
  }
  function end() {
    if (!F) return;
    if (F.phase === 'spin' || F.phase === 'choose') { clear(); close(nextBtn.getBoundingClientRect()); return; }
    record('stopped'); clear(); close(nextBtn.getBoundingClientRect());
    nextBtn.focus();
  }
  function skip() {
    if (!F || F.phase === 'spin' || F.phase === 'choose') return;
    record('skipped');
    var skipped = F.skipped.concat([F.id]);
    var list = openTasks().filter(function (x) { return skipped.indexOf(x.id) < 0; });
    if (!list.length) { clear(); close(nextBtn.getBoundingClientRect()); toast('Nothing else open in your Top 3.'); return; }
    var keepMin = F.min;
    F = { id: null, title: '', picked: 'spin', phase: list.length > 1 ? 'choose' : 'spin', setLen: lastLen() * MIN, endAt: 0, pausedLeft: null,
          focusedMs: 0, runStart: 0, upAt: 0, respin: true, respinUntil: 0, skipped: skipped, min: false };
    clearInterval(timer); markRow(); dlg.classList.remove('up', 'landed', 'paused'); bar.classList.remove('up');
    document.title = baseTitle; save();
    if (keepMin) restore(true);
    putTime(fmt(F.setLen));
    if (list.length > 1) { glow.classList.remove('go'); chooseMode(list); }     // the same choice screen, minus what you skipped
    else spin(list.map(function (x) { return x.id; }));
  }
  function respin() {
    if (!F || !F.respinUntil || now() >= F.respinUntil) return;
    var list = openTasks();
    clearInterval(timer); F.respin = true; F.respinUntil = 0; F.endAt = 0; F.runStart = 0; F.focusedMs = 0;
    F.setLen = lastLen() * MIN; putTime(fmt(F.setLen)); markRow();
    spin(list.map(function (x) { return x.id; }));     // a real re-spin: the same task can come up again
  }

  /* ---------- stepping away and back ---------- */
  function minimize() {
    if (!F || F.phase === 'spin' || F.phase === 'choose') return;
    endEdit(true);
    F.min = true; save();
    var b = bar; b.hidden = false; paint();
    var anim = fly(dlg, b.getBoundingClientRect(), true, 340);
    lightsDown(false);
    after(anim, 340, function () { if (F && F.min) dlg.hidden = true; if (anim) anim.cancel(); });
    if (!reduced() && b.animate && !document.hidden) b.animate([{ transform: 'translate(-50%,24px)', opacity: 0 }, { transform: 'translate(-50%,0)', opacity: 1 }], { duration: 380, easing: EASE });
    markRow();
  }
  function restore(quiet) {
    if (!F) return;
    F.min = false; save();
    var from = bar.hidden ? nextBtn.getBoundingClientRect() : bar.getBoundingClientRect();
    bar.hidden = true;
    lightsDown(true); dlg.hidden = false;
    if (!quiet) { var a = fly(dlg, from, false, 460); if (a) dlg.classList.add('flying'); after(a, 460, function () { dlg.classList.remove('flying'); }); }
    drawActs(); paint(); dlg.focus({ preventScroll: true });
  }

  /* ---------- events ---------- */
  nextBtn.addEventListener('click', function () { open(); });
  veil.addEventListener('click', function () { if (F && (F.phase === 'spin')) return skipSpin(); minimize(); });
  dlg.addEventListener('click', function (e) {
    var b = e.target.closest('[data-fo],[data-pre],[data-adj],[data-pick]');
    if (!b) { if (F && F.phase === 'spin') skipSpin(); return; }
    if (b.dataset.pre) return preset(+b.dataset.pre);
    if (b.dataset.adj) return adjust(+b.dataset.adj);
    if (b.dataset.pick != null) return spin(chooseEl._ids, +b.dataset.pick);
    var a = b.dataset.fo;
    if (F && F.phase === 'spin' && a !== 'end' && a !== 'sound') { skipSpin(); if (a !== 'edit') return; }
    if (a === 'sound') { store(SND_KEY, !soundOn()); drawActs(); if (soundOn()) tone(880, .25, .05); }
    else if (a === 'min') minimize();
    else if (a === 'end') end();
    else if (a === 'edit') editTime();
    else if (a === 'pause') togglePause();
    else if (a === 'done') done();
    else if (a === 'skip') skip();
    else if (a === 'respin') respin();
    else if (a === 'more') more();
    else if (a === 'keep') keepGoing();
    else if (a === 'spinnow') spin(chooseEl._ids);
  });
  slices.addEventListener('click', function (e) {
    var s = e.target.closest('.fo-slice'); if (s && F && F.phase === 'choose') { e.stopPropagation(); spin(chooseEl._ids, +s.dataset.i); }
  });
  bar.addEventListener('click', function (e) {
    var b = e.target.closest('[data-fo]'); if (!b) return;
    if (b.dataset.fo === 'open') restore(); else if (b.dataset.fo === 'pause') togglePause(); else if (b.dataset.fo === 'done') done();
  });
  // keys: while the dialog is up it owns the keyboard (Ctrl K and the page's own shortcuts wait)
  window.addEventListener('keydown', function (e) {
    if (!F || dlg.hidden) return;
    e.stopPropagation();
    var inInput = e.target === inEl, onBtn = e.target.closest && e.target.closest('button');
    if (inInput) {
      if (e.key === 'Enter') { e.preventDefault(); endEdit(true); }
      else if (e.key === 'Escape') { e.preventDefault(); endEdit(false); }
      return;
    }
    if (e.key === 'Tab') {
      var f = [].filter.call(dlg.querySelectorAll('button:not([disabled]),input:not([hidden])'), function (n) { return n.offsetParent; });
      if (!f.length) return;
      var i = f.indexOf(document.activeElement);
      if (e.shiftKey && (i <= 0)) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && (i === f.length - 1 || i < 0)) { e.preventDefault(); f[0].focus(); }
      return;
    }
    if (F.phase === 'spin' && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); return skipSpin(); }
    if (e.key === 'Escape') { e.preventDefault(); return F.phase === 'choose' ? end() : (F.phase === 'spin' ? skipSpin() : minimize()); }
    if (F.phase === 'choose' && /^[1-3]$/.test(e.key) && chooseEl._ids[+e.key - 1]) { e.preventDefault(); return spin(chooseEl._ids, +e.key - 1); }
    if (F.phase === 'choose' && (e.key === 's' || e.key === 'S')) { e.preventDefault(); return spin(chooseEl._ids); }
    if (F.phase === 'choose' && e.key === 'Enter' && !onBtn) { e.preventDefault(); return spin(chooseEl._ids, 0); }
    if (onBtn && (e.key === ' ' || e.key === 'Enter')) return;          // a focused button does its own thing
    if (e.key === ' ') { e.preventDefault(); togglePause(); }
    else if (e.key === 'Enter') { e.preventDefault(); done(); }
    else if (e.key === 'ArrowUp' || e.key === 'ArrowDown') { e.preventDefault(); if (F.phase === 'run' || F.phase === 'spin') adjust(e.key === 'ArrowUp' ? 1 : -1); }
  }, true);
  document.addEventListener('visibilitychange', function () { if (!document.hidden) paint(); });

  // the Top 3 redraws (every pull, every edit): keep the focus row marked, and notice a task that changed elsewhere
  window.renderTop3 = (function (orig) { return function () { orig.apply(this, arguments); markRow(); }; })(window.renderTop3);
  document.addEventListener('live:render', function () {
    if (!F || !F.id || F.phase === 'spin' || F.phase === 'choose') return;
    var x = task();
    if (!x) { clear(); close(null); toast('That task was deleted.'); return; }
    if (x.col === 4) { var id = F.id; record('done'); clear(); close(rowRect(id)); return; }
    if (x.t !== titleEl.textContent && F.phase !== 'spin') showTask(x, false);
  });

  /* a session saved before a reload picks up where it was; a reload mid-spin lands on its result */
  function resume() {
    var s = load(KEY); if (!s || F) return;
    var x = taskById(s.id);
    if (!x || x.col === 4) { store(KEY, null); return; }
    F = s;
    var ids = openTasks().map(function (t) { return t.id; });
    if (ids.indexOf(F.id) < 0) ids = [F.id];
    drawSlices(ids);
    var win = slices.children[ids.indexOf(F.id)];
    [].forEach.call(slices.children, function (el) { el.classList.add('lose'); });
    win.classList.remove('lose'); win.classList.add('win'); arc(win, 0, 360);
    dlg.classList.add('landed'); showTask(x, false);
    if (F.phase === 'spin') { F.phase = 'run'; F.runStart = now(); F.endAt = now() + F.setLen; F.pausedLeft = null; F.respinUntil = 0; }
    if (F.phase === 'up') { dlg.classList.add('up'); bar.classList.add('up'); }
    save(); markRow();
    if (F.min) { bar.hidden = false; drawActs(); } else { lightsDown(true); dlg.hidden = false; drawActs(); dlg.focus({ preventScroll: true }); }
    startTimer();
  }
  if (window.__live && window.__live.state && window.__live.state.ready) resume();
  else document.addEventListener('live:ready', resume, { once: true });

  window.__focus = {
    pick: pick, open: open, state: function () { return F; }, left: left, skipSpin: skipSpin,
    running: function () { return !!F && (F.phase === 'run' || F.phase === 'over') && F.pausedLeft == null; }
  };
})();
