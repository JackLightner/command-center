"""Run: python app/test_feeds.py -- the automated trials feed: what gets refused (nothing is written),
freshness on Today, and picking up the routine's files from the drop folder. Throwaway DB."""
import json
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

tmp = tempfile.mkdtemp()
os.environ["DASHBOARD_DB"] = os.path.join(tmp, "feeds.db")
os.environ["DASHBOARD_FEEDS_DIR"] = os.path.join(tmp, "drop")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import feeds  # noqa: E402
import seed  # noqa: E402

seed.main()
db.CLOCK = lambda: datetime(2026, 10, 22, 7, 5)     # 7:05 am; the source has finished days through Oct 20


def raises(fn, *a, **k):
    try:
        fn(*a, **k)
    except db.DashboardError:
        return True
    return False


def days(through, n, trials=800, paid=100):
    end = date.fromisoformat(through)
    return [{"date": (end - timedelta(days=i)).isoformat(), "trials": trials, "paid_30d": paid}
            for i in reversed(range(n))]


def stored(key, d):
    s = db.get_kpi_series(key, d, d)
    return s[0]["value"] if s else None


assert db.feed_status("trials")["status"] == "never"
assert raises(db.feed_status, "nope") and raises(db.ingest_feed, "nope", days("2026-10-20", 7), "2026-10-20")

# ---- refused pulls write nothing and show up as the feed's error
bad = [
    (days("2026-10-22", 7), "2026-10-22"),                                          # today is still filling in
    (days("2026-10-21", 7), "2026-10-20"),                                          # a row after data_through
    (days("2026-10-19", 7), "2026-10-20"),                                          # data_through not sent
    (days("2026-10-20", 6), "2026-10-20"),                                          # too few days
    ([r for r in days("2026-10-20", 10) if r["date"] != "2026-10-15"], "2026-10-20"),   # a gap
    (days("2026-10-20", 7) + days("2026-10-20", 1), "2026-10-20"),                  # a day twice
    (days("2026-10-20", 7, paid=900), "2026-10-20"),                                # more paid than trials
    (days("2026-10-20", 7, trials=0, paid=0), "2026-10-20"),                        # a day with no trials
    (days("2026-10-20", 7, trials=12.5), "2026-10-20"),                             # not a whole number
    (days("2026-10-20", 7, trials="lots"), "2026-10-20"),
    (days("2026-10-20", 7, trials=999999), "2026-10-20"),                           # absurd
    ([], "2026-10-20"),
]
for rows, through in bad:
    assert raises(db.ingest_feed, "trials", rows, through), (rows[:1], through)
assert stored("free_trial_starts", "2026-10-20") is None, "a refused pull writes nothing"
st = db.feed_status("trials")
assert st["status"] == "never" and st["last_error"] and st["last_attempt_at"] == "2026-10-22 07:05:00"
assert raises(db.ingest_feed, "trials", days("2026-10-20", 7), "2026-10-20", source_system="excel")

# ---- a good pull: both series written for every day, freshness recorded, logged
r = db.ingest_feed("trials", days("2026-10-20", 65), "2026-10-20", source_refreshed_at="2026-10-22T00:09:04Z",
                   generated_at="2026-10-22T07:04:00-04:00")
assert r["days"] == 65 and r["written"] == 130 and r["first"] == "2026-08-17"
assert stored("free_trial_starts", "2026-10-20") == 800 and stored("paid_from_trials", "2026-08-17") == 100
st = db.feed_status("trials")
assert st["status"] == "ok" and st["last_error"] is None and st["data_through"] == "2026-10-20" and st["days_behind"] == 2
assert st["source_refreshed_at"] == "2026-10-22T00:09:04Z" and st["rows"] == 130
assert any(a["kind"] == "feed_sync" for a in db.get_activity(limit=20))
assert db.ingest_feed("trials", days("2026-10-20", 65), "2026-10-20",
                      generated_at="2026-10-22T07:04:00-04:00")["skipped"], "the same payload twice is skipped"

# re-sending days replaces them (conversions keep arriving for recent trial days)
db.ingest_feed("trials", days("2026-10-20", 10, paid=130), "2026-10-20", generated_at="2026-10-22T12:04:00-04:00")
assert stored("paid_from_trials", "2026-10-20") == 130 and stored("paid_from_trials", "2026-10-10") == 100

