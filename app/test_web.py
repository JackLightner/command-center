"""Run: python app/test_web.py -- builds the live page from the mockup and checks it is served."""
import os
import re
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "web.db")
sys.path.insert(0, HERE)

subprocess.run([sys.executable, os.path.join(ROOT, "build_web.py")], check=True, stdout=subprocess.DEVNULL)
import api  # noqa: E402

c = api.app.test_client()
H = {"Host": "127.0.0.1:5000"}

page = c.get("/", headers=H)
html = page.get_data(as_text=True)
assert page.status_code == 200
assert '<script src="live.js"></script>' in html and html.index("live.js") > html.rindex("<script>"), \
    "live.js must load after the mockup's own script"
assert 'href="live.css"' in html and 'class="live-loading"' in html and 'id="live-fatal"' in html
assert html.count("<script src=") == 12 and "</body>" in html
assert html.index('src="campaigns.js"') > html.index('src="live.js"'), "campaigns.js builds on live.js"
assert 'href="campaigns.css"' in html
assert html.index('src="reorder.js"') > html.index('src="live.js"'), "reorder.js builds on live.js"
assert html.index('src="wrapup.js"') > html.index('src="live.js"'), "wrapup.js builds on live.js"
assert html.index('src="liftoff.js"') > html.index('src="wrapup.js"') and 'href="liftoff.css"' in html, "liftoff.js plays after wrapup.js"
for name, marker in (("live.js", "syncAll"), ("live.css", "live-loading"), ("wrapup.js", "makePicker"),
                     ("wrapup.css", "wr-slot"), ("liftoff.js", "__liftoff"), ("liftoff.css", "lo-plane"), ("reorder.js", "rd-grip"), ("reorder.css", "rd-ghost"),
                     ("campaigns.js", "v-campaigns"), ("campaigns.css", "cmp-row")):
    r = c.get("/" + name, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), name
assert c.get("/nope.js", headers=H).status_code == 404

# the Admin menu and Changelog page: added to the mockup's sidebar and router, reads /api/changelog
assert html.index('src="admin.js"') > html.index('src="campaigns.js"') and 'href="admin.css"' in html
for name, marker in (("admin.js", "v-admin"), ("admin.css", "adm-foot")):
    r = c.get("/" + name, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), name
assert 'class="rail"' in html and 'id="main"' in html, "admin.js puts its menu in the mockup's .rail and its page in #main"
assert c.get("/api/changelog", headers=H).json["releases"], "the Changelog page needs releases from CHANGELOG.md"

# collapsible panels: hooks the mockup's .rail / .brand and the notebook's .nb-side / .nb-bar
assert html.index('src="collapse.js"') > html.index('src="admin.js"') and 'href="collapse.css"' in html
for name, marker in (("collapse.js", "cc.pages.board"), ("collapse.css", "col-rail-off")):
    r = c.get("/" + name, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), name
nbjs = open(os.path.join(ROOT, "web", "notebook.js"), encoding="utf-8").read()
assert all(s in nbjs for s in ('class="nb-side"', 'class="nb-bar"', "nb-title")) and 'class="brand"' in html, \
    "collapse.js needs .nb-side, .nb-bar and the rail's .brand"

# the beat on At A Glance: wraps renderGlance after live.js, plays only when the numbers themselves changed
assert html.index('src="beat.js"') > html.index('src="live.js"') and 'href="beat.css"' in html
for name, marker in (("beat.js", "__beat"), ("beat.css", "beat-ring")):
    r = c.get("/" + name, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), name
for hook in ('aria-label="At A Glance"', 'data-m="trials"', 'class="sc-v"', 'class="dl', "function renderGlance", "function drawTrend", 'id="v-today"'):
    assert hook in html, "beat.js needs the mockup's " + hook

# focus mode: takes over Next action, spins the open Top 3, completes through the mockup's setStatus
assert html.index('src="focus.js"') > html.index('src="live.js"') and 'href="focus.css"' in html
for name, marker in (("focus.js", "__focus"), ("focus.css", "fo-veil")):
    r = c.get("/" + name, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), name
for hook in ('id="nextBtn"', 'id="top3"', 'class="app"', "function renderTop3", "function setStatus",
             "function taskById", "function toast(", "function chip(", "var FW=", 'id="i-chd"', 'id="i-x"', 'id="i-zap"'):
    assert hook in html, "focus.js needs the mockup's " + hook
