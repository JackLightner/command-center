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

print("notebook test passed")