# a settled day halving means the source changed: refused, the old numbers stay
assert raises(db.ingest_feed, "trials", days("2026-10-20", 30, trials=300, paid=10), "2026-10-20")
assert stored("free_trial_starts", "2026-10-01") == 800 and db.feed_status("trials")["status"] == "error"
# ...unless it's a deliberate restatement under a new definition
r = db.ingest_feed("trials", days("2026-10-20", 30, trials=300, paid=10), "2026-10-20", restate=True)
assert r["days"] == 30 and stored("free_trial_starts", "2026-10-01") == 300
db.ingest_feed("trials", days("2026-10-20", 30), "2026-10-20", restate=True)
assert stored("free_trial_starts", "2026-10-01") == 800
# ...but a recent day may move a lot (it was still filling in)
db.ingest_feed("trials", days("2026-10-20", 7, trials=300, paid=10), "2026-10-20")
assert stored("free_trial_starts", "2026-10-20") == 300 and db.feed_status("trials")["status"] == "ok"

# the source didn't refresh: recorded, numbers untouched
assert db.record_feed_error("trials", "Power BI last refreshed 2 days ago")["status"] == "error"
assert stored("free_trial_starts", "2026-10-01") == 800

# ---- staleness: the source runs ~2 days behind; 4+ days behind is stale
db.CLOCK = lambda: datetime(2026, 10, 23, 7, 5)
assert db.feed_status("trials")["status"] == "error"            # 3 days behind and the last try failed
db.CLOCK = lambda: datetime(2026, 10, 24, 7, 5)
st = db.feed_status("trials")
assert st["status"] == "stale" and st["days_behind"] == 4
assert db.get_today()["feeds"][0]["status"] == "stale" and db.get_bootstrap()["feeds"][0]["status"] == "stale"
db.CLOCK = lambda: datetime(2026, 10, 22, 7, 5)

# ---- what Today shows: trials end on their own day; trial-to-paid reads the trials from 30 days back
db.upsert_kpis([{"metric_key": "sales_usd", "date": "2026-10-13", "value": 1000}])     # a source running behind
s = {m["metric_key"]: m for m in db.kpi_summary(headline=True)["metrics"]}
assert s["free_trial_starts"]["window"] == ["2026-09-21", "2026-10-20"]
assert s["sales_usd"]["as_of"] == "2026-10-13" and s["sales_usd"]["window"] == ["2026-09-14", "2026-10-13"]
assert s["trial_to_paid"]["window"] == ["2026-08-22", "2026-09-20"] and round(s["trial_to_paid"]["current"], 1) == 12.5
wk = db.kpi_trend("trial_to_paid", "weekly", buckets=8)["points"]
assert wk[-1]["value"] is None and wk[0]["value"] is not None, "weeks still maturing are left blank"
dl = db.kpi_trend("trial_to_paid", "daily", buckets=3)["points"]
assert dl[-1]["start"] == "2026-09-20" and round(dl[-1]["value"], 1) == 12.5

# ---- the bars under each card cover the same days as the card
b7 = db.kpi_bars("free_trial_starts", "7d")
assert b7["grain"] == "day" and len(b7["bars"]) == 7 and b7["bars"][-1]["start"] == "2026-10-20" and not b7["per_day"]
b30 = db.kpi_bars("free_trial_starts")
assert b30["period"] == "30d" and len(b30["bars"]) == 30 and b30["window"] == s["free_trial_starts"]["window"]
assert sum(x["value"] for x in b30["bars"]) == s["free_trial_starts"]["current"], "the bars add up to the number"
bp = db.kpi_bars("trial_to_paid")
assert bp["window"] == s["trial_to_paid"]["window"] and all(x["value"] is not None for x in bp["bars"]), \
    "trial-to-paid bars are the matured trials, none left blank"
b90 = db.kpi_bars("free_trial_starts", "90d")
assert b90["grain"] == "week" and b90["per_day"] and len(b90["bars"]) == 13
assert {k: v for k, v in b90["bars"][-1].items() if k != "prior"} == \
    {"start": "2026-10-14", "end": "2026-10-20", "value": 300.0, "days_with_data": 7}