focusjs = open(os.path.join(ROOT, "web", "focus.js"), encoding="utf-8").read()
focuscss = open(os.path.join(ROOT, "web", "focus.css"), encoding="utf-8").read()
assert 'data-fo="spinnow"' in focusjs and "putTime" in focusjs and 'data-tl="8"' in focuscss, "choice screen / long clock"
# focus on any task: a play button on board rows and cards, a session kept on the server as it runs
# log time by hand (focus.js) and the release before / after (usage.js)
assert "data-fo-log" in focusjs and "'/focus/log'" in focusjs and ".fo-lp" in focuscss and 'id="i-clock"' in html
usagejs = open(os.path.join(ROOT, "web", "usage.js"), encoding="utf-8").read()
assert "/api/usage/release" in usagejs and "us-impact" in usagejs and "data-us-rel" in usagejs
# Admin > Usage: usage.js after admin.js, a page of its own inside #v-admin, Today's card classes
assert html.index('src="usage.js"') > html.index('src="admin.js"') and 'href="usage.css"' in html
r = c.get("/usage.js", headers=H)
assert r.status_code == 200 and "dataset.page = 'usage'" in r.get_data(as_text=True)
adminjs = open(os.path.join(ROOT, "web", "admin.js"), encoding="utf-8").read()
assert 'class="adm-page" data-page="changelog"' in adminjs and "admin:page" in adminjs and "ADM.route = onRoute" in adminjs
for hook in ('class="score"', 'class="score-b"', ".sc-l{", ".sc-v{", ".sc-d{", ".dl.up", "function chip(", "var LOOPS="):
    assert hook in html, "usage.js needs the mockup's " + hook
# page events: track.js after focus.js, reading the mockup's own state and functions
assert html.index('src="track.js"') > html.index('src="focus.js"')
r = c.get("/track.js", headers=H)
trackjs = r.get_data(as_text=True)
assert r.status_code == 200 and "window.track" in trackjs
assert "addEventListener('click'" in trackjs and "target: go" in trackjs, "a mouse pick on a Ctrl K result is a pick, not a miss"
for hook in ("var P={", "pMode=", "function renderToolbar", "function openThread", "function cpOpen", 'class="tundo"',
             "id=\"toast\"", "spop button[data-go]", "function searchRender"):
    assert hook in html, "track.js needs the mockup's " + hook
assert "window.track('action', { area: 'slash'" in open(os.path.join(ROOT, "web", "notebook.js"), encoding="utf-8").read()
assert "data-fo-go" in focusjs and ".fo-go" in focuscss and "'/focus/sessions'" in focusjs and "/end'" in focusjs
for hook in ("function renderTable", "function renderBoard", 'class="c-task"', "'<article class=\"card'", "donecard"):
    assert hook in html, "the focus play button needs the mockup's " + hook
livejs = open(os.path.join(ROOT, "web", "live.js"), encoding="utf-8").read()
assert "__focus" in livejs and "live:ready" in livejs and "_sid" in livejs, "focus.js relies on live.js"

# the Notebook: an ES module importing the saved TipTap copy, so .js must be served as JavaScript
assert html.index('<script type="module" src="notebook.js">') > html.index('src="campaigns.js"') and 'href="notebook.css"' in html
for path, marker in (("/notebook.js", "v-notebook"), ("/vendor/tiptap/index.js", "StarterKit"),
                     ("/vendor/tiptap/tiptap-core.js", "Editor"), ("/notebook.css", "nb-prose")):
    r = c.get(path, headers=H)
    assert r.status_code == 200 and marker in r.get_data(as_text=True), path
    assert r.mimetype in ("text/javascript", "application/javascript", "text/css"), (path, r.mimetype)
nbjs = open(os.path.join(ROOT, "web", "notebook.js"), encoding="utf-8").read()
for marker in ("B('mergeCells'", "B('splitCell'", 'data-tmode="table"', 'data-tmode="text"', "NB.tableMode", "KEEP_ON_TURN"):
    assert marker in nbjs, "notebook.js lost " + marker + " (merge / split cells, the text <-> table toolbar swap, alignment kept on Turn into)"
vend = os.path.join(ROOT, "web", "vendor", "tiptap")
idx =open(os.path.join(vend, "index.js"), encoding="utf-8").read()
for name in re.search(r"import \{([^}]*)\} from './vendor/tiptap/index.js'", nbjs).group(1).split(","):
    assert re.search(r"\b" + name.strip() + r"\b", idx), "vendor/tiptap/index.js doesn't export " + name.strip()
for spec in re.findall(r"from '\./vendor/tiptap/([^']+)'", nbjs):
    assert os.path.exists(os.path.join(vend, spec)), "notebook.js imports vendor/tiptap/" + spec + ", which isn't saved"
