/* boards.js: a Notebook page of kind 'board', a Miro-style whiteboard (Excalidraw, saved locally in vendor/excalidraw/
   by tools/vendor_excalidraw.py). notebook.js imports this the first time a board opens, so the 6 MB editor only
   loads for boards, and it owns everything else (tree, title, saving, conflicts, Trash).

   The board's doc is { type: 'board', elements, background } (app/boarddoc.py checks it; the server works out
   `files`). Images are uploaded the moment they land (generateIdForFile), so an image's fileId IS its upload name
   and it loads from /api/files/<name>. Where you were looking (scroll + zoom) is kept per board in this browser,
   not on the server, so panning around never counts as an edit.

   Controls on top of Excalidraw's own: the mouse wheel zooms toward the pointer (a trackpad still scrolls, pinch
   still zooms), and holding the wheel button pans (Excalidraw's). Classes start with bd-. */
import { Excalidraw, MainMenu, React, createRoot, getSceneVersion, FONT_FAMILY } from './vendor/excalidraw/index.js';

const h = React.createElement;
const ZOOM_MIN = 0.1, ZOOM_MAX = 30, ZOOM_STEP = 1.1;
const IMAGE_TYPES = /^image\/(png|jpeg|gif|webp)$/;

function remember(key, val) { try { if (val === undefined) return localStorage.getItem(key); localStorage.setItem(key, val); } catch (e) { } return null; }

/* a mouse wheel notch (whole-number steps, nothing sideways) zooms; a trackpad's small, fractional, two-axis scroll pans */
function isWheelNotch(e) { return e.deltaX === 0 && Number.isInteger(e.deltaY) && Math.abs(e.deltaY) >= 50; }

