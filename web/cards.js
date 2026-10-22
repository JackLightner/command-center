/* cards.js: live code cards on a board (imported by boards.js). A card is an Excalidraw 'embeddable' element whose link
   starts with CARD_LINK; its code lives in the element's customData.card = { name, html, css, js, width }. boarddoc.py
   checks the same shape.

   The card runs as a real page in a sandboxed frame: scripts, forms and pop-ups work, but its origin is opaque
   ("null"), so it can't read the dashboard, its storage or its cookies, and api.py refuses API calls from it. The page
   is laid out at the card's width (Desktop 1440, Tablet 768, Mobile 390 or custom) and scaled to fit the card, so
   resizing the card on the board never reflows it. Script errors are posted back (bdCard / error) and shown on the
   card and in the editor.

   The editor panel (CodeMirror, saved in vendor/codemirror/ by tools/vendor_codemirror.py) sits beside the board, not
   inside Excalidraw's container, so keys typed into it never reach the board's shortcuts. */
import { basicSetup, EditorView, EditorState, syntaxHighlighting, html as htmlLang, css as cssLang, javascript as jsLang,
  oneDarkHighlightStyle } from './vendor/codemirror/index.js';

export const CARD_LINK = 'https://card.invalid/';
export const WIDTHS = [['Desktop', 1440], ['Tablet', 768], ['Mobile', 390]];
export const STARTER = { name: '', html: '<h1>New card</h1>\n', css: 'body {\n  margin: 0;\n  padding: 48px;\n  font-family: system-ui, sans-serif;\n}\n', js: '', width: 1440 };
export const SANDBOX = 'allow-scripts allow-forms allow-modals allow-popups';
const TABS = [['html', 'HTML'], ['css', 'CSS'], ['js', 'JS']];

export function isCard(el) { return !!el && el.type === 'embeddable' && !el.isDeleted && String(el.link || '').startsWith(CARD_LINK); }
export function cardOf(el) { return Object.assign({}, STARTER, (el && el.customData && el.customData.card) || {}); }

/* the page a card runs: its HTML (a fragment, or a whole document), CSS in the head, JS at the end of the body.
   report=true is the board's copy: the error reporter, a viewport as wide as the card's page and a white backdrop.
   Exports (copy, download) are the plain page: a phone-friendly viewport, nothing added. */
