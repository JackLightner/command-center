"""Run: python app/test_campaigns.py -- campaigns: lifecycle, tagging, health, calendar, weekly, delete
(throwaway DB, fake clock)."""
import os
import sys
import tempfile
from datetime import datetime

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "campaigns.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

db.CLOCK = lambda: datetime(2026, 10, 15, 9, 0, 0)      # Thursday
db.init_db()
db.set_actor("ui")


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


# ---- create
assert db.list_campaigns() == []
c = db.add_campaign("BFCM 2026", start_date="2026-11-16", end_date="2026-11-30", ready_by="2026-11-10",
                    objective="Sell the Full Journey Pass at BFCM pricing", workstreams=["Web", "Lifecycle"])
cid = c["id"]
assert c["status"] == "Planning" and c["opened_at"] is None and c["closed_at"] is None
assert c["target"] is None and c["workstreams"] == ["Web", "Lifecycle"]
assert c["health"]["total"] == 0 and c["health"]["days_to_ready_by"] == 26
assert raises(db.add_campaign, "") and raises(db.add_campaign, "x", start_date="nope")
assert raises(db.add_campaign, "x", start_date="2026-12-01", end_date="2026-11-01")
assert raises(db.add_campaign, "x", loop="GL1"), "campaigns carry no loop"

# ---- update
u = db.update_campaign(cid, target="  ", success_metric="Revenue", notes="hello")
assert u["target"] is None and u["success_metric"] == "Revenue" and u["notes"] == "hello"
assert raises(db.update_campaign, cid) and raises(db.update_campaign, cid, status="Open"), "status goes through open/close"
assert raises(db.update_campaign, 999, notes="x")

# ---- tagging tasks
t1 = db.add_task("Pricing page", campaign_id=cid, workstream="Web", owner="Jack", due_date="2026-11-05")
t2 = db.add_task("Preview email", campaign_id=cid, workstream="Lifecycle", due_date="2026-11-12")
t3 = db.add_task("Loose end", campaign_id=cid)
t4 = db.add_task("Unrelated", due_date="2026-10-01")
assert t1["campaign_id"] == cid and t1["workstream"] == "Web" and t4["campaign_id"] is None
assert raises(db.add_task, "x", campaign_id=999) and raises(db.add_task, "x", workstream="Web"), "workstream needs a campaign"
t5 = db.add_task("New stream", campaign_id=cid, workstream="Design to Dev", revenue_note="launch")
assert db.get_campaign(cid)["workstreams"] == ["Web", "Lifecycle", "Design to Dev"], "new workstream is added"
assert [t["title"] for t in db.list_tasks(campaign_id=cid)] == ["Pricing page", "Preview email", "Loose end", "New stream"]

h = db.get_campaign(cid)["health"]
assert (h["total"], h["done"], h["open"]) == (4, 0, 4)
assert h["no_owner"] == 3 and h["no_date"] == 2 and h["overdue"] == 0
assert h["no_revenue_note"] == 3, "t5 has a revenue note; the rest are gaps"
assert h["after_ready_by"] == 1, "Preview email is due 11/12, after ready_by 11/10"
assert {w["name"]: (w["done"], w["total"]) for w in h["workstreams"]} == \
    {"Web": (0, 1), "Lifecycle": (0, 1), "Design to Dev": (0, 1), None: (0, 1)}
db.complete_task(t1["id"])
assert db.get_campaign(cid)["health"]["done"] == 1

# moving between campaigns / out clears the workstream
c2 = db.add_campaign("Spring push")
m = db.update_task(t2["id"], campaign_id=c2["id"])
assert m["campaign_id"] == c2["id"] and m["workstream"] is None
m = db.update_task(t3["id"], campaign_id=c2["id"], workstream="Email")
assert m["workstream"] == "Email" and db.get_campaign(c2["id"])["workstreams"] == ["Email"]
m = db.update_task(t3["id"], campaign_id=None)
assert m["campaign_id"] is None and m["workstream"] is None
assert raises(db.update_task, t3["id"], workstream="Web"), "can't set a workstream with no campaign"
db.update_task(t2["id"], campaign_id=cid, workstream="Lifecycle")
db.update_task(t3["id"], campaign_id=cid)
assert db.get_campaign(cid)["health"]["total"] == 4

# workstream rename / removal
r = db.rename_workstream(cid, "Web", "Website")
assert r["workstreams"] == ["Website", "Lifecycle", "Design to Dev"] and db.get_task(t1["id"])["workstream"] == "Website"
assert raises(db.rename_workstream, cid, "Nope", "x") and raises(db.rename_workstream, cid, "Website", "Lifecycle")
db.update_campaign(cid, workstreams=["Lifecycle", "Design to Dev"])
assert db.get_task(t1["id"])["workstream"] is None, "dropping a workstream clears it on its tasks"
assert db.get_task(t2["id"])["workstream"] == "Lifecycle"

