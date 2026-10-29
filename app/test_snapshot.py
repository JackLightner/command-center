"""Run: python app/test_snapshot.py -- db.campaign_snapshot: one campaign's page frozen, and nothing else in it."""
import base64
import json
import os
import sys
import tempfile

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "snapshot.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

db.init_db()
db.set_actor("ui")


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
pdf = b"%PDF-1.4\n%%EOF\n"

# ---- the campaign under test: everything in it carries IN-
ann, cy = db.add_person("Ann Inside"), db.add_person("Cy Inside")
bob = db.add_person("Bob Leaky")
alpha = db.add_campaign("IN-Alpha", workstreams=["Email", "Video"], objective="IN-objective", ready_by="2026-11-10")
a1 = db.add_task("IN-task one", campaign_id=alpha["id"], workstream="Email", owners=[ann["id"]], due_date="2026-11-05",
                 comment="IN-comment line", revenue_note="IN-revenue", top3_rank=1)
a2 = db.add_task("IN-task two", campaign_id=alpha["id"], workstream="Video", status="Completed")
s1 = db.add_subtask(a1["id"], "IN-subtask", owner="Ann Inside")
db.add_comment("task", a1["id"], "Jack", "IN-task comment")
db.add_comment("subtask", s1["id"], "Jack", "IN-subtask comment")
db.add_comment("campaign", alpha["id"], "Jack", "IN-decision")
db.add_attachment("task", a1["id"], "https://example.com/in-brief", "IN-link")
shot = db.add_file_attachment("task", a2["id"], png + b"in", "IN-shot.png")
deck = db.add_file_attachment("subtask", s1["id"], pdf, "IN-deck.pdf")
db.set_workstream_lead(alpha["id"], "Video", cy["id"])
db.add_calendar_item("IN-key date", "2026-11-12", campaign_id=alpha["id"], color="teal")
folder = db.add_note_folder("IN-folder", campaign_id=alpha["id"])
img = db.save_upload(png + b"note", "note.png")
other_page = db.add_note("IN-other page", folder_id=folder["id"], campaign_id=alpha["id"], markdown="IN-body")
page = db.add_note("IN-page", folder_id=folder["id"], campaign_id=alpha["id"],
                   markdown="# IN-page\n\n![pic](%s)\n\nSee [[IN-other page]]" % img["url"])
board = db.add_note("IN-board", folder_id=folder["id"], campaign_id=alpha["id"], kind="board")
gone = db.add_note("IN-trashed", folder_id=folder["id"], campaign_id=alpha["id"], markdown="IN-trashed body")
db.trash_note(gone["id"])

# ---- everything else: every marker carries LEAK
beta = db.add_campaign("LEAK-Beta", workstreams=["LEAK-ws"], objective="LEAK-objective")
db.add_task("LEAK-task beta", campaign_id=beta["id"], workstream="LEAK-ws", owners=[bob["id"]], comment="LEAK-comment")
loose = db.add_task("LEAK-task loose", owners=[bob["id"]], project="LEAK-project", notes="LEAK-notes", top3_rank=2)
db.add_comment("task", loose["id"], "LEAK-author", "LEAK-comment body")
db.add_attachment("task", loose["id"], "https://example.com/leak", "LEAK-link")
leak_shot = db.add_file_attachment("task", loose["id"], png + b"leak", "LEAK-shot.png")
db.add_comment("campaign", beta["id"], "Jack", "LEAK-decision")
db.add_calendar_item("LEAK-event", "2026-11-12")
db.add_calendar_item("LEAK-beta key date", "2026-11-13", campaign_id=beta["id"])
db.add_test("LEAK-test", loop="GL1")
leak_page = db.add_note("LEAK-notebook page", markdown="LEAK-body ![x](%s)" % db.save_upload(png + b"leakimg", "l.png")["url"])
db.add_note("LEAK-beta page", campaign_id=beta["id"], markdown="LEAK-beta body")
db.save_wrapup(note="LEAK-wrapup note")
db.set_setting("wrapup_time", "16:45")

with db.tx() as c:
    before = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("activity_log", "sessions", "wrapups", "weekly_updates", "project_groups", "daily_plans")}
snap = db.campaign_snapshot(alpha["id"])
with db.tx() as c:
    after = {t: c.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in before}
assert before == after, "taking a snapshot writes nothing (no rollover, no weekly build, no groups made)"

# ---- the parts are a fixed list, and the page still gets every key the app's own load has
assert set(snap) == {"campaign_id", "today", "bootstrap", "calendar", "notebook", "notes", "backlinks", "comments", "files", "summary"}
assert set(snap["bootstrap"]) == set(db.get_bootstrap()), "a key added to get_bootstrap has to be decided here (scoped or emptied)"
text = json.dumps(snap)
assert "LEAK" not in text, "nothing from outside the campaign: " + text[max(0, text.find("LEAK") - 60):text.find("LEAK") + 60]
assert "wrapup note" not in text and "16:45" not in text

