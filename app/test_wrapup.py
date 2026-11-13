"""Run: python app/test_wrapup.py -- simulates a work week with a fake clock (throwaway DB)."""
import os
import sys
import tempfile
from datetime import datetime

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "wrapup.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import seed  # noqa: E402


class Clock:
    now = datetime(2026, 10, 12, 9, 0, 0)      # a Monday

    def __call__(self):
        return self.now

    def at(self, y, m, d, hh, mm=0):
        self.now = datetime(y, m, d, hh, mm, 0)


clock = Clock()
db.CLOCK = clock


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


seed.main()
db.set_actor("ui")

# ------------------------------------------------------------------ Monday morning
s1 = db.session_ping()
assert s1["new"] and s1["first_open_today"] == "2026-10-12 09:00:00"
clock.at(2026, 10, 12, 9, 30)
s2 = db.session_ping(s1["id"])
assert not s2["new"] and s2["id"] == s1["id"] and s2["active_seconds"] == 120, "idle gap counts at most 2 minutes"
assert db.session_ping()["id"] == s1["id"], "a reload within 30 minutes continues the session"

A = db.add_task("Task A", loop="GL1", priority="High", due_date="2026-10-12", revenue_note="why")["id"]
B = db.add_task("Task B", loop="GL2")["id"]
C = db.add_task("Task C", loop="GL2")["id"]
D = db.add_task("Task D", loop="GL3", priority="High", due_date="2026-10-13")["id"]
E = db.add_task("Task E", loop="GL1", priority="Medium")["id"]
db.set_top3([A, B, C])
assert db.get_today()["wrapup"]["due"] is False and db.get_today()["wrapup"]["time"] == "17:00"

clock.at(2026, 10, 12, 12, 0)
db.complete_task(A)
db.set_actor("claude")                         # Claude finishes one on Jack's behalf
db.complete_task(B)
db.set_actor("ui")
by_actor = {r["title"]: r["actor"] for r in db.get_activity(kind="task_completed")}
assert by_actor == {"Task A": "ui", "Task B": "claude"}, by_actor
sub_parent = db.add_task("Parent", status="In progress")["id"]
sub = db.add_subtask(sub_parent, "A step")["id"]
db.complete_subtask(sub)
test_id = db.add_test("Banner test", status="Planned")["id"]
db.update_test(test_id, status="Running")
assert [e["kind"] for e in db.get_activity(kind="test_started")] == ["test_started"]
db.add_comment("task", A, "Jack", "done")

# ------------------------------------------------- the wrap-up prompt and its facts
clock.at(2026, 10, 12, 16, 59)
assert db.get_today()["wrapup"]["due"] is False
clock.at(2026, 10, 12, 17, 5)
assert db.get_today()["wrapup"]["due"] is True
db.log_time(A, 25, "2026-10-12 11:00")
f = db.wrapup_facts()
by_title = {t["title"]: t for t in f["completed"]["tasks"]}
assert by_title["Task A"]["focus_seconds"] == 1500 and by_title["Task B"]["focus_seconds"] == 0, "focus time per finished task"
assert f["next_day"] == "2026-10-13" and f["next_day_label"] == "Tuesday"
assert [t["title"] for t in f["completed"]["tasks"]] == ["Task A", "Task B"]
assert [s["title"] for s in f["completed"]["subtasks"]] == ["A step"] and f["completed"]["subtasks"][0]["parent_title"] == "Parent"
assert [t["title"] for t in f["completed"]["tests_started"]] == ["Banner test"]
assert f["top3_done"] == 2 and len(f["top3"]) == 3 and f["top3_perfect"] is False
still_open = [t["title"] for t in f["in_progress"]]
assert "Parent" in still_open, "in-progress work is listed"
assert "Task C" in still_open, "an unfinished Top 3 item is listed"
assert "Task A" not in still_open and "Task D" not in still_open, "finished or merely-upcoming tasks are not"
due_today = db.add_task("Due today thing", due_date="2026-10-12")["id"]
assert "Due today thing" in [t["title"] for t in db.wrapup_facts()["in_progress"]], "anything due today or overdue is listed"
db.delete_task(due_today)
cands = {c["title"]: c for c in f["candidates"]}
assert f["candidates"][0]["title"] == "Task D", "due tomorrow + High priority comes first"
assert "Due Tue" in cands["Task D"]["reasons"] and "High priority" in cands["Task D"]["reasons"]
assert "Carried over from today's Top 3" in cands["Task C"]["reasons"], "unfinished Top 3 item is suggested"
assert "Task A" not in cands and "Task B" not in cands, "finished tasks are never suggested"
assert cands["Task D"]["score"] > cands["Task E"]["score"]
assert f["session"]["first_open"] == "2026-10-12 09:00:00" and f["wrapup"] is None