assert b90["bars"][0]["start"] == "2026-07-23" and b90["bars"][0]["end"] == "2026-07-28", "the oldest bar may be short"
assert b90["bars"][0]["value"] is None, "no data that far back in this test"
by = db.kpi_bars("free_trial_starts", "ytd")
assert by["grain"] == "month" and by["window"] == ["2026-01-01", "2026-10-20"] and len(by["bars"]) == 10
assert by["bars"][-1]["start"] == "2026-10-01" and by["bars"][-1]["value"] == 625.0      # per day, Oct 1-20 (13 x 800, 7 x 300)
# each bar carries its comparison days: the line view draws them as a second line
assert [x["value"] for x in b7["bars"]] == [300.0] * 7 and [x["prior"]["prev"] for x in b7["bars"]] == [800.0] * 7
assert all(x["prior"]["yoy"] is None for x in b7["bars"]), "nothing last year in this test: a gap, not zero"
assert b7["prior_windows"]["prev"] == ["2026-10-07", "2026-10-13"] and b7["prior_windows"]["yoy"] == ["2025-10-15", "2025-10-21"]
assert b90["bars"][-1]["prior"]["prev"] is None and b90["prior_windows"]["prev"][1] == "2026-07-22"
assert db.kpi_bars("sales_usd", "7d")["bars"][-1]["start"] == "2026-10-13", "sales end on their own day"
assert db.kpi_summary("90d")["window"] == ["2026-07-23", "2026-10-20"]
assert db.kpi_summary("ytd")["window"] == ["2026-01-01", "2026-10-20"]
assert raises(db.kpi_bars, "free_trial_starts", "bogus") and raises(db.kpi_bars, "nope")
# month to date compares the same dates: last month's days for prev, a calendar year back for yoy
sm = {m["metric_key"]: m for m in db.kpi_summary("mtd", "prev", headline=True)["metrics"]}
assert sm["free_trial_starts"]["window"] == ["2026-10-01", "2026-10-20"]
assert sm["free_trial_starts"]["prior_window"] == ["2026-09-01", "2026-09-20"]
assert sm["sales_usd"]["window"] == ["2026-10-01", "2026-10-13"], "a source running behind keeps its own days"
assert sm["trial_to_paid"]["window"] == ["2026-09-01", "2026-09-20"], "matured trials are still a month to date"
assert sm["trial_to_paid"]["prior_window"] == ["2026-08-01", "2026-08-20"]
sy = db.kpi_summary("mtd", "yoy", headline=True)
assert not sy["aligned"] and {m["metric_key"]: m for m in sy["metrics"]}["trial_to_paid"]["prior_window"] ==     ["2025-09-01", "2025-09-20"]
bm = db.kpi_bars("free_trial_starts", "mtd")
assert bm["grain"] == "day" and len(bm["bars"]) == 20 and bm["window"] == sm["free_trial_starts"]["window"]
assert bm["prior_windows"]["prev"] == ["2026-09-01", "2026-09-20"] and bm["prior_windows"]["yoy"] == ["2025-10-01", "2025-10-20"]
assert [x["prior"]["prev"] for x in bm["bars"]] == [800.0] * 20 and all(x["prior"]["yoy"] is None for x in bm["bars"])
assert db.kpi_bars("trial_to_paid", "mtd")["window"] == ["2026-09-01", "2026-09-20"]
mar = db.kpi_bars("free_trial_starts", "mtd", end="2026-03-31")
assert len(mar["bars"]) == 31 and mar["prior_windows"]["prev"] == ["2026-02-01", "2026-02-28"]
assert mar["bars"][28]["start"] == "2026-03-29" and mar["bars"][28]["prior"]["prev"] is None, "Feb has no 29th: a gap"
import api  # noqa: E402
import mcp_server  # noqa: E402
cl = api.app.test_client()
assert len(cl.get("/api/kpis/free_trial_starts/bars?period=7d").json["bars"]) == 7
assert cl.get("/api/kpis/free_trial_starts/bars?period=zzz").status_code == 400
assert callable(mcp_server.get_kpi_bars)

# ---- the drop folder: the routine's files are picked up, totals must match, errors are shown
drop = feeds.FEEDS_DIR
os.makedirs(drop)


def write(name, obj):
    with open(os.path.join(drop, name), "w", encoding="utf-8") as f:
        json.dump(obj, f)


assert feeds.sync()["feeds"]["trials"]["skipped"] and feeds.pull() is None, "nothing there yet: fine, no git"
rows = days("2026-10-20", 65, trials=700, paid=90)
payload = {"feed": "trials", "source_system": "powerbi", "generated_at": "2026-10-22T07:30:00-04:00",
           "source_refreshed_at": "2026-10-22T00:09:04Z", "data_through": "2026-10-20", "rows": rows,
           "totals": {"days": 65, "trials": 700 * 65, "paid_30d": 90 * 65}}