# ---- milestones are calendar items with a campaign_id
ms = db.add_calendar_item("Build done", "2026-11-10", campaign_id=cid)
db.add_calendar_item("Preview week", "2026-11-16", "2026-11-22", campaign_id=cid)
db.add_calendar_item("Public sale", "2026-11-26", campaign_id=cid)
db.add_calendar_item("Unrelated thing", "2026-11-11")
assert ms["campaign_id"] == cid and raises(db.add_calendar_item, "x", "2026-11-01", campaign_id=999)
h = db.get_campaign(cid)["health"]
assert [m["title"] for m in h["milestones"]] == ["Build done", "Preview week", "Public sale"]
assert h["next_milestone"]["title"] == "Build done" and h["next_milestone"]["days_until"] == 26
assert db.update_calendar_item(ms["id"], campaign_id=None)["campaign_id"] is None
db.update_calendar_item(ms["id"], campaign_id=cid)

cal = db.get_calendar("2026-11-01", "2026-11-30", campaign_id=cid)
kinds = sorted((i["kind"], i["title"]) for i in cal)
assert ("camp", "BFCM 2026") in kinds and ("event", "Build done") in kinds and ("task", "Pricing page") in kinds
assert ("event", "Unrelated thing") not in kinds, "the campaign filter leaves other items out"
allcal = db.get_calendar("2026-11-01", "2026-11-30")
assert any(i["kind"] == "camp" and i["title"] == "BFCM 2026" for i in allcal)
assert any(i["title"] == "Unrelated thing" and i["campaign_id"] is None for i in allcal)

# ---- lifecycle
assert raises(db.reopen_campaign, cid), "can't reopen what isn't closed"
o = db.open_campaign(cid)
assert o["status"] == "Open" and o["opened_at"] == "2026-10-15 09:00:00"
assert raises(db.open_campaign, cid), "already open"
db.CLOCK = lambda: datetime(2026, 12, 2, 9, 0, 0)
cl = db.close_campaign(cid, "Preview week converted well; start emails a week earlier.")
assert cl["status"] == "Closed" and cl["closed_at"] == "2026-12-02 09:00:00" and cl["health"]["open"] == 3, \
    "closing with unfinished tasks is allowed and reports how many"
assert cl["close_note"].startswith("Preview week")
assert raises(db.close_campaign, cid), "already closed"
db.CLOCK = lambda: datetime(2026, 12, 3, 9, 0, 0)
ro = db.reopen_campaign(cid)
assert ro["status"] == "Open" and ro["closed_at"] is None and ro["opened_at"] == "2026-10-15 09:00:00", \
    "reopening clears closed_at and keeps the first opened_at"
assert ro["close_note"].startswith("Preview week")
assert db.close_campaign(c2["id"])["status"] == "Closed", "a planned campaign can be closed (dropped)"
assert [x["name"] for x in db.list_campaigns()] == ["BFCM 2026", "Spring push"], "open first, closed last"
assert [x["name"] for x in db.list_campaigns("Closed")] == ["Spring push"]
assert raises(db.list_campaigns, "Nope")

# ---- comments, activity record, weekly facts, today, bootstrap, export
cm = db.add_comment("campaign", cid, "Jack", "Pricing is a placeholder for now")
assert [x["body"] for x in db.list_comments("campaign", cid)] == ["Pricing is a placeholder for now"]
assert db.get_campaign(cid)["comment_count"] == 1
assert raises(db.add_comment, "campaign", 999, "Jack", "x")
kinds = [a["kind"] for a in db.get_activity("2026-10-15", "2026-12-31", limit=500)]
for k in ("campaign_created", "campaign_opened", "campaign_closed", "campaign_reopened", "task_campaign"):
    assert k in kinds, k
assert all(a["actor"] == "ui" for a in db.get_activity("2026-10-15", "2026-12-31", kind="campaign_opened"))

wf = db.week_facts("2026-11-30")
assert [x["name"] for x in wf["campaigns"]["closed_this_week"]] == ["Spring push"]
assert [x["name"] for x in wf["campaigns"]["active"]] == ["BFCM 2026"]
td = db.get_today()
assert [x["name"] for x in td["campaigns"]] == ["BFCM 2026"] and td["campaigns"][0]["total"] == 4
bs = db.get_bootstrap()
assert [x["name"] for x in bs["campaigns"]] == ["BFCM 2026", "Spring push"] and "campaign" in bs["comments"]
assert bs["tasks"][0]["campaign_id"] in (cid, c2["id"], None)
assert "campaigns" in db.export_all()

# ---- delete keeps the tasks, drops milestones and comments
d = db.delete_campaign(cid)
assert d == {"deleted": cid, "tasks_untagged": 4}
assert db.get_task(t1["id"])["campaign_id"] is None and db.get_task(t1["id"])["workstream"] is None
assert not [i for i in db.get_calendar("2026-11-01", "2026-11-30") if i["title"] in ("Build done", "Public sale", "BFCM 2026")]
assert db.list_comments("campaign", cid) == [] and raises(db.get_campaign, cid) and raises(db.delete_campaign, cid)
assert any(a["kind"] == "campaign_deleted" for a in db.get_activity("2026-10-15", "2026-12-31", limit=500))

print("campaign tests passed")