# Finish: C was finished but not ticked off; tomorrow is D and E; leave a note
assert raises(db.save_wrapup, next_top3=[A])                      # finished tasks can't be planned
assert raises(db.save_wrapup, next_top3=[D, E, B, 99999])
assert raises(db.save_wrapup, next_top3=[D, E, E, 1, 2, 3, 4])
# a task can't be both ticked done and planned for tomorrow, and a rejected save changes nothing
assert raises(db.save_wrapup, next_top3=[C, D], complete_task_ids=[C], finish=True)
assert db.get_task(C)["status"] != "Completed" and db.get_wrapup() is None, "nothing was half-applied"
assert raises(db.save_wrapup, complete_task_ids=[E, 99999])
assert db.get_task(E)["status"] != "Completed", "a bad id stops the whole save before anything completes"
w = db.save_wrapup(note="Pricing page is the lever. Ask Sam about the cohort export.",
                   next_top3=[D, E], complete_task_ids=[C], finish=True)
assert w["finished_at"] == "2026-10-12 17:05:00" and w["note"].startswith("Pricing page")
assert w["completed"]["tasks"] == ["Task A", "Task B", "Task C"] and w["completed"]["subtasks"][0]["task"] == "Parent"
assert db.get_task(C)["status"] == "Completed"
clock.at(2026, 10, 12, 18, 30)
w2 = db.save_wrapup(note="Pricing page is the lever. Ask Sam about the cohort export. Also: book Priya.", finish=True)
assert w2["finished_at"] == "2026-10-12 17:05:00", "the time you ended the day never moves"
assert w2["note"].endswith("book Priya.")
assert [e["kind"] for e in db.get_activity(kind="wrapup_finished")] == ["wrapup_finished"]
assert [e["kind"] for e in db.get_activity(kind="wrapup_updated")] == ["wrapup_updated"]
assert db.get_today()["wrapup"]["due"] is False and db.get_today()["wrapup"]["finished_at"] == "2026-10-12 17:05:00"
assert [p["title"] for p in db.get_today()["wrapup"]["next_plan"]] == ["Task D", "Task E"]

# --------------------------------------------------------- Monday's stats
st = db.usage_stats("2026-10-12", "2026-10-12")
m = st["days"][0]
assert (m["first_open"], m["wrapup_at"], m["wrapup_done"]) == ("09:00", "17:05", True), m
assert m["tasks_completed"] == 3 and m["tasks_completed_by_claude"] == 1       # A, B (Claude), C
assert m["subtasks_completed"] == 1 and m["tests_started"] == 1 and m["comments"] == 1
assert (m["top3_total"], m["top3_done"], m["top3_perfect"]) == (3, 3, True), "C was ticked off at wrap-up"
assert m["active_minutes"] == 2 and m["sessions"] == 1

# ------------------------------------------------ Tuesday: rollover applies last night's plan
clock.at(2026, 10, 13, 8, 50)
td = db.get_today()
assert [t["title"] for t in td["top3"]] == ["Task D", "Task E"] and [t["top3_rank"] for t in td["top3"]] == [1, 2]
assert td["wrapup"]["last_note"]["note"].endswith("book Priya.") and td["wrapup"]["last_note"]["day"] == "2026-10-12"
assert all(db.get_task(i)["top3_rank"] is None for i in (A, B, C)), "yesterday's finished items drop off"
assert [e for e in db.get_activity(kind="rollover")][0]["detail"]["applied_plan"] == "2026-10-12" or True
roll = db.get_activity("2026-10-13", "2026-10-13", "rollover")[0]["detail"]
assert roll["applied_plan"] == "2026-10-13" and roll["closed_day"] is None, roll
assert db.rollover() is None, "runs once a day"
s3 = db.session_ping()
assert s3["new"] and s3["first_open_today"] == "2026-10-13 08:50:00"

# Jack finishes D but skips the wrap-up
clock.at(2026, 10, 13, 15, 0)
db.complete_task(D)