write("trials.json", payload)
out = feeds.sync()["feeds"]["trials"]
assert out["days"] == 65 and stored("free_trial_starts", "2026-10-20") == 700
assert feeds.ingest_dir()["trials"]["skipped"], "already ingested"

# a newer failed run is shown; the numbers stay
write("trials.error.json", {"feed": "trials", "generated_at": "2026-10-23T07:30:00-04:00",
                            "error": "Power BI dataset did not refresh"})
assert "did not refresh" in feeds.ingest_dir()["trials"]["error"]
assert db.feed_status("trials")["status"] == "error" and stored("free_trial_starts", "2026-10-20") == 700
n_err = sum(a["kind"] == "feed_error" for a in db.get_activity(limit=200))
feeds.ingest_dir()
assert sum(a["kind"] == "feed_error" for a in db.get_activity(limit=200)) == n_err, "the same error isn't logged twice"

# a newer good file wins over the older error; a copy that doesn't add up is refused
bad_copy = dict(payload, generated_at="2026-10-23T12:00:00-04:00", rows=rows[:-1] + [dict(rows[-1], trials=7000)])
write("trials.json", bad_copy)
assert "adds up to" in feeds.ingest_dir()["trials"]["error"] and stored("free_trial_starts", "2026-10-20") == 700
write("trials.json", dict(payload, generated_at="2026-10-23T12:05:00-04:00", rows=days("2026-10-20", 65, 710, 90),
                          totals={"days": 65, "trials": 710 * 65, "paid_30d": 90 * 65}))
assert feeds.ingest_dir()["trials"]["days"] == 65 and db.feed_status("trials")["status"] == "ok"
with open(os.path.join(drop, "trials.json"), "w") as f:
    f.write("{not json")
assert "unreadable" in feeds.ingest_dir()["trials"]["error"]
assert raises(feeds.check_totals, {"feed": "trials", "rows": rows})
assert "no feeds folder" in feeds.pull(os.path.join(tmp, "missing"))

# ---- the routine's side (tools/feeds-repo/build_payload.py): a faithful copy becomes trials.json, a bad one doesn't
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "tools", "feeds-repo"))
import build_payload  # noqa: E402

csv = ";".join(f"{r['date']},{r['trials']},{r['paid_30d']}" for r in days("2026-10-20", 65, 720, 95))
result = {"[data_through]": "2026-10-20", "[newest_order]": "2026-10-21 09:27", "[days]": 65,
          "[trials]": 720 * 65, "[paid_30d]": 95 * 65, "[csv]": csv}
p = build_payload.build(result, "2026-10-22T00:09:04Z", today=date(2026, 10, 22))
assert p["data_through"] == "2026-10-20" and len(p["rows"]) == 65 and p["totals"]["trials"] == 720 * 65
assert build_payload.build({"results": [{"tables": [{"rows": [result]}]}]}, None, today=date(2026, 10, 22))["rows"] == p["rows"]


def refused(row, today=date(2026, 10, 22)):
    try:
        build_payload.build(row, None, today=today)
    except (ValueError, KeyError):
        return True
    return False


assert refused(dict(result, **{"[csv]": csv.rsplit(";", 1)[0]})), "a lost row"
assert refused(dict(result, **{"[csv]": csv.replace("2026-10-20,720", "2026-10-20,702")})), "a mistyped number"
assert refused(result, today=date(2026, 10, 20)), "data_through must be a finished day"
assert refused(dict(result, **{"[data_through]": "2026-10-19"}))
assert refused({k: v for k, v in result.items() if k != "[csv]"})
# --out: the morning pull on the PC writes to its own folder; ingest_dir reads that folder
local = os.path.join(tmp, "local-pull")
with open(os.path.join(tmp, "result.json"), "w") as f:
    json.dump(result, f)
build_payload.today_eastern = lambda: date(2026, 10, 22)
build_payload.main(["--result", os.path.join(tmp, "result.json"), "--refreshed", "2026-10-22T00:06:12Z", "--out", local])
assert json.load(open(os.path.join(local, "trials.json")))["data_through"] == "2026-10-20"
assert not os.path.exists(os.path.join(os.path.dirname(build_payload.__file__), "trials.json")), "nothing beside the script"
try:
    build_payload.main(["--error", "Power BI tools not available", "--out", local])
except SystemExit as e:
    assert e.code == 1
assert "not available" in feeds.ingest_dir(local)["trials"]["error"], "the newer error file wins"
build_payload.OUT = build_payload.HERE

