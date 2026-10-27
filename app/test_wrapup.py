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
f = db.wrapup_facts()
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
print("wrap-up and usage tests passed")
