"""Run: python app/test_growth.py -- the Growth Update page (the Weekly update page Jack shows Chad).

With a fake clock: key numbers are the last 7 days against the 7 before (a percent change, rates too), the
projects that moved, tests in days, the log by day, the page's own headlines and next-week plan, saving what
you write (and only that), going back to the page's pick, picking projects, and refusing bad input.
"""
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "growth.db")
os.environ["DASHBOARD_QUIET"] = "1"
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import seed  # noqa: E402


class Clock:
    now = datetime(2026, 10, 20, 9, 0, 0)       # Tuesday of the week of Oct 19

    def __call__(self):
        return self.now


clock = Clock()
db.CLOCK = clock
seed.main()                                    # the real metric definitions
db.set_actor("ui")


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


# ---- 14 days of trials and sales: the last 7 are 10% up on the 7 before
rows = []
for i in range(14):
    d = (date(2026, 10, 5) + timedelta(days=i)).isoformat()      # Oct 5 .. Oct 18
    rows += [{"metric_key": "free_trial_starts", "date": d, "value": 100 if i < 7 else 110},
             {"metric_key": "sales_usd", "date": d, "value": 1000}]
db.upsert_kpis(rows, source="manual")

# ---- work: two projects, one moving this week (a revenue task and an internal one)
a = db.add_task("Ship pricing page", project="Launch", revenue_note="Pricing drives paid")
b = db.add_task("Fix a bug", project="Launch")
db.add_task("Still to do", project="Launch", due_date="2026-10-22", status="In progress")
db.add_task("Quiet one", project="Backlog")
db.complete_task(a["id"])
clock.now = datetime(2026, 10, 21, 10, 0, 0)
db.complete_task(b["id"])
t = db.add_test("Title tags", start_date="2026-10-12", end_date="2026-10-24")
db.update_test(t["id"], status="Running")

g = db.growth_update()
assert g["week"] == "2026-10-19" and g["is_current"] and g["label"] == "Oct 19 – 23", g["label"]
assert g["weeks"][0] == {"week": "2026-10-19", "label": "Oct 19 – 23", "current": True}

cards = {c["key"]: c for row in g["cards"] for c in row}
assert [c["key"] for c in g["cards"][0]] == ["free_trial_starts", "trial_to_paid", "sales_usd"]
assert [c["key"] for c in g["cards"][1]] == ["organic_clicks", "organic_impressions", "organic_key_events",
                                            "ai_referral_sessions", "ai_key_events"]
tr = cards["free_trial_starts"]
assert tr["value"] == 770 and tr["prior"] == 700 and tr["pct"] == 10.0 and tr["text"] == "770"
assert tr["series"] == [110] * 7 and tr["prior_series"] == [100] * 7 and tr["window"] == ["2026-10-12", "2026-10-18"]
assert cards["sales_usd"]["pct"] == 0.0 and cards["sales_usd"]["text"] == "$7.0k"
assert cards["organic_key_events"]["value"] is None and cards["organic_key_events"]["series"] == [], "no data yet, never a made-up number"
assert cards["ai_key_events"]["label"] == "AI conversions"

proj = {p["name"]: p for p in g["projects"]}
assert proj["Launch"] == {"name": "Launch", "total": 3, "done": 2, "week": 2}
assert proj["Backlog"]["week"] == 0 and g["projects"][0]["name"] == "Launch", "projects that moved come first"
assert g["projects_shown"] is None, "no choice yet: the page shows the projects that moved"

assert g["tests"][0]["day"] == 10 and g["tests"][0]["of"] == 13 and g["tests"][0]["left"] == 3 and not g["tests"][0]["closed"]
assert [(d["day"], len(d["items"])) for d in g["log"]] == [("Tue", 1), ("Wed", 1)] and g["done_count"] == 2
assert g["log"][0]["items"][0]["revenue"] and not g["log"][1]["items"][0]["revenue"]

assert "**Launch: 2 tasks done this week** (2 of 3)" in g["headlines_md"], g["headlines_md"]
assert "Free trial starts up 10.0%" in g["headlines_md"]
assert "### Launch" in g["plan_md"] and "Still to do" in g["plan_md"] and "Thu Oct 22" in g["plan_md"]
assert "Title tags ends" in g["plan_md"], "a test ending in the next 7 days is on the plan"
assert g["headlines"] is None and g["auto_headlines"]["type"] == "doc"