for f in os.listdir(vend):
    if f.endswith(".js"):
        src = open(os.path.join(vend, f), encoding="utf-8").read()
        for spec in re.findall(r"""(?:from|import)\s*\(?\s*["']([^"']+)["']""", src):
            assert spec.startswith("./") and os.path.exists(os.path.join(vend, spec[2:])), f + " imports " + spec + " (not saved locally)"
for fn in ("searchIndex", "searchRender", "toastUndo", "toast", "route", "safeHref", "openThread"):
    assert ("function " + fn + "(") in html, "notebook.js hooks the mockup function " + fn + " (Ctrl K search, Undo, routing, links)"
assert 'class="search"' in html and "spop" in html, "notebook.js adds notes to the mockup's Ctrl K search popup (.search / .spop)"
for node in ("callout", "preformatted", "embed", "noteLink", "caption"):
    assert node in nbjs, "notebook.js must define the '" + node + "' node that app/notedoc.py writes"
assert "cico.open(" in nbjs and "data-cemoji" in nbjs and "button.nb-callout-ic" in open(os.path.join(ROOT, "web", "notebook.css"), encoding="utf-8").read(), \
    "a callout's icon is a button that opens the emoji picker (cico)"
# resizing images: grab bars in the image's node view write the `width` attribute notedoc.py keeps (same range)
assert "nb-rs" in nbjs and "imgSetWidth(" in nbjs and "'[': () => imgStep(" in nbjs, "the image node view has its resize bars and [ ] keys"
import notedoc as _nd  # noqa: E402
assert "IMG_MIN_PCT = " + str(_nd.IMAGE_WIDTH_MIN) + ";" in nbjs and _nd.IMAGE_WIDTH_MAX == 100, \
    "notebook.js IMG_MIN_PCT and notedoc.IMAGE_WIDTH_MIN differ"
# table cell highlights: the editor keeps the attribute notedoc.py checks, with the same colour names
import notedoc  # noqa: E402
assert "TableCell.extend(CellBg)" in nbjs and "TableHeader.extend(CellBg)" in nbjs and "data-tmenu" in nbjs
# cells use the text highlight colours (BG_COLORS): their labels, lower case, are the names notedoc.py accepts
assert "const CELL_COLORS = BG_COLORS.map(" in nbjs
js_bg = re.search(r"const BG_COLORS = \[(.*?)\];", nbjs, re.S).group(1)
assert tuple(n.lower() for n in re.findall(r"\['(\w+)', 'rgba", js_bg)) == notedoc.CELL_COLORS, \
    "notebook.js BG_COLORS and notedoc.CELL_COLORS differ"
assert "const CELL_OLD = { grey: 'gray', violet: 'purple', rose: 'pink', teal: 'green' }" in nbjs and \
    notedoc.CELL_OLD == {"grey": "gray", "violet": "purple", "rose": "pink", "teal": "green"}

# Boards: notebook.js imports boards.js on demand, which imports the saved Excalidraw copy (and its fonts)
assert 'href="boards.css"' in html and "import('./boards.js')" in nbjs and "EXCALIDRAW_ASSET_PATH" in nbjs
bdjs = open(os.path.join(ROOT, "web", "boards.js"), encoding="utf-8").read()
xv = os.path.join(ROOT, "web", "vendor", "excalidraw")
xidx = open(os.path.join(xv, "index.js"), encoding="utf-8").read()
xmain = open(os.path.join(xv, "excalidraw-excalidraw.js"), encoding="utf-8").read()
for name in re.search(r"import \{([^}]*)\} from './vendor/excalidraw/index.js'", bdjs).group(1).split(","):
    n = name.strip()
    assert re.search(r"\b" + n + r"\b", xidx) or re.search(r"\bas " + n + r"\b", xmain), "vendor/excalidraw doesn't export " + n
for f in os.listdir(xv):
    if f.endswith(".js"):
        src = open(os.path.join(xv, f), encoding="utf-8").read()
        for spec in re.findall(r"""(?:from|import)\s*\(?\s*["'](\./[^"']+)["']""", src):
            assert os.path.exists(os.path.join(xv, spec[2:])), f + " imports " + spec + ", which isn't saved"
        assert not re.search(r"""(?:from|import)\s*\(?\s*["'](/npm/|https?:)""", src), f + " still imports from the CDN"
# hide / move the menus: boardui.js toggles classes and variables that boards.css styles, over Excalidraw's own panels
bduijs = open(os.path.join(ROOT, "web", "boardui.js"), encoding="utf-8").read()
bdcss = open(os.path.join(ROOT, "web", "boards.css"), encoding="utf-8").read()
assert "from './boardui.js'" in bdjs and "boardChrome(host, box" in bdjs and "chrome.destroy()" in bdjs
for sel in re.findall(r"sel: '([^']+)'", bduijs) + re.findall(r"look: '([^']+)'", bduijs):
    assert sel in bdcss or sel in xmain or all(part.strip().lstrip(".>").strip() in xmain for part in sel.split(" ") if part.startswith(".")), "Excalidraw panel selector not found: " + sel