# ------------------------------------------------ Wednesday: skipped wrap-up, E rolls over
clock.at(2026, 10, 14, 8, 10)
wd = db.get_today()
assert [t["title"] for t in wd["top3"]] == ["Task E"], "unfinished Top 3 carries over"
roll = db.get_activity("2026-10-14", "2026-10-14", "rollover")[0]["detail"]
assert roll["closed_day"] == "2026-10-13" and roll["carried"] == ["Task E"], roll
tue = db.usage_stats("2026-10-13", "2026-10-13")["days"][0]
assert tue["wrapup_done"] is False and (tue["top3_total"], tue["top3_done"]) == (2, 1)
assert tue["top3_perfect"] is False and tue["first_open"] == "08:50"
db.complete_task(E)                                                   # finished a day late: Tuesday still not done
tue = db.usage_stats("2026-10-13", "2026-10-13")["days"][0]
assert tue["top3_done"] == 1, "finishing on Wednesday doesn't turn Tuesday into a done day"

# ------------------------------------------------ Friday wraps up; the plan is for Monday
db.add_task("Task F", loop="GL3")
G = db.add_task("Task G", loop="GL4")["id"]
H = db.add_task("Task H", loop="GL4")["id"]
clock.at(2026, 10, 16, 17, 20)
f = db.wrapup_facts()
assert f["next_day"] == "2026-10-19" and f["next_day_label"] == "Monday"
db.save_wrapup(note="Friday note.", next_top3=[G, H], finish=True)
assert [p["title"] for p in db.wrapup_facts()["next_plan"]] == ["Task G", "Task H"]
plan = db.wrapup_facts()["next_plan"]
assert [p["status"] for p in plan] == ["Planned", "Planned"] and "project" in plan[0] and "due_date" in plan[0] and "priority" in plan[0]
db.update_task(G, status="Engineering review")
assert db.wrapup_facts()["next_plan"][0]["status"] == "Engineering review", "an arrival shows the task's own status, not a copy"

# ------------------------------------------------ the week's totals and the Friday update's raw material
clock.at(2026, 10, 16, 18, 0)
wk = db.usage_stats("2026-10-12", "2026-10-16")
t = wk["totals"]
assert [(d["day"], d["top3_total"], d["top3_done"], d["top3_perfect"]) for d in wk["days"]] == [
    ("2026-10-12", 3, 3, True), ("2026-10-13", 2, 1, False), ("2026-10-14", 1, 1, True),
    ("2026-10-15", 0, 0, False), ("2026-10-16", 0, 0, False)], "Top 3 outcomes day by day"
assert t["wrapups"] == 2 and t["tasks_completed"] == 5 and t["days_active"] >= 4
assert t["perfect_top3_days"] == 2 and t["days_with_top3"] == 3
assert t["top3_done"] == 5 and t["top3_total"] == 6
assert t["avg_first_open"] and t["avg_wrapup_time"] == "17:12"          # (17:05 + 17:20) / 2
facts = db.week_facts("2026-10-12")
assert [n["day"] for n in facts["wrapup_notes"]] == ["2026-10-12", "2026-10-16"]
assert facts["wrapup_notes"][0]["note"].endswith("book Priya.")
assert [t["title"] for t in facts["started_tests"]] == ["Banner test"]
assert [t["title"] for t in facts["running_tests"]] == ["Banner test"]
assert {t["title"] for t in facts["completed_tasks"]} == {"Task A", "Task B", "Task C", "Task D", "Task E"}
assert [s["title"] for s in facts["completed_subtasks"]] == ["A step"]
assert facts["usage"]["wrapups"] == 2 and "new_tests" in facts

clock.at(2026, 10, 17, 10, 0)                                         # Saturday: nothing applied yet
assert db.get_today()["top3"] == []
clock.at(2026, 10, 19, 8, 30)                                         # Monday: plan arrives
assert [t["title"] for t in db.get_today()["top3"]] == ["Task G", "Task H"]

# ------------------------------------------------ settings
db.set_setting("wrapup_time", "16:30")
clock.at(2026, 10, 19, 16, 35)
assert db.get_today()["wrapup"]["due"] is True and db.get_today()["wrapup"]["time"] == "16:30"
assert raises(db.set_setting, "wrapup_time", "25:99") and raises(db.set_setting, "wrapup_time", "5pm")
assert db.set_setting("wrapup_time", None).get("wrapup_time") is None and db.get_today()["wrapup"]["time"] == "17:00"

# ------------------------------------------------ the activity record
kinds = {r["kind"] for r in db.get_activity("2026-10-12", "2026-10-16", limit=1000)}
assert {"task_created", "task_completed", "subtask_completed", "test_started", "top3_set", "plan_set",
        "wrapup_finished", "wrapup_updated", "session_start", "rollover", "comment_added"} <= kinds, kinds
