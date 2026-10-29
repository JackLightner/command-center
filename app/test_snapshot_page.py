"""Run: python app/test_snapshot_page.py -- the campaign file: built from a throwaway database (app/snapshot.py), checked for what
must never be in it, then opened in headless Edge (also inside a sandboxed frame, as a host might show it) and walked and clicked
through by web/snapshot-test.js. Skips the browser part when no Edge or Chrome is found."""
import datetime
import html as htmllib
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import zlib

tmp = tempfile.mkdtemp()
os.environ["DASHBOARD_DB"] = os.path.join(tmp, "page.db")
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)
import build_web  # noqa: E402
import db  # noqa: E402
import pdfexport  # noqa: E402
import snapshot  # noqa: E402

with open(os.path.join(ROOT, "mockups", "board.html"), encoding="utf-8") as f:
    build_web.build_snapshot(f.read())
db.init_db()
db.set_actor("ui")


def png(w, h):
    raw = b"".join(b"\x00" + b"".join(bytes((x * 255 // w, y * 255 // h, 140)) for x in range(w)) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)  # noqa: E731
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


# ---- a campaign with everything the page shows, a script-shaped name and title, and neighbours that must not appear
day = lambda n: (datetime.date.today() + datetime.timedelta(days=n)).isoformat()  # noqa: E731
XSS = "</script><script>window.__xss=1</script>"
ann, ben = db.add_person("Ann Inside"), db.add_person("Ben Inside")
camp = db.add_campaign("Spring %s push" % XSS, workstreams=["Email", "Video"], objective="Grow trials", start_date=day(-5), end_date=day(14), ready_by=day(7))
cid = camp["id"]
t1 = db.add_task("Write the launch email", campaign_id=cid, workstream="Email", owners=[ann["id"]], due_date=day(2), priority="High", status="In progress", comment="draft v2")
t2 = db.add_task("Cut the teaser video", campaign_id=cid, workstream="Video", owners=[ben["id"]], due_date=day(5), priority="High")
db.add_task("Send the old email", campaign_id=cid, workstream="Email", due_date=day(-3), status="Completed")
db.add_task("Fix %s banner" % XSS, campaign_id=cid, workstream="Video")
db.add_subtask(t1["id"], "Subject lines", owner="Ann Inside")
db.add_comment("task", t1["id"], "Jack", "Use the bundle offer")
db.add_attachment("task", t1["id"], "https://example.com/brief", "Brief")
db.add_file_attachment("task", t1["id"], png(96, 64), "launch-page.png")
db.add_file_attachment("task", t1["id"], b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF\n", "Signed-off brief.pdf")
db.add_calendar_item("Preview week", day(3), day(6), campaign_id=cid, color="teal")
db.add_calendar_item("Launch", day(10), campaign_id=cid)
db.set_workstream_lead(cid, "Email", ann["id"])
db.add_comment("campaign", cid, "Jack", "Decision: lead with the bundle")
folder = db.add_note_folder("Plan", campaign_id=cid)
pic = db.save_upload(png(120, 80), "diagram.png")
db.add_note("Launch checklist", folder_id=folder["id"], campaign_id=cid, markdown="## Checklist\n\n1. Copy\n2. Design")
db.add_note("Launch brief", folder_id=folder["id"], campaign_id=cid, markdown="# Launch brief\n\n![diagram](%s)\n\nSee [[Launch checklist]]" % pic["url"])
other = db.add_campaign("LEAK-other campaign")
db.add_task("LEAK-other task", campaign_id=other["id"], owners=[db.add_person("Leo Leak")["id"]])
db.add_note("LEAK-private page", markdown="LEAK-private body")

# ---- what is in the file (no browser needed)
built = snapshot.build(cid)
text = built["html"].decode("utf-8")
assert built["filename"].endswith(".html") and not re.search(r'[<>:"/\\|?*]', built["filename"]) and "– Snapshot –" in built["filename"]
assert re.match(r'^<!DOCTYPE html>|^<!doctype html>', text, re.I)
assert text.index("Content-Security-Policy") < text.index("<style>") and "connect-src 'none'" in text and "default-src 'none'" in text
assert "<!--SNAPSHOT" not in text and not re.search(r'^\s*<(script[^>]* src=|link[^>]*href=)', text, re.M), "every script and style is inline"
assert not re.search(r'(?:src|href)="https?://', text), "nothing in it loads from anywhere"
assert XSS not in text and "window.__xss=1</script>" not in text, "a name that looks like a script stays text"
assert "LEAK" not in text, "nothing from outside the campaign"
assert "snapshot-test" not in text and "scaled-down copies of its screens" not in text, "a real file has no self-test"
assert text.count('type="importmap"') == 1 and text.count('<script type="module">') == 1
data = json.loads(re.search(r'<script type="application/json" id="snap-data">(.*?)</script>', text, re.S).group(1))
assert data["campaign_id"] == cid and data["bootstrap"]["tasks"] and data["label"] and data["exported_at"] and len(data["files"]) == 3
assert [c["name"] for c in data["bootstrap"]["campaigns"]] == [camp["name"]] and data["bootstrap"]["today"] == data["today"]
files = json.loads(re.search(r'<script type="application/json" id="snap-files">(.*?)</script>', text, re.S).group(1))
assert set(files) == {f["name"] for f in data["files"]}
lean = snapshot.build(cid, include_notes=False)["html"].decode("utf-8")
assert "Launch checklist" not in lean and "Launch brief" not in lean and "Decision: lead" not in lean
assert snapshot.filename('A/B: C*?"x', datetime.datetime(2026, 10, 29, 14, 41)) == "A-B- C---x – Snapshot – 2026-10-29 1441.html"
snapshot.FILE_CAP = 10                                    # a file that doesn't fit stays a labelled row with nothing to open
small = snapshot.build(cid)
assert small["warnings"] and "did not fit" in small["warnings"][0]
sd = json.loads(re.search(r'<script type="application/json" id="snap-data">(.*?)</script>', small["html"].decode("utf-8"), re.S).group(1))
rows = sd["bootstrap"]["attachments"]["task"][str(t1["id"])]
assert all(a["kind"] == "link" and a["url"] == "" and a["note"] == "Too large to include" for a in rows if a["title"] in ("launch-page.png", "Signed-off brief.pdf")), rows
snapshot.FILE_CAP = 25 * 1024 ** 2
snapshot.export(cid, include_notes=False)                  # what the page's button and Claude's tool call: the file, and a line in the record
rec = db.get_activity(kind="campaign_exported")
assert len(rec) == 1 and rec[0]["detail"]["notes"] is False and rec[0]["detail"]["bytes"] > 100000 and rec[0]["detail"]["tasks"] == 4 and rec[0]["entity_id"] == cid, rec
assert snapshot.summary(cid)["summary"]["pages"] == 2 and snapshot.summary(cid, False)["summary"]["pages"] == 0 and len(db.get_activity(kind="campaign_exported")) == 1, "counting writes nothing"
try:
    db.log_campaign_export(99999, True, 1, {})
    raise AssertionError("an unknown campaign")
except db.DashboardError:
    pass
print("snapshot file checks passed (%d KB)" % (len(built["html"]) // 1024))

# ---- opened in a browser
browser = pdfexport.find_browser()
if not browser:
    print("no Edge or Chrome found: the browser walk-through was skipped")
    sys.exit(0)


def edge(url, budget=240000):
    r = subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--mute-audio", "--hide-scrollbars", "--run-all-compositor-stages-before-draw",
                        "--window-size=1440,1000", "--virtual-time-budget=%d" % budget, "--user-data-dir=" + tempfile.mkdtemp(prefix="snaptest-"), "--dump-dom", url],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=420, stdin=subprocess.DEVNULL)
    found = re.findall(r'<pre id="selftest">(.*?)</pre>', r.stdout, re.S)
    said = htmllib.unescape(found[-1]).strip() if found else ""
    assert said, "the page never finished its self-test (a framing page says: %s)" % re.findall(r"<title>(.*?)</title>", r.stdout, re.S) + r.stdout[-300:] + r.stderr[-300:]
    res = json.loads(said)
    assert "crashed" not in res, res
    return res


def check(res, label):
    s, st = res["steps"], res["steps"]
    assert res["errors"] == [] and res["blocked"] == [] and res["unhandled"] == [], (label, res["errors"], res["blocked"], res["unhandled"])
    assert res["start"]["today"] == data["today"] and res["start"]["chip"].startswith("As of ") and res["start"]["xss"] is False, res["start"]
    assert "Spring" in res["start"]["title"] and res["start"]["hash"] == "#campaigns/%d" % cid
    ov = s["overview"]
    assert ov["cells"] >= 28 and ov["chips"] > 0 and ov["keyDates"] >= 3 and ov["workstreams"] == 2 and ov["leads"] >= 1, ov
    assert ov["calMoved"] and ov["dayPanel"] and ov["details"], ov
    tk = s["tasks"]
    assert tk["rows"] >= 3 and tk["groups"] >= 1 and tk["board"]["shown"] and tk["gantt"]["shown"] and tk["backToTable"] and tk["searchHides"], tk
    dr = tk["drawer"]
    assert dr["open"] and dr["attachments"] == 3 and dr["files"] == 1 and dr["pics"]["total"] == dr["pics"]["loaded"] == 1, dr
    assert not dr["composer"] and not dr["addRow"] and tk["drawerClosed"], dr
    nt = s["notes"]
    assert nt["rows"] >= 3 and nt["page"]["editor"] and nt["page"]["editable"] == "false" and nt["page"]["titleReadonly"], nt
    assert nt["page"]["text"] and nt["page"]["pics"]["total"] == nt["page"]["pics"]["loaded"] >= 1 and nt["decisions"] == 1, nt
    assert all(v == [] for v in res["dead"].values()), ("controls that do nothing but are shown", res["dead"])
    for k in ("fuzzOverview", "fuzzTasks", "fuzzBoard", "fuzzGantt", "fuzzNotes"):
        assert s[k]["clicked"] > 100 and s[k]["changedData"] == [] and s[k]["writesAttempted"] == 0, (label, k, s[k])


path = os.path.join(tmp, "campaign.html")
with open(path, "wb") as f:
    f.write(snapshot.build(cid, selftest=True)["html"])
res = edge("file:///" + path.replace("\\", "/"))
check(res, "page")
assert res["start"]["storage"] is True
print("campaign page walk-through passed (%d clicks, no data changed, no write attempted)" % sum(res["steps"][k]["clicked"] for k in res["steps"] if k.startswith("fuzz")))

# the same file where the browser refuses storage, as a sandboxed frame on a hosting site does (a frame like that can't be driven
# from a headless test, so the refusal is made here: reading localStorage throws, before any of the page's own code runs)
blocked = os.path.join(tmp, "no-storage.html")
with open(path, encoding="utf-8") as f:
    page = f.read()
with open(blocked, "w", encoding="utf-8") as f:
    f.write(page.replace("<head>", "<head>\n<script>Object.defineProperty(window,'localStorage',{configurable:true,get:function(){throw new DOMException('denied','SecurityError')}});</script>", 1))
nb = edge("file:///" + blocked.replace("\\", "/"))
check(nb, "storage refused")
assert nb["start"]["storage"] is True, "with storage refused the page keeps its settings in memory"
print("storage-refused walk-through passed")
print("snapshot page tests passed")
