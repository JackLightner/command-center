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

# ---- workstream leads: one person each; they follow a rename, go with a drop, and stop their person being deleted
sam, jo = db.add_person("Sam Rivera"), db.add_person("Jo Park")
assert db.get_campaign(cid)["leads"] == {}
r = db.set_workstream_lead(cid, "Lifecycle", sam["id"])
assert r["leads"] == {"Lifecycle": sam["id"]}
assert {w["name"]: w["lead"] for w in r["health"]["workstreams"]}["Lifecycle"] == sam["id"]
assert db.set_workstream_lead(cid, "Lifecycle", "Jo Park")["leads"] == {"Lifecycle": jo["id"]}, "one lead each; a name works"
assert db.set_workstream_lead(cid, "Design to Dev", str(sam["id"]))["leads"] == {"Lifecycle": jo["id"], "Design to Dev": sam["id"]}
assert raises(db.set_workstream_lead, cid, "Nope", sam["id"]) and raises(db.set_workstream_lead, 9999, "Lifecycle", sam["id"])
assert raises(db.set_workstream_lead, cid, "Design to Dev", 99999), "no such person"
db.archive_person(jo["id"])
assert raises(db.set_workstream_lead, cid, "Design to Dev", jo["id"]), "an archived person can't be picked"
assert db.get_campaign(cid)["leads"]["Lifecycle"] == jo["id"], "but one who already leads stays"
db.restore_person(jo["id"])
r = db.rename_workstream(cid, "Lifecycle", "Lifecycle email")
assert r["leads"] == {"Lifecycle email": jo["id"], "Design to Dev": sam["id"]}, "a lead follows a rename"
db.rename_workstream(cid, "Lifecycle email", "Lifecycle")
assert db.set_workstream_lead(cid, "Design to Dev", None)["leads"] == {"Lifecycle": jo["id"]}, "None clears the lead"
assert db.set_workstream_lead(cid, "Design to Dev", " ")["leads"] == {"Lifecycle": jo["id"]}, "so does blank"
assert any(a["kind"] == "workstream_lead_set" for a in db.get_activity(limit=50)), "lead changes are logged"
assert raises(db.delete_person, jo["id"]), "someone who leads a workstream isn't deleted by accident"
d = db.delete_person(jo["id"], unassign=True)
assert d["leads_cleared"] == 1 and db.get_campaign(cid)["leads"] == {}
tmp = db.add_campaign("Drop test", workstreams=["A", "B"])
db.set_workstream_lead(tmp["id"], "A", sam["id"])
assert db.update_campaign(tmp["id"], workstreams=["B"])["leads"] == {}, "dropping a workstream drops its lead"
db.update_campaign(tmp["id"], workstreams=["A", "B"])
assert db.get_campaign(tmp["id"])["leads"] == {}, "and it doesn't come back with the name"
db.set_workstream_lead(tmp["id"], "B", sam["id"])
db.delete_campaign(tmp["id"])
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM campaign_leads WHERE campaign_id=?", (tmp["id"],)).fetchone()[0] == 0
assert "campaign_leads" in db.export_all()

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
assert not [i for i in db.get_calendar("2026-11-01", "2026-11-30") if i["title"] in ("Build done", "Public sale", "BFCM 2026") and i["kind"] != "proj"]  # its project stays
assert db.list_comments("campaign", cid) == [] and raises(db.get_campaign, cid) and raises(db.delete_campaign, cid)
assert any(a["kind"] == "campaign_deleted" for a in db.get_activity("2026-10-15", "2026-12-31", limit=500))

# ---- the linked project, both ways
p = db.add_campaign("Summer Sale")
pid = p["id"]
assert p["project"] == "Summer Sale" and p["project_own"] == 1 and "Summer Sale" in [g["name"] for g in db.list_groups("task")]
k1 = db.add_task("Banner", campaign_id=pid)
assert k1["project"] == "Summer Sale", "a campaign task is filed under the campaign's project"
k2 = db.add_task("Typed on Projects", project="Summer Sale")
assert k2["campaign_id"] == pid and k2["workstream"] is None, "a task added to the campaign's own project joins it"
k3 = db.add_task("Chosen on purpose", campaign_id=pid, project="Elsewhere")
assert k3["project"] == "Elsewhere"
plain = db.add_task("Loose", project="Misc")
assert db.update_task(plain["id"], campaign_id=pid)["project"] == "Misc", "a task with its own project keeps it"
nop = db.add_task("No project")
assert db.update_task(nop["id"], campaign_id=pid)["project"] == "Summer Sale", "a task with none takes the campaign's"
moved = db.update_task(k1["id"], project="Misc")
assert moved["campaign_id"] == pid, "moving a task out of the project keeps it in the campaign"
assert db.update_task(k1["id"], project="Summer Sale")["campaign_id"] == pid

# shared projects: pointing the campaign at a busy project doesn't make it the campaign's own
for n in range(3):
    db.add_task(f"email {n}", project="Email")
sh = db.update_campaign(pid, project="Email")
assert sh["project"] == "Email" and sh["project_own"] == 0
assert db.get_task(k1["id"])["project"] == "Email" and db.get_task(nop["id"])["project"] == "Email", "its tasks move along"
assert db.get_task(plain["id"])["project"] == "Misc" and db.get_task(k3["id"])["project"] == "Elsewhere", "others stay"
assert "Summer Sale" not in [g["name"] for g in db.list_groups("task")], "the emptied own project goes"
assert db.add_task("Newsletter", project="Email")["campaign_id"] is None, "a shared project pulls nothing in"
assert db.add_task("Promo email", campaign_id=pid)["project"] == "Email"
assert raises(db.update_campaign, pid, project="  "), "a campaign always has a project"

# renaming: the campaign's own project follows its name; a renamed project keeps its campaigns
r = db.add_campaign("Winter")
db.add_task("w1", campaign_id=r["id"])
r2 = db.update_campaign(r["id"], name="Winter Sale")
assert r2["project"] == "Winter Sale" and db.list_tasks(project="Winter Sale")[0]["title"] == "w1"
db.rename_group("task", "Winter Sale", "Winter 26")
assert db.get_campaign(r["id"])["project"] == "Winter 26"
assert db.update_campaign(r["id"], name="Winter again")["project"] == "Winter 26", "a renamed project is no longer the default name"
# a closed campaign's own project no longer pulls new tasks in
db.close_campaign(r["id"])
assert db.add_task("after", project="Winter 26")["campaign_id"] is None
# a campaign whose project's group is deleted links one again when it next gets a task
z = db.add_campaign("Pop-up")
db.delete_group("task", "Pop-up")
assert db.get_campaign(z["id"])["project"] is None
assert db.add_task("pop", campaign_id=z["id"])["project"] == "Pop-up"
# the calendar doesn't repeat a campaign's band as a project bar
cal = db.add_campaign("Dated", start_date="2026-11-02", end_date="2026-11-06")
db.add_task("dated task", campaign_id=cal["id"], due_date="2026-11-03")
kinds = [(i["kind"], i["title"]) for i in db.get_calendar("2026-11-01", "2026-11-08")]
assert ("camp", "Dated") in kinds and ("proj", "Dated") not in kinds

print("campaign tests passed")
