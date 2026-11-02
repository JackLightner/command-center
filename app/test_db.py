"""Run: python app/test_db.py   (uses a throwaway DB, never touches data/dashboard.db)"""
import os
import sys
import tempfile

tmp = tempfile.mkdtemp()
os.environ["DASHBOARD_DB"] = os.path.join(tmp, "test.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import seed  # noqa: E402


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


seed.main()
seed.main()   # idempotent

# ---- drag-to-reorder and the Other loop/channel (written first so later tests see their own data)
o1 = db.add_task("Misc admin", loop="OL1", channels=["Other"], project="Zeta")
assert o1["loop"] == "OL1" and o1["channels"] == ["Other"]
misc_test = db.add_test("Misc test", loop="OL1")
assert misc_test["loop"] == "OL1" and not raises(db.list_tasks, loop="OL1")
db.delete_test(misc_test["id"])
za, zb, zc = (db.add_task(n, project="Zeta")["id"] for n in ("za", "zb", "zc"))
assert [t["title"] for t in db.list_tasks(project="Zeta")] == ["Misc admin", "za", "zb", "zc"], "new tasks go last"
assert db.reorder_items("task", "Zeta", [zc, za]) == [zc, za, o1["id"], zb]
assert [t["title"] for t in db.list_tasks(project="Zeta")] == ["zc", "za", "Misc admin", "zb"]
other = db.add_task("loose", project="Eta")["id"]
db.reorder_items("task", "Eta", [za, other])                       # moves za out of Zeta, to the top of Eta
assert [t["title"] for t in db.list_tasks(project="Eta")] == ["za", "loose"]
assert "za" not in [t["title"] for t in db.list_tasks(project="Zeta")]
assert raises(db.reorder_items, "task", "Eta", [999999]) and raises(db.reorder_items, "nope", "Eta", [1])
s1, s2, s3 = (db.add_subtask(zc, n)["id"] for n in ("s1", "s2", "s3"))
assert db.reorder_subtasks(zc, [s3, s1]) == [s3, s1, s2]
assert raises(db.reorder_subtasks, zc, [s1, 999999])
ta, tb = db.add_test("ta", project="TG")["id"], db.add_test("tb", project="TG")["id"]
db.reorder_items("test", "TG", [tb, ta])
assert [t["title"] for t in db.list_tests(project="TG")] == ["tb", "ta"]
for tid in (o1["id"], za, zb, zc, other):
    db.delete_task(tid)
for tid in (ta, tb):
    db.delete_test(tid)
for kind, name in (("task", "Zeta"), ("task", "Eta"), ("test", "TG")):
    db.delete_group(kind, name)

# ---- tasks: several channels, new fields, ranked Top 3
t1 = db.add_task("Pricing FAQ schema", loop="GL1", channels=["SEO", "AI search"], project="Pricing page",
                 priority="High", owner="Jack", start_date="2026-10-08", due_date="2026-10-09",
                 est="45m", revenue_note="Pricing is the last page before the form", top3_rank=1)
assert t1["channels"] == ["SEO", "AI search"] and t1["top3_rank"] == 1 and t1["is_top3"]
assert t1["revenue_linked"] and t1["priority"] == "High" and t1["est"] == "45m"
t2 = db.add_task("Day-5 nudge", loop="GL2", channel="Lifecycle", is_top3=True)   # aliases
assert t2["channels"] == ["Lifecycle"] and t2["top3_rank"] == 2 and not t2["revenue_linked"]
t3 = db.add_task("Banner test brief", loop="GL3", est="Design", top3_rank=3)
t4 = db.add_task("Fix 404s", loop="GL1", channels="SEO, CRO")                      # comma string
assert t4["channels"] == ["SEO", "CRO"] and t4["priority"] == "Medium" and t4["est"] is None

assert [t["id"] for t in db.list_tasks(top3=True)] == [t1["id"], t2["id"], t3["id"]]   # rank order
assert {t["id"] for t in db.list_tasks(channel="SEO")} == {t1["id"], t4["id"]}          # multi-channel filter
assert {t["id"] for t in db.list_tasks(channel="AI search")} == {t1["id"]}
assert raises(db.add_task, "x", top3_rank=1), "occupied slot should be rejected"
assert raises(db.update_task, t4["id"], is_top3=True), "full Top 3 should be rejected"
assert raises(db.add_task, "bad", loop="GL9")
assert raises(db.add_task, "bad", channels=["Nope"])
assert raises(db.add_task, "bad", priority="Urgent")
assert raises(db.add_task, "bad", top3_rank=4)
assert raises(db.add_task, "bad", start_date="2026-10-10", due_date="2026-10-09")
assert raises(db.update_task, t1["id"], status="Nope")
assert raises(db.update_task, t1["id"], bogus=1)

# completing frees the slot and stamps completed_at; reopening clears it
done = db.complete_task(t1["id"])
assert done["completed_at"] and done["top3_rank"] == 1, "a finished Top 3 item keeps its rank today"
assert t1["id"] in [t["id"] for t in db.get_today(db._today())["top3"]], \
    "a finished Top 3 item stays visible in today's Top 3"
assert db.update_task(t4["id"], top3_rank=1)["top3_rank"] == 1, "a finished task doesn't hold the slot"
assert raises(db.update_task, t1["id"], top3_rank=2), "completed task can't be put in Top 3"
reopened = db.update_task(t1["id"], status="In progress")
assert reopened["completed_at"] is None and reopened["top3_rank"] is None, "slot was taken; rank dropped"
assert db.update_task(t4["id"], comment="Pulling queries")["comment"] == "Pulling queries"
assert db.update_task(t4["id"], comment="")["comment"] is None                       # blank clears

# set_top3 ranks in the order given
ranked = db.set_top3([t3["id"], t2["id"]])
assert [(t["id"], t["top3_rank"]) for t in ranked] == [(t3["id"], 1), (t2["id"], 2)]
assert raises(db.set_top3, [1, 2, 3, 4])

# ---- tests: new statuses, fields, progress
x = db.add_test("Banner on member dashboard", hypothesis="h", loop="GL3", channels=["CRO"],
                status="Running", owner="Jack", primary_metric="Upgrade rate",
                start_date="2026-10-01", end_date="2026-10-14",
                writeup={"background": "b", "variants": ["A", "B"]})
assert x["closed_at"] is None and x["channels"] == ["CRO"] and x["writeup"]["variants"] == ["A", "B"]
assert x["progress"] and x["progress"].startswith("Day ")
assert len(db.list_tests(open_only=True)) == 1
# revenue link lives in the writeup JSON (no schema change) and survives a round trip
rev = {"how": "More guide readers reach the trial CTA", "size": "Medium", "est": ""}
x = db.update_test(x["id"], writeup={"background": "b", "variants": ["A", "B"], "rev": rev})
assert db.get_test(x["id"])["writeup"]["rev"] == rev
assert raises(db.add_test, "bad", status="Concluded"), "old status words are gone"
assert raises(db.close_test, x["id"], "Running")
c = db.close_test(x["id"], "Won", result="+0.9 pt", result_note="97% confident", next_step="Roll out")
assert c["status"] == "Won" and c["closed_at"] and c["result"] == "+0.9 pt" and c["progress"] is None
assert not db.list_tests(open_only=True)
assert db.update_test(x["id"], status="Running")["closed_at"] is None               # reopen clears

# ---- KPIs: sums, ratios, rates, YoY / previous / semester comparisons
rows = []
for i in range(60):   # 60 days ending 2026-10-07 (trial_to_paid reads 30 days back), plus the same days 364 days earlier
    day = (db._d("2026-10-07") - db.timedelta(days=i)).isoformat()
    prev = (db._d("2026-10-07") - db.timedelta(days=i + 364)).isoformat()
    rows += [{"metric_key": "free_trial_starts", "date": day, "value": 200},
             {"metric_key": "free_trial_starts", "date": prev, "value": 100},
             {"metric_key": "paid_from_trials", "date": day, "value": 20},
             {"metric_key": "paid_from_trials", "date": prev, "value": 15},
             {"metric_key": "organic_clicks", "date": day, "value": 50},
             {"metric_key": "organic_impressions", "date": day, "value": 1000},
             {"metric_key": "organic_clicks", "date": prev, "value": 40},
             {"metric_key": "organic_impressions", "date": prev, "value": 1000}]
rows.append({"metric_key": "semrush_ai_score", "date": "2026-10-07", "value": 61})
rows.append({"metric_key": "semrush_ai_score", "date": "2025-10-08", "value": 54})
assert db.upsert_kpis(rows)["written"] == len(rows)
db.upsert_kpis(rows)   # idempotent
assert raises(db.upsert_kpis, [{"metric_key": "typo", "date": "2026-10-07", "value": 1}])
assert raises(db.upsert_kpis, [{"metric_key": "trial_to_paid", "date": "2026-10-07", "value": 9}]), \
    "ratio metrics are computed, not written"
assert raises(db.upsert_kpis, [{"metric_key": "organic_clicks", "date": "10/07", "value": 1}])

s = db.kpi_summary("28d", "yoy")
assert s["as_of"] == "2026-10-07" and s["window"] == ["2026-09-10", "2026-10-07"] and s["aligned"]
m = {k["metric_key"]: k for k in s["metrics"]}
assert m["free_trial_starts"]["current"] == 200 * 28 and m["free_trial_starts"]["delta"] == 100.0
assert m["free_trial_starts"]["delta_kind"] == "pct"
assert round(m["trial_to_paid"]["current"], 1) == 10.0 and round(m["trial_to_paid"]["prior"], 1) == 15.0
assert m["trial_to_paid"]["delta"] == -5.0 and m["trial_to_paid"]["delta_kind"] == "pt"
assert m["trial_to_paid"]["window"] == ["2026-08-11", "2026-09-07"], "the trials that have had 30 days to pay"
assert m["trial_to_paid"]["prior_window"] == ["2025-08-12", "2025-09-08"] and m["trial_to_paid"]["as_of"] == "2026-10-07"
assert m["free_trial_starts"]["window"] == s["window"]
s30 = db.kpi_summary()
assert s30["period"] == "30d" and s30["window"] == ["2026-09-08", "2026-10-07"], "rolling 30 days is the default"
assert m["organic_ctr"]["current"] == 5.0 and m["organic_ctr"]["delta"] == 1.0
assert m["semrush_ai_score"]["current"] == 61 and m["semrush_ai_score"]["delta"] == 7.0
assert m["sales_usd"]["current"] is None and m["sales_usd"]["delta"] is None       # no data, no guess
# a total whose data starts inside last year's window has no change (30 days vs 5 would be a fake jump)
db.upsert_kpis([{"metric_key": "ai_referral_sessions", "date": (db._d("2026-10-07") - db.timedelta(days=i + o)).isoformat(),
                 "value": 10} for i in range(28) for o in (0, 364) if o == 0 or i < 5])
a = [k for k in db.kpi_summary("28d", "yoy")["metrics"] if k["metric_key"] == "ai_referral_sessions"][0]
assert a["current"] == 280 and a["prior"] == 50 and a["delta"] is None and a["days_with_data"] == {"current": 28, "prior": 5}
assert db.kpi_summary("7d", "yoy", panel="ai")["metrics"][0]["delta"] is None
assert [k for k in db.kpi_summary("7d", "prev", panel="ai")["metrics"] if k["metric_key"] == "ai_referral_sessions"][0]["delta"] == 0.0

y = db.kpi_summary("yesterday", "yoy")
assert y["window"] == ["2026-10-07", "2026-10-07"]
assert {k["metric_key"] for k in db.kpi_summary("7d", "yoy", headline=True)["metrics"]} == \
    {"free_trial_starts", "trial_to_paid", "sales_usd"}
assert db.kpi_summary("7d", "yoy", panel="organic")["metrics"][0]["panel"] == "organic"
mtd = db.kpi_summary("mtd", "yoy")
assert mtd["window"] == ["2026-10-01", "2026-10-07"]
# month to date compares the same dates (your example: Oct 1-21 vs Sep 1-21 and Oct 1-21 last year)
assert mtd["prior_window"] == ["2025-10-01", "2025-10-07"] and not mtd["aligned"], "calendar dates, not weekdays"
assert db.kpi_summary("mtd", "prev")["prior_window"] == ["2026-09-01", "2026-09-07"]
assert db.kpi_summary("mtd", "prev", end="2026-10-21")["prior_window"] == ["2026-09-01", "2026-09-21"]
assert db.kpi_summary("mtd", "yoy", end="2026-10-21")["prior_window"] == ["2025-10-01", "2025-10-21"]
assert db.kpi_summary("mtd", "prev", end="2026-10-31")["window"] == ["2026-10-01", "2026-10-31"], "on Nov 1: all of October"
assert db.kpi_summary("mtd", "prev", end="2026-03-31")["prior_window"] == ["2026-02-01", "2026-02-28"]
assert db.kpi_summary("mtd", "prev", end="2027-01-15")["prior_window"] == ["2026-12-01", "2026-12-15"]
assert db.kpi_summary("mtd", "yoy", end="2028-02-29")["prior_window"] == ["2027-02-01", "2027-02-28"]
assert db.kpi_summary("mtd", "sem")["prior_window"] == ["2025-10-02", "2025-10-08"], "semester weeks keep their own rule"

prev = {k["metric_key"]: k for k in db.kpi_summary("7d", "prev")["metrics"]}
assert prev["free_trial_starts"]["delta"] == 0.0          # flat vs the 7 days before
assert db.kpi_summary("7d", "prev")["prior_window"] == ["2026-09-24", "2026-09-30"]

assert raises(db.kpi_summary, "sem", "yoy"), "semester period needs the setting"
assert raises(db.set_setting, "nonsense", "2026-08-24")
assert db.pdf_branding() is True, "the PDF header is on until switched off"
assert raises(db.set_setting, "pdf_branding", "maybe")
db.set_setting("pdf_branding", "off")
assert db.pdf_branding() is False
db.set_setting("pdf_branding", None)
assert db.pdf_branding() is True
db.set_setting("semester_start", "2026-08-24")
sem = db.kpi_summary("sem", "yoy")
assert sem["window"] == ["2026-08-24", "2026-10-07"]
semc = db.kpi_summary("28d", "sem")
assert semc["aligned"] is False and semc["prior_window"] == db.kpi_summary("28d", "yoy")["prior_window"]
db.set_setting("prior_semester_start", "2025-08-18")        # last year's semester began a week earlier
semc = db.kpi_summary("28d", "sem")
assert semc["aligned"] is True and semc["prior_window"][0] == "2025-09-04"          # shift is 371 days
assert raises(db.kpi_summary, "bogus", "yoy") and raises(db.kpi_summary, "7d", "bogus")

# trends: weekly buckets are Monday-aligned; a partial newest week is compared to the same days
tr = db.kpi_trend("free_trial_starts", "weekly", buckets=4, end="2026-10-07")
assert [p["start"] for p in tr["points"]][-1] == "2026-10-05"
assert tr["points"][-1]["end"] == "2026-10-07" and tr["points"][-1]["value"] == 600
assert tr["points"][-1]["prior"] == 300 and tr["points"][-2]["value"] == 1400
td = db.kpi_trend("trial_to_paid", "daily", buckets=3, end="2026-10-07")
assert len(td["points"]) == 3 and round(td["points"][-1]["value"], 1) == 10.0
assert raises(db.kpi_trend, "nope")
ser = db.get_kpi_series("trial_to_paid", "2026-10-06", "2026-10-07")
assert len(ser) == 2 and round(ser[0]["value"], 1) == 10.0

yo = db.get_yoy("organic_clicks", end="2026-10-07", days=1)
assert yo["current"] == 50 and yo["prior"] == 40 and yo["pct_change"] == 25.0
assert db.get_yoy("sales_usd", end="2026-10-07")["pct_change"] is None

# metric catalog rules
assert raises(db.upsert_kpi_def, "bad_ratio", "x", agg="ratio")
assert raises(db.upsert_kpi_def, "bad_ratio", "x", agg="ratio", numerator_key="nope", denominator_key="organic_clicks")
assert raises(db.upsert_kpi_def, "r2", "x", agg="ratio", numerator_key="organic_ctr", denominator_key="organic_clicks")
assert raises(db.delete_kpi_def, "organic_clicks")
assert db.delete_kpi_def("klaviyo_flow_conv")["deleted"] == "klaviyo_flow_conv"

# csv import is all-or-nothing
assert db.import_kpis_csv("metric_key,date,value\nupsells,2026-10-07,5\n")["written"] == 1
assert raises(db.import_kpis_csv, "metric_key,date,value\nupsells,2026-10-07,6\nupsells,2026-10-08,abc\n")
assert db.get_kpi_series("upsells", "2026-10-07", "2026-10-08")[0]["value"] == 5

# ---- reporting breakdowns
assert raises(db.replace_breakdown, "organic", "nope", "2026-10-07", [{"label": "a"}])
db.replace_breakdown("organic", "top_queries", "2026-10-07",
                     [{"label": "simple nursing", "clicks": 6820, "impressions": 31200, "ctr": "21.9%", "change": 8.4},
                      {"label": "nclex cheat sheet", "clicks": 3140}])
db.replace_breakdown("organic", "top_queries", "2026-10-07", [{"label": "only one", "clicks": 1}])   # replaces
db.replace_breakdown("organic", "top_queries", "2026-10-14", [{"label": "newer", "clicks": 2}])
bd = db.get_breakdown("organic")
tq = next(t for t in bd["tables"] if t["table_key"] == "top_queries")
assert tq["as_of"] == "2026-10-14" and tq["rows"] == [{"label": "newer", "clicks": 2}]
old = next(t for t in db.get_breakdown("organic", "2026-10-07")["tables"] if t["table_key"] == "top_queries")
assert old["rows"] == [{"label": "only one", "clicks": 1}]
assert len(bd["tables"]) == 3 and tq["columns"][0]["type"] == "name"
assert raises(db.get_breakdown, "nope")
assert raises(db.define_breakdown, "organic", "t", "T", [{"key": "a", "label": "A", "type": "wrong"}])
assert raises(db.replace_breakdown, "organic", "top_queries", "2026-10-07", [{"clicks": 1}])

# ---- calendar: manual items plus automatic tests and projects
db.add_calendar_item("Semester kickoff", "2026-10-12", "2026-10-13", loop="GL1", notes="n")
assert raises(db.add_calendar_item, "x", "2026-10-12", "2026-10-11")
assert raises(db.add_calendar_item, "x", "2026-10-12", kind="bogus")
ev = db.add_calendar_item("Conference", "2026-10-20")
assert ev["color"] is None, "no colour = the default"
assert db.update_calendar_item(ev["id"], color="Blue")["color"] == "blue", "colour names are lower-cased"
assert [i["color"] for i in db.get_calendar("2026-10-20", "2026-10-20") if i.get("title") == "Conference"] == ["blue"]
assert raises(db.update_calendar_item, ev["id"], color="orange"), "orange is not in the palette"
assert db.update_calendar_item(ev["id"], color="")["color"] is None, "an empty colour goes back to the default"
assert db.add_calendar_item("Tinted", "2026-10-21", color="teal")["color"] == "teal" and raises(db.add_calendar_item, "x", "2026-10-21", color="chartreuse")
assert ev["end_date"] == "2026-10-20"
db.update_calendar_item(ev["id"], end_date="2026-10-22")
assert raises(db.update_calendar_item, ev["id"], end_date="2026-10-01")
cal = db.get_calendar("2026-10-01", "2026-10-31")
kinds = {(i["kind"], i["title"]) for i in cal}
assert ("event", "Semester kickoff") in kinds and ("event", "Conference") in kinds
assert ("test", "Banner on member dashboard") in kinds      # running test shows from its dates
assert ("proj", "Pricing page") in kinds                    # project derived from its task dates
assert not db.get_calendar("2027-01-01", "2027-01-31")
db.close_test(x["id"], "Lost")
assert ("test", "Banner on member dashboard") not in {(i["kind"], i["title"]) for i in db.get_calendar("2026-10-01", "2026-10-31")}
assert ("test", "Banner on member dashboard") in {(i["kind"], i["title"]) for i in db.get_calendar("2026-10-01", "2026-10-31", include_closed=True)}
assert db.delete_calendar_item(ev["id"])["deleted"] == ev["id"] and raises(db.delete_calendar_item, 9999)

# ---- schedule, weekly, loops, today
evs = [{"start_time": "09:00", "title": "Standup", "external_id": "a"}]
db.replace_schedule("2026-10-09", evs)
assert len(db.replace_schedule("2026-10-09", evs)) == 1
assert db.monday_of("2026-10-09") == "2026-10-05"
facts = db.week_facts("2026-10-09")
assert facts["week_start"] == "2026-10-05" and "metrics" in facts["kpis"]
ft = db.add_task("Linked work", status="Completed")
db.add_attachment("task", ft["id"], "https://example.com/deck", "Deck")
got = [t for t in db.week_facts()["completed_tasks"] if t["id"] == ft["id"]]
assert got and got[0]["attachments"] == [{"title": "Deck", "url": "https://example.com/deck"}], "links reach the weekly update"
loop = db.get_loop("GL1")
assert loop["loop"] == "GL1" and loop["open_tasks"] and "kpis" in loop
today = db.get_today("2026-10-09")
assert [t["top3_rank"] for t in today["top3"]] == [1, 2] and today["schedule"]
assert today["kpis"]["period"] == "30d" and today["no_revenue_link"]
assert [f["feed"] for f in today["feeds"]] == ["trials", "sales", "search", "klaviyo", "ai_traffic"]
assert db.get_today("2026-10-09", period="7d", compare="prev")["kpis"]["compare"] == "prev"

# ---- new task fields, revenue link toggle, today's finished Top 3
tl = db.add_task("Timeline task", start_date="2026-10-19", end_date="2026-10-23", due_date="2026-10-23",
                 revenue_note="why")
assert tl["end_date"] == "2026-10-23" and tl["revenue_linked"] is True
assert db.update_task(tl["id"], revenue_linked=False)["revenue_linked"] is False   # toggle keeps the note
assert db.get_task(tl["id"])["revenue_note"] == "why"
assert raises(db.update_task, tl["id"], end_date="2026-10-01")
today_str = db._today()
top = db.add_task("Done today", top3_rank=3)
db.complete_task(top["id"])
gt = db.get_today(today_str)
assert top["id"] in [t["id"] for t in gt["top3"]], "today's finished Top 3 item still listed"
assert all(t["status"] != "Completed" for t in db.get_today("2020-01-01")["top3"]), \
    "finished items only show on the day they were finished"
bonus = db.add_task("Bonus", top3_rank=3)           # slot is free again; three done + open is fine
assert bonus["top3_rank"] == 3

# ---- groups: ordered, can be empty, rename and delete carry their tasks along
assert db.set_groups("task", ["Trial journey", "Pricing page", "Empty group"])
names = [g["name"] for g in db.list_groups("task")]
assert names[:3] == ["Trial journey", "Pricing page", "Empty group"]
assert [g for g in db.list_groups("task") if g["name"] == "Pricing page"][0]["count"] >= 1
db.add_task("Lazy group", project="Brand new")
assert "Brand new" in [g["name"] for g in db.list_groups("task")], "projects register themselves"
assert db.set_groups("task", ["Pricing page", "Trial journey"])[0]["name"] == "Pricing page"
db.rename_group("task", "Pricing page", "Pricing refresh")
assert db.get_task(t1["id"])["project"] == "Pricing refresh"
assert raises(db.rename_group, "task", "Nope", "x") and raises(db.rename_group, "task", "Trial journey", "Pricing refresh")
assert raises(db.delete_group, "task", "Pricing refresh"), "non-empty group needs a destination"
db.delete_group("task", "Pricing refresh", move_to="Trial journey")
assert db.get_task(t1["id"])["project"] == "Trial journey"
db.delete_group("task", "Empty group")
assert "Empty group" not in [g["name"] for g in db.list_groups("task")]
db.add_test("Grouped test", project="Trial to paid")
assert [g["name"] for g in db.list_groups("test")] == ["Trial to paid"]
assert raises(db.list_groups, "widget")
bs = db.get_bootstrap()
assert set(bs) == {"today", "wrapup", "tasks", "subtasks", "tests", "campaigns", "comments", "attachments", "people", "groups", "notebook", "feeds", "weekly", "settings"}
assert any(t["status"] == "Completed" for t in bs["tasks"]), "bootstrap includes finished tasks"

# ---- comments
cm = db.add_comment("test", x["id"], "Sam", "Power BI export is ready.")
db.add_comment("test", x["id"], "Jack", "Thanks, holding for 95%.")
db.add_comment("task", t4["id"], "Jack", "Needs a revenue link")
assert [c["author"] for c in db.list_comments("test", x["id"])] == ["Sam", "Jack"]
assert db.get_test(x["id"])["comment_count"] == 2 and db.get_task(t4["id"])["comment_count"] == 1
assert {t["id"]: t["comment_count"] for t in db.list_tasks()}[t4["id"]] == 1
assert db.get_task(t3["id"])["comment_count"] == 0
allc = db.list_all_comments("test")
assert [c["author"] for c in allc[str(x["id"])]] == ["Sam", "Jack"] and "task" not in allc
assert raises(db.add_comment, "test", x["id"], "Jack", "  "), "empty comment"
assert raises(db.add_comment, "test", x["id"], "", "hi"), "author required"
assert raises(db.add_comment, "task", 9999, "Jack", "hi"), "unknown task"
assert raises(db.add_comment, "project", 1, "Jack", "hi"), "bad entity type"
assert db.delete_comment(cm["id"])["deleted"] == cm["id"] and raises(db.delete_comment, cm["id"])
assert db.get_test(x["id"])["comment_count"] == 1

# ---- editing a comment: a fix inside 5 minutes is quiet, later changes are marked, same text does nothing
from datetime import datetime, timedelta  # noqa: E402
_t0 = datetime(2026, 11, 2, 9, 0, 0)
_real_clock = db.CLOCK
db.CLOCK = lambda: _t0
ec = db.add_comment("task", t3["id"], "Jack", "Launch on Fri")
assert ec["edited_at"] is None
db.CLOCK = lambda: _t0 + timedelta(minutes=2)
q = db.update_comment(ec["id"], "  Launch on Thu  ")
assert q["body"] == "Launch on Thu" and q["edited_at"] is None and q["created_at"] == ec["created_at"], "inside the grace period"
db.CLOCK = lambda: _t0 + timedelta(minutes=6)
assert db.update_comment(ec["id"], "Launch on Thu")["edited_at"] is None, "same text changes nothing"
m = db.update_comment(ec["id"], "Launch on Wed")
assert m["body"] == "Launch on Wed" and m["edited_at"] == "2026-11-02 09:06:00", "after the grace period"
db.CLOCK = lambda: _t0 + timedelta(minutes=7)
assert db.update_comment(ec["id"], "Launch Tue")["edited_at"] == "2026-11-02 09:07:00", "a marked comment stays marked"
db.CLOCK = _real_clock
assert db.list_comments("task", t3["id"])[0]["edited_at"] == "2026-11-02 09:07:00"
assert raises(db.update_comment, ec["id"], "  "), "empty text"
assert raises(db.update_comment, 999999, "x"), "unknown comment"
with db.tx() as c:
    ev = [dict(r) for r in c.execute("SELECT kind, detail FROM activity_log WHERE kind='comment_edited'")]
assert len(ev) == 3, "one log row per real change, none for the same text"
db.delete_comment(ec["id"])
# ---- attached links
lk = db.add_attachment("task", t4["id"], "https://drive.google.com/file/d/abc", "Final deck", "v3 sent to Sam")
assert lk["kind"] == "link" and lk["title"] == "Final deck" and lk["note"] == "v3 sent to Sam"
assert db.add_attachment("task", t4["id"], "www.example.com/a?b=1")["url"] == "https://www.example.com/a?b=1", "bare address gets https"
assert db.add_attachment("task", t4["id"], "localhost:8080/x")["url"] == "https://localhost:8080/x", "host:port is not a scheme"
assert db.list_attachments("task", t4["id"])[2]["title"] == "localhost", "title defaults to the site name"
assert db.get_task(t4["id"])["attachment_count"] == 3 and db.get_task(t3["id"])["attachment_count"] == 0
assert [a["title"] for a in db.list_attachments("task", t4["id"])][0] == "Final deck"
for bad in ("javascript:alert(1)", "data:text/html,hi", "file:///C:/x.docx", "ftp://x.com/a", "https://", "two words", "  ", None):
    assert raises(db.add_attachment, "task", t4["id"], bad), f"refused: {bad!r}"
assert raises(db.add_attachment, "task", 9999, "https://x.com"), "unknown task"
assert raises(db.add_attachment, "project", 1, "https://x.com"), "bad entity type"
assert db.get_bootstrap()["attachments"]["task"][str(t4["id"])][0]["title"] == "Final deck"
assert any(r["kind"] == "attachment_added" for r in db.get_activity(limit=50)), "adding a link is logged"
assert db.delete_attachment(lk["id"])["deleted"] == lk["id"] and raises(db.delete_attachment, lk["id"])
assert db.get_task(t4["id"])["attachment_count"] == 2
# ---- attached files: a picture or PDF as proof of finished work, stored like Notebook images
import base64  # noqa: E402
_png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
_pdf = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"
fa = db.add_file_attachment("task", t4["id"], _png, "C:" + chr(92) + "caps" + chr(92) + "launch page.png")
assert fa["kind"] == "file" and fa["title"] == "launch page.png" and fa["url"].startswith("/api/files/") and fa["url"].endswith(".png")
assert fa["note"].startswith("PNG") and "KB" in fa["note"] and fa["note"].count(" · ") == 1
fp = db.add_file_attachment("task", t4["id"], _pdf, "brief.pdf", "Signed-off brief", "v2")
assert fp["kind"] == "file" and fp["title"] == "Signed-off brief" and fp["note"] == "v2" and fp["url"].endswith(".pdf")
pdf_name = fp["url"].rsplit("/", 1)[1]
assert db.file_path(pdf_name)[1] == "application/pdf" and db.file_original_name(pdf_name) == "brief.pdf"
assert [a["kind"] for a in db.list_attachments("task", t4["id"])] == ["link", "link", "file", "file"]
assert db.get_task(t4["id"])["attachment_count"] == 4
sub_t = db.add_subtask(t4["id"], "Capture the page")
assert db.add_file_attachment("subtask", sub_t["id"], _png, "step.png")["entity_type"] == "subtask"
assert db.add_file_attachment("task", t4["id"], _png, "again.png")["url"] == fa["url"], "the same picture is kept once"
assert raises(db.save_upload, _pdf, "x.pdf"), "the Notebook's images never take a PDF"
for bad in (b"", b"<svg onload=alert(1)/>", b"plain text", b"MZ" + b"x" * 40, b"%PDF-" + b"x" * db.UPLOAD_MAX):
    assert raises(db.add_file_attachment, "task", t4["id"], bad, "x.pdf"), bad[:12]
assert raises(db.add_file_attachment, "task", 9999, _png, "x.png"), "unknown task"
assert raises(db.add_file_attachment, "project", 1, _png, "x.png"), "bad entity type"
assert db.get_task(t4["id"])["attachment_count"] == 5, "refused files attach nothing"
db.delete_task(t4["id"])
assert db.list_comments("task", t4["id"]) == [], "comments go with their task"
assert db.list_attachments("task", t4["id"]) == [], "links go with their task"

# ---- subtasks: small steps under a task, kept out of everything task-level
par = db.add_task("Parent for subtasks", loop="GL1", status="In progress")
s1 = db.add_subtask(par["id"], "Validate FAQ schema", status="Completed", owner="Jack", due_date="2026-10-09")
s2 = db.add_subtask(par["id"], "Add internal links", priority="High")
s3 = db.add_subtask(par["id"], "Request re-index", owner="Sam", due_date="2026-10-12")
assert [s["position"] for s in (s1, s2, s3)] == [0, 1, 2] and s1["completed_at"] and not s2["completed_at"]
assert s2["status"] == "Planned" and s2["priority"] == "High" and s2["owner"] is None
assert [s["title"] for s in db.list_subtasks(par["id"])] == ["Validate FAQ schema", "Add internal links", "Request re-index"]
assert [s["title"] for s in db.list_subtasks(par["id"], include_completed=False)] == ["Add internal links", "Request re-index"]
p = db.get_task(par["id"])
assert p["subtask_count"] == 3 and p["subtasks_done"] == 1, "parent shows its subtask progress"
assert db.get_task(t3["id"])["subtask_count"] == 0
assert db.update_subtask(s2["id"], status="Completed")["completed_at"]
assert db.get_task(par["id"])["subtasks_done"] == 2
assert db.update_subtask(s2["id"], status="In progress")["completed_at"] is None, "reopening clears completion"
assert db.update_subtask(s3["id"], owner="")["owner"] is None and db.update_subtask(s3["id"], due_date="")["due_date"] is None
assert raises(db.add_subtask, 99999, "orphan"), "needs a real parent"
assert raises(db.add_subtask, par["id"], "  ")
assert raises(db.update_subtask, s1["id"], status="Nope") and raises(db.update_subtask, s1["id"], bogus=1)
assert raises(db.update_subtask, s1["id"], due_date="10/09") and raises(db.update_subtask, 9999, title="x")
assert db.complete_subtask(s3["id"])["status"] == "Completed"
assert par["id"] not in [t["id"] for t in db.get_today(db._today())["top3"]]
assert not {"Validate FAQ schema", "Add internal links", "Request re-index"} & \
    {t["title"] for t in db.list_tasks(include_completed=True)}, "subtasks are never listed as tasks"
sub_c = db.add_comment("subtask", s1["id"], "Jack", "Validator passed")
assert db.get_subtask(s1["id"])["comment_count"] == 1 and db.list_comments("subtask", s1["id"])[0]["body"] == "Validator passed"
assert db.list_all_comments("subtask")[str(s1["id"])][0]["author"] == "Jack"
allsub = db.list_all_subtasks()
assert [s["id"] for s in allsub[str(par["id"])]] == [s1["id"], s2["id"], s3["id"]]
assert str(par["id"]) in db.get_bootstrap()["subtasks"]
assert db.delete_subtask(s2["id"])["deleted"] == s2["id"] and raises(db.delete_subtask, s2["id"])
assert db.get_task(par["id"])["subtask_count"] == 2
db.delete_task(par["id"])
assert db.list_subtasks(par["id"]) == [] and db.list_comments("subtask", s1["id"]) == [], \
    "deleting a task removes its subtasks and their comments"

# ---- AI search: do the proxies predict the outcome? (weekly changes, best lag, honest verdicts)
from datetime import date as _dt, timedelta as _td
mon0 = _dt(2024, 1, 1)                                  # a Monday
NW = 24
def _wk(i):
    return mon0 + _td(days=7 * i)
rows = []
for i in range(NW):
    # crawler hits drive AI sessions one week later; GSC impressions move with the same week; Bing is noise
    crawl = 1000 * (1 + 0.3 * ((i * 7) % 5 - 2) / 2)
    gsc = 500 * (1 + 0.25 * ((i * 3) % 7 - 3) / 3)
    noise = 200 * (1 + ((i * 11) % 13 - 6) / 20)
    rows.append((i, crawl, gsc, noise))
crawl_chg = [rows[i][1] for i in range(NW)]
for i, crawl, gsc, noise in rows:
    sessions = 400 * (crawl_chg[i - 1] / 1000 if i else 1.0) + 0.0
    for d in range(7):
        day = (_wk(i) + _td(days=d)).isoformat()
        db.upsert_kpis([{"metric_key": "ai_crawler_hits", "date": day, "value": crawl / 7},
                        {"metric_key": "ai_gsc_impressions", "date": day, "value": gsc / 7},
                        {"metric_key": "bing_ai_citations", "date": day, "value": noise / 7},
                        {"metric_key": "ai_referral_sessions", "date": day, "value": sessions / 7}], log=False)
end_ai = (_wk(NW - 1) + _td(days=6)).isoformat()
pr = db.ai_predictiveness(end=end_ai, weeks=NW)
cell = {r["proxy"]: r["outcomes"] for r in pr["rows"]}
assert cell["ai_crawler_hits"]["ai_referral_sessions"]["verdict"] == "tracks"
assert cell["ai_crawler_hits"]["ai_referral_sessions"]["lag"] == 1, "crawler leads sessions by a week"
assert cell["bing_ai_citations"]["ai_referral_sessions"]["verdict"] in ("none", "weak")
assert cell["ai_gsc_impressions"]["ai_key_events"]["verdict"] == "not_enough", "no data = not enough, not zero"
assert cell["ai_crawler_hits"]["ai_key_events"]["verdict"] == "not_enough"
assert len(pr["weeks"]) == NW and len(pr["series"]["ai_referral_sessions"]) == NW
short = db.ai_predictiveness(end=end_ai, weeks=8)
assert short["rows"][0]["outcomes"]["ai_referral_sessions"]["verdict"] == "not_enough", "under 8 weeks of change"
partial = db.ai_predictiveness(end=(_wk(NW - 1) + _td(days=3)).isoformat(), weeks=NW)
assert partial["weeks"][-1] == _wk(NW - 2).isoformat(), "a partial newest week is left out"
assert raises(db.ai_predictiveness, end="nope")

# overall revenue link: revenue follows sessions the same week, so lag 0 wins and a 10% rise is worth money
for i, _c, _g, _n in rows:
    sess_i = 400 * (crawl_chg[i - 1] / 1000 if i else 1.0)
    for d in range(7):
        db.upsert_kpis([{"metric_key": "sales_usd", "date": (_wk(i) + _td(days=d)).isoformat(),
                         "value": (50000 + 100 * sess_i) / 7}], log=False)
rl = db.ai_revenue_link(end=end_ai, weeks=NW)
assert rl["best_lag"] == 0 and rl["lags"][0]["verdict"] == "tracks" and rl["lags"][0]["usd_per_10pct"] > 0
assert len(rl["lags"]) == 4 and rl["avg_weekly_revenue"] > 50000
assert db.ai_revenue_link(end=end_ai, weeks=8)["lags"][0]["verdict"] == "not_enough"
assert db.ai_revenue_link(end="2020-01-06", weeks=NW)["best_lag"] is None, "no data = no answer"

# ---- people and multiple owners
pj = db.add_person("Avery Quinn", role="Email")
assert pj["initials"] == "A" and pj["active"] and pj["assigned"] == 0
pz = db.add_person("Avery Zed")
assert pz["initials"] == "AV", "initials grow until they are unique"
assert db.add_person("avery quinn")["id"] == pj["id"], "same name (any case) is the same person"
for bad in (lambda: db.add_person(" "), lambda: db.add_person("Other", initials="a")):
    try:
        bad(); raise SystemExit("expected a DashboardError")
    except db.DashboardError:
        pass
mt = db.add_task("Multi-owner", owners=["Avery Quinn", pz["id"]])
assert [o["name"] for o in mt["owners"]] == ["Avery Quinn", "Avery Zed"] and mt["owner"] == "Avery Quinn"
assert db.get_person(pj["id"])["assigned"] == 1
mt = db.update_task(mt["id"], owners=[pz["id"], "Avery Quinn", "Brand New"])
assert [o["name"] for o in mt["owners"]] == ["Avery Zed", "Avery Quinn", "Brand New"] and mt["owner"] == "Avery Zed"
assert "Brand New" in [p["name"] for p in db.list_people()], "an unknown name becomes a person"
assert [t["id"] for t in db.list_tasks(owner="Avery Quinn")] == [mt["id"]], "filter matches any owner"
assert [t["id"] for t in db.list_tasks(owner=str(pz["id"]))] == [mt["id"]], "filter takes a person id too"
assert db.update_task(mt["id"], owner="Solo")["owners"][0]["name"] == "Solo" and len(db.get_task(mt["id"])["owners"]) == 1
assert db.update_task(mt["id"], owner="")["owners"] == [] and db.get_task(mt["id"])["owner"] is None
assert db.update_task(mt["id"], title="Renamed")["owners"] == [], "other edits leave owners alone"
ms = db.add_subtask(mt["id"], "Sub", owners=["Avery Quinn", "Avery Zed"])
assert [o["initials"] for o in ms["owners"]] == ["A", "AV"]
mtest = db.add_test("Multi test", owners=["Avery Quinn"])
assert db.set_owners("test", mtest["id"], ["Avery Zed", "Avery Quinn"])["owners"][1]["name"] == "Avery Quinn"
kinds = [a["kind"] for a in db.get_activity(limit=200)]
assert "owner_added" in kinds and "owner_removed" in kinds and "person_added" in kinds
# rename flows into the mirrored text; archiving keeps assignments; delete is refused while they own things
db.update_person(pj["id"], name="Avery Q")
assert db.get_subtask(ms["id"])["owner"] == "Avery Q" and db.get_subtask(ms["id"])["owners"][0]["name"] == "Avery Q"
arch = db.archive_person(pj["id"])
assert not arch["active"] and pj["id"] not in [p["id"] for p in db.list_people()]
assert pj["id"] in [p["id"] for p in db.list_people(include_archived=True)]
assert db.get_subtask(ms["id"])["owners"][0]["active"] is False, "archived owners stay on old items"
try:
    db.delete_person(pj["id"]); raise SystemExit("expected a refusal")
except db.DashboardError as e:
    assert "owns" in str(e)
gone = db.delete_person(pj["id"], unassign=True)
assert gone["unassigned"] == 2 and [o["name"] for o in db.get_subtask(ms["id"])["owners"]] == ["Avery Zed"]
assert db.get_subtask(ms["id"])["owner"] == "Avery Zed", "the next owner becomes primary"
assert db.delete_person(db.add_person("Nobody")["id"])["unassigned"] == 0
db.delete_task(mt["id"])
with db.tx() as c:
    assert c.execute("SELECT COUNT(*) FROM task_owners WHERE entity_type IN ('task','subtask') AND entity_id=?",
                     (mt["id"],)).fetchone()[0] == 0, "deleting a task removes its owner links"

# ---- liftoff chances: three rare endings, 3% each by default, the rest is the normal liftoff
lc = db.liftoff_chances()
assert lc["chances"] == {"missile": 3, "kaiju": 3, "ufo": 3} and lc["normal"] == 91 and lc["defaults"] == lc["chances"]
assert db.set_setting("liftoff_chances", {"kaiju": 10})["liftoff_chances"]
lc = db.liftoff_chances()
assert lc["chances"] == {"missile": 3, "kaiju": 10, "ufo": 3} and lc["normal"] == 84, "a missing ending keeps its default"
db.set_setting("liftoff_chances", '{"missile": 0, "kaiju": 0, "ufo": 0}')
assert db.liftoff_chances()["normal"] == 100, "all zero: the normal liftoff every time"
for bad in ({"missile": -1}, {"missile": 101}, {"missile": 2.5}, {"missile": True}, {"missile": "3"}, {"godzilla": 5}, {"missile": 50, "kaiju": 40, "ufo": 20}, [1, 2, 3], "not json"):
    assert raises(db.set_setting, "liftoff_chances", bad), bad
assert db.liftoff_chances()["normal"] == 100, "a refused change leaves the saved chances alone"
db.set_setting("liftoff_chances", None)
assert "liftoff_chances" not in db.get_settings() and db.liftoff_chances()["normal"] == 91, "clearing goes back to the defaults"

# ---- export / backup
assert set(db.export_all()) >= {"tasks", "tests", "kpi_defs", "calendar_items", "breakdown_rows", "settings"}
assert os.path.exists(db.backup())

print("all data-layer tests passed")