for k in ("menu", "tools", "props", "top", "zoom", "help"):
    assert ".bd-off-" + k in bdcss and "--bd-" + k + "-x" in bdcss, "boards.css lacks the " + k + " panel's hide / move rules"
assert ".bd-all" in bdcss and ".bd-off-bar" in bdcss and ".bd-dock" in bdcss and ".bd-arr" in bdcss
for path, kind in (("/boards.js", "javascript"), ("/boardui.js", "javascript"), ("/boards.css", "css"), ("/vendor/excalidraw/index.js", "javascript"),
                   ("/vendor/excalidraw/index.css", "css"), ("/vendor/excalidraw/fonts/Nunito/" +
                    sorted(os.listdir(os.path.join(xv, "fonts", "Nunito")))[0], "woff2")):
    r = c.get(path, headers=H)
    assert r.status_code == 200 and kind in r.mimetype, (path, r.mimetype)
for fn in ("drawBoard", "loadBoards"):
    assert ("function " + fn + "(") in nbjs, fn

# code cards: cards.js (imported by boards.js) edits code with the saved CodeMirror copy
cdjs = open(os.path.join(ROOT, "web", "cards.js"), encoding="utf-8").read()
for name in re.search(r"import \{([^}]*)\} from './cards.js'", bdjs).group(1).split(","):
    assert re.search(r"export (const|function) " + name.strip() + r"\b", cdjs), "cards.js doesn't export " + name.strip()
cv = os.path.join(ROOT, "web", "vendor", "codemirror")
cidx = open(os.path.join(cv, "index.js"), encoding="utf-8").read()
for name in re.search(r"import \{([^}]*)\} from './vendor/codemirror/index.js'", cdjs).group(1).split(","):
    n = name.strip().split(" as ")[0]
    assert re.search(r"\b" + n + r"\b", cidx), "vendor/codemirror/index.js doesn't export " + n
for f in os.listdir(cv):
    if f.endswith(".js"):
        src = open(os.path.join(cv, f), encoding="utf-8").read()
        for spec in re.findall(r"""(?:from|import)\s*\(?\s*["'](\./[^"']+)["']""", src):
            assert os.path.exists(os.path.join(cv, spec[2:])), f + " imports " + spec + ", which isn't saved"
        assert not re.search(r"""(?:from|import)\s*\(?\s*["'](/npm/|https?:)""", src), f + " still imports from the CDN"
for path in ("/cards.js", "/vendor/codemirror/index.js"):
    r = c.get(path, headers=H)
    assert r.status_code == 200 and "javascript" in r.mimetype, path
assert "allow-same-origin" not in cdjs, "a card must never share the dashboard's origin"
import boarddoc  # noqa: E402
assert boarddoc.CARD_LINK in cdjs, "cards.js and boarddoc.py must agree on the card link"

# the new screen's class names must not collide with the mockup's own (the Test write-up page owns "wu-")
import re
mock = open(os.path.join(ROOT, "mockups", "board.html"), encoding="utf-8").read()
ours = set(re.findall(r"\.(wr-[a-z0-9-]+)", open(os.path.join(ROOT, "web", "wrapup.css"), encoding="utf-8").read()))
clash = sorted(n for n in ours if re.search(r"\." + re.escape(n) + r"\b", mock))
assert not clash, "wrapup.css reuses class names the mockup already styles: " + ", ".join(clash)
assert "wu-" not in open(os.path.join(ROOT, "web", "wrapup.css"), encoding="utf-8").read().replace("#wu", ""), \
    "wrapup.css must not use the mockup's wu- prefix"

ours = set(re.findall(r"\.(lo-[a-z0-9-]+)", open(os.path.join(ROOT, "web", "liftoff.css"), encoding="utf-8").read()))
clash = sorted(n for n in ours if re.search(r"\." + re.escape(n) + r"\b", mock))
assert not clash, "liftoff.css reuses class names the mockup already styles: " + ", ".join(clash)
# the Wrap up screen: two steps then liftoff; the pieces wrapup.js, liftoff.js and track.js hook each other by name
wjs0 = open(os.path.join(ROOT, "web", "wrapup.js"), encoding="utf-8").read()
ljs = open(os.path.join(ROOT, "web", "liftoff.js"), encoding="utf-8").read()
for marker in ("Pre-Flight Checks", "Taxi For Liftoff", "__liftoff.play", "next_plan", "focus_seconds", "pg-next", "wuBar", "data-act=\"new\"", "create: true"):
    assert marker in wjs0, "wrapup.js lost " + marker