export function mountBoard(host, note, hooks) {
  const viewKey = 'bd.view.' + note.id;
  let api = null, root = null, baseline = null, pointer = false, viewTimer = null;
  let saved = null; try { saved = JSON.parse(remember(viewKey) || 'null'); } catch (e) { }

  const doc = note.doc || {};
  const filesOf = d => Object.keys(d.files || {}).map(id => ({ id, dataURL: '/api/files/' + id, mimeType: d.files[id].mimeType, created: 0 }));
  const sceneKey = (els, st) => getSceneVersion(els) + '|' + st.viewBackgroundColor;

  function onChange(els, st) {
    const key = sceneKey(els, st);
    if (baseline === null) baseline = key;                              // the first call is the board as loaded
    else if (key !== baseline) { baseline = key; hooks.onChange(); }
    clearTimeout(viewTimer);
    viewTimer = setTimeout(() => remember(viewKey, JSON.stringify({ scrollX: st.scrollX, scrollY: st.scrollY, zoom: st.zoom.value })), 400);
  }

  async function generateIdForFile(file) {                             // upload now; the upload's name becomes the image's id
    if (!IMAGE_TYPES.test(file.type)) { hooks.say('Only PNG, JPG, GIF and WebP images can go on a board.'); throw new Error('unsupported image'); }
    const fd = new FormData(); fd.append('file', file);
    hooks.uploading(1);
    try {
      const r = await fetch('/api/files', { method: 'POST', body: fd });
      const j = await r.json().catch(() => null);
      if (!r.ok) throw new Error((j && j.error) || 'Upload failed (' + r.status + ')');
      return j.name;
    } catch (e) { hooks.say('Couldn’t add that image: ' + (e.message === 'Failed to fetch' ? 'can’t reach the server' : e.message)); throw e; }
    finally { hooks.uploading(-1); }
  }

  function onWheel(e) {                                                // capture phase, before Excalidraw's own wheel handling
    if (!api || e.ctrlKey || e.metaKey || !isWheelNotch(e)) return;
    if (e.target.closest && !e.target.closest('.excalidraw__canvas, .excalidraw-container')) return;
    if (e.target.closest && e.target.closest('.Island, .dropdown-menu, .sidebar, .Modal, .popover')) return;   // menus scroll as usual
    e.preventDefault(); e.stopPropagation();
    const st = api.getAppState(), z = st.zoom.value;
    const nz = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, e.deltaY < 0 ? z * ZOOM_STEP : z / ZOOM_STEP));
    if (nz === z) return;
    const cx = e.clientX - st.offsetLeft, cy = e.clientY - st.offsetTop;   // keep the point under the pointer still
    api.updateScene({ appState: { zoom: { value: nz }, scrollX: st.scrollX + cx / nz - cx / z, scrollY: st.scrollY + cy / nz - cy / z } });
  }

  function onKey(e) {                                                  // Ctrl K is the app's search everywhere, boards too
    if (!(e.ctrlKey || e.metaKey) || e.key.toLowerCase() !== 'k') return;
    e.preventDefault(); e.stopPropagation();
    const i = document.querySelector('.gbar .search input'); if (i) { i.focus(); i.select(); }
  }

  const D = MainMenu.DefaultItems;
  function Board() {
    return h(Excalidraw, {
      excalidrawAPI: a => { api = a; },
      initialData: {
        elements: doc.elements || [],
        files: Object.fromEntries(filesOf(doc).map(f => [f.id, f])),
        appState: Object.assign({
          viewBackgroundColor: doc.background || '#ffffff', currentItemRoughness: 0, currentItemFontFamily: FONT_FAMILY.Nunito,
          currentItemRoundness: 'round', currentItemStrokeWidth: 1
        }, saved ? { scrollX: saved.scrollX, scrollY: saved.scrollY, zoom: { value: saved.zoom } } : {}),
        scrollToContent: !saved
      },
      theme: 'dark', langCode: 'en', autoFocus: false, handleKeyboardGlobally: false,
      UIOptions: { canvasActions: { loadScene: false, saveToActiveFile: false, export: false, toggleTheme: false } },
      onChange, generateIdForFile,
      onPointerDown: () => { pointer = true; },
      onPointerUp: () => { pointer = false; }
    }, h(MainMenu, null, D.SaveAsImage && h(D.SaveAsImage), D.SearchMenu && h(D.SearchMenu), D.Help && h(D.Help),
      D.ClearCanvas && h(D.ClearCanvas), h(MainMenu.Separator), D.ChangeCanvasBackground && h(D.ChangeCanvasBackground)));
  }

  const box = document.createElement('div');
  box.className = 'bd-host';
  host.appendChild(box);
  box.addEventListener('wheel', onWheel, { capture: true, passive: false });
  box.addEventListener('keydown', onKey, true);
  root = createRoot(box);
  root.render(h(Board));

  return {
    /* the board as it is now, for saving */
    getDoc() {
      if (!api) return doc;
      return { type: 'board', elements: api.getSceneElements(), background: api.getAppState().viewBackgroundColor };
    },
    /* true while you are in the middle of something (drawing, dragging, typing on the board) */
    busy() {
      if (!api) return false;
      const st = api.getAppState();
      return pointer || !!(st.editingTextElement || st.newElement || st.multiElement || st.selectedElementsAreBeingDragged ||
        st.resizingElement || st.editingLinearElement || st.activeEmbeddable) || box.contains(document.activeElement) && /^(INPUT|TEXTAREA)$/.test(document.activeElement.tagName);
    },
    /* a newer version from the server (Claude, another tab): swap it in where you are looking, without counting it as an edit */
    replace(next) {
      if (!api) return;
      baseline = null;
      api.addFiles(filesOf(next));
      api.updateScene({ elements: next.elements || [], appState: { viewBackgroundColor: next.background || '#ffffff' } });
    },
    focus() { const c = box.querySelector('.excalidraw'); if (c) c.focus(); },
    api: () => api,                                                     // Excalidraw's own API (console, tests)
    destroy() {
      clearTimeout(viewTimer);
      box.removeEventListener('wheel', onWheel, { capture: true });
      box.removeEventListener('keydown', onKey, true);
      if (root) root.unmount();
      box.remove();
      root = null; api = null;
    }
  };
}