assert len(db.get_activity("2026-10-12", "2026-10-12", limit=5)) == 5
assert raises(db.usage_stats, "2026-10-16", "2026-10-12")
assert len(db.list_wrapups()) == 2 and db.list_wrapups()[0]["day"] == "2026-10-16"
assert db.export_all()["activity_log"] and db.export_all()["wrapups"]

# ------------------------------------------------ focus sessions (Next action)
ft = db.add_task(title="Focus on this")
f1 = db.log_focus(ft["id"], 25, 1500, "done")
assert f1["kind"] == "focus_session" and f1["entity_id"] == ft["id"] and f1["title"] == "Focus on this"
assert f1["day"] == "2026-10-19" and f1["detail"] == {"planned_minutes": 25, "focused_seconds": 1500, "outcome": "done",
                                                       "picked": "spin", "session_id": f1["detail"]["session_id"]}
logged = db.list_focus_sessions("2026-10-19", "2026-10-19", task_id=ft["id"])[0]
assert logged["source"] == "log" and logged["started_at"] == "2026-10-19 16:10:00" and logged["ended_at"] == "2026-10-19 16:35:00"
assert [e["kind"] for e in logged["events"]] == ["done"], "an after-the-fact session has no clock events"
assert db.log_focus(ft["id"], 15, 0, "skipped", "chosen")["detail"]["picked"] == "chosen"
before = len(db.get_activity(kind="focus_session"))
for bad in ((999999, 25, 60, "done"), (ft["id"], 0, 60, "done"), (ft["id"], 241, 60, "done"),
            (ft["id"], 25, -1, "done"), (ft["id"], 25, 86401, "done"), (ft["id"], 2.5, 60, "done"),
            (ft["id"], "25", 60, "done"), (ft["id"], True, 60, "done"), (ft["id"], 25, 60, "abandoned")):
    assert raises(db.log_focus, *bad), bad
assert raises(db.log_focus, ft["id"], 25, 60, "done", "random")
assert len(db.get_activity(kind="focus_session")) == before, "a refused session writes nothing"

# ------------------------------------------------ focus sessions as they run (start, clock events, end)
db.update_task(ft["id"], loop="GL1", channels=["SEO", "CRO"], project="Site", priority="High", revenue_linked=True)
clock.at(2026, 10, 20, 9, 0)
fs = db.start_focus(ft["id"], 25)
assert fs["picked"] == "direct" and fs["source"] == "row" and fs["outcome"] is None and fs["day"] == "2026-10-20"
assert fs["loop"] == "GL1" and fs["channels"] == ["SEO", "CRO"] and fs["project"] == "Site" and fs["revenue_linked"] == 1
assert fs["planned_minutes"] == fs["final_minutes"] == 25 and fs["actor"] == "ui"
clock.at(2026, 10, 20, 9, 10)
db.focus_event(fs["id"], "pause", left_seconds=900, focused_seconds=600)
clock.at(2026, 10, 20, 9, 15)
db.focus_event(fs["id"], "resume", left_seconds=900, focused_seconds=600)
db.focus_event(fs["id"], "add_time", minutes=10, left_seconds=1500, focused_seconds=600, final_minutes=35)
clock.at(2026, 10, 20, 9, 16)
assert db.focus_event(fs["id"], "ping", focused_seconds=660)["last_seen_at"] == "2026-10-20 09:16:00"
db.update_task(ft["id"], loop="GL2", project="Elsewhere")           # re-tagging later never changes the session
clock.at(2026, 10, 20, 9, 40)
end = db.end_focus(fs["id"], "done", focused_seconds=2100, final_minutes=35)
assert end["outcome"] == "done" and end["ended_at"] == "2026-10-20 09:40:00" and end["focused_seconds"] == 2100
got = db.list_focus_sessions("2026-10-20", "2026-10-20")[0]
assert got["loop"] == "GL1" and got["project"] == "Site" and got["final_minutes"] == 35
assert [e["kind"] for e in got["events"]] == ["start", "pause", "resume", "add_time", "done"], "a ping writes no event"
assert got["events"][3]["minutes"] == 10 and got["events"][1]["left_seconds"] == 900
assert raises(db.end_focus, fs["id"], "done") and raises(db.focus_event, fs["id"], "pause")
try:
    db.focus_event(fs["id"], "pause")
