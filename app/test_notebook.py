"""Run: python app/test_notebook.py -- the Notebook: documents, markdown, folders, notes, links, trash,
search, conflicts (throwaway DB, fake clock)."""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "notebook.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import notedoc  # noqa: E402

NOW = [datetime(2026, 10, 21, 9, 0, 0)]
db.CLOCK = lambda: NOW[0]
db.init_db()
db.set_actor("ui")


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


def P(*kids):
    return {"type": "paragraph", "content": list(kids)}


def T(s, *marks):
    n = {"type": "text", "text": s}
    if marks:
        n["marks"] = list(marks)
    return n


# ---- notedoc: safety
d = notedoc.clean_doc({"type": "doc", "content": [
    P(T("ok", {"type": "link", "attrs": {"href": "javascript:alert(1)"}}), T("")),
    {"type": "image", "attrs": {"src": "data:image/png;base64,xx"}},
    {"type": "image", "attrs": {"src": "/api/files/ab12.png", "caption": "Chart"}},
    {"type": "embed", "attrs": {"src": "https://www.youtube.com/embed/x"}},
    P(T("me", {"type": "link", "attrs": {"href": "#notebook/4"}}))]})
assert d["content"][0] == P(T("ok")), "unsafe link mark dropped, empty text node dropped, text kept"
assert [n["type"] for n in d["content"]] == ["paragraph", "image", "embed", "paragraph"], "data: image dropped"
assert notedoc.note_ids(d) == [4]
laid = {"type": "doc", "content": [{"type": "paragraph", "attrs": {"indent": 2, "spacing": "loose", "textAlign": "center"},
                                    "content": [T("Laid out")]}]}
assert notedoc.clean_doc(laid) == laid, "layout attributes (indent, spacing, alignment) are kept"
assert notedoc.doc_to_markdown(laid) == "Laid out\n" and notedoc.doc_to_text(laid) == "Laid out"


def cell(kind, text, bg):
    return {"type": kind, "attrs": {"colspan": 1, "rowspan": 1, "colwidth": None, "background": bg}, "content": [P(T(text))]}


tbl = notedoc.clean_doc({"type": "doc", "content": [{"type": "table", "content": [
    {"type": "tableRow", "content": [cell("tableHeader", "Name", "grey"), cell("tableHeader", "Score", None)]},
    {"type": "tableRow", "content": [cell("tableCell", "A", "yellow"), cell("tableCell", "1", "orange")]},
    {"type": "tableRow", "content": [cell("tableCell", "B", "red; x: url(y)"), cell("tableCell", "2", "rose")]},
    {"type": "tableRow", "content": [cell("tableCell", "C", "teal"), cell("tableCell", "3", 7)]}]},
    {"type": "paragraph", "attrs": {"background": "blue"}, "content": [T("not a cell")]}]})
bgs = [[c["attrs"]["background"] for c in r["content"]] for r in tbl["content"][0]["content"]]
assert bgs == [["gray", None], ["yellow", "orange"], [None, "pink"], ["green", None]], \
    "cell highlights: the text highlight names kept, 0.73's names moved to their nearest, anything else cleared"
assert tbl["content"][1]["attrs"]["background"] is None, "a highlight only belongs on a table cell"
assert "| Name | Score |" in notedoc.doc_to_markdown(tbl) and "yellow" not in notedoc.doc_to_markdown(tbl), "markdown leaves highlights out"
assert notedoc.doc_to_text(tbl).splitlines()[0] == "Name | Score"

# merged cells: spans are kept (whole numbers 1-100), and markdown stays a rectangle with the text in the first square
def span(kind, text, cs=1, rs=1):
    c = cell(kind, text, None)
    c["attrs"].update(colspan=cs, rowspan=rs)
    return c


merged = notedoc.clean_doc({"type": "doc", "content": [{"type": "table", "content": [
    {"type": "tableRow", "content": [span("tableHeader", "Wide", 2), span("tableHeader", "Tall", 1, 2)]},
    {"type": "tableRow", "content": [span("tableCell", "a"), span("tableCell", "b")]},
    {"type": "tableRow", "content": [span("tableCell", "c", 1, 1), span("tableCell", "d", 99999, "x"), span("tableCell", "e")]}]}]})
rws = merged["content"][0]["content"]
assert rws[0]["content"][0]["attrs"]["colspan"] == 2 and rws[0]["content"][1]["attrs"]["rowspan"] == 2, "spans survive cleaning"
assert rws[2]["content"][1]["attrs"]["colspan"] == 1 and rws[2]["content"][1]["attrs"]["rowspan"] == 1, "a silly span goes back to 1"
mdl = [ln for ln in notedoc.doc_to_markdown(merged).splitlines() if ln]
assert mdl[0] == "| Wide |  | Tall |", mdl
assert mdl[2] == "| a | b |  |", "the square under a tall cell is blank, not shifted: " + mdl[2]