for marker in ("Congratulations, you", "Arrivals", "DEPARTED", "prefers-reduced-motion", "onLift", "Escape", "Back to Today", "hashchange"):
    assert marker in ljs or marker in open(os.path.join(ROOT, "web", "liftoff.css"), encoding="utf-8").read(), "liftoff lost " + marker
assert "window.parseTask" in wjs0 and "function parseTask(" in open(os.path.join(ROOT, "mockups", "board.html"), encoding="utf-8").read(), "Wrap up reads new tasks the way Projects does"
assert "'#v-wrapup [data-act]'" in open(os.path.join(ROOT, "web", "track.js"), encoding="utf-8").read(), "track.js counts the wrap-up buttons"
# the rare liftoff endings and the Settings page that sets their chances
for ending in ("missile", "kaiju", "ufo"):
    assert '"%s"' % ending in ljs or "%s:" % ending in ljs, ending
    assert "lo-f-" + ending in open(os.path.join(ROOT, "web", "liftoff.css"), encoding="utf-8").read(), ending
assert "__liftoff.pick(" in wjs0 and "/liftoff/chances" in wjs0 and "pick: pick" in ljs, "wrapup.js rolls the ending with liftoff.js"
assert html.index('src="settings.js"') > html.index('src="admin.js"') and 'href="settings.css"' in html, "settings.js adds a page to Admin"
sjs = open(os.path.join(ROOT, "web", "settings.js"), encoding="utf-8").read()
for marker in ("liftoff_chances", "/liftoff/chances", "adm-page", "__liftoff.play", "data-page"):
    assert marker in sjs or marker in open(os.path.join(ROOT, "web", "settings.js"), encoding="utf-8").read(), "settings.js lost " + marker
admjs = open(os.path.join(ROOT, "web", "admin.js"), encoding="utf-8").read()
assert "#admin/settings" in admjs, "the Admin menu lists Settings"
ours = set(re.findall(r"\.(st-[a-z0-9-]+)", open(os.path.join(ROOT, "web", "settings.css"), encoding="utf-8").read()))
clash = sorted(n for n in ours if re.search(r"\." + re.escape(n) + r"\b", mock))
assert not clash, "settings.css reuses class names the mockup already styles: " + ", ".join(clash)

ours = set(re.findall(r"\.(rd-[a-z0-9-]+)", open(os.path.join(ROOT, "web", "reorder.css"), encoding="utf-8").read()))
clash = sorted(n for n in ours if re.search(r"\." + re.escape(n) + r"\b", mock))
assert not clash, "reorder.css reuses class names the mockup already styles: " + ", ".join(clash)
ours = set(re.findall(r"\.(cmp-[a-z0-9-]+)", open(os.path.join(ROOT, "web", "campaigns.css"), encoding="utf-8").read()))
clash = sorted(n for n in ours if re.search(r"\." + re.escape(n) + r"\b", mock))
assert not clash, "campaigns.css reuses class names the mockup already styles: " + ", ".join(clash)
# campaign calendar: range bars, owner chips, the day panel and the jump to the board (0.60)
cj = open(os.path.join(ROOT, "web", "campaigns.js"), encoding="utf-8").read()
cc = open(os.path.join(ROOT, "web", "campaigns.css"), encoding="utf-8").read()
for hook in ("dayPanel(", "ownChip(", "jumpTo(", "revealTask(", 'data-act="day-open"', "data-task=", "data-km=", "cmp-lane", "cmp-rg"):
    assert hook in cj, "campaigns.js lost its calendar hook " + hook
for hook in ("swatchesHTML(", "paintEvents(", "data-sw="):
    assert hook in cj, "campaigns.js lost its key-date colour hook " + hook
assert "col: a.color" in open(os.path.join(ROOT, "web", "live.js"), encoding="utf-8").read(), "live.js must carry an event's colour to the Calendar page"
# workstream leads (0.64): the Workstreams card's lead picker uses the mockup's own dropdown, avatar and person helpers
for hook in ("leadHTML(", "personById(", "/workstreams/lead", "data-lead=", "lead: (c.leads || {})[n]", 'class="dBtn cmp-ldb"'):
    assert hook in cj, "campaigns.js lost its workstream lead hook " + hook
assert ".cmp-ld" in cc and ".cmp-lpop" in cc
for fn in ("closePop", "avatar", "personName", "PEOPLE_OFF"):
    assert re.search(r"(function %s\(|var %s\b)" % (fn, fn), mock), "the lead picker needs the mockup's " + fn