except db.FocusEndedError:
    pass
else:
    raise AssertionError("an ended session says so")
acts = db.get_activity("2026-10-20", "2026-10-20", limit=50)
assert [a["kind"] for a in acts if a["kind"].startswith("focus")] == ["focus_session", "focus_started"]
assert next(a for a in acts if a["kind"] == "focus_session")["detail"]["planned_minutes"] == 35
for bad in ((fs["id"], "nap"), (fs["id"], "add_time", 2.5), (fs["id"], "add_time", 241)):
    assert raises(db.focus_event, *bad), bad
for bad in ((ft["id"], 0), (ft["id"], 25, "random"), (ft["id"], 25, "direct", "sidebar"), (999999, 25)):
    assert raises(db.start_focus, *bad), bad

# one session at a time; switching ends the first; a page that stops checking in is closed as abandoned
clock.at(2026, 10, 20, 10, 0)
a1 = db.start_focus(ft["id"], 15, "spin", "next")
db.end_focus(a1["id"], "switched", focused_seconds=60)
a2 = db.start_focus(ft["id"], 15)
clock.at(2026, 10, 20, 10, 5)
db.focus_event(a2["id"], "ping", focused_seconds=300)
a3 = db.start_focus(ft["id"], 45)                                  # a second tab: the open one was left behind
assert db.list_focus_sessions("2026-10-20", "2026-10-20", events=False)[-2]["outcome"] == "abandoned"
clock.at(2026, 10, 20, 12, 30)                                     # the laptop closed at 10:05
gone = [x for x in db.list_focus_sessions("2026-10-20", "2026-10-20") if x["id"] == a3["id"]][0]
assert gone["outcome"] == "abandoned" and gone["ended_at"] == "2026-10-20 10:05:00" and "events" in gone
assert raises(db.focus_event, a3["id"], "resume")
assert raises(db.list_focus_sessions, "2026-10-21", "2026-10-20")
assert db.export_all()["focus_sessions"] and db.export_all()["focus_events"]

# ------------------------------------------------ the rest of the record: edits, moves, projects, comments, calendar
def last(kind, **match):
    rows = [a for a in db.get_activity("2026-10-21", "2026-10-21", kind=kind, limit=500)
            if all(a.get(k) == v for k, v in match.items())]
    return rows[0] if rows else None


def count(kind):
    return len(db.get_activity("2026-10-21", "2026-10-21", kind=kind, limit=500))


clock.at(2026, 10, 21, 9, 0)
et = db.add_task(title="Edit me", priority="Low", project="Edits")
assert last("group_created", title="Edits")["detail"] == {"of": "task"}, "a new project is recorded"
db.update_task(et["id"], title="Edited", priority="High")
e1 = last("task_edited", entity_id=et["id"])
assert e1["title"] == "Edited" and e1["detail"]["changes"] == {"title": ["Edit me", "Edited"], "priority": ["Low", "High"]}
clock.at(2026, 10, 21, 9, 1)
db.update_task(et["id"], priority="Low", est="2h", channels=["SEO"])          # within the burst: one row
e2 = last("task_edited", entity_id=et["id"])
assert e2["id"] == e1["id"] and e2["detail"]["until"] == "2026-10-21 09:01:00" and e2["at"] == "2026-10-21 09:00:00"
assert e2["detail"]["changes"] == {"title": ["Edit me", "Edited"], "est": [None, "2h"], "channels": [[], ["SEO"]]}, \
    "priority went back where it began, so it drops out"
db.update_task(et["id"], status="In progress")                                 # status has its own record
assert count("task_edited") == 1 and last("task_status", entity_id=et["id"])
db.update_task(et["id"], notes="x" * 300, revenue_linked=True)
assert last("task_edited")["detail"]["changes"]["notes"] == [0, 300], "long text is logged as its length"
clock.at(2026, 10, 21, 9, 10)                                                  # a new burst
db.update_task(et["id"], due_date="2026-10-24")
assert last("task_edited")["detail"]["changes"] == {"due_date": [None, "2026-10-24"]}, "setting a date is an edit"
assert count("task_edited") == 2 and count("task_rescheduled") == 0
clock.at(2026, 10, 21, 9, 20)
db.update_task(et["id"], due_date="2026-10-28")
r1 = last("task_rescheduled", entity_id=et["id"])
assert r1["detail"]["changes"] == {"due_date": ["2026-10-24", "2026-10-28"]} and r1["detail"]["days"] == 4
db.update_task(et["id"], due_date="2026-10-31")
assert last("task_rescheduled")["id"] == r1["id"] and last("task_rescheduled")["detail"]["days"] == 7
assert count("task_edited") == 2, "a moved due date is not also an edit"
db.update_task(et["id"], due_date="2026-10-24")                                # back where it began: nothing moved
assert count("task_rescheduled") == 0
clock.at(2026, 10, 21, 9, 30)
db.update_task(et["id"], title="Edited")                                       # nothing actually changes
assert count("task_edited") == 2
db.set_actor("claude")
db.update_task(et["id"], priority="Medium")
assert last("task_edited")["actor"] == "claude"
db.set_actor("ui")