p["generated_at"] = "2026-10-24T11:00:00Z"
write("trials.json", p)
assert feeds.ingest_dir()["trials"]["days"] == 65 and stored("paid_from_trials", "2026-10-20") == 95

# ---- the morning run's own feeds: sales (cents), Search Console, AI traffic
def series(through, n, **vals):
    end = date.fromisoformat(through)
    return [dict(vals, date=(end - timedelta(days=i)).isoformat()) for i in reversed(range(n))]


db.CLOCK = lambda: datetime(2026, 10, 21, 7, 5)
assert db.feed_status("sales")["status"] == "never"
assert raises(db.ingest_feed, "sales", series("2026-10-21", 7, sales=19573.98), "2026-10-21", "powerbi")  # today
assert raises(db.ingest_feed, "sales", series("2026-10-20", 7, sales=19573.981), "2026-10-20", "powerbi")  # sub-cent
assert raises(db.ingest_feed, "sales", series("2026-10-20", 7, sales=0), "2026-10-20", "powerbi")
r = db.ingest_feed("sales", series("2026-10-20", 14, sales=19573.98), "2026-10-20", "powerbi")
assert r["days"] == 14 and stored("sales_usd", "2026-10-20") == 19573.98
assert db.feed_status("sales")["status"] == "ok" and db.feed_status("sales")["source_system"] == "powerbi"
assert raises(db.ingest_feed, "search", series("2026-10-19", 7, clicks=600, impressions=500), "2026-10-19", "gsc")
db.ingest_feed("search", series("2026-10-19", 7, clicks=4957, impressions=526332), "2026-10-19", "gsc")
assert stored("organic_impressions", "2026-10-19") == 526332 and db.feed_status("search")["status"] == "ok"
db.ingest_feed("ai_traffic", series("2026-10-20", 7, sessions=0, key_events=3), "2026-10-20", "ga4")
assert stored("ai_referral_sessions", "2026-10-20") == 0 and stored("ai_key_events", "2026-10-20") == 3
db.CLOCK = lambda: datetime(2026, 10, 23, 7, 5)
assert db.feed_status("search")["status"] == "ok", "Search Console runs further behind: 4 days is still fresh"
db.CLOCK = lambda: datetime(2026, 10, 24, 7, 5)
assert db.feed_status("sales")["status"] == "stale" and db.feed_status("search")["status"] == "stale"
db.CLOCK = lambda: datetime(2026, 10, 22, 7, 5)
sp = {"feed": "sales", "rows": series("2026-10-20", 7, sales=0.1), "data_through": "2026-10-20",
      "totals": {"days": 7, "sales": 0.7}}
assert feeds.ingest_payload(sp)["days"] == 7, "decimal totals add up without float noise"

# ---- Organic search tables: raw Search Console numbers in, CTR / share / change worked out here
db.CLOCK = lambda: datetime(2026, 10, 22, 7, 5)
db.upsert_kpis([{"metric_key": "organic_clicks", "date": (date(2026, 9, 21) + timedelta(days=i)).isoformat(), "value": 5000}
                for i in range(30)])                                   # the site: 150,000 clicks in the window
q = [{"label": "simple nursing", "clicks": 9320, "impressions": 48680, "ly_clicks": 20280},
     {"label": "nanda nursing diagnosis list", "clicks": 306, "impressions": 4417, "ly_clicks": None}]
pg = [{"label": "https://simplenursing.com/", "clicks": 12134, "impressions": 119761, "ly_clicks": 27325},
      {"label": "https://simplenursing.com/ca/", "clicks": 2629, "impressions": 13842, "ly_clicks": 0}]
br = {"brand": {"clicks": 18045, "impressions": 84286, "ly_clicks": 33720},
      "nonbrand": {"clicks": 47231, "impressions": 5029309, "ly_clicks": 87839}}
r = db.ingest_search_tables("2026-09-21", "2026-10-20", q, pg, br)
assert r["queries"] == 2 and r["brand_share"] == 27.6
t = {x["table_key"]: x for x in db.get_breakdown("organic")["tables"]}
assert t["top_queries"]["as_of"] == "2026-10-20"
assert t["top_queries"]["rows"][0] == {"label": "simple nursing", "clicks": 9320, "impressions": 48680, "ctr": "19.1%", "change": -54.0}
assert t["top_queries"]["rows"][1]["change"] is None, "no clicks last year: no change, not -100% or +inf"
assert [x["label"] for x in t["top_pages"]["rows"]] == ["/", "/ca/"] and t["top_pages"]["rows"][1]["change"] is None
assert t["brand_split"]["rows"] == [{"label": "Brand", "clicks": 18045, "share": 27.6, "change": -46.5},
                                    {"label": "Non-brand", "clicks": 47231, "share": 72.4, "change": -46.2}]
