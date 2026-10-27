/* growth.js: the Weekly update page as the Growth Update, the page Jack shows Chad in their 1-on-1.
   An ES module (imports TipTap from vendor/tiptap/, like notebook.js), injected by build_web.py after the rest.

   It fills #v-weekly. Export PDF asks the server for the PDF (GET /api/growth/pdf: Edge prints web/print.html,
   which loads this same file in print mode: body.gu-print, read-only, one tall page) and falls back to the print
   dialog on that page if the server can't. The clock button sets the weekly cutoff. Everything comes from
   GET /api/growth (db.growth_update): key numbers
   (last 7 days vs the 7 before, Today's card style), Growth Headlines and Next Week Plan (TipTap editors; the
   page's own pick until you edit, saved 0.8 s after typing with PUT /api/growth), projects as brick towers (one
   brick per task; this week's stack on top; the picker chooses which show), tests (Today's Live tests rows) and
   the log of everything finished. Like the notebook, it stays out of live.js's diff loop. */
import { Editor, StarterKit, Underline, Highlight, TextStyle, Color, Link, Placeholder } from './vendor/tiptap/index.js';

const SAVE_DELAY = 800, REFRESH_MS = 60000;
const SAFE_HREF = /^(https?:\/\/[^\s/]|mailto:[^\s]|#notebook\/\d+$)/i;
const PARTS = { headlines: 'Growth Headlines', plan: 'Next Week Plan' };
const PRINT = document.body.classList.contains('gu-print');      // web/print.html: the PDF's page
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const G = { view: null, root: null, data: null, week: null, eds: {}, pending: {}, timer: null, saving: null,
            confirm: {}, loads: 0, refreshT: null, exporting: false };

const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => Array.prototype.slice.call(r.querySelectorAll(s));
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const use = name => '<svg class="ic" aria-hidden="true"><use href="#i-' + name + '"/></svg>';
const path = (d, w) => '<svg width="' + (w || 16) + '" height="' + (w || 16) + '" viewBox="0 0 16 16" aria-hidden="true"><path d="' + d + '" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"/></svg>';
const IC = { prev: 'M9.5 3.5L5 8l4.5 4.5', next: 'M6.5 3.5L11 8l-4.5 4.5', cal: 'M2.5 4h11v9.5h-11zM2.5 7h11M5.5 2v3M10.5 2v3',
  list: 'M3 4h10M5 8h6M7 12h2', refresh: 'M13 8a5 5 0 1 1-1.5-3.6M13 2.5v3h-3', pdf: 'M8 2.5v8M4.5 7L8 10.5 11.5 7M3 13.5h10',
  clock: 'M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12zM8 5v3.2l2 1.3',
  ul: 'M6 4h8M6 8h8M6 12h8M2.5 4h.01M2.5 8h.01M2.5 12h.01', ol: 'M7 4h7M7 8h7M7 12h7M2 3h1.5v3M2 10h2.5L2 13h3',
  color: 'M4.5 11L8 3l3.5 8M5.8 8.2h4.4', chev: 'M4 6l4 4 4-4' };

function say(msg) { if (typeof toast === 'function') toast(esc(msg)); }
function active() { const v = G.view || document.getElementById('v-weekly'); return !!v && v.classList.contains('is-active'); }
function call(method, p, body, extra) {
  return fetch('/api' + p, Object.assign({
    method, cache: 'no-store', headers: body !== undefined ? { 'Content-Type': 'application/json' } : {},
    body: body !== undefined ? JSON.stringify(body) : undefined
  }, extra || {})).then(r => r.json().catch(() => null).then(j => {
    if (!r.ok) throw new Error((j && j.error) || ('Request failed (' + r.status + ')'));
    return j;
  }));
}

/* ================================================================ mount */
function mount() {
  G.view = document.getElementById('v-weekly');
  if (!G.view || G.root) return !!G.root;
  G.view.classList.add('gu-on');
  G.root = document.createElement('div');
  G.root.className = 'gu';
  G.root.innerHTML =
    '<div class="gu-top"><h1 class="gu-h1">Growth Update</h1>' +
      '<button class="btn gu-export" type="button" data-gu="export">' + path(IC.pdf) + '<span>Export PDF</span></button>' +
      '<div class="gu-sub"><div class="gu-who"></div><div class="gu-wsel"></div></div></div>' +
    '<div class="gu-wrap"><div class="gu-main">' +
      '<section class="gu-sec"><h2>Key numbers</h2><div class="gu-k"></div></section>' +
      '<section class="gu-sec"><h2>Growth Headlines</h2>' + editorShell('headlines', 'Pull the week’s headlines again') + '</section>' +
      '<section class="gu-sec"><div class="gu-sh"><h2>Projects</h2><div class="gu-pick"></div></div><div class="gu-proj"></div></section>' +
      '<section class="gu-sec"><h2>Next Week Plan</h2>' + editorShell('plan', 'Pull in what’s due next week again') + '</section>' +
      '<section class="gu-sec"><h2>Tests</h2><div class="live gu-tests"></div></section>' +
    '</div><aside class="gu-log" aria-label="Everything finished"></aside></div>';
  G.view.insertBefore(G.root, G.view.firstChild);
  G.root.addEventListener('click', onClick);
  G.root.addEventListener('change', onChange);
  document.addEventListener('click', e => { if (!e.target.closest('.gu-pop, [data-gu="weeks"], [data-gu="pick"], [data-gu="sched"]')) closePops(); });
  G.root.addEventListener('keydown', e => {
    if (e.key === 'Escape' && $('.gu-pop:not([hidden])', G.root)) { closePops(); e.stopPropagation(); }
    else if (e.key === 'Enter' && e.target.closest('.gu-schedpop')) { e.preventDefault(); saveSched(); }
  });
  return true;
}

function editorShell(part, refreshLabel) {
  const b = (cmd, label, inner) => '<button type="button" data-cmd="' + cmd + '" aria-label="' + label + '" title="' + label + '">' + inner + '</button>';
  return '<div class="gu-ed" data-part="' + part + '"><div class="gu-tb" role="toolbar" aria-label="Format ' + PARTS[part] + '">' +
    b('h', 'Heading', '<span class="gu-tbt">Heading</span>') + '<span class="gu-sep"></span>' +
    b('bold', 'Bold', '<b>B</b>') + b('italic', 'Italic', '<i>I</i>') + b('underline', 'Underline', '<u>U</u>') +
    b('strike', 'Strikethrough', '<s>S</s>') + '<span class="gu-sep"></span>' +
    b('ul', 'Bulleted list', path(IC.ul)) + b('ol', 'Numbered list', path(IC.ol)) +
    b('color', 'Highlight colour', path(IC.color) + '<i class="gu-sw"></i>') + '<span class="gu-fill"></span>' +
    '<button type="button" class="gu-refresh" data-cmd="refresh" aria-label="' + refreshLabel + '" title="' + refreshLabel + '">' + path(IC.refresh, 15) + '<span>Refresh</span></button>' +
    '</div><div class="gu-host"></div></div>';
}

/* ================================================================ load and render */
function load(week, quiet) {
  const n = ++G.loads;
  return flush().then(() => call('GET', '/growth' + (week ? '?week_start=' + week : ''))).then(d => {
    if (n !== G.loads) return;
    const changed = !G.data || G.data.week !== d.week;
    G.data = d; G.week = d.week;
    render(changed);
  }, err => { if (!quiet) say('Couldn’t load the Growth Update: ' + err.message); });
}

function render(newWeek) {
  const d = G.data;
  $('.gu-who', G.root).innerHTML = d.person ? '<span class="gu-pill"><span class="gu-av">' + esc(d.person.initials) + '</span>' + esc(d.person.name) + '</span>' : '';
  renderWeeks(); renderSched(); renderCards(); renderProjects(); renderTests(); renderLog();
  Object.keys(PARTS).forEach(p => renderEditor(p, newWeek));
  if (PRINT) printReady();
}

/* the weekly cutoff: when a week's report window closes (db.run_weekly_if_due fixes it then). It sits at the foot of
   the week list, since it decides what a week is; Change opens the fields in place. */
function hm12(t) { const p = String(t).split(':'), h = +p[0]; return (h % 12 || 12) + ':' + p[1] + ' ' + (h < 12 ? 'am' : 'pm'); }
function renderSched() {
  const s = G.data.schedule, box = $('.gu-sched', G.root);
  if (!s || !box) return;
  const form = $('.gu-schedpop', box);
  if (form && !form.hidden) return;                         // being changed: leave the fields alone
  box.innerHTML = '<div class="gu-cut">' + path(IC.clock, 14) + '<span>Closes ' + s.day + ' ' + hm12(s.time) + '</span>' +
      '<button type="button" data-gu="sched" aria-expanded="false">Change</button></div>' +
    '<div class="gu-schedpop" hidden><label>Day<select data-sched="day">' +
      DAYS.map(d => '<option' + (d === s.day ? ' selected' : '') + '>' + d + '</option>').join('') + '</select></label>' +
      '<label>Time<input type="time" data-sched="time" value="' + s.time + '"></label>' +
      '<p class="gu-err" hidden></p><button type="button" class="btn sm" data-gu="sched-save">Save</button></div>';
}

function toggleSched(btn) {
  const form = $('.gu-schedpop', G.root), open = form.hidden;
  form.hidden = !open; btn.setAttribute('aria-expanded', String(open));
  if (open) $('select', form).focus();
}

function saveSched() {
  const day = $('[data-sched="day"]', G.root).value, time = $('[data-sched="time"]', G.root).value, err = $('.gu-schedpop .gu-err', G.root);
  call('PUT', '/weekly/schedule', { day, time }).then(() => { closePops(); load(G.week); }, e => { err.textContent = e.message; err.hidden = false; });
}

/* print mode: one page exactly as tall as the content, so the PDF reads like the screen */
function printReady() {
  const fonts = document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve();
  fonts.then(() => requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(() => {
    const h = Math.ceil(document.documentElement.scrollHeight) + 24, w = Math.ceil(document.body.getBoundingClientRect().width);
    let st = document.getElementById('gu-page-size');
    if (!st) { st = document.createElement('style'); st.id = 'gu-page-size'; document.head.appendChild(st); }
    st.textContent = '@page{size:' + w + 'px ' + h + 'px;margin:0}';
    document.title = 'Growth Update – ' + G.data.label;
    document.documentElement.dataset.ready = '1';
    if (/[?&]dialog=1/.test(location.search) && !G.printed) {
      G.printed = true;
      window.addEventListener('afterprint', () => { call('POST', '/growth/' + G.week + '/exported', { how: 'print' }).catch(() => { }); }, { once: true });
      window.print();
    }
  }, 100))));
}