# a resized image keeps its width (whole percent of the column, 10-100); anything else goes back to natural size
def img(w):
    return {"type": "image", "attrs": {"src": "/api/files/" + "a" * 64 + ".png", "alt": None, "caption": "Cap", "width": w}}


sized = notedoc.clean_doc({"type": "doc", "content": [img(w) for w in (50, 100, 10, 33.6, None, 0, 9, 101, 500, -1, "50", True, float("nan"))]})
assert [n["attrs"]["width"] for n in sized["content"]] == [50, 100, 10, 33, None, None, None, None, None, None, None, None, None]
assert notedoc.clean_doc(sized) == sized, "a cleaned width survives a second clean"
assert "50" not in notedoc.doc_to_markdown({"type": "doc", "content": [img(50)]}), "markdown leaves an image's width out"
para_w = notedoc.clean_doc({"type": "doc", "content": [{"type": "paragraph", "attrs": {"width": 50}, "content": [T("x")]}]})
assert para_w["content"][0]["attrs"]["width"] == 50, "width is only checked on images (other nodes keep what they had)"
assert notedoc.clean_doc(None) == {"type": "doc", "content": []} and notedoc.clean_doc('{"type":"doc"}')["content"] == []
for bad in ('{"type":"para"}', "not json", {"type": "doc", "content": "x"}, {"type": "doc", "content": [{"text": "x"}]}):
    try:
        notedoc.clean_doc(bad)
        raise AssertionError(f"accepted {bad!r}")
    except notedoc.DocError:
        pass
deep = {"type": "doc", "content": []}
cur = deep
for _ in range(100):
    nxt = {"type": "blockquote", "content": []}
    cur["content"].append(nxt)
    cur = nxt
try:
    notedoc.clean_doc(deep)
    raise AssertionError("accepted a 100-deep document")
except notedoc.DocError:
    pass

# ---- notedoc: markdown in and out
md = """## Plan
Some **bold**, *italic*, ~~gone~~, `code`, ==hot==, <u>under</u>, x<sup>2</sup>, H<sub>2</sub>O, [site](example.com/a)
second line

- one
  - nested
- two

3. three
4. four

- [ ] todo
- [x] done

> quoted

> [!WARNING]
> careful

```sql
SELECT 1;
```

---

| Metric | Value |
|---|---|
| Trials | 12 |

![Funnel](https://example.com/f.png "The funnel")
"""
doc = notedoc.clean_doc(notedoc.markdown_to_doc(md))
types = [n["type"] for n in doc["content"]]
assert types == ["heading", "paragraph", "bulletList", "orderedList", "taskList", "blockquote", "callout",
                 "codeBlock", "horizontalRule", "table", "image"], types
