"""Run: python app/test_weekly_schedule.py -- the weekly update builds itself on its day, with a fake clock.

Walks two weeks: the default Friday 08:00 cutoff, refreshing while untouched, your edits winning, Regenerate,
Create Outlook draft stopping the nudge, a change of day (nothing missed or counted twice), the laptop being
off at the cutoff (catch-up on first open), and failures that must not stop the app.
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
import weekly  # noqa: E402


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


def html(ws):
    return db.get_weekly(ws)["options"]["html"]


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

# ---- Friday: nothing at 07:59, the report at 08:00 (once), by the system
clock.at(2026, 10, 16, 7, 59)
assert db.run_weekly_if_due()["status"] == "not_due" and db.get_weekly(W1) is None
clock.at(2026, 10, 16, 8, 0)
assert db.run_weekly_if_due() == {"status": "generated", "week": W1}
w = db.get_weekly(W1)
assert w["generated_by"] == "schedule" and w["generated_at"] == "2026-10-16 08:00:00" and w["edited_at"] is None
assert w["period_start"] == "2026-10-12 00:00:00" and w["period_end"] == "2026-10-16 08:00:00"
assert "Ship pricing FAQ" in html(W1) and w["options"]["subject"] == "Growth update: week of Oct 12, and priorities for Oct 19"
assert w["options"]["length"] == "Short" and "Ship pricing FAQ" in w["summary"] and "<" not in w["summary"]
gen = log("weekly_generated")
assert len(gen) == 1 and gen[0]["actor"] == "system", "built by the schedule even when a page request triggered it"
st = db.weekly_status()
assert st["week"] == W1 and st["due"] and st["ready"] and st["built"] and st["generated_by"] == "schedule"
assert db.get_bootstrap()["weekly"]["ready"], "Today's nudge reads this"

clock.at(2026, 10, 16, 8, 1)
assert db.run_weekly_if_due()["status"] == "current"
clock.at(2026, 10, 16, 8, 10)
assert db.run_weekly_if_due()["status"] == "current", "same facts: no rewrite"
assert len(log("weekly_generated")) == 1 and not log("weekly_refreshed")

# work finished after the cutoff belongs to next week's report
b = db.add_task("Welcome flow fix", loop="GL2")
clock.at(2026, 10, 16, 10)
db.complete_task(b["id"])
clock.at(2026, 10, 16, 10, 10)
assert db.run_weekly_if_due()["status"] == "current" and "Welcome flow fix" not in html(W1)

# a feed that catches up refreshes the untouched draft
db.upsert_kpi_def("free_trial_starts", "Free trial starts")
db.upsert_kpis([{"metric_key": "free_trial_starts", "date": "2026-10-15", "value": 300}])
clock.at(2026, 10, 16, 10, 20)
assert db.run_weekly_if_due()["status"] == "refreshed"
assert "Free trial starts were <b>300" in html(W1) and len(log("weekly_refreshed")) == 1
assert db.get_weekly(W1)["period_end"] == "2026-10-16 08:00:00", "the window doesn't move"

# ---- your edits win: the schedule leaves an edited draft alone
db.save_weekly_draft(W1, "my words", "p", options={**db.get_weekly(W1)["options"], "html": "<h2>Mine</h2>"})
assert db.get_weekly(W1)["edited_at"] == "2026-10-16 10:20:00"
db.upsert_kpis([{"metric_key": "free_trial_starts", "date": "2026-10-16", "value": 999}])
clock.at(2026, 10, 16, 11)
assert db.run_weekly_if_due()["status"] == "kept" and html(W1) == "<h2>Mine</h2>"
assert db.get_weekly(W1)["summary"] == "my words"

# Regenerate replaces it only on purpose, and remembers your length
assert raises(db.generate_weekly, W1), "edited: needs force"
assert raises(db.generate_weekly, W1, {"length": "Huge"}, True)
g = db.generate_weekly(W1, {"length": "Standard", "included": {"Tests": False}}, force=True)
assert g["generated_by"] == "ui" and g["edited_at"] is None and g["options"]["length"] == "Standard"
assert "<h2>Tests</h2>" not in g["options"]["html"] and g["counts"]["Finished tasks"] == 1
assert g["period_end"] == "2026-10-16 08:00:00"

# ---- Create Outlook draft: the nudge stops, once
assert raises(db.mark_weekly_drafted, W1, "fax") and raises(db.mark_weekly_drafted, "2026-09-07")
clock.at(2026, 10, 16, 11, 30)
d = db.mark_weekly_drafted(W1, "outlook")
assert d["drafted_at"] == "2026-10-16 11:30:00"
clock.at(2026, 10, 16, 12)
assert db.mark_weekly_drafted(W1, "copy")["drafted_at"] == "2026-10-16 11:30:00" and len(log("weekly_drafted")) == 1
assert db.run_weekly_if_due()["status"] == "current"
st = db.weekly_status()
assert not st["ready"] and st["week"] == W1 and st["drafted_at"], "the drafted report stays on the page today"
clock.at(2026, 10, 17, 9)
st = db.weekly_status()
assert not st["ready"] and st["week"] == W2, "the next day the page shows next week's preview"
assert st["period_start"] == "2026-10-16 08:00:00" and st["period_end"] == "2026-10-23 08:00:00"
assert db.get_weekly(W1)["options"]["counts"]["Finished tasks"] == 1, "counts are saved with the draft"

# ---- switch to Mondays: next report covers Friday 08:00 to Monday 08:00, nothing missed or doubled
clock.at(2026, 10, 17, 10)
st = db.set_weekly_schedule("Mon", "08:00")
assert st["week"] == W2 and st["period_start"] == "2026-10-16 08:00:00" and st["period_end"] == "2026-10-19 08:00:00"
ch = log("weekly_schedule_changed")
assert len(ch) == 1 and ch[0]["detail"]["day"] == "Mon" and ch[0]["detail"]["was_day"] == "Fri"
db.set_weekly_schedule("Mon", "08:00")
assert len(log("weekly_schedule_changed")) == 1, "no change, no log"

# the laptop is off from Saturday until Tuesday: the first open builds Monday's report
clock.at(2026, 10, 20, 9)
st = db.weekly_status()
assert st["week"] == W2 and st["ready"] and st["generated_by"] == "schedule"
w2 = db.get_weekly(W2)
assert w2["period_start"] == "2026-10-16 08:00:00" and w2["period_end"] == "2026-10-19 08:00:00"
assert "Welcome flow fix" in html(W2) and "Ship pricing FAQ" not in html(W2)
assert w2["options"]["length"] == "Standard", "your last length choice carries over"

# a change of day after this week's report is built applies from next week
clock.at(2026, 10, 20, 10)
st = db.set_weekly_schedule("Thu", "08:00")
assert st["week"] == W2 and st["ready"] and st["period_end"] == "2026-10-19 08:00:00"
clock.at(2026, 10, 22, 9)
assert db.run_weekly_if_due()["status"] in ("current", "refreshed")
assert db.get_weekly(W2)["period_end"] == "2026-10-19 08:00:00" and len(log("weekly_generated")) == 3

# ---- you start typing while it builds: your draft wins
db.mark_weekly_drafted(W2)
clock.at(2026, 10, 29, 9)       # Thursday of the next week, past the cutoff
orig = db._build_weekly


def typing_meanwhile(ws, options=None):
    out = orig(ws, options)
    db.save_weekly_draft(ws, "typed", "p")
    return out


db._build_weekly = typing_meanwhile
assert db.run_weekly_if_due()["status"] == "kept" and db.get_weekly("2026-10-26")["summary"] == "typed"
db._build_weekly = orig

# ---- a broken build never stops the app
clock.at(2026, 11, 5, 9)
real_build = weekly.build
weekly.build = lambda f, o=None: 1 / 0
err = io.StringIO()
with contextlib.redirect_stderr(err):
    r = db.run_weekly_if_due()
    s = db.weekly_status()
assert r["status"] == "failed" and "weekly update build failed" in err.getvalue()
assert db.get_weekly("2026-11-02") is None and not s["built"]
weekly.build = real_build
assert db.run_weekly_if_due()["status"] == "generated"

print("weekly schedule tests passed")