nbj = open(os.path.join(ROOT, "web", "notebook.js"), encoding="utf-8").read()
for hook in ("attach: (id, host)", "detach:", "const base = () =>", "function hrefOf(", "function sharedOf("):
    assert hook in nbj, "notebook.js lost its campaign-scope hook " + hook
for hook in ("nbPark(", "nbEnter(", "nbLeave(", 'id="cmp-nbhost"', "inNotes("):
    assert hook in cj, "campaigns.js lost its Notes-tab hook " + hook
for fn in ("gSet", "groupsFor", "scopeTasks", "personName", "firstName", "avatar"):
    assert re.search(r"function " + fn + r"\(", mock), "campaigns.js calendar needs the mockup's " + fn
assert ".cmp-bx > b" in cc and ".cmp-bx b" not in cc.replace(".cmp-bx > b", ""), "the bar rules must not reach the tooltip's <b> (it showed as a highlight)"
for el_id in ("ptb", "ptable", "pboard", "pgantt", "newPop", "groupPop", "hidePop", "viewPop", "tbNew", "tbGroup", "tbSearch", "tbSearchBtn", "v-projects"):
    assert 'id="' + el_id + '"' in mock, "campaigns.js moves the Projects board into its Tasks tab and needs #" + el_id
for fn in ("renderTestsTable", "refreshTests", "renderProjects", "filtersActive", "tFiltersActive", "testById"):
    assert ("function " + fn + "(") in mock, "reorder.js needs the mockup function " + fn

# the mockup must still expose everything live.js hooks into; if a redesign renames one,
# fail here with a clear message instead of a blank page
needed = ["TASKS", "TESTS", "GROUPS", "TG", "EVENTS", "SUBS", "GLANCE", "WEEKLY", "WEEKS", "PEOPLE", "STATUS_OF", "TST",
          "renderProjects", "renderTop3", "refreshTests", "commit", "renderGlance", "drawToday", "renderMetric",
          "renderReporting", "renderLoop", "renderLive", "buildTiles", "route", "tlParse", "tlFmt", "iso2md",
          "md2iso", "taskById", "testById", "tAlias", "tLabel", "personName", "setStatus", "drawBars", "drawTrend", "glLine", "curC", "curP", "ctlHTML", "syncControls",
          "dailySeries", "parseNum", "deltaOf", "scaleF", "pctD", "ptD", "usd", "toast", "esc", "chip",
          "cellHTML", "addTask", "toggleDone", "STATUS_OF", "PEOPLE",
          "visibleTasks", "groupsFor", "visCols", "renderTable", "renderToolbar", "renderProjects", "renderGantt", "setPMode",
          "aiBodyHTML", "aiDraw", "aiModel", "aiRevHTML", "kMetric", "rPanel",
          "sortList", "optBtn", "cpBody", "cpOptions", "cpClose", "closePop", "commit",
          "ownsOf", "setOwns", "avatars", "activePeople", "ownerPeople", "addPerson", "openPeople", "PEOPLE_OFF"]   # campaigns.js and live.js hook these (owners)
missing = [n for n in needed if ("function " + n + "(") not in html and ("var " + n + "=") not in html
           and ("var " + n + " =") not in html and (", " + n + "=") not in html and ("," + n + "=") not in html]
assert not missing, "mockup no longer defines: " + ", ".join(missing)
# calendar: the range menu lists the views in this order and opens on This month; picking a view returns to the
# current period, so there is no Today button
assert "var CAL_V=[['day','Today'],['week','This week'],['month','This month'],['6m','6 months'],['year','This year']]" in mock, \
    "the calendar's range menu must list Today, This week, This month, 6 months, This year in that order"
assert "var calV='month'" in mock, "the calendar must open on This month"
assert 'id="calToday"' not in mock, "the calendar's Today button was removed; picking a view goes back to the current period"
for fn in ("calRange", "calStep", "calStartOf", "calLayout", "calTasks", "calSnap", "renderDay", "renderList",
           "renderTimeline", "renderCalendar", "refreshCal", "calGoto", "openCalForm"):
    assert ("function " + fn + "(") in mock, "the calendar needs the mockup function " + fn
# completion moment + Hide completed: campaigns.js carries P.hideDone per board, and the counters, the exit
# animation and the filter all live in the mockup
for fn in ("scopeTasks", "hiddenDoneCount", "cntHTML", "lvAttr", "celebrate", "settleLinger", "fwAnchor", "showDone"):
    assert ("function " + fn + "(") in mock, "completion feature needs the mockup function " + fn
for marker in ("hideDone:true", "data-hd", "data-showdone", "var FW=", "if(RAW)return TASKS.slice()",
               "P.hideDone&&x.col===4&&!LINGER[x.id]", "x.col!==4}).length,all.length"):
    assert marker in mock, "mockup lost part of the completion feature: " + marker