para = doc["content"][1]["content"]
marks = {n["text"]: [m["type"] for m in n.get("marks", [])] for n in para if n["type"] == "text"}
assert marks["bold"] == ["bold"] and marks["italic"] == ["italic"] and marks["gone"] == ["strike"]
assert marks["code"] == ["code"] and marks["hot"] == ["highlight"] and marks["under"] == ["underline"]
assert marks["2"] in (["superscript"], ["subscript"]) and marks["site"] == ["link"]
link = next(n for n in para if n.get("text") == "site")["marks"][0]["attrs"]["href"]
assert link == "https://example.com/a", "a bare address gets https://"
nested = doc["content"][2]["content"][0]["content"]
assert nested[1]["type"] == "bulletList", "indented item nests"
assert doc["content"][3]["attrs"]["start"] == 3
assert [i["attrs"]["checked"] for i in doc["content"][4]["content"]] == [False, True]
assert doc["content"][6]["attrs"] == {"icon": "⚠️", "color": "warning"}
assert doc["content"][7]["attrs"]["language"] == "sql"
assert doc["content"][9]["content"][0]["content"][0]["type"] == "tableHeader"
assert doc["content"][10]["attrs"]["caption"] == "The funnel"
out = notedoc.doc_to_markdown(doc)
again = notedoc.clean_doc(notedoc.markdown_to_doc(out))
assert again == doc, "markdown -> doc -> markdown -> doc is stable"
# a callout's own emoji (the icon you pick in the editor) survives every trip, including joined emoji
for icon in ("🎯", "🧑‍💻", "🏳️‍🌈"):
    cd = notedoc.clean_doc({"type": "doc", "content": [{"type": "callout", "attrs": {"icon": icon, "color": "tip"},
                                                          "content": [{"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}]}]})
    assert cd["content"][0]["attrs"]["icon"] == icon, icon
    cmd = notedoc.doc_to_markdown(cd)
    assert "[!TIP] " + icon in cmd, cmd
    assert notedoc.clean_doc(notedoc.markdown_to_doc(cmd)) == cd, "custom callout icon round-trips through markdown"
default = notedoc.clean_doc({"type": "doc", "content": [{"type": "callout", "attrs": {"icon": "x" * 40, "color": "warning"},
                                                           "content": [{"type": "paragraph"}]}]})
assert default["content"][0]["attrs"]["icon"] == "⚠️", "an over-long icon falls back to the type's own"
assert "[!NOTE]\n" in notedoc.doc_to_markdown(notedoc.clean_doc(notedoc.markdown_to_doc("> [!NOTE]\n> plain"))), "default icon stays implicit"
text = notedoc.doc_to_text(doc)
assert "Trials | 12" in text and "SELECT 1;" in text and "**" not in text

# ---- folders
assert db.get_notebook() == {"folders": [], "notes": []}
work = db.add_note_folder("Work", icon="💼")
bfcm = db.add_note_folder("BFCM", parent_id=work["id"])
ideas = db.add_note_folder("Ideas")
assert [f["name"] for f in db.list_note_folders()] == ["Work", "Ideas", "BFCM"], "top level first, then children"
assert raises(db.add_note_folder, "  ") and raises(db.add_note_folder, "x", parent_id=999)
assert db.update_note_folder(ideas["id"], name="Someday")["name"] == "Someday"
assert db.update_note_folder(work["id"], icon="")["icon"] is None
assert raises(db.update_note_folder, ideas["id"]) and raises(db.update_note_folder, ideas["id"], name="")
assert raises(db.move_note_folder, work["id"], bfcm["id"]), "no folder inside its own child"
assert raises(db.move_note_folder, work["id"], work["id"])
db.move_note_folder(ideas["id"], work["id"], position=0)
assert [f["id"] for f in db.list_note_folders() if f["parent_id"] == work["id"]] == [ideas["id"], bfcm["id"]]
assert [f["id"] for f in db.reorder_note_folders(work["id"], [bfcm["id"]])] == [bfcm["id"], ideas["id"]]

# ---- notes
a = db.add_note("Pricing ideas", folder_id=bfcm["id"], markdown="# Ideas\nBundle the **Full Journey Pass**")
assert a["version"] == 1 and a["folder_id"] == bfcm["id"] and a["font"] == "default" and a["favorite"] is False
assert a["doc"]["content"][0]["type"] == "heading" and a["words"] == 6
b = db.add_note("Weekly plan", markdown="See [[pricing IDEAS]] and [[No such note]]", favorite=True)
assert b["links"] == [{"id": a["id"], "title": "Pricing ideas", "icon": None}], "[[title]] matched ignoring case"
assert any(n.get("text") == "[[No such note]]" for n in b["doc"]["content"][0]["content"]), "unknown link stays as text"
assert db.get_backlinks(a["id"])[0]["id"] == b["id"] and db.get_note(a["id"])["backlinks"][0]["title"] == "Weekly plan"
assert db.get_backlinks(a["id"])[0]["context"] == "See «Pricing ideas» and [[No such note]]", "backlinks quote the linking sentence"
long = notedoc.link_context(notedoc.clean_doc({"type": "doc", "content": [P(T("x" * 300 + " before "),
    {"type": "noteLink", "attrs": {"id": 9, "title": "Nine"}}, T(" after " + "y" * 300))]}), 9)
assert long.startswith("…") and long.endswith("…") and "«Nine»" in long and len(long) <= 162
assert notedoc.link_context(b["doc"], 999) is None
assert notedoc.retitle(b["doc"], {a["id"]: "Renamed"})["content"][0]["content"][1]["attrs"]["title"] == "Renamed"
assert b["doc"]["content"][0]["content"][1]["attrs"]["title"] == "Pricing ideas", "retitle copies, never changes the original"
assert raises(db.add_note, "x", folder_id=999) and raises(db.add_note, "x", markdown="a", doc={"type": "doc"})
assert raises(db.add_note, "x", font="comic") and raises(db.add_note, "x", colour="red")
assert raises(db.add_note, "x", doc={"type": "nope"})
blank = db.add_note(None)
assert blank["title"] == "" and blank["doc"] == {"type": "doc", "content": []}
assert [n["id"] for n in db.list_notes(favorites=True)] == [b["id"]]
assert [n["id"] for n in db.list_notes(folder_id=bfcm["id"])] == [a["id"]]
assert db.list_notes(folder_id=bfcm["id"])[0]["preview"].startswith("Ideas")
assert db.get_note(999) is None

# sub-pages take the parent's folder and follow it
sub = db.add_note("Tiered discount", parent_id=a["id"], markdown="Draft")
assert sub["folder_id"] == bfcm["id"] and sub["parent_id"] == a["id"]
assert db.get_note(a["id"])["subpages"] == [{"id": sub["id"], "title": "Tiered discount", "icon": None}]
assert raises(db.move_note, a["id"], parent_id=sub["id"]), "no page inside its own sub-page"
assert raises(db.move_note, a["id"], parent_id=a["id"])
db.move_note(a["id"], folder_id=ideas["id"])
assert db.get_note(sub["id"])["folder_id"] == ideas["id"], "sub-pages move with their page"
db.move_note(b["id"], parent_id=a["id"], position=0)
assert [n["id"] for n in db.reorder_notes(ideas["id"], a["id"], [sub["id"]])] == [sub["id"], b["id"]]
assert db.get_note(b["id"])["folder_id"] == ideas["id"]
db.move_note(b["id"], folder_id=None)
top = db.reorder_notes(None, None, [b["id"], blank["id"]])
assert [n["id"] for n in top] == [b["id"], blank["id"]]

# ---- updates, versions, conflicts
u = db.update_note(a["id"], base_version=1, title="Pricing ideas v2", font="serif", full_width=True)
assert u["version"] == 2 and u["font"] == "serif" and u["full_width"] is True and u["title"] == "Pricing ideas v2"
try:
    db.update_note(a["id"], base_version=1, title="stale")
    raise AssertionError("stale save accepted")
except db.ConflictError as e:
    assert e.current["version"] == 2 and e.current["title"] == "Pricing ideas v2"
assert db.get_note(a["id"])["title"] == "Pricing ideas v2", "a refused save changes nothing"
assert "[[Pricing ideas v2]]" in db.get_note(b["id"], markdown=True)["markdown"], "markdown shows a linked page's current title"
assert "«Pricing ideas v2»" in db.get_backlinks(a["id"])[0]["context"], "backlinks quote the current title too"
doc2 = {"type": "doc", "content": [P(T("Linking back to "), {"type": "noteLink", "attrs": {"id": b["id"], "title": "Weekly plan"}})]}
u = db.update_note(a["id"], base_version=2, doc=json.dumps(doc2))
assert u["version"] == 3 and u["links"][0]["id"] == b["id"]
assert db.get_backlinks(b["id"])[0]["id"] == a["id"]
assert raises(db.update_note, a["id"]) and raises(db.update_note, a["id"], status="x")
ap = db.append_to_note(a["id"], "- [ ] call Chad")
assert ap["version"] == 4 and ap["doc"]["content"][0] == doc2["content"][0], "append keeps what was there"
assert ap["doc"]["content"][1]["type"] == "taskList"
assert raises(db.append_to_note, a["id"], "  ")
assert "- [ ] call Chad" in db.get_note(a["id"], markdown=True)["markdown"]
assert "doc" not in db.get_note(a["id"], markdown=True, include_doc=False)

# edits are logged at most once per note per 30 minutes per actor
with db.tx() as c:
    n_edits = lambda: c.execute("SELECT COUNT(*) FROM activity_log WHERE kind='note_edited' AND entity_id=?",
                                (a["id"],)).fetchone()[0]
    assert n_edits() == 1
NOW[0] += timedelta(minutes=31)
db.update_note(a["id"], markdown="Rewritten")
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM activity_log WHERE kind='note_edited' AND entity_id=?",
                     (a["id"],)).fetchone()[0] == 2
    assert c.execute("SELECT 1 FROM activity_log WHERE kind='note_created' AND actor='ui'").fetchone()
db.update_note(a["id"], favorite=True)
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM activity_log WHERE kind='note_edited' AND entity_id=?",
                     (a["id"],)).fetchone()[0] == 2, "starring isn't an edit"

# ---- search
db.update_note(sub["id"], markdown="Campaign pricing for the **semester** start")
hits = db.search_notes("semest")
assert [h["id"] for h in hits] == [sub["id"]] and "«semester»" in hits[0]["snippet"]
assert db.search_notes("pricing")[0]["id"] == a["id"], "title hits rank first"
assert db.search_notes("") == [] and db.search_notes("!!!") == []
assert db.search_notes('"unbalanced') == [] and db.search_notes("AND OR NOT") == []
assert db.search_notes("pricing", folder_id=999) == []

# ---- duplicate
dup = db.duplicate_note(a["id"])
assert dup["title"] == "Pricing ideas v2 (copy)" and dup["favorite"] is False and dup["doc"] == db.get_note(a["id"])["doc"]
order = [n["id"] for n in db.list_notes(folder_id=ideas["id"]) if n["parent_id"] is None]
assert order.index(dup["id"]) == order.index(a["id"]) + 1, "the copy lands right below"

# ---- trash, restore, delete
assert raises(db.delete_note, a["id"]), "only trashed notes can be deleted"
t = db.trash_note(a["id"])
assert set(t["trashed"]) == {a["id"], sub["id"]}
assert {n["id"] for n in db.list_notes(trashed=True)} == {a["id"], sub["id"]}
assert a["id"] not in [n["id"] for n in db.list_notes()] and db.search_notes("semester") == []
assert db.get_backlinks(b["id"]) == [], "trashed notes don't show as backlinks"
assert raises(db.update_note, a["id"], title="x") and raises(db.add_note, "x", parent_id=a["id"])
assert db.trash_note(a["id"]) == {"trashed": []}
r = db.restore_note(a["id"])
assert r["trashed_at"] is None and r["folder_id"] == ideas["id"] and r["subpages"][0]["id"] == sub["id"]
assert raises(db.restore_note, a["id"])

# deleting a folder trashes its notes; restoring brings them back to the top level
gone = db.delete_note_folder(work["id"])
assert gone["folders_deleted"] == 3 and gone["notes_trashed"] == 3     # a, its sub-page and the copy
assert db.list_note_folders() == []
r = db.restore_note(a["id"])
assert r["folder_id"] is None and db.get_note(sub["id"])["folder_id"] is None and db.get_note(sub["id"])["trashed_at"] is None
assert db.get_note(dup["id"])["trashed_at"], "only what was trashed with it comes back"
db.trash_note(sub["id"])
db.trash_note(a["id"])
db.restore_note(sub["id"])
assert db.get_note(sub["id"])["parent_id"] is None, "a sub-page whose page is still in the Trash comes back at the top"
db.trash_note(sub["id"])
d = db.delete_note(a["id"])
assert d["deleted"] == [a["id"]] and db.get_note(a["id"]) is None
assert db.get_note(b["id"])["links"] == [], "links to a deleted note are gone"
assert db.get_note(b["id"])["doc"]["content"][0]["content"][1]["type"] == "noteLink", "the text keeps the link"
e = db.empty_note_trash()
assert set(e["deleted"]) == {sub["id"], dup["id"]} and db.list_notes(trashed=True) == []
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM notes_fts").fetchone()[0] == len(db.list_notes())
    kinds = {r[0] for r in c.execute("SELECT kind FROM activity_log")}
assert {"folder_created", "folder_renamed", "folder_moved", "folder_deleted", "note_created", "note_edited",
        "note_moved", "note_trashed", "note_restored", "note_deleted", "note_trash_emptied"} <= kinds

# ---- bootstrap and export
assert {n["id"] for n in db.get_bootstrap()["notebook"]["notes"]} == {b["id"], blank["id"]}
assert "doc" not in db.get_bootstrap()["notebook"]["notes"][0], "the tree carries no bodies"
ex = db.export_all()
assert {"note_folders", "notes", "note_links"} <= set(ex) and len(ex["notes"]) == 2

# ---- files: images are stored by their content, checked by their bytes, pruned only when unused and old
import base64  # noqa: E402
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
gif = b"GIF89a" + bytes([1, 0, 1, 0, 0, 0, 0]) + b";"
f1 = db.save_upload(png, "/".join(["C:", "Users", "me", "shot.png"]).replace("/", chr(92)))   # a Windows path
assert f1["mime"] == "image/png" and f1["url"] == "/api/files/" + f1["name"] and f1["original_name"] == "shot.png"
assert f1["name"].endswith(".png") and len(f1["name"]) == 64 + 4
assert db.save_upload(png, "again.png")["id"] == f1["id"], "the same picture is kept once"
assert db.save_upload(gif, "x.png")["mime"] == "image/gif", "the type comes from the bytes, not the name"
for bad in (b"", b"<svg onload=alert(1)/>", b"%PDF-1.4", bytes([0x89]) + b"PNG" + b"x" * (db.UPLOAD_MAX)):
    assert raises(db.save_upload, bad, "x.png"), bad[:12]
assert db.file_path(f1["name"])[1] == "image/png"
for bad in ("../notebook.db", f1["name"].upper(), "x.png", f1["name"][:-4] + ".svg"):
    assert db.file_path(bad) is None, bad
pic = db.add_note("With a picture", markdown="![A dot](" + f1["url"] + " \"Our dot\")")
assert pic["doc"]["content"][0]["attrs"] == {"src": f1["url"], "alt": "A dot", "caption": "Our dot"}
used = {f["name"]: f["used"] for f in db.list_files()}
assert used[f1["name"]] == 1 and len(used) == 2
assert db.prune_files()["deleted"] == [], "nothing is younger than a week... and the dot is in use"
NOW[0] += timedelta(days=8)
gone = db.prune_files()["deleted"]
assert gone and f1["name"] not in gone and db.file_path(f1["name"]), "in use: kept"
assert all(db.file_path(n) is None for n in gone), "unused and old: deleted from disk"
db.trash_note(pic["id"])
assert db.prune_files()["deleted"] == [], "a page in the Trash still holds its images"
assert "files" in db.export_all()

# ---- boards: a note of kind 'board' holds a whiteboard scene (boarddoc.py), with the same tree, versions and trash
import boarddoc  # noqa: E402
target = db.add_note("Pricing page")
f2 = db.save_upload(png + b"on a board", "board.png")
b = db.add_note("Signup flow", kind="board")
assert b["kind"] == "board" and b["doc"] == boarddoc.EMPTY_DOC and b["version"] == 1
assert [n["kind"] for n in db.list_notes() if n["id"] == b["id"]] == ["board"], "the tree knows which notes are boards"
assert raises(db.add_note, "x", kind="slides")


def box(i, label=None, **k):
    e = {"id": i, "type": "rectangle", "x": 0, "y": 0, "width": 100, "height": 40}
    if label:
        e["boundElements"] = [{"id": i + "t", "type": "text"}]
    e.update(k)
    return e


def words(i, s, container=None, **k):
    return dict({"id": i, "type": "text", "x": 0, "y": 0, "text": s, "originalText": s, "containerId": container}, **k)


scene = {"type": "board", "background": "#fffce8", "elements": [
    box("a", "Landing", link="#notebook/%d" % target["id"], frameId="f"), words("at", "Landing", "a"),
    box("b", "Start trial", x=300, link="javascript:alert(1)", frameId="f"), words("bt", "Start trial", "b"),
    {"id": "r", "type": "arrow", "x": 100, "y": 20, "width": 200, "height": 0, "startBinding": {"elementId": "a"},
     "endBinding": {"elementId": "b"}, "boundElements": [{"id": "rt", "type": "text"}]}, words("rt", "free", "r"),
    {"id": "img", "type": "image", "x": 0, "y": 100, "width": 10, "height": 10, "fileId": f2["name"], "status": "pending"},
    {"id": "evil", "type": "image", "x": 0, "y": 100, "width": 10, "height": 10, "fileId": "../../notebook.db"},
    {"id": "web", "type": "embeddable", "x": 0, "y": 300, "width": 200, "height": 100, "link": "#notebook/1"},
    {"id": "gone", "type": "rectangle", "x": 0, "y": 0, "isDeleted": True},
    {"id": "f", "type": "frame", "x": -20, "y": -20, "width": 500, "height": 200, "name": "Trial signup"},
    words("loose", "Ideas parking lot", y=600)]}
v = db.update_note(b["id"], base_version=1, doc=scene)
ids = [e["id"] for e in v["doc"]["elements"]]
assert "gone" not in ids and "evil" not in ids, "deleted elements and pictures that aren't this app's uploads are dropped"
els = {e["id"]: e for e in v["doc"]["elements"]}
assert els["a"]["link"] == "#notebook/%d" % target["id"] and els["b"]["link"] is None, "unsafe links are cleared"
assert els["web"]["link"] is None, "an embed shows a web page, nothing else"
assert els["img"]["status"] == "saved" and v["doc"]["files"] == {f2["name"]: {"mimeType": "image/png"}}
assert v["doc"]["background"] == "#fffce8" and v["version"] == 2
assert db.update_note(b["id"], doc=dict(scene, background="url(x)"))["doc"]["background"] == "#1f1e1c"
for bad in ({"type": "doc", "content": []}, {"type": "board", "elements": [{"id": "x", "type": "script"}]},
            {"type": "board", "elements": [{"type": "rectangle"}]}, {"type": "board", "elements": "nope"},
            {"type": "board", "elements": [box("n", x=float("nan"))]}):
    assert raises(db.update_note, b["id"], doc=bad), bad
assert raises(db.update_note, b["id"], markdown="# no"), "boards aren't written in markdown"
assert raises(db.append_to_note, b["id"], "more"), "or appended to"
assert raises(db.add_note, "x", kind="board", markdown="# no")
md = db.get_note(b["id"], markdown=True)["markdown"]
assert "## Trial signup" in md and '- Box "Landing" (link: #notebook/%d)' % target["id"] in md
assert '- "Landing" → "Start trial" (label "free")' in md and "/api/files/" + f2["name"] in md
assert "## Outside frames" in md and "- Ideas parking lot" in md
assert [x["id"] for x in db.search_notes("parking")] == [b["id"]], "the words on a board are searchable"
back = db.get_backlinks(target["id"])
assert back[0]["id"] == b["id"] and back[0]["context"] == "«Landing»", "a link on a board is a backlink"
assert {f["name"]: f["used"] for f in db.list_files()}[f2["name"]] == 1, "a picture on a board counts as used"
stale = b["version"]
try:
    db.update_note(b["id"], base_version=stale, doc=scene)
    assert False, "an old version must not overwrite the board"
except db.ConflictError as e:
    assert e.current["kind"] == "board" and e.current["version"] > stale
dup = db.duplicate_note(b["id"])
assert dup["kind"] == "board" and len(dup["doc"]["elements"]) == len(ids)
# live code cards: an embeddable with the card link; its code is checked, named in the outline and searchable
card = {"id": "c1", "type": "embeddable", "x": 0, "y": 900, "width": 720, "height": 450, "link": boarddoc.CARD_LINK + "card",
        "customData": {"card": {"name": "Pricing hero", "html": "<h1>Hi</h1>", "css": "h1{color:red}", "js": "", "width": 390}}}
cv = db.update_note(dup["id"], doc=dict(scene, elements=scene["elements"] + [card]))
cd = [e for e in cv["doc"]["elements"] if e["id"] == "c1"][0]
assert cd["customData"]["card"] == {"name": "Pricing hero", "html": "<h1>Hi</h1>", "css": "h1{color:red}", "js": "", "width": 390}
assert cd["link"] == boarddoc.CARD_LINK + "card"
assert '- Code card "Pricing hero" (390 px wide, id c1)' in db.get_note(dup["id"], markdown=True)["markdown"]
assert db.search_notes("pricing hero")[0]["id"] == dup["id"]
bare = boarddoc.clean_doc({"type": "board", "elements": [dict(card, customData={})]})["elements"][0]["customData"]["card"]
assert bare == {"html": "", "css": "", "js": "", "name": "", "width": 1440}, "a card with no code yet gets empty code"
for bad in ({"html": 5}, {"width": 10}, {"width": True}, {"js": "x" * (boarddoc.CARD_CODE_MAX + 1)}, "not code"):
    assert raises(db.update_note, dup["id"], doc={"type": "board", "elements": [dict(card, customData={"card": bad})]}), bad
# Claude's card tools: add beside a frame (stepping past what's there), read, change; versions protect Jack's edits
nc = db.add_card(dup["id"], html="<p>Phone</p>", name="Signup (phone)", width=390, beside="f")
assert nc["width"] == 390 and nc["name"] == "Signup (phone)" and nc["version"] == cv["version"] + 1
placed = [e for e in db.get_note(dup["id"])["doc"]["elements"] if e["id"] == nc["id"]][0]
frame = els["f"]
assert placed["x"] == frame["x"] + frame["width"] + 80 and (placed["width"], placed["height"]) == (195, 422)
assert placed["link"] == boarddoc.CARD_LINK + "card" and placed["version"] == 1, "a new element starts at version 1"
got = db.get_card(dup["id"], nc["id"])
assert got["html"] == "<p>Phone</p>" and got["version"] == nc["version"]
ch = db.set_card_code(dup["id"], nc["id"], base_version=got["version"], css="p{color:red}")
assert ch["css"] == "p{color:red}" and ch["html"] == "<p>Phone</p>", "only what's given changes"
assert db.get_card(dup["id"], nc["id"])["version"] == ch["version"] == got["version"] + 1
try:
    db.set_card_code(dup["id"], nc["id"], base_version=got["version"], js="x()")
    assert False, "a stale card edit must not overwrite the board"
except db.ConflictError:
    pass
assert raises(db.get_card, dup["id"], "nope") and raises(db.set_card_code, dup["id"], "a", html="x"), "a box isn't a card"
assert raises(db.add_card, dup["id"], beside="nope") and raises(db.add_card, dup["id"], width=50)
assert raises(db.add_card, target["id"]), "cards go on boards, not pages"
assert "(frame id f)" in db.get_note(dup["id"], markdown=True)["markdown"], "Claude can place a card beside a frame"

# a task or campaign can link to a page, a board or one card (kind 'note'), titled after it
tk = db.add_task("Ship the signup page", loop="GL1")
a1 = db.add_attachment("task", tk["id"], "#notebook/%d" % dup["id"])
assert (a1["kind"], a1["title"], a1["note"]) == ("note", dup["title"], "Board")
a2 = db.add_attachment("task", tk["id"], "#notebook/%d/card/%s" % (dup["id"], nc["id"]))
assert (a2["kind"], a2["title"], a2["note"]) == ("note", "Signup (phone) · " + dup["title"], "Code card")
assert db.add_attachment("task", tk["id"], "#notebook/%d" % target["id"])["note"] == "Page"
assert db.add_attachment("task", tk["id"], "example.com/x")["kind"] == "link", "web links work as before"
for bad in ("#notebook/99999", "#notebook/%d/card/nope" % dup["id"], "#notebook/%d/card/c1" % target["id"], "#notebook/x"):
    assert raises(db.add_attachment, "task", tk["id"], bad), bad
db.trash_note(b["id"]), db.trash_note(dup["id"])
assert f2["name"] not in db.prune_files(min_age_days=0)["deleted"] and db.file_path(f2["name"]), "a trashed board still holds its pictures"
assert db.restore_note(b["id"])["kind"] == "board"

# ---- campaign notes (schema v21): a campaign's own folders and pages, never part of the Notebook
camp = db.add_campaign("Notes campaign")
other = db.add_campaign("Other campaign")
cf = db.add_note_folder("Plans", campaign_id=camp["id"])
assert cf["campaign_id"] == camp["id"]
cp = db.add_note("Launch plan", folder_id=cf["id"], markdown="# Plan\n\nHello")
assert cp["campaign_id"] == camp["id"], "a folder decides the page's campaign"
sub = db.add_note("Details", parent_id=cp["id"])
assert sub["campaign_id"] == camp["id"] and sub["folder_id"] == cf["id"]
loose = db.add_note("Loose", campaign_id=camp["id"])
assert loose["campaign_id"] == camp["id"] and loose["folder_id"] is None
nb = db.add_note("Notebook page", markdown="Secret-free text")
nbf = db.add_note_folder("Notebook folder")
# nothing leaks into the Notebook
tree = db.get_notebook()
assert "Launch plan" not in [n["title"] for n in tree["notes"]] and "Plans" not in [f["name"] for f in tree["folders"]]
assert not {"Launch plan", "Details", "Loose"} & {n["title"] for n in db.list_notes()} and not {n["id"] for n in db.list_notes()} & {cp["id"], sub["id"], loose["id"]}
assert not [r for r in db.search_notes("launch")], "the Notebook search never finds campaign pages"
assert [r["title"] for r in db.search_notes("launch", campaign_id=camp["id"])] == ["Launch plan"]
ct = db.get_campaign_notebook(camp["id"])
assert sorted(n["title"] for n in ct["notes"]) == ["Details", "Launch plan", "Loose"] and [f["name"] for f in ct["folders"]] == ["Plans"]
assert db.get_campaign_notebook(other["id"]) == {"folders": [], "notes": []}
assert raises(db.get_campaign_notebook, 9999)
# positions are per campaign: top-level pages of different scopes don't share an order
o1 = db.add_note("Other first", campaign_id=other["id"])
assert o1["position"] == 0 and loose["position"] == 0, "each campaign numbers its own top level"
# moves never cross scopes
assert raises(db.move_note, cp["id"], folder_id=nbf["id"]), "campaign page into a Notebook folder"
assert raises(db.move_note, nb["id"], folder_id=cf["id"]), "Notebook page into a campaign folder"
assert raises(db.move_note_folder, cf["id"], parent_id=nbf["id"])
assert raises(db.add_note, "x", folder_id=cf["id"], campaign_id=other["id"]), "a folder of another campaign"
assert raises(db.reorder_notes, None, None, [cp["id"], nb["id"]])
assert db.move_note(loose["id"], folder_id=cf["id"])["campaign_id"] == camp["id"]
# links: a campaign page may link a Notebook page and its own pages; the Notebook can't link into a campaign
db.update_note(cp["id"], markdown="See [[Notebook page]] and [[Details]]")
assert sorted(l["title"] for l in db.get_note(cp["id"])["links"]) == ["Details", "Notebook page"]
assert db.get_note(nb["id"])["backlinks"] == [], "a Notebook page never lists a campaign page as a backlink"
assert [b["id"] for b in db.get_note(sub["id"])["backlinks"]] == [cp["id"]]
link_doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "noteLink", "attrs": {"id": cp["id"], "title": "Launch plan"}}]}]}
assert raises(db.update_note, nb["id"], doc=link_doc), "Notebook -> campaign is refused"
assert raises(db.add_note, "Sneaky", doc=link_doc)
o_link = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "noteLink", "attrs": {"id": cp["id"], "title": "x"}}]}]}
assert raises(db.update_note, o1["id"], doc=o_link), "another campaign's page is refused"
db.update_note(nb["id"], markdown="Mentions [[Launch plan]]")
assert "[[Launch plan]]" in db.get_note(nb["id"], markdown=True)["markdown"], "a title only a campaign has stays plain text in the Notebook"
# trash and duplicate stay inside the campaign
dup = db.duplicate_note(cp["id"])
assert dup["campaign_id"] == camp["id"] and dup["folder_id"] == cf["id"]
db.trash_note(dup["id"])
assert [n["id"] for n in db.list_notes(trashed=True, campaign_id=camp["id"])] == [dup["id"]]
assert dup["id"] not in db.empty_note_trash()["deleted"] and db.get_note(dup["id"]), "emptying the Notebook Trash leaves campaign trash alone"
assert db.empty_note_trash(camp["id"])["deleted"] == [dup["id"]]
# deleting the campaign deletes its notes and folders (and nothing else)
n_before = len(db.list_notes())
db.delete_campaign(camp["id"])
assert db.get_note(cp["id"]) is None and db.get_note(sub["id"]) is None and db.get_note(loose["id"]) is None
assert len(db.list_notes()) == n_before and db.get_note(o1["id"]) and db.get_note(nb["id"])
print("campaign notes passed")

# ---- a file attached to a task is in use too: an old screenshot is kept while the task shows it, pruned once it doesn't
att_task = db.add_task("Landing page live")
shot = db.add_file_attachment("task", att_task["id"], png + b"launch", "launch.png")
deck = db.add_file_attachment("task", att_task["id"], b"%PDF-1.4\n%%EOF\n", "brief.pdf")
shot_n, deck_n = (a["url"].rsplit("/", 1)[1] for a in (shot, deck))
used = {f["name"]: f["used"] for f in db.list_files()}
assert used[shot_n] == 1 and used[deck_n] == 1, "attachments count as use"
NOW[0] += timedelta(days=8)
assert not {shot_n, deck_n} & set(db.prune_files()["deleted"]), "attached and old: kept"
db.delete_attachment(shot["id"])
gone = db.prune_files()["deleted"]
assert shot_n in gone and db.file_path(shot_n) is None and deck_n not in gone and db.file_path(deck_n), "only the unattached one goes"
db.delete_task(att_task["id"])
assert deck_n in db.prune_files()["deleted"], "a deleted task's files go once unused"
print("attached files passed")

print("notebook test passed")