/* Export PDF: the server prints it with Edge; if it can't, the print dialog opens on the same page */
function exportPdf(btn) {
  if (G.exporting || !G.week) return;
  G.exporting = true;
  const label = $('span', btn), was = label.textContent;
  label.textContent = 'Exporting…'; btn.disabled = true;
  const week = G.week, done = () => { G.exporting = false; label.textContent = was; btn.disabled = false; };
  flush().then(() => fetch('/api/growth/pdf?week_start=' + week, { cache: 'no-store' })).then(r => {
    if (!r.ok) throw new Error('fallback');
    const cd = r.headers.get('Content-Disposition') || '', m = /filename\*=UTF-8''([^;]+)/i.exec(cd) || /filename="?([^";]+)"?/i.exec(cd);
    return r.blob().then(b => {
      const a = document.createElement('a'), url = URL.createObjectURL(b);
      a.href = url; a.download = m ? decodeURIComponent(m[1]) : 'Growth Update.pdf';
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      say('Exported.');
      if (window.__live && window.__live.pull) window.__live.pull(true);
    });
  }).catch(() => {
    const w = window.open('print.html?week=' + week + '&dialog=1', '_blank');
    if (!w) say('Couldn’t make the PDF. Allow pop-ups for this page and try again.');
  }).then(done, done);
}