assert "hideDone: P.hideDone" in open(os.path.join(ROOT, "web", "campaigns.js"), encoding="utf-8").read(), \
    "campaigns.js must save and restore each board's Hide completed setting"
# attached links: the drawer lives in the mockup (x.at), live.js adapts it and the Undo window applies
for fn in ("renderThread", "openThread", "postLink", "safeHref", "hostOf"):
    assert ("function " + fn + "(") in mock, "links feature needs the mockup function " + fn
for marker in ("data-adel", "#lkPost", "target=\"_blank\" rel=\"noopener noreferrer\""):
    assert marker in mock, "mockup lost part of the links feature: " + marker
# attached files: the drawer picks / pastes / drops them and calls live.js's liveAttachFile; a picture shows as a thumbnail
for marker in ("function lkRow(", "function attachFiles(", "id=\"lkFile\"", "id=\"lkFileIn\"", "window.liveAttachFile", "i-clip", "i-file",
               "lk-th", "/api\\/files\\/[0-9a-f]{64}"):
    assert marker in mock, "mockup lost part of the attached files feature: " + marker
live = open(os.path.join(ROOT, "web", "live.js"), encoding="utf-8").read()
for marker in ("function mkAt(", "function syncAttachments(", "function atDirty(", "/attachments", "window.liveAttachFile = ", "k: a.kind"):
    assert marker in live, "live.js lost part of the links feature: " + marker
# the Growth Update fills the mockup's (empty) Weekly view, exports as a PDF and sets the weekly cutoff; it reuses
# Today's own card and Live tests classes, so those must keep their names in the mockup
assert re.search(r'<section class="view" id="v-weekly"[^>]*></section>', mock), "growth.js fills the mockup's Weekly view"
assert not re.search(r'class="(mail|mail-b|mail-h|wk)"', mock), "the email to Chad is gone"
assert "S.weekly = boot.weekly" in live and "loadWeekly" not in live and "/weekly/generate" not in live
wjs = open(os.path.join(ROOT, "web", "wrapup.js"), encoding="utf-8").read()
assert "dismiss-weekly" in wjs and "Outlook" not in wjs, "Today and Wrap up nudge until the update is exported"
assert html.index('<script type="module" src="growth.js">') > html.index('src="notebook.js"') and 'href="growth.css"' in html
gjs = open(os.path.join(ROOT, "web", "growth.js"), encoding="utf-8").read()
for marker in ("/growth", "v-weekly", "./vendor/tiptap/index.js", "/growth/pdf", "print.html?week=", "dialog=1",
               "/weekly/schedule", "gu-print", "@page{size:", "__live.pull"):
    assert marker in gjs, "growth.js lost " + marker
# the PDF's page: the mockup's styles and icons, growth.css and growth.js, none of the app's other scripts
pr = c.get("/print.html", headers=H)
assert pr.status_code == 200
ptxt = pr.get_data(as_text=True)
assert 'class="gu-print"' in ptxt and 'id="v-weekly"' in ptxt and 'src="growth.js"' in ptxt and 'href="growth.css"' in ptxt
assert 'id="i-up"' in ptxt and "--bg:" in ptxt and "live.js" not in ptxt and "notebook.js" not in ptxt
assert ".gu-print" in open(os.path.join(ROOT, "web", "growth.css"), encoding="utf-8").read()
# a Notebook page's PDF: notebook.js in print mode on its own page, with the mockup's styles and icons and notebook.css
nr = c.get("/print-note.html", headers=H)
assert nr.status_code == 200
ntxt = nr.get_data(as_text=True)
assert 'class="nb-print"' in ntxt and 'id="nb-print"' in ntxt and 'src="notebook.js"' in ntxt and 'href="notebook.css"' in ntxt
assert 'id="i-copy"' in ntxt and "--bg:" in ntxt and "live.js" not in ntxt and 'src="growth.js"' not in ntxt
njs = open(os.path.join(ROOT, "web", "notebook.js"), encoding="utf-8").read()
for marker in ("nb-print", "printNote", "/pdf", "print-note.html?note=", "dialog=1", "export-pdf", "@page{size:",
               "brandHeader", "nb-brand", "brand=0", "data-brand", "pdf_branding", "favicon.svg"):
    assert marker in njs, "notebook.js lost " + marker
assert "body.nb-print" in open(os.path.join(ROOT, "web", "notebook.css"), encoding="utf-8").read()
for cls in (".score{", ".score-b{", ".sc{", ".sc-l{", ".sc-v{", ".sc-d{", ".flow{", ".dl{", ".live{", ".lt{", ".lt-n{", ".lt-p{", ".lt-m{",
            'id="i-up"', 'id="i-down"', 'id="i-chev"'):
    assert cls in mock, "growth.js reuses Today's " + cls
