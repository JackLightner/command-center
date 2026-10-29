"""Run: python app/test_snapshot_links.py -- the campaign file in a real (headless) browser, opened from disk, with real mouse and key events:
a picture opens over the page (no new tab) and Esc closes it before the drawer behind it, a picture in a note does the same, and a PDF opens
in a new tab as a PDF. test_snapshot_page.py can't do this (it has no user gesture and sees no new tabs). Skips when no Edge or Chrome is found."""
import json
import os
import struct
import sys
import tempfile
import time
import zlib

tmp = tempfile.mkdtemp()
os.environ["DASHBOARD_DB"] = os.path.join(tmp, "links.db")
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import build_web  # noqa: E402
import db  # noqa: E402
import pdfexport  # noqa: E402
import snapshot  # noqa: E402

if not pdfexport.find_browser():
    print("no Edge or Chrome found: the real-click check was skipped")
    sys.exit(0)
import cdp_client  # noqa: E402

with open(os.path.join(os.path.dirname(HERE), "mockups", "board.html"), encoding="utf-8") as f:
    build_web.build_snapshot(f.read())
db.init_db()
db.set_actor("ui")


def png(w, h):
    raw = b"".join(b"\x00" + b"".join(bytes((x * 255 // w, y * 255 // h, 140)) for x in range(w)) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


camp = db.add_campaign("Links", workstreams=["Email"])
task = db.add_task("Write the email", campaign_id=camp["id"], workstream="Email")
db.add_file_attachment("task", task["id"], png(96, 64), "launch-page.png")
db.add_file_attachment("task", task["id"], b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n", "Signed-off brief.pdf")
pic = db.save_upload(png(120, 80), "diagram.png")
page = db.add_note("Brief", campaign_id=camp["id"], markdown="# Brief\n\n![diagram](%s)" % pic["url"])
path = os.path.join(tmp, "links.html")
with open(path, "wb") as f:
    f.write(snapshot.build(camp["id"])["html"])


def click(ws, js):
    """A real left click at the middle of the element `js` evaluates to."""
    at = cdp_client.ev(ws, "(function(){ var a = %s; if (!a) return null; var b = a.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2]; })()" % js)
    assert at and at[0] > 0, "nothing to click: " + js
    for kind in ("mousePressed", "mouseReleased"):
        ws.call("Input.dispatchMouseEvent", type=kind, x=at[0], y=at[1], button="left", clickCount=1)


def esc(ws):
    for kind in ("keyDown", "keyUp"):
        ws.call("Input.dispatchKeyEvent", type=kind, key="Escape", code="Escape", windowsVirtualKeyCode=27)


def tabs(e):
    return [t for t in e.targets() if t["type"] == "page" and t["url"].startswith(("file:", "blob:"))]       # the browser's own pages aren't ours


def until(fn, what, seconds=12):
    end = time.time() + seconds
    while time.time() < end:
        got = fn()
        if got:
            return got
        time.sleep(0.25)
    raise AssertionError("timed out waiting for " + what)


e = cdp_client.Edge()
try:
    ws = e.page()
    ws.call("Page.enable")
    ws.call("Page.navigate", url="file:///" + path.replace("\\", "/") + "#campaigns/%d/tasks" % camp["id"])
    until(lambda: cdp_client.ev(ws, "!!(window.__live && __live.state.ready)"), "the page to load")
    time.sleep(1)
    assert len(tabs(e)) == 1
    cdp_client.ev(ws, "openThread(TASKS.filter(function(x){ return x.at && x.at.length; })[0].id)", wait=False)
    until(lambda: cdp_client.ev(ws, "!!document.querySelector('.thread .lk-th img') && document.querySelector('.thread .lk-th img').naturalWidth > 0"), "the thumbnail")

    click(ws, "document.querySelector('.thread .lk-th')")                           # a picture opens over the page, no new tab
    until(lambda: cdp_client.ev(ws, "!!document.querySelector('.snap-lb img') && document.querySelector('.snap-lb img').naturalWidth > 0"), "the picture viewer")
    assert len(tabs(e)) == 1, "a picture needs no new tab"
    esc(ws)                                                                         # Esc closes the picture, not the drawer behind it
    until(lambda: cdp_client.ev(ws, "!document.querySelector('.snap-lb')"), "the viewer to close")
    assert cdp_client.ev(ws, "!document.querySelector('.thread').hidden"), "the drawer stays"

    click(ws, "[].slice.call(document.querySelectorAll('.thread .lk a')).filter(function(a){ return /pdf/i.test(a.textContent); })[0]")     # a PDF opens in a tab, as a PDF
    new = until(lambda: [t for t in tabs(e) if t["url"].startswith("blob:")], "the PDF tab")
    assert cdp_client.ev(e.page("blob:"), "document.contentType") == "application/pdf", new

    ws.call("Page.navigate", url="file:///" + path.replace("\\", "/") + "#campaigns/%d/notes/%d" % (camp["id"], page["id"]))   # a picture in a note
    until(lambda: cdp_client.ev(ws, "!!document.querySelector('.nb-editor img') && document.querySelector('.nb-editor img').naturalWidth > 0"), "the note's picture")
    click(ws, "document.querySelector('.nb-editor img')")
    until(lambda: cdp_client.ev(ws, "!!document.querySelector('.snap-lb img')"), "the note's picture viewer")
finally:
    e.close()
print("snapshot links passed (picture viewer, Esc, PDF tab, note picture; real clicks)")