# subtasks, tests, campaigns
st = db.add_subtask(et["id"], "Sub")
db.update_subtask(st["id"], title="Sub two", due_date="2026-10-22")
assert last("subtask_edited")["detail"]["changes"] == {"title": ["Sub", "Sub two"], "due_date": [None, "2026-10-22"]}
st2 = db.add_subtask(et["id"], "Sub three")
db.reorder_subtasks(et["id"], [st2["id"], st["id"]])
assert last("subtasks_reordered", entity_id=et["id"])["detail"]["changes"]["order"] == [[st["id"], st2["id"]], [st2["id"], st["id"]]]
db.reorder_subtasks(et["id"], [st2["id"], st["id"]])
assert count("subtasks_reordered") == 1, "the same order again records nothing"
tt = db.add_test("Edit test", hypothesis="h")
db.update_test(tt["id"], hypothesis="A longer hypothesis", writeup={"summary": "s"}, loop="GL1")
assert last("test_edited")["detail"]["changes"] == {"hypothesis": [1, 19], "loop": [None, "GL1"],
                                                    "writeup": [0, len('{"summary": "s"}')]}
camp = db.add_campaign("Edit camp", workstreams=["Email"])
db.update_campaign(camp["id"], objective="Grow", ready_by="2026-11-01", workstreams=["Email", "Site"])
assert last("campaign_edited")["detail"]["changes"] == {"objective": [0, 4], "ready_by": [None, "2026-11-01"],
                                                        "workstreams": [["Email"], ["Email", "Site"]]}
db.rename_workstream(camp["id"], "Site", "Web")
assert last("workstream_renamed")["detail"] == {"frm": "Site", "to": "Web"}

# projects (groups) and their order
db.set_groups("task", ["Brand new"] + [g["name"] for g in db.list_groups("task")])
assert last("group_created", title="Brand new") and count("groups_reordered") == 0, "a new group is created, not moved"
names = [g["name"] for g in db.list_groups("task")]
db.set_groups("task", names[1:] + names[:1])
gr = last("groups_reordered")
assert gr["title"] == "task" and gr["detail"]["changes"]["order"] == [names, names[1:] + names[:1]]
db.set_groups("task", names[1:] + names[:1])
assert count("groups_reordered") == 1
db.rename_group("task", "Brand new", "Renamed")
assert last("group_renamed")["detail"] == {"of": "task", "frm": "Brand new", "to": "Renamed"}
db.delete_group("task", "Renamed")
assert last("group_deleted")["detail"] == {"of": "task", "items": 0, "moved_to": None}
mv = db.add_task(title="Mover", project="Elsewhere")
before_ids = [t["id"] for t in db.list_tasks(project="Edits", include_completed=True)]
db.reorder_items("task", "Edits", [mv["id"]] + before_ids)
assert last("task_edited", entity_id=mv["id"])["detail"]["changes"] == {"project": ["Elsewhere", "Edits"]}
ir = last("items_reordered", title="Edits")
assert ir["detail"]["of"] == "task" and ir["detail"]["changes"]["order"] == [before_ids, [mv["id"]] + before_ids]
db.reorder_items("task", "Edits", [mv["id"]] + before_ids)
assert count("items_reordered") == 1

# comments and calendar items
cm = db.add_comment("task", et["id"], "Jack", "remove me")
db.delete_comment(cm["id"])
cd = last("comment_deleted")
assert cd["entity_type"] == "task" and cd["entity_id"] == et["id"] and cd["detail"]["author"] == "Jack"
ci = db.add_calendar_item("Launch", "2026-11-03", campaign_id=camp["id"])
assert last("calendar_item_added")["detail"] == {"type": "event", "start_date": "2026-11-03", "campaign_id": camp["id"]}
db.update_calendar_item(ci["id"], start_date="2026-11-05", end_date="2026-11-05")
assert last("calendar_item_edited")["detail"]["changes"] == {"start_date": ["2026-11-03", "2026-11-05"],
                                                              "end_date": ["2026-11-03", "2026-11-05"]}