r = c.get("/growth.js", headers=H)
assert r.status_code == 200 and r.mimetype in ("text/javascript", "application/javascript")
r = c.get("/api/growth", headers=H)
assert r.status_code == 200 and {"cards", "projects", "tests", "log", "weeks", "auto_headlines"} <= set(r.get_json())
# owners: live.js tracks the list ('owns') and loads people from the bootstrap, and the mockup's pickers use them
live = open(os.path.join(ROOT, "web", "live.js"), encoding="utf-8").read()
assert "'owns'" in live and "setPeople(boot.people)" in live and "window.livePeople" in live,     "live.js must track owners as a list, load people from the server and expose livePeople"
assert "owners" in live and "ownerIds(" in live
# installable app: Chrome installs it from the manifest (own window and taskbar icon); the launcher opens it
assert '<link rel="manifest" href="manifest.webmanifest">' in html and "<title>Command Center</title>" in html
r = c.get("/manifest.webmanifest", headers=H)
assert r.status_code == 200 and r.mimetype == "application/manifest+json"
man = r.get_json(force=True)
assert man["id"] == "/" and man["start_url"] == "/" and man["display"] == "standalone" and man["name"] == "Command Center", \
    "changing the manifest id or start page makes Chrome treat it as a different app"
for icon in man["icons"]:
    r = c.get("/" + icon["src"], headers=H)
    n = int(icon["sizes"].split("x")[0])
    assert r.status_code == 200 and r.data[:8] == b"\x89PNG\r\n\x1a\n" and int.from_bytes(r.data[16:20], "big") == n, icon["src"]
# the shareable campaign file (0.67): its template, and the switches the app's own scripts carry for it
snap = open(os.path.join(ROOT, "web", "snapshot.html"), encoding="utf-8").read()
order = [snap.index(m) for m in ('<!--SNAPSHOT-DATA-->', 'src="snapshot.js"', 'src="live.js"', 'src="campaigns.js"', '<script type="module" src="notebook.js">', '<!--SNAPSHOT-TEST-->')]
assert order == sorted(order), "snapshot.js stands in for the server, so it loads before live.js; the data comes first"
assert snap.index('href="campaigns.css"') < snap.index('href="notebook.css"') < snap.index('href="snapshot.css"')
assert re.findall(r'<script[^>]* src="([^"]+)"', snap) == ["snapshot.js", "live.js", "campaigns.js", "notebook.js"], "only the scripts a campaign page needs"
assert re.findall(r'<link[^>]* href="([^"]+)"', snap) == ["live.css", "campaigns.css", "notebook.css", "snapshot.css"], "and only its styles"
for marker in ("var realNow = window.SNAPSHOT ?", "window.TODAY = window.SNAPSHOT ? SNAPSHOT.today", "if (window.SNAPSHOT) return Promise.resolve();", "if (!window.SNAPSHOT) setInterval"):
    assert marker in live, "live.js lost a snapshot switch: " + marker
assert "editable: !window.SNAPSHOT" in nbj and "window.SNAPSHOT ? ' readonly'" in nbj, "a snapshot's notes are only read"
sj = open(os.path.join(ROOT, "web", "snapshot.js"), encoding="utf-8").read()
for marker in ("var ALLOW = [", "function open(", "'dragenter', 'dragover', 'drop', 'submit'", "window.fetch = function", "window.__blocked.push", "function stay()", "function openLb(", "window.open(a.getAttribute('href')"):
    assert marker in sj, "snapshot.js lost part of its guard: " + marker
assert os.path.isfile(os.path.join(ROOT, "web", "snapshot.css")) and os.path.isfile(os.path.join(ROOT, "web", "snapshot-test.js"))
assert ".snap-lb" in open(os.path.join(ROOT, "web", "snapshot.css"), encoding="utf-8").read() and os.path.isfile(os.path.join(ROOT, "app", "cdp_client.py"))
# the Export button and its panel (0.68): the page asks the server for the count and the file; the file itself has neither
for hook in ('data-act="export"', "function exportHTML(", "function exportGo(", "/snapshot/summary?notes=", "/snapshot.html?notes=", "data-x-notes", "C.exp.cid !== c.id"):
    assert hook in cj, "campaigns.js lost part of the export button: " + hook
assert ".cmp-export" in cc and ".cmp-export" in open(os.path.join(ROOT, "web", "snapshot.css"), encoding="utf-8").read(), "the file carries no export panel"
print("web build test passed")