function renderWeeks() {
  const d = G.data, i = d.weeks.findIndex(w => w.week === d.week), cur = d.weeks[i] || { label: d.label };
  const box = $('.gu-wsel', G.root), was = $('.gu-weekpop', box), open = !!(was && !was.hidden);
  const sched = was ? $('.gu-sched', was) : null;           // kept as it is, so a cutoff being changed survives the refresh
  box.innerHTML =
    '<button type="button" data-gu="older" aria-label="Previous week"' + (i >= d.weeks.length - 1 ? ' disabled' : '') + '>' + path(IC.prev, 14) + '</button>' +
    '<button type="button" class="gu-wbtn" data-gu="weeks" aria-haspopup="true" aria-expanded="' + open + '">' + path(IC.cal, 15) + '<span>' + esc(cur.label) + '</span></button>' +
    '<button type="button" data-gu="newer" aria-label="Next week"' + (i <= 0 ? ' disabled' : '') + '>' + path(IC.next, 14) + '</button>' +
    '<div class="gu-pop gu-weekpop"' + (open ? '' : ' hidden') + '><div role="listbox" aria-label="Choose a week">' + d.weeks.map(w =>
      '<button type="button" role="option" data-week="' + w.week + '" aria-selected="' + (w.week === d.week) + '"><span>' + esc(w.label) + '</span>' +
      (w.current ? '<small>This week</small>' : '') + '</button>').join('') + '</div></div>';
  $('.gu-weekpop', box).appendChild(sched || Object.assign(document.createElement('div'), { className: 'gu-sched' }));
}