st = db.feed_status("search")
bad = [
    ("2026-09-21", "2026-10-22", q, pg, br),                                            # today isn't finished
    ("2026-10-20", "2026-09-21", q, pg, br),                                            # backwards
    ("2026-01-01", "2026-10-20", q, pg, br),                                            # window too long
    ("2026-09-21", "2026-10-20", [], pg, br),
    ("2026-09-21", "2026-10-20", list(reversed(q)), pg, br),                            # not in order
    ("2026-09-21", "2026-10-20", [dict(q[0], clicks=60000)], pg, br),                   # more clicks than impressions
    ("2026-09-21", "2026-10-20", q + [dict(q[1])], pg, br),                             # repeated label
    ("2026-09-21", "2026-10-20", q, pg, {"brand": br["brand"]}),                        # no non-brand
    ("2026-09-21", "2026-10-20", q, pg, {"brand": dict(br["brand"], clicks=120000, impressions=900000),
                                         "nonbrand": br["nonbrand"]}),                  # more than the whole site
    ("2026-09-21", "2026-10-20", q, pg, {"brand": {"clicks": 5, "impressions": 9, "ly_clicks": 1},
                                         "nonbrand": {"clicks": 5, "impressions": 9, "ly_clicks": 1}}),  # top query > all
]
for args in bad:
    assert raises(db.ingest_search_tables, *args), args[:2]
assert db.get_breakdown("organic")["tables"][0]["rows"][0]["clicks"] == 9320, "a refused pull changes nothing"
assert db.feed_status("search")["last_error"].startswith("Search tables:"), "and it shows on Today"

# the morning pull's side: saved Search Console replies -> filters for last year -> tables
sd = os.path.join(tmp, "search")
os.makedirs(sd)
def reply(name, rows):
    with open(os.path.join(sd, name + ".json"), "w", encoding="utf-8") as f:
        json.dump({"_meta": {}, "data": {"rows": [{"keys": k, "clicks": c, "impressions": i, "ctr": 1, "position": 2}
                                                  for k, c, i in rows]}}, f)
reply("search_queries", [(["simple nursing"], 9320, 48680), (["nclex (practice) q's"], 351, 9105)])
reply("search_pages", [(["https://simplenursing.com/"], 12134, 119761), (["https://simplenursing.com/a-b/"], 10, 50)])
rx = feeds.search_regex(sd)
assert rx["queries"] == r"^(simple nursing|nclex \(practice\) q's)$", rx["queries"]
assert rx["pages"] == r"^(https://simplenursing\.com/|https://simplenursing\.com/a-b/)$", "no escaped hyphens or spaces (RE2)"
reply("search_queries_ly", [(["simple nursing"], 20280, 61755)])               # the other query had no clicks last year
reply("search_pages_ly", [(["https://simplenursing.com/a-b/"], 5, 40), (["https://simplenursing.com/"], 27325, 170111)])
reply("search_brand", [([], 18045, 84286)])
reply("search_brand_ly", [([], 33720, 108759)])
reply("search_nonbrand", [([], 47231, 5029309)])
reply("search_nonbrand_ly", [])                                               # no matching searches last year at all
r = feeds.ingest_search_tables(sd, "2026-09-21", "2026-10-20")
t = {x["table_key"]: x for x in db.get_breakdown("organic")["tables"]}
assert [x["change"] for x in t["top_queries"]["rows"]] == [-54.0, None]
assert [x["change"] for x in t["top_pages"]["rows"]] == [-55.6, 100.0], "last year's pages matched by address, any order"
assert t["brand_split"]["rows"][1]["change"] is None
os.remove(os.path.join(sd, "search_brand_ly.json"))
assert raises(feeds.ingest_search_tables, sd, "2026-09-21", "2026-10-20"), "a missing reply is refused"
assert "search_brand_ly.json is missing" in db.feed_status("search")["last_error"]
assert callable(mcp_server.ingest_search_tables)
assert cl.post("/api/search-tables", json={"start": "2026-09-21", "end": "2026-10-20", "queries": [], "pages": pg,
                                            "brand": br}).status_code == 400

# export carries the feed table
assert db.export_all()["data_feeds"][0]["feed"] == "trials"
print("feeds test passed")