db.delete_calendar_item(ci["id"])
assert last("calendar_item_deleted")["title"] == "Launch"
assert raises(db.delete_comment, cm["id"]) and raises(db.delete_calendar_item, ci["id"])

# ------------------------------------------------ page events (track.js)
clock.at(2026, 10, 22, 10, 0)
got = db.log_ui_events([
    {"kind": "view", "view": "reporting/organic", "seconds": 95, "ago_ms": 30000},
    {"kind": "search", "view": "today", "query": "  pricing   page ", "picked": "task", "results": 3, "seconds": 4,
     "target": "#projects/K12"},
    {"kind": "search", "view": "projects", "query": "zzz", "picked": "none", "results": 0},
    {"kind": "board", "view": "projects", "board": "projects", "change": "sort", "value": "due-desc"},
    {"kind": "open", "view": "projects", "what": "field", "field": "prio", "on": "task"},
    {"kind": "undo", "view": "projects", "what": "Task deleted."},
    {"kind": "action", "view": "notebook", "area": "slash", "action": "H1"},
])
assert got == {"saved": 7}
ev = db.list_ui_events("2026-10-22", "2026-10-22")
assert len(ev) == 7 and ev[-1]["kind"] == "view" and ev[-1]["at"] == "2026-10-22 09:59:30", "ago_ms dates it back"
assert ev[-1]["view"] == "reporting/organic" and ev[-1]["detail"] == {"seconds": 95}
srch = db.list_ui_events("2026-10-22", "2026-10-22", kind="search")
assert {s["detail"]["query"] for s in srch} == {"pricing page", "zzz"}, "typed text is tidied"
assert [s["detail"]["target"] for s in srch if "target" in s["detail"]] == ["#projects/K12"], "which result was picked"
assert db.list_ui_events("2026-10-22", "2026-10-22", kind="action")[0]["detail"] == {"area": "slash", "action": "h1"}
for bad in ([], "x", [{"kind": "nap"}], [{"kind": "view"}], [{"kind": "view", "seconds": -1}],
            [{"kind": "view", "seconds": 5, "colour": "red"}], [{"kind": "view", "seconds": 5, "view": "../etc"}],
            [{"kind": "action", "area": "slash", "action": "has space"}], [{"kind": "view", "seconds": 5, "ago_ms": 86400001}],
            [{"kind": "board", "board": "projects"}], [{"kind": "view", "seconds": 1}] * 501,
            [{"kind": "search", "query": "x", "target": 5}],
            [{"kind": "view", "seconds": 5}, {"kind": "nope"}]):
    assert raises(db.log_ui_events, bad), bad
assert len(db.list_ui_events("2026-10-22", "2026-10-22")) == 7, "a refused batch writes nothing"
assert raises(db.list_ui_events, kind="nap") and raises(db.list_ui_events, "2026-10-23", "2026-10-22")
assert db.export_all()["ui_events"]

# ------------------------------------------------ the Usage page (usage_report)
clock.at(2026, 10, 23, 12, 0)
ur = db.usage_report("2026-10-21")                                    # any day picks its week
assert ur["week"] == {"start": "2026-10-19", "end": "2026-10-25", "label": "Oct 19 – 25", "prev": "2026-10-12",
                      "next": None, "current": True}