function spark(c) {
  const now = c.series.filter(v => v != null), all = now.concat(c.prior_series.filter(v => v != null));
  if (now.length < 2) return '';
  const lo = Math.min.apply(null, all), hi = Math.max.apply(null, all), r = hi - lo || 1, n = c.series.length;
  const y = v => (54 - (v - lo) / r * 46).toFixed(1), x = j => (j / (n - 1) * 200).toFixed(1);
  const pts = a => a.map((v, j) => v == null ? null : x(j) + ',' + y(v)).filter(Boolean).join(' ');
  const line = pts(c.series), lastI = c.series.length - 1 - c.series.slice().reverse().findIndex(v => v != null);
  const dotY = (y(c.series[lastI]) / 60 * 100).toFixed(1), dotX = (lastI / (n - 1) * 100).toFixed(1);
  return '<div class="gu-spark"><svg viewBox="0 0 200 60" preserveAspectRatio="none" aria-hidden="true">' +
    '<path class="gu-area" d="M0,60 L' + line.replace(/ /g, ' L') + ' L' + x(lastI) + ',60 Z"/>' +
    '<polyline class="gu-prior" points="' + pts(c.prior_series) + '"/><polyline class="gu-line" points="' + line + '"/></svg>' +
    '<i class="gu-dot" style="left:' + dotX + '%;top:' + dotY + '%"></i></div>';
}

function cardHTML(c, i, flow) {
  const has = c.value != null, pct = c.pct, cls = pct == null ? 'neu' : pct >= 0 ? 'up' : 'down';
  const tip = has && c.window ? ' title="' + esc(c.window[0] + ' to ' + c.window[1] + ' vs the 7 days before') + '"' : '';
  return '<div class="sc"' + tip + '>' + (flow && i ? '<span class="flow">' + use('chev') + '</span>' : '') +
    '<div class="sc-l">' + esc(c.label) + '</div><div class="sc-v">' + esc(has ? c.text : '—') + '</div>' +
    '<div class="sc-d">' + (has && pct != null
      ? '<span class="dl ' + cls + '">' + use(pct >= 0 ? 'up' : 'down') + '<b>' + Math.abs(pct).toFixed(1) + '%</b></span>'
      : '<span class="dl neu">' + (has ? 'No change to compare' : 'No data yet') + '</span>') + '</div>' +
    (has ? spark(c) : '<div class="gu-spark"></div>') + '</div>';
}

function renderCards() {
  const rows = G.data.cards;
  $('.gu-k', G.root).innerHTML = '<section class="score gu-score"><div class="score-b">' + (rows[0] || []).map((c, i) => cardHTML(c, i, true)).join('') + '</div>' +
    ((rows[1] || []).length ? '<div class="score-b gu-k2" style="--n:' + rows[1].length + '">' + rows[1].map((c, i) => cardHTML(c, i, false)).join('') + '</div>' : '') + '</section>';
}

function shownProjects() {
  const d = G.data, list = d.projects_shown;
  return list ? d.projects.filter(p => list.indexOf(p.name) >= 0) : d.projects.filter(p => p.week > 0);
}