# ---- what you write is kept; only the parts you pass change
doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Mine"}]}]}
s = db.save_growth("2026-10-19", headlines=doc)
assert s["headlines"]["content"][0]["content"][0]["text"] == "Mine" and s["plan"] is None and s["edited_at"]
assert db.save_growth("2026-10-19", projects_shown=["Backlog", "Backlog"])["projects_shown"] == ["Backlog"]
g = db.growth_update("2026-10-21")
assert g["headlines"]["content"][0]["content"][0]["text"] == "Mine" and g["headlines_md"].strip() == "Mine"
assert g["projects_shown"] == ["Backlog"] and g["plan"] is None
assert db.save_growth("2026-10-19", plan_md="- **Do this**")["plan"]["content"][0]["type"] == "bulletList"
assert db.save_growth("2026-10-19", reset=["headlines", "projects"])["headlines"] is None
g = db.growth_update()
assert g["headlines"] is None and g["projects_shown"] is None and g["plan"] is not None
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM activity_log WHERE kind='growth_edited'").fetchone()[0] == 1, "logged once per 30 min"

# ---- the cutoff fixes the week's window without touching the page's text
clock.now = datetime(2026, 10, 23, 8, 0, 0)
assert db.run_weekly_if_due() == {"status": "generated", "week": "2026-10-19"}
assert db.growth_update("2026-10-19")["plan"] is not None
clock.now = datetime(2026, 10, 21, 10, 0, 0)

# ---- bad input is refused and nothing changes
assert raises(db.save_growth, "2026-10-19", headlines={"type": "nope"})
assert raises(db.save_growth, "2026-10-19", projects_shown="Launch")
assert raises(db.save_growth, "2026-10-19", reset=["everything"])
assert raises(db.save_growth, "2026-10-19")
assert db.growth_update()["plan"] is not None

# ---- next week: last week is still there to pick, labelled with the days it covered
clock.now = datetime(2026, 10, 27, 9, 0, 0)
assert db.weekly_status()["ready"], "due and not exported: Today and Wrap up remind you"
assert raises(db.mark_weekly_exported, "2026-10-19", "outlook")
assert db.mark_weekly_exported("2026-10-19", "pdf")["drafted_at"] == "2026-10-27 09:00:00"
assert db.mark_weekly_exported("2026-10-19", "print")["drafted_at"] == "2026-10-27 09:00:00", "only the first export counts"
assert len(db.get_activity("2026-10-01", "2026-11-30", kind="weekly_exported")) == 1
assert not db.weekly_status()["ready"] and db.growth_update()["exported_at"]
assert db.growth_update()["week"] == "2026-10-19", "a report exported today stays on the page for the day"
clock.now = datetime(2026, 10, 28, 9, 0, 0)
g = db.growth_update()
assert g["week"] == "2026-10-26" and g["done_count"] == 0 and g["headlines_md"].startswith("- ")
assert [w["week"] for w in g["weeks"]] == ["2026-10-26", "2026-10-19"] and g["weeks"][1]["label"] == "Oct 19 – 23"
old = db.growth_update("2026-10-19")
assert not old["is_current"] and old["done_count"] == 2 and old["plan"] is not None
# ---- the PDF: the browser's command line, the file name, and no browser = a clear error (no Edge started here)
import pdfexport  # noqa: E402
cmd = pdfexport.command("edge.exe", "http://127.0.0.1:5000/print.html?week=2026-10-19", "out.pdf", "prof")
assert cmd[0] == "edge.exe" and "--headless=new" in cmd and "--print-to-pdf=out.pdf" in cmd and "--no-pdf-header-footer" in cmd
assert cmd[-1].endswith("week=2026-10-19") and "--user-data-dir=prof" in cmd, "its own throwaway profile, never Jack's"
assert pdfexport.filename("Jack", "Oct 19 – 23") == "Growth Update – Jack – Oct 19–23.pdf"
assert pdfexport.filename(None, "Oct 30 – Nov 6") == "Growth Update – Oct 30–Nov 6.pdf"
assert pdfexport.filename("A/B:C", "x") == "Growth Update – ABC – x.pdf"
os.environ["DASHBOARD_BROWSER"] = os.path.join(tempfile.mkdtemp(), "missing.exe")
assert pdfexport.find_browser() is None
try:
    pdfexport.render("http://127.0.0.1:5000/print.html")
    raise AssertionError("no browser must raise")
except pdfexport.PdfError as e:
    assert "no Edge or Chrome" in str(e)
print("growth update test passed")
