"""Run: python app/test_weekly_schedule.py -- the weekly cutoff, with a fake clock.

Walks two weeks: the default Friday 08:00 cutoff fixing the week's window (once), work after the cutoff
belonging to next week, exporting the Growth Update stopping the reminder, a change of day (nothing missed or
counted twice), the laptop being off at the cutoff (catch-up on first open), and failures that must not stop
the app.
"""
import contextlib
import io
import os
import sys
import tempfile
from datetime import datetime

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "weekly_schedule.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402


class Clock:
    now = datetime(2026, 10, 12, 9, 0, 0)      # Monday: the feature arrives

    def __call__(self):
        return self.now

    def at(self, y, m, d, hh, mm=0):
        self.now = datetime(y, m, d, hh, mm, 0)


clock = Clock()
db.CLOCK = clock
db.init_db()
db.set_actor("ui")


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


def log(kind):
    return db.get_activity("2026-10-01", "2026-11-30", kind=kind)


def titles(ws):
    return [x["title"] for d in db.growth_update(ws)["log"] for x in d["items"]]


W1, W2 = "2026-10-12", "2026-10-19"

# ---- the schedule: Friday 08:00 by default, checked on the way in
assert db.get_weekly_schedule() == {"day": "Fri", "time": "08:00"}
assert db.get_settings()["weekly_since"] == "2026-10-12 09:00:00"
assert raises(db.set_weekly_schedule, "Funday", "08:00") and raises(db.set_weekly_schedule, "Fri", "25:00")
assert raises(db.set_weekly_schedule, "Fri", None) and raises(db.set_setting, "weekly_day", "Xyz")
assert raises(db.set_setting, "weekly_time", "8am") and db.get_weekly_schedule()["time"] == "08:00"
assert not log("weekly_schedule_changed"), "a refused change changes nothing"

st = db.weekly_status()
assert st["week"] == W1 and st["period_start"] == "2026-10-12 00:00:00" and st["period_end"] == "2026-10-16 08:00:00"
assert not st["due"] and not st["ready"] and not st["built"] and st["next_cutoff"] == "2026-10-16 08:00:00"
assert db.run_weekly_if_due()["status"] == "not_due", "last Friday's cutoff was before the feature arrived"

a = db.add_task("Ship pricing FAQ", loop="GL1")
clock.at(2026, 10, 13, 10)
db.complete_task(a["id"])

# ---- Friday: nothing at 07:59, the window is fixed at 08:00 (once), by the system
clock.at(2026, 10, 16, 7, 59)
assert db.run_weekly_if_due()["status"] == "not_due" and db.get_weekly(W1) is None
clock.at(2026, 10, 16, 8, 0)
assert db.run_weekly_if_due() == {"status": "generated", "week": W1}
w = db.get_weekly(W1)
assert w["generated_by"] == "schedule" and w["generated_at"] == "2026-10-16 08:00:00"
assert w["period_start"] == "2026-10-12 00:00:00" and w["period_end"] == "2026-10-16 08:00:00"
assert w["summary"] is None and w["options"] is None, "no email is written any more"
gen = log("weekly_generated")
assert len(gen) == 1 and gen[0]["actor"] == "system", "fixed by the schedule even when a page request triggered it"
st = db.weekly_status()
assert st["week"] == W1 and st["due"] and st["ready"] and st["built"] and st["generated_by"] == "schedule"
assert db.get_bootstrap()["weekly"]["ready"], "Today's nudge reads this"
assert "Ship pricing FAQ" in titles(W1)

clock.at(2026, 10, 16, 8, 30)
assert db.run_weekly_if_due()["status"] == "current" and len(log("weekly_generated")) == 1

# work finished after the cutoff belongs to next week's report
b = db.add_task("Welcome flow fix", loop="GL2")
clock.at(2026, 10, 16, 10)
db.complete_task(b["id"])
assert "Welcome flow fix" not in titles(W1)

# ---- what you wrote on the page before the cutoff survives it
db.save_growth(W1, plan_md="- Mine")
assert db.run_weekly_if_due()["status"] == "current" and db.growth_update(W1)["plan_md"].strip() == "- Mine"

# ---- exporting the PDF: the reminder stops, once
assert raises(db.mark_weekly_exported, W1, "fax") and raises(db.mark_weekly_exported, "not-a-date")
clock.at(2026, 10, 16, 11, 30)
assert db.mark_weekly_exported(W1, "pdf")["drafted_at"] == "2026-10-16 11:30:00"
clock.at(2026, 10, 16, 12)
assert db.mark_weekly_exported(W1, "print")["drafted_at"] == "2026-10-16 11:30:00" and len(log("weekly_exported")) == 1
st = db.weekly_status()
assert not st["ready"] and st["week"] == W1 and st["drafted_at"], "the exported report stays on the page today"
clock.at(2026, 10, 17, 9)
st = db.weekly_status()
assert not st["ready"] and st["week"] == W2, "the next day the page shows next week's"
assert st["period_start"] == "2026-10-16 08:00:00" and st["period_end"] == "2026-10-23 08:00:00"

# ---- switch to Mondays: next report covers Friday 08:00 to Monday 08:00, nothing missed or doubled
clock.at(2026, 10, 17, 10)
st = db.set_weekly_schedule("Mon", "08:00")
assert st["week"] == W2 and st["period_start"] == "2026-10-16 08:00:00" and st["period_end"] == "2026-10-19 08:00:00"
ch = log("weekly_schedule_changed")
assert len(ch) == 1 and ch[0]["detail"]["day"] == "Mon" and ch[0]["detail"]["was_day"] == "Fri"
db.set_weekly_schedule("Mon", "08:00")
assert len(log("weekly_schedule_changed")) == 1, "no change, no log"

# the laptop is off from Saturday until Tuesday: the first open fixes Monday's window
clock.at(2026, 10, 20, 9)
st = db.weekly_status()
assert st["week"] == W2 and st["ready"] and st["generated_by"] == "schedule"
w2 = db.get_weekly(W2)
assert w2["period_start"] == "2026-10-16 08:00:00" and w2["period_end"] == "2026-10-19 08:00:00"
assert "Welcome flow fix" in titles(W2) and "Ship pricing FAQ" not in titles(W2)

# a change of day after this week's window is fixed applies from next week
clock.at(2026, 10, 20, 10)
st = db.set_weekly_schedule("Thu", "08:00")
assert st["week"] == W2 and st["ready"] and st["period_end"] == "2026-10-19 08:00:00"
clock.at(2026, 10, 22, 9)
assert db.run_weekly_if_due()["status"] == "current"
assert db.get_weekly(W2)["period_end"] == "2026-10-19 08:00:00" and len(log("weekly_generated")) == 2

# ---- a failure never stops the app
db.mark_weekly_exported(W2)
clock.at(2026, 11, 5, 9)
real = db._weekly_week
db._weekly_week = lambda c, ws, sched: 1 / 0
err = io.StringIO()
with contextlib.redirect_stderr(err):
    r = db.run_weekly_if_due()
assert r["status"] == "failed" and "weekly update build failed" in err.getvalue()
db._weekly_week = real
assert db.get_weekly("2026-11-02") is None
assert db.run_weekly_if_due()["status"] == "generated"

print("weekly schedule tests passed")