function renderProjects() {
  const d = G.data, shown = shownProjects(), names = shown.map(p => p.name);
  const label = shown.length === d.projects.length ? 'All projects' : shown.length + ' of ' + d.projects.length + ' projects';
  const open = !!$('.gu-pick .gu-pop:not([hidden])', G.root);
  $('.gu-pick', G.root).innerHTML = '<button type="button" class="btn sm" data-gu="pick" aria-haspopup="true" aria-expanded="' + open + '">' + path(IC.list, 15) + '<span>' + esc(label) + '</span></button>' +
    '<div class="gu-pop gu-picklist"' + (open ? '' : ' hidden') + '>' + d.projects.map(p =>
      '<label><input type="checkbox" data-proj="' + esc(p.name) + '"' + (names.indexOf(p.name) >= 0 ? ' checked' : '') + '><span>' + esc(p.name) + '</span>' +
      '<small>' + (p.week ? '+' + p.week + ' this week' : 'None this week') + '</small></label>').join('') + '</div>';
  const box = $('.gu-proj', G.root);
  if (!shown.length) { box.innerHTML = '<p class="live-empty">' + (d.projects_shown ? 'No projects chosen. Pick some from the list above.' : 'No project had a task finished this week.') + '</p>'; return; }
  // Brick height and gap are whole screen pixels (devicePixelRatio, so Windows display scaling counts); in CSS pixels a
  // 5px brick on a 125% screen is 6.25 device pixels and each brick rounds its own way, so some look thicker.
  const dpr = window.devicePixelRatio || 1, maxN = Math.max.apply(null, shown.map(p => p.total));
  const gapD = Math.max(1, Math.round(2 * dpr)), bhD = Math.max(2, Math.min(Math.round(6 * dpr), Math.floor(240 * dpr / maxN) - gapD));
  const bh = bhD / dpr, gap = gapD / dpr;
  box.innerHTML = '<div class="gu-towers" style="--bh:' + bh + 'px;--gap:' + gap + 'px;--stack:' + (maxN * (bhD + gapD) / dpr) + 'px">' + shown.map(p => {
    let b = '';
    for (let k = 0; k < p.total; k++) b += '<i class="' + (k < p.done - p.week ? 'e' : k < p.done ? 'w' : 'o') + '"></i>';
    return '<div class="gu-tower" title="' + esc(p.name + ': ' + p.done + ' of ' + p.total + ' tasks done, ' + p.week + ' this week') + '">' +
      '<div class="gu-bricks">' + b + '</div><div class="gu-pn">' + esc(p.name.replace(/^(SPRINT|TEST|Build|GTM): /, '')) + '</div></div>';
  }).join('') + '</div><div class="gu-key"><span><i class="w"></i>This week</span><span><i class="e"></i>Earlier</span><span><i class="o"></i>To do</span></div>';
}

function renderTests() {
  const t = G.data.tests, box = $('.gu-tests', G.root);
  box.innerHTML = t.length ? t.map(x => {
    const pct = x.of ? Math.round(x.day / x.of * 100) : 0;
    const right = x.closed ? 'Closed' : x.left == null ? 'No end date' : x.left === 0 ? 'Ends today' : x.left + (x.left === 1 ? ' day left' : ' days left');
    const left = x.closed ? esc(x.result || x.status) : x.of ? pct + '%' : 'No dates yet';
    return '<a class="lt' + (x.closed ? ' gu-closed' : '') + '" href="#tests/T-' + x.id + '"><div class="lt-n"><span>' + esc(x.title) + '</span>' + use('chev').replace('class="ic"', 'class="ic go"') + '</div>' +
      '<div class="lt-p"><i style="--p:' + (x.closed ? 100 : pct) + '%"></i></div><div class="lt-m"><span>' + left + '</span><span>' + right + '</span></div></a>';
  }).join('') : '<p class="live-empty">No tests running.</p>';
}

function renderLog() {
  const d = G.data;
  $('.gu-log', G.root).innerHTML = '<h2>Everything done<span>' + d.done_count + '</span></h2><p class="gu-lg"><i></i>Revenue work</p>' +
    (d.log.length ? d.log.map(day => '<div class="gu-day"><h3><span>' + esc(day.day) + '</span><span>' + day.items.length + '</span></h3>' +
      day.items.map(it => '<div class="gu-it' + (it.revenue ? ' rv' : '') + '"><i></i><div>' + esc(it.title) + (it.project ? '<small>' + esc(it.project) + '</small>' : '') + '</div></div>').join('') + '</div>').join('')
      : '<p class="live-empty">Nothing finished yet.</p>');
}

/* ================================================================ editors */
function extensions(part) {
  return [StarterKit.configure({ heading: { levels: [3] }, codeBlock: false, blockquote: false, horizontalRule: false, code: false }),
    Underline, TextStyle, Color, Highlight.configure({ multicolor: true }),
    Link.configure({ openOnClick: false, autolink: true, linkOnPaste: true, defaultProtocol: 'https', isAllowedUri: h => SAFE_HREF.test(h),
      HTMLAttributes: { rel: 'noopener noreferrer', target: '_blank' } }),
    Placeholder.configure({ placeholder: part === 'plan' ? 'What’s happening next week' : 'The week’s biggest talking points' })];
}