# ---- what is in it
b = snap["bootstrap"]
assert [c["name"] for c in b["campaigns"]] == ["IN-Alpha"] and b["campaigns"][0]["leads"] == {"Video": cy["id"]}
assert sorted(t["title"] for t in b["tasks"]) == ["IN-task one", "IN-task two"]
assert all(t["top3_rank"] is None and not t.get("is_top3") for t in b["tasks"]), "your own Top 3 is left off"
assert db.get_task(a1["id"])["top3_rank"] == 1, "and only in the snapshot"
assert {k: [s["title"] for s in v] for k, v in b["subtasks"].items()} == {str(a1["id"]): ["IN-subtask"]}
assert b["tests"] == [] and b["feeds"] == [] and b["weekly"] is None and b["wrapup"] is None and b["settings"] == {}
assert b["notebook"] == {"folders": [], "notes": []}, "the Notebook itself isn't there"
assert b["today"] == snap["today"] == db.get_bootstrap()["today"]
assert [c["body"] for c in b["comments"]["task"][str(a1["id"])]] == ["IN-task comment"] and b["comments"]["test"] == {}
assert list(b["comments"]["subtask"]) == [str(s1["id"])] and list(b["comments"]["campaign"]) == [str(alpha["id"])]
assert [c["body"] for c in snap["comments"]] == ["IN-decision"]
assert sorted(a["title"] for a in b["attachments"]["task"][str(a1["id"])]) == ["IN-link"]
assert b["attachments"]["task"][str(a2["id"])][0]["kind"] == "file" and list(b["attachments"]["subtask"]) == [str(s1["id"])]
assert [(p["name"], p["assigned"]) for p in b["people"]] == [("Ann Inside", 2), ("Cy Inside", 0)], "only people on the campaign, counted here"
assert [(g["name"], g["count"]) for g in b["groups"]["task"]] == [(alpha["project"], 2)], "only its own project, counted here"
assert b["groups"]["test"] == []
assert {i["title"] for i in snap["calendar"]} >= {"IN-key date", "IN-task one"} and all(i["campaign_id"] == alpha["id"] for i in snap["calendar"])
assert all("LEAK" not in i["title"] for i in snap["calendar"])

# ---- the Notes tab: pages and folders, no boards, no Trash; each page whole
assert [f["name"] for f in snap["notebook"]["folders"]] == ["IN-folder"]
assert sorted(n["title"] for n in snap["notebook"]["notes"]) == ["IN-other page", "IN-page"]
assert set(snap["notes"]) == {str(page["id"]), str(other_page["id"])} and snap["notes"][str(page["id"])]["doc"]
assert set(snap["backlinks"]) == set(snap["notes"]) and snap["backlinks"][str(other_page["id"])][0]["id"] == page["id"]
assert snap["summary"]["boards_left_out"] == 1 and "IN-board" not in text and "IN-trashed" not in text

# ---- the stored files it points at: its own, once each, with what the page needs to show them
names = {f["name"]: f for f in snap["files"]}
assert set(names) == {shot["url"].rsplit("/", 1)[1], deck["url"].rsplit("/", 1)[1], img["name"]}, "task files and a page's picture, no one else's"
assert names[img["name"]]["mime"] == "image/png" and names[deck["url"].rsplit("/", 1)[1]]["original_name"] == "IN-deck.pdf"
assert snap["summary"] == {"tasks": 2, "subtasks": 1, "comments": 3, "attachments": 3, "pages": 2, "boards_left_out": 1,
                           "files": 3, "file_bytes": sum(f["size"] for f in snap["files"])}

# ---- without the Notes tab: no pages, no folders, no Decisions, no picture only a page used
lean = db.campaign_snapshot(alpha["id"], include_notes=False)
assert lean["notebook"] == {"folders": [], "notes": []} and lean["notes"] == {} and lean["backlinks"] == {} and lean["comments"] == []
assert lean["bootstrap"]["comments"]["campaign"] == {} and "IN-decision" not in json.dumps(lean) and "IN-page" not in json.dumps(lean)
assert img["name"] not in {f["name"] for f in lean["files"]} and len(lean["files"]) == 2
assert [t["title"] for t in lean["bootstrap"]["tasks"]] == [t["title"] for t in b["tasks"]]

# ---- the other campaign gets its own, and never this one
other = json.dumps(db.campaign_snapshot(beta["id"]))
assert "LEAK-task beta" in other and "LEAK-beta page" in other and "LEAK-decision" in other
assert "IN-" not in other.replace("LEAK-", ""), "nothing of Alpha in Beta's"
assert raises(db.campaign_snapshot, 99999) and raises(db.campaign_snapshot, None)

# ---- a campaign with nothing in it still comes out whole
empty = db.campaign_snapshot(db.add_campaign("Empty")["id"])
assert empty["bootstrap"]["tasks"] == [] and empty["files"] == [] and empty["summary"]["tasks"] == 0

print("snapshot tests passed")