export function buildDoc(card, id, report) {
  const css = String(card.css || '').replace(/<\/style/gi, '<\\/style'), js = String(card.js || '').replace(/<\/script/gi, '<\\/script');
  const own = /<meta[^>]+name=["']?viewport/i.test(card.html || '');       // a pasted page that sets its own viewport keeps it
  const head = '<meta charset="utf-8">' + (own ? '' : '<meta name="viewport" content="' + (report ? 'width=' + (card.width || 1440) : 'width=device-width, initial-scale=1') + '">') +
    (report ? '<script>(function(){var id=' + JSON.stringify(String(id)) + ';function send(m){try{parent.postMessage({bdCard:id,error:String(m).slice(0,300)},"*")}catch(e){}}' +
      'addEventListener("error",function(e){send((e.message||"Error")+(e.lineno&&e.lineno>=window.__jsLine?" (JS line "+(e.lineno-window.__jsLine+1)+")":""))});' +
      'addEventListener("unhandledrejection",function(e){send(e.reason&&e.reason.message||e.reason)})})()<\/script>' : '') +
    (report ? '<style>html{background:#fff}</style>' : '') + (css.trim() ? '<style>\n' + css + '\n</style>' : '');
  let html = String(card.html || ''), doc;
  const tail = js.trim() ? '<script>\n' + js + '\n</script>' : '';
  if (/<html[\s>]|<!doctype/i.test(html)) {                                // a whole page pasted in: slot ours into it
    if (/<head[^>]*>/i.test(html)) html = html.replace(/<head[^>]*>/i, m => m + head);
    else html = html.replace(/<html[^>]*>/i, m => m + '<head>' + head + '</head>');
    doc = /<\/body>/i.test(html) ? html.replace(/<\/body>/i, tail + '</body>') : html + tail;
  } else {
    doc = '<!doctype html><html><head>' + head + '</head><body>\n' + html + '\n' + tail + '</body></html>';
  }
  if (report && tail) {                                                    // where the JS starts, so errors can say "JS line 3"
    const at = doc.lastIndexOf('<script>\n' + js);
    doc = doc.replace('var id=', 'window.__jsLine=' + (doc.slice(0, at).split('\n').length + 1) + ';var id=');
  }
  return doc;
}

/* ---- errors posted back from running cards */
const ERR = new Map(), LISTENERS = new Set();
function setErr(id, msg) { if (msg) ERR.set(id, msg); else ERR.delete(id); LISTENERS.forEach(f => f(id)); }
export function cardError(id) { return ERR.get(id) || ''; }
export function onCardError(f) { LISTENERS.add(f); return () => LISTENERS.delete(f); }
window.addEventListener('message', e => {
  const d = e.data;
  if (!d || typeof d.bdCard !== 'string' || typeof d.error !== 'string') return;
  const frame = [...document.querySelectorAll('iframe[data-card]')].find(f => f.contentWindow === e.source);
  if (frame && frame.dataset.card === d.bdCard) setErr(d.bdCard, d.error);   // only a card's own frame can report for it
});

/* the React component Excalidraw draws inside a card (renderEmbeddable) */
export function makeCardFrame(React) {
  const h = React.createElement;
  return function CardFrame({ el }) {
    const card = cardOf(el), key = [card.html, card.css, card.js, card.width].join('\u0000');
    const [doc, setDoc] = React.useState(() => buildDoc(card, el.id, true));
    const [err, setE] = React.useState(() => cardError(el.id));
    React.useEffect(() => {                                              // re-run the page a moment after typing stops
      const t = setTimeout(() => { setErr(el.id, ''); setDoc(buildDoc(card, el.id, true)); }, 350);
      return () => clearTimeout(t);
    }, [key]);
    React.useEffect(() => onCardError(id => { if (id === el.id) setE(cardError(id)); }), [el.id]);
    const W = card.width || 1440, scale = el.width / W, H = Math.max(1, Math.round(el.height / scale));
    return h('div', { className: 'bd-card' },
      h('iframe', {
        srcDoc: doc, sandbox: SANDBOX, title: card.name || 'Code card', 'data-card': el.id, referrerPolicy: 'no-referrer',
        style: { width: W + 'px', height: H + 'px', transform: 'scale(' + scale + ')' }
      }),
      err ? h('div', { className: 'bd-card-err', title: err }, err) : null);
  };
}

/* ---- the editor panel */
const edTheme = EditorView.theme({
  '&': { height: '100%', fontSize: '13px', backgroundColor: 'transparent', color: 'var(--text)' },
  '.cm-scroller': { fontFamily: '"Cascadia Mono", Consolas, monospace', lineHeight: '1.55' },
  '.cm-gutters': { backgroundColor: 'transparent', color: 'var(--text-3)', border: 'none' },
  '.cm-activeLine, .cm-activeLineGutter': { backgroundColor: 'rgba(250, 246, 236, .04)' },
  '.cm-cursor': { borderLeftColor: 'var(--accent)' },
  '&.cm-focused .cm-selectionBackground, .cm-selectionBackground, ::selection': { backgroundColor: 'rgba(217, 119, 87, .28) !important' },
  '.cm-tooltip': { backgroundColor: 'var(--surface-2)', border: '1px solid var(--line-2)', color: 'var(--text)' },
  '.cm-panels': { backgroundColor: 'var(--surface-2)', color: 'var(--text)' }
}, { dark: true });
const LANGS = { html: () => htmlLang(), css: () => cssLang(), js: () => jsLang() };

/* hooks: get(id) -> the element or null, update(id, patch) writes customData.card, onClose() */
export function cardEditor(hooks) {
  const root = document.createElement('aside');
  root.className = 'bd-ed'; root.hidden = true;
  root.setAttribute('role', 'dialog'); root.setAttribute('aria-label', 'Code card');
  const icon = d => '<svg class="ic" viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
  root.innerHTML = '<header class="bd-ed-head"><input class="bd-ed-name" placeholder="Untitled card" aria-label="Card name" spellcheck="false">' +
    '<button class="bd-ed-x" data-cardact="copy" title="Copy the page’s HTML" aria-label="Copy the page’s HTML">' + icon('M9 9h10v10H9zM5 15V5h10') + '</button>' +
    '<button class="bd-ed-x" data-cardact="download" title="Download as an .html file" aria-label="Download as an .html file">' + icon('M12 4v11M7 10l5 5 5-5M5 20h14') + '</button>' +
    '<button class="bd-ed-x" data-cardact="attach" title="Attach to a task or campaign" aria-label="Attach to a task or campaign">' + icon('M16.5 6.5l-7.8 7.8a2 2 0 0 0 2.8 2.8l7.8-7.8a4 4 0 0 0-5.6-5.6l-7.8 7.8a6 6 0 0 0 8.5 8.5L20 14') + '</button>' +
    '<button class="bd-ed-x" data-close aria-label="Close" title="Close (Esc)">' + icon('M6 6l12 12M18 6L6 18') + '</button></header>' +
    '<div class="bd-ed-bar"><div class="bd-ed-tabs" role="tablist">' + TABS.map(t => '<button role="tab" data-tab="' + t[0] + '">' + t[1] + '</button>').join('') + '</div>' +
    '<div class="bd-ed-w" role="radiogroup" aria-label="Page width">' + WIDTHS.map(w => '<button role="radio" data-w="' + w[1] + '" title="' + w[1] + ' px">' + w[0] + '</button>').join('') +
    '<input class="bd-ed-wn" type="number" min="200" max="4000" step="10" aria-label="Custom width in pixels"></div></div>' +
    '<div class="bd-ed-code"></div><div class="bd-ed-err" role="status" hidden></div>';
  const $ = s => root.querySelector(s);
  let id = null, tab = 'html', states = {}, timer = null, pending = {}, view = null, unsub = null;

  function card() { const el = id && hooks.get(id); return el ? cardOf(el) : null; }
  function stateFor(k, text) {
    return EditorState.create({
      doc: text, extensions: [basicSetup, LANGS[k](), syntaxHighlighting(oneDarkHighlightStyle), edTheme, EditorView.lineWrapping,
        EditorView.updateListener.of(u => { if (u.docChanged) queue(k, u.state.doc.toString()); })]
    });
  }
  function queue(k, text) { pending[k] = text; clearTimeout(timer); timer = setTimeout(flush, 250); }
  function flush() { clearTimeout(timer); if (id && Object.keys(pending).length) hooks.update(id, pending); pending = {}; }
  function drawTabs() {
    root.querySelectorAll('[data-tab]').forEach(b => { b.setAttribute('aria-selected', b.dataset.tab === tab); b.tabIndex = b.dataset.tab === tab ? 0 : -1; });
    const c = card(); if (!c) return;
    root.querySelectorAll('[data-w]').forEach(b => b.setAttribute('aria-checked', +b.dataset.w === +c.width));
    const wn = $('.bd-ed-wn'); if (document.activeElement !== wn) wn.value = c.width;
  }
  function drawErr() { const e = id ? cardError(id) : '', box = $('.bd-ed-err'); box.hidden = !e; box.textContent = e; }
  function show(k) {
    tab = k; drawTabs();
    if (!view) view = new EditorView({ state: states[k], parent: $('.bd-ed-code') });
    else view.setState(states[k]);
  }

  root.addEventListener('click', e => {
    const t = e.target.closest('[data-tab]'); if (t) { show(t.dataset.tab); view.focus(); return; }
    const w = e.target.closest('[data-w]'); if (w) { flush(); hooks.update(id, { width: +w.dataset.w }); drawTabs(); return; }
    if (e.target.closest('[data-close]')) close();
    const a = e.target.closest('[data-cardact]'); if (a) { flush(); act(a.dataset.cardact, a); }
  });

  /* the card as a page of its own: copied, downloaded (no error reporter), or attached to a task */
  function act(what, btn) {
    const c = card(); if (!c) return;
    const page = buildDoc(c, id, false), file = (c.name || 'card').trim().replace(/[^\w.-]+/g, '-').replace(/^-+|-+$/g, '').toLowerCase() || 'card';
    if (what === 'copy') navigator.clipboard.writeText(page).then(() => hooks.say('Copied the page’s HTML'), () => hooks.say('Couldn’t copy; try again'));
    if (what === 'download') {
      const a = document.createElement('a');
      a.href = URL.createObjectURL(new Blob([page], { type: 'text/html' })); a.download = file + '.html';
      document.body.appendChild(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    }
    if (what === 'attach') hooks.attach(id, btn);
  }
  root.addEventListener('input', e => {
    if (e.target.matches('.bd-ed-name')) hooks.update(id, { name: e.target.value });
  });
  root.addEventListener('change', e => {
    if (!e.target.matches('.bd-ed-wn')) return;
    const n = Math.round(+e.target.value);
    if (n >= 200 && n <= 4000) { flush(); hooks.update(id, { width: n }); }
    drawTabs();
  });
  root.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); return; }
    const t = e.target.closest('[data-tab]');
    if (t && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
      const i = TABS.findIndex(x => x[0] === tab), n = TABS[(i + (e.key === 'ArrowRight' ? 1 : TABS.length - 1)) % TABS.length][0];
      show(n); root.querySelector('[data-tab="' + n + '"]').focus();
    }
  });

  function open(cardId) {
    if (id === cardId && !root.hidden) return;
    flush();
    id = cardId;
    const c = card(); if (!c) return;
    states = {}; TABS.forEach(t => { states[t[0]] = stateFor(t[0], c[t[0]] || ''); });
    $('.bd-ed-name').value = c.name || '';
    root.hidden = false; hooks.onOpen && hooks.onOpen(id);
    if (!unsub) unsub = onCardError(x => { if (x === id) drawErr(); });
    show(c.html.trim() || !(c.css.trim() || c.js.trim()) ? (tab || 'html') : 'css');
    drawErr();
  }
  function close() {
    if (root.hidden) return;
    flush(); root.hidden = true; id = null;
    if (unsub) { unsub(); unsub = null; }
    hooks.onClose();
  }
  /* the card changed outside the panel (Claude, Undo): show it, unless you are typing here */
  function sync() {
    if (!id || root.hidden) return;
    const el = hooks.get(id);
    if (!el) { close(); return; }
    if (root.contains(document.activeElement) || Object.keys(pending).length) { drawTabs(); return; }
    const c = cardOf(el); let changed = false;
    TABS.forEach(t => { if (states[t[0]].doc.toString() !== (c[t[0]] || '')) { states[t[0]] = stateFor(t[0], c[t[0]] || ''); changed = true; } });
    if (changed) view.setState(states[tab]);
    $('.bd-ed-name').value = c.name || '';
    drawTabs();
  }
  return { el: root, open, close, sync, flush, current: () => (root.hidden ? null : id), destroy() { flush(); if (view) view.destroy(); if (unsub) unsub(); root.remove(); } };
}