function docFor(part) { const d = G.data; return d[part] || d['auto_' + part]; }

function renderEditor(part, newWeek) {
  const wrap = $('.gu-ed[data-part="' + part + '"]', G.root), host = $('.gu-host', wrap);
  let ed = G.eds[part];
  if (!ed) {
    ed = G.eds[part] = new Editor({ element: host, extensions: extensions(part), content: docFor(part), editable: !PRINT,
      editorProps: { attributes: { class: 'gu-doc', 'aria-label': PARTS[part], spellcheck: 'true' } },
      onUpdate: ({ editor }) => queue(part, editor.getJSON()),
      onSelectionUpdate: () => toolbar(part), onTransaction: () => toolbar(part) });
    toolbar(part);
    return;
  }
  // a new week replaces the text; the same week only swaps in a fresher pick you haven't edited or aren't typing in
  if (newWeek || (!G.data[part] && !ed.isFocused && !(part in G.pending))) ed.commands.setContent(docFor(part), false);
}

function toolbar(part) {
  const ed = G.eds[part], wrap = ed && $('.gu-ed[data-part="' + part + '"]', G.root);
  if (!wrap) return;
  const on = { h: ed.isActive('heading'), bold: ed.isActive('bold'), italic: ed.isActive('italic'), underline: ed.isActive('underline'),
    strike: ed.isActive('strike'), ul: ed.isActive('bulletList'), ol: ed.isActive('orderedList'), color: ed.isActive('highlight') };
  $$('[data-cmd]', wrap).forEach(b => { if (b.dataset.cmd in on) b.setAttribute('aria-pressed', on[b.dataset.cmd]); });
}

function runCmd(part, cmd, btn) {
  const ed = G.eds[part];
  if (!ed) return;
  if (cmd === 'refresh') return refresh(part, btn);
  const c = ed.chain().focus();
  ({ h: () => c.toggleHeading({ level: 3 }), bold: () => c.toggleBold(), italic: () => c.toggleItalic(), underline: () => c.toggleUnderline(),
     strike: () => c.toggleStrike(), ul: () => c.toggleBulletList(), ol: () => c.toggleOrderedList(),
     color: () => ed.isActive('highlight') ? c.unsetHighlight() : c.setHighlight({ color: 'rgba(217,119,87,.3)' }) })[cmd]().run();
}

/* Refresh puts the page's own pick back. Your edited text asks once first (the button reads "Replace your text?"). */
function refresh(part, btn) {
  if (G.data[part] && !G.confirm[part]) {
    G.confirm[part] = setTimeout(() => { G.confirm[part] = null; $('span', btn).textContent = 'Refresh'; btn.classList.remove('gu-ask'); }, 4000);
    $('span', btn).textContent = 'Replace your text?'; btn.classList.add('gu-ask');
    return;
  }
  clearTimeout(G.confirm[part]); G.confirm[part] = null; $('span', btn).textContent = 'Refresh'; btn.classList.remove('gu-ask');
  delete G.pending[part];
  save({ reset: [part] }).then(() => load(G.week, true)).then(() => { G.eds[part].commands.setContent(docFor(part), false); });
}

/* ================================================================ saving */
function queue(part, val) {
  G.pending[part] = val;
  clearTimeout(G.timer);
  G.timer = setTimeout(flush, SAVE_DELAY);
}

function flush() {
  clearTimeout(G.timer);
  const p = G.pending, keys = Object.keys(p);
  if (!keys.length) return G.saving || Promise.resolve();
  G.pending = {};
  const body = {};
  keys.forEach(k => { body[k === 'projects' ? 'projects_shown' : k] = p[k]; });
  return save(body).catch(() => { keys.forEach(k => { if (!(k in G.pending)) G.pending[k] = p[k]; }); G.timer = setTimeout(flush, 3000); });
}

function save(body) {
  const week = G.week;
  const run = () => call('PUT', '/growth', Object.assign({ week_start: week }, body)).then(r => {
    if (G.data && G.data.week === r.week) {
      G.data.headlines = r.headlines; G.data.plan = r.plan; G.data.projects_shown = r.projects_shown; G.data.edited_at = r.edited_at;
    }
    return r;
  }, err => { say('Couldn’t save the Growth Update: ' + err.message); throw err; });
  G.saving = (G.saving || Promise.resolve()).then(run, run);
  return G.saving;
}