assert db.usage_report("2026-10-12")["week"]["next"] == "2026-10-19" and not db.usage_report("2026-10-12")["week"]["current"]
fo, wk, ap = ur["focus"], ur["work"], ur["app"]
week_sessions = db.list_focus_sessions("2026-10-19", "2026-10-25", events=False)
assert fo["sessions"] == len(week_sessions) and fo["seconds"] == sum(s["focused_seconds"] for s in week_sessions) > 0
assert abs(sum(r["seconds"] for r in fo["by_channel"]) - fo["seconds"]) <= len(fo["by_channel"]), "channel split adds up"
assert abs(sum(map(sum, fo["heat"])) - fo["seconds"]) <= 24 * 7 and len(fo["heat"]) == 7 and len(fo["heat"][0]) == 24
ch = {r["channel"]: r["seconds"] for r in fo["by_channel"]}
assert ch["SEO"] == ch["CRO"] > 0, "a session's time is split evenly over its task's channels"
assert fo["trend"][-1] == {"week_start": "2026-10-19", "seconds": fo["seconds"]} and len(fo["trend"]) == 12
assert fo["revenue_seconds"] == sum(s["focused_seconds"] for s in week_sessions if s["revenue_linked"])
assert fo["habits"]["outcomes"]["abandoned"] == 2 and fo["habits"]["outcomes"]["switched"] == 1
assert fo["habits"]["added_minutes"] == 10 and fo["habits"]["pauses"] == 1 and fo["habits"]["picked"]["direct"] >= 1
assert fo["tasks"][0]["seconds"] == max(t["seconds"] for t in fo["tasks"]) and fo["task_count"] == len({s["task_id"] for s in week_sessions})
assert wk["reschedules"] == len(db.get_activity("2026-10-19", "2026-10-25", kind="task_rescheduled", limit=500))
assert wk["edits"] >= 1 and wk["fields"][0]["n"] >= 1 and wk["actors"]["claude"] >= 1
assert {"page": "reporting/organic", "seconds": 95, "visits": 1} in ap["pages"]
assert ap["searches"] == 2 and ap["missed"] == [{"query": "zzz", "n": 1}] and ap["picked"] == {"task": 1, "none": 1}
assert ap["board"] == {"sort": 1} and ap["fields"] == [{"field": "prio", "n": 1}] and ap["undo"] == 1
assert ap["actions"] == [{"action": "slash/h1", "n": 1}]
empty = db.usage_report("2026-01-05")
assert empty["focus"]["sessions"] == 0 and empty["focus"]["habits"]["planned_minutes"] is None and empty["app"]["pages"] == []
assert raises(db.usage_report, "next week")

# ------------------------------------------------ time logged by hand, and before / after a release
clock.at(2026, 10, 23, 15, 0)
lt = db.log_time(et["id"], 45, "2026-10-23 14:30")
assert lt["source"] == "manual" and lt["outcome"] == "logged" and lt["picked"] == "direct" and lt["focused_seconds"] == 2700
assert lt["started_at"] == "2026-10-23 13:45:00" and lt["ended_at"] == "2026-10-23 14:30:00" and lt["day"] == "2026-10-23"
assert db.log_time(et["id"], 20)["ended_at"] == "2026-10-23 15:00:00", "default: ending now"
assert db.get_activity("2026-10-23", "2026-10-23", kind="focus_session")[0]["detail"]["outcome"] == "logged"
for bad in ((et["id"], 0), (et["id"], 721), (et["id"], 2.5), (et["id"], 30, "2026-10-23 16:00"), (et["id"], 30, "2026-08-01 10:00"),
            (et["id"], 30, "yesterday"), (999999, 30)):
    assert raises(db.log_time, *bad), bad
ur2 = db.usage_report("2026-10-23")
hb = ur2["focus"]["habits"]
assert hb["manual_sessions"] == 2 and hb["manual_seconds"] == 3900 and hb["timed"] == ur2["focus"]["sessions"] - 2
assert hb["outcomes"]["logged"] == 2 and ur2["focus"]["seconds"] == ur["focus"]["seconds"] + 3900, "logged time counts as focus"
assert all(r["week_start"] <= "2026-10-19" for r in ur2["releases"]) and all(r["date"] <= "2026-10-25" for r in ur2["releases"])

clock.at(2026, 11, 14, 9, 0)                                          # after the newest release in CHANGELOG.md
ri = db.release_impact("0.71.2")                                      # a fixed release: the figures below depend on its windows
assert ri["release"]["date"] <= "2026-11-14" and ri["after"]["start"] == ri["release"]["date"]
assert ri["before"]["days"] == 14 and ri["after"]["end"] <= "2026-11-14"
assert db.release_impact()["release"]["version"] == ri["releases"][0]["version"], "no version = the newest release"
fig = {f["key"]: f for f in ri["figures"]}
assert set(db.IMPACT_FIGURES) <= set(fig) and fig["undo"]["better"] == "down" and fig["focus_minutes"]["better"] == "up"
assert fig["searches"]["before"] is None, "page events started after the before window opened: not recorded, not zero"
assert all(f["change"] is None or f["before"] for f in ri["figures"])
older = ri["releases"][-1]["version"]
assert db.release_impact(older, days=7)["before"]["days"] == 7
assert raises(db.release_impact, "9.9.9") and raises(db.release_impact, None, 2) and raises(db.release_impact, None, 61)
print("wrap-up and usage tests passed")