window.addEventListener('beforeunload', () => {
  const p = G.pending;
  if (!G.week || !Object.keys(p).length) return;
  const body = { week_start: G.week };
  Object.keys(p).forEach(k => { body[k === 'projects' ? 'projects_shown' : k] = p[k]; });
  try { fetch('/api/growth', { method: 'PUT', keepalive: true, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }); } catch (e) { }
});

/* ================================================================ events */
function closePops() {
  $$('.gu-pop, .gu-schedpop', G.root || document).forEach(p => { p.hidden = true; });
  $$('[data-gu="weeks"], [data-gu="pick"], [data-gu="sched"]', G.root || document).forEach(b => b.setAttribute('aria-expanded', 'false'));
}

function togglePop(btn) {
  const pop = btn.parentNode.querySelector('.gu-pop'), was = pop.hidden;
  closePops();
  pop.hidden = !was; btn.setAttribute('aria-expanded', String(was));
  if (was) { const f = pop.querySelector('[aria-selected="true"], input, select'); if (f) f.focus(); }
}

function onClick(e) {
  const cmd = e.target.closest('[data-cmd]');
  if (cmd) { e.preventDefault(); runCmd(cmd.closest('.gu-ed').dataset.part, cmd.dataset.cmd, cmd); return; }
  const wk = e.target.closest('[data-week]');
  if (wk) { closePops(); if (wk.dataset.week !== G.week) load(wk.dataset.week); return; }
  const a = e.target.closest('[data-gu]');
  if (!a) return;
  const d = G.data, i = d ? d.weeks.findIndex(w => w.week === d.week) : -1;
  if (a.dataset.gu === 'weeks' || a.dataset.gu === 'pick') togglePop(a);
  else if (a.dataset.gu === 'sched') toggleSched(a);
  else if (a.dataset.gu === 'older' && d && d.weeks[i + 1]) load(d.weeks[i + 1].week);
  else if (a.dataset.gu === 'newer' && d && d.weeks[i - 1]) load(d.weeks[i - 1].week);
  else if (a.dataset.gu === 'export') exportPdf(a);
  else if (a.dataset.gu === 'sched-save') saveSched();
}

function onChange(e) {
  const box = e.target.closest('[data-proj]');
  if (!box) return;
  const names = $$('.gu-picklist [data-proj]', G.root).filter(x => x.checked).map(x => x.dataset.proj);
  G.data.projects_shown = names;
  renderProjects();
  const again = $('.gu-picklist [data-proj="' + CSS.escape(box.dataset.proj) + '"]', G.root);
  if (again) again.focus();
  queue('projects', names);
}

// zooming or moving the window to another screen changes devicePixelRatio: size the bricks again
let lastDpr = window.devicePixelRatio;
window.addEventListener('resize', () => {
  if (window.devicePixelRatio === lastDpr) return;
  lastDpr = window.devicePixelRatio;
  if (G.data && $('.gu-proj', G.root)) renderProjects();
});

/* ================================================================ routing */
function onRoute() {
  setTimeout(() => {
    if (!active()) { flush(); return; }
    if (!mount()) return;
    load(G.week);
  }, 0);
}

function start() {
  if (PRINT) {                     // the PDF's page: one week, read-only, no refreshing
    const m = /[?&]week=(\d{4}-\d{2}-\d{2})/.exec(location.search);
    if (mount()) load(m ? m[1] : null);
    return;
  }
  window.addEventListener('hashchange', onRoute);
  // the mockup shows a view by toggling .is-active (also after the loading screen, with no hash change)
  const v = document.getElementById('v-weekly');
  let was = active();
  if (v) new MutationObserver(() => { const on = v.classList.contains('is-active'); if (on !== was) { was = on; onRoute(); } })
    .observe(v, { attributes: true, attributeFilter: ['class'] });
  window.addEventListener('focus', () => { if (active() && G.data) load(G.week, true); });
  G.refreshT = setInterval(() => { if (active() && G.data && !document.hidden) load(G.week, true); }, REFRESH_MS);
  onRoute();
}

window.__growth = { state: G, load: d => load(d), flush };
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
