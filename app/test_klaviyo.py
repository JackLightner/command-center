"""Run: python app/test_klaviyo.py -- the Klaviyo pull against a fake Klaviyo: backfill, the feed and both tables,
unfinished days, errors (nothing written, feed error recorded), rate limits, the key, and the once-a-day schedule.
Throwaway DB; never touches the network."""
import io
import json
import os
import sys
import tempfile
import urllib.error
from datetime import date, datetime, timedelta

tmp = tempfile.mkdtemp()
os.environ["DASHBOARD_DB"] = os.path.join(tmp, "klaviyo.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import klaviyo  # noqa: E402
import seed  # noqa: E402

seed.main()
sleeps = []
klaviyo.SLEEP = sleeps.append
TODAY = date(2026, 10, 22)                       # the account's today
db.CLOCK = lambda: datetime(2026, 10, 22, 7, 5)
calls = []
broken = {"shape": False, "metrics": 1}


def stored(key, d):
    s = db.get_kpi_series(key, d, d)
    return s[0]["value"] if s else None


def fake(method, url, body=None):
    calls.append((method, url))
    if "/metrics" in url:
        m = [{"id": "MET1", "attributes": {"name": "Placed Order", "integration": {"name": "Shopify"}}},
             {"id": "MET9", "attributes": {"name": "Opened Email"}}]
        if broken["metrics"] == 2:
            m.append({"id": "MET2", "attributes": {"name": "Placed Order", "integration": {"name": "Other"}}})
        return {"data": m}
    if "/accounts" in url:
        return {"data": [{"attributes": {"timezone": "US/Central", "contact_information": {"organization_name": "Acme"}}}]}
    if "/flows" in url:
        return {"data": [{"id": "F1", "attributes": {"name": "Welcome series", "status": "live"}},
                         {"id": "F2", "attributes": {"name": "Referral prompt", "status": "draft"}},
                         {"id": "F3", "attributes": {"name": "Trial nurture", "status": "live"}}]}
    if "/campaigns" in url:
        if "'email'" not in url:
            return {"data": []}
        return {"data": [{"id": "C1", "attributes": {"name": "Semester kickoff", "send_time": "2026-10-14T15:00:00+00:00"}},
                         {"id": "C2", "attributes": {"name": "Weekly study tips", "send_time": "2026-10-01T15:00:00+00:00"}}]}
    a = body["data"]["attributes"]
    if url.endswith("/metric-aggregates"):
        assert body["data"]["type"] == "metric-aggregate" and a["metric_id"] == "MET1" and a["interval"] == "day"
        assert a["by"] == ["$attributed_message", "$attributed_flow"] and a["timezone"] == "US/Central"
        if broken["shape"]:
            return {"data": {"attributes": {"oops": 1}}}
        first = date.fromisoformat(a["filter"][0].split(",")[1][:10])
        end = date.fromisoformat(a["filter"][1].split(",")[1][:10])
        assert end <= TODAY, "today is never asked for"
        d = [(first + timedelta(days=i)).isoformat() + "T00:00:00+00:00" for i in range((end - first).days)]
        row = lambda m, f, v: {"dimensions": [m, f], "measurements": {"sum_value": [v] * len(d)}}
        if "page_cursor" not in a:                  # two pages: flows first
            return {"data": {"attributes": {"dates": d, "data": [row("M1", "F1", 40.0), row("M2", "F3", 60.0)]}},
                    "links": {"next": "https://a.klaviyo.com/api/metric-aggregates?page%5Bcursor%5D=abc"}}
        assert a["page_cursor"] == "abc"
        return {"data": {"attributes": {"dates": d, "data": [
            row("CM1", "", 100.0), row("CM2", None, 50.0), row("CM3", "None", 0.0), row("", "", 999.0)]}}, "links": {}}
    kind, mode = url.rstrip("/").split("/")[-1].replace("-reports", "").split("-")
    assert mode == "values" and body["data"]["type"] == f"{kind}-values-report" and a["conversion_metric_id"] == "MET1"
    if broken["shape"]:
        return {"data": {"attributes": {"oops": 1}}}
    cur = a["timeframe"]["start"][:10] == (TODAY - timedelta(days=30)).isoformat()
    g = lambda i, rev, n, o, c: {"groupings": {f"{kind}_id": i}, "statistics": {
        "conversion_value": rev, "recipients": n, "open_rate": o, "click_rate": c}}
    if kind == "flow":
        res = [g("F1", 2000 if cur else 1000, 1000, 0.62, 0.1), g("F3", 3000, 500, 0.58, 0.09)]
    else:
        res = [g("C1", 3000, 1000, 0.4, 0.04), g("C2", 1500, 500, 0.3, 0.02), g("C2", 0, 500, 0.5, 0.0)]
    return {"data": {"attributes": {"results": res}}}


real_http = klaviyo._http
klaviyo._http = fake
os.environ[klaviyo.KEY_VAR] = "pk_test_not_a_real_key"

# ---- first pull: a year of days, the feed, both tables
assert db.feed_status("klaviyo")["status"] == "never"
r = klaviyo.pull()
assert r["data_through"] == "2026-10-21" and r["days"] == klaviyo.BACKFILL_DAYS == 390, r  # 999 unattributed per day would show as 1249 below
assert stored("klaviyo_campaign_revenue", "2026-10-21") == 150 and stored("klaviyo_flow_revenue", "2026-10-21") == 100
assert stored("klaviyo_revenue", "2026-10-21") == 250 and stored("klaviyo_revenue", "2025-09-27") == 250
assert stored("klaviyo_revenue", "2026-10-22") is None, "today is not finished"
assert stored("klaviyo_revenue", "2025-09-26") is None
assert db.get_settings()["klaviyo_metric_id"] == "MET1" and db.feed_status("klaviyo")["status"] == "ok"
assert db.feed_status("klaviyo")["source_system"] == "klaviyo"
t = {x["table_key"]: x for x in db.get_breakdown("klaviyo")["tables"]}
fl, cp = t["flows"]["rows"], t["campaigns"]["rows"]
assert [x["label"] for x in fl] == ["Trial nurture", "Welcome series"], "Paused flow with no sends is left out; biggest first"
assert fl[0]["revenue"] == 3000 and fl[0]["change"] == 0.0 and fl[1]["change"] == 100.0
assert fl[1]["open_rate"] == "62.0%" and fl[1]["click_rate"] == "10.0%" and fl[0]["status"] == "Live" and fl[0]["recipients"] == 500
assert [x["label"] for x in cp] == ["Semester kickoff", "Weekly study tips"]
assert cp[1]["recipients"] == 1000 and cp[1]["open_rate"] == "40.0%" and cp[1]["click_rate"] == "1.0%", "messages of one campaign add up"
assert cp[0]["sent"] == "Oct 14" and cp[0]["revenue"] == 3000
reports = [u for m, u in calls if m == "POST"]
assert len(reports) == 11 and len(sleeps) >= 10, "4 revenue-by-day chunks of 2 pages, 3 reports, each spaced out"

# ---- later pulls re-send the recent days only
TODAY = date(2026, 10, 23)
db.CLOCK = lambda: datetime(2026, 10, 23, 7, 5)
calls.clear()
r = klaviyo.pull()
assert r["data_through"] == "2026-10-22" and r["days"] == 30 and stored("klaviyo_revenue", "2026-10-22") == 250
assert len([1 for m, u in calls if m == "POST"]) == 5

# ---- a report in an unknown shape: nothing written, the feed says why
TODAY = date(2026, 10, 24)
db.CLOCK = lambda: datetime(2026, 10, 24, 7, 5)
broken["shape"] = True
try:
    klaviyo.pull()
    raise SystemExit("an unknown report shape was accepted")
except klaviyo.KlaviyoError:
    pass
st = db.feed_status("klaviyo")
assert st["last_error"] and "shape" in st["last_error"] and st["data_through"] == "2026-10-22" and stored("klaviyo_revenue", "2026-10-23") is None
broken["shape"] = False

# ---- a revenue day that falls by half since the last pull is refused (the source changed)
old = fake


def halved(method, url, body=None):
    r = old(method, url, body)
    if url.endswith("/metric-aggregates"):
        for row in r["data"]["attributes"]["data"]:
            row["measurements"]["sum_value"] = [v / 10 for v in row["measurements"]["sum_value"]]
    return r


klaviyo._http = halved
try:
    klaviyo.pull()
    raise SystemExit("a collapsed pull was accepted")
except db.DashboardError:
    pass
assert stored("klaviyo_revenue", "2026-10-15") == 250
klaviyo._http = fake

# ---- two Placed Order metrics: refuses to guess
db.set_setting("klaviyo_metric_id", None)
broken["metrics"] = 2
try:
    klaviyo.metric_id()
    raise SystemExit("guessed between two metrics")
except klaviyo.KlaviyoError as e:
    assert "MET1" in str(e) and "MET2" in str(e) and "klaviyo_metric_id" in str(e)
broken["metrics"] = 1
assert klaviyo.metric_id() == "MET1"

# ---- the real HTTP layer: key header, a 429 waits and retries, a refusal never repeats the key
klaviyo._http = real_http
seen, script = [], []


def fake_open(req, timeout=0):
    seen.append(req)
    step = script.pop(0)
    if isinstance(step, urllib.error.HTTPError):
        raise step
    return io.BytesIO(json.dumps(step).encode())


klaviyo.urllib.request.urlopen = fake_open
err = lambda code, hdr=None: urllib.error.HTTPError("u", code, "x", hdr or {}, io.BytesIO(json.dumps(
    {"errors": [{"detail": "slow down"}]}).encode()))
del sleeps[:]
script[:] = [err(429, {"Retry-After": "7"}), {"data": [{"id": "A"}]}]
assert klaviyo._http("GET", klaviyo.API + "/flows/") == {"data": [{"id": "A"}]}
assert sleeps == [8] and len(seen) == 2
assert seen[0].get_header("User-agent").startswith("CommandCenter")
assert seen[0].get_header("Authorization") == "Klaviyo-API-Key pk_test_not_a_real_key" and seen[0].get_header("Revision") == klaviyo.REVISION
script[:] = [err(403)]
try:
    klaviyo._http("GET", klaviyo.API + "/flows/")
    raise SystemExit("403 accepted")
except klaviyo.KlaviyoError as e:
    assert "pk_test" not in str(e) and "403" in str(e) and "/api/flows/" in str(e)
script[:] = [err(400)]
try:
    klaviyo._http("GET", klaviyo.API + "/flows/")
except klaviyo.KlaviyoError as e:
    assert "400" in str(e) and "slow down" in str(e)
os.environ.pop(klaviyo.KEY_VAR)
try:
    klaviyo._http("GET", klaviyo.API + "/flows/")
    raise SystemExit("ran without a key")
except klaviyo.KlaviyoError as e:
    assert klaviyo.KEY_VAR in str(e)

# ---- the daily schedule: after the pull time, once a day, hourly retries, quiet without a key
klaviyo._http = fake
ran = []
klaviyo.pull = lambda: ran.append(db._now()) or {"ok": 1}
klaviyo.pull = lambda: ran.append(db._now()) or {"ok": 1}
assert klaviyo.run_if_due() == {"skipped": "no key"}
os.environ[klaviyo.KEY_VAR] = "pk_test_not_a_real_key"
db.CLOCK = lambda: datetime(2026, 10, 30, 5, 59)
assert klaviyo.run_if_due() == {"skipped": "not time yet"} and not ran
db.CLOCK = lambda: datetime(2026, 10, 30, 6, 0)
assert klaviyo.run_if_due() == {"ok": 1} and len(ran) == 1
db.ingest_feed("klaviyo", [{"date": (date(2026, 10, 29) - timedelta(days=i)).isoformat(), "flow_revenue": 1,
                            "campaign_revenue": 1, "revenue": 2} for i in range(7)], "2026-10-29", "klaviyo")
assert klaviyo.run_if_due() == {"skipped": "done today"}
db.set_setting("klaviyo_pull_time", "08:30")
db.CLOCK = lambda: datetime(2026, 10, 31, 8, 0)
assert klaviyo.run_if_due() == {"skipped": "not time yet"}, "the pull time is a setting"
db.CLOCK = lambda: datetime(2026, 10, 31, 8, 30)
assert klaviyo.run_if_due() == {"ok": 1} and len(ran) == 2
db.CLOCK = lambda: datetime(2026, 11, 1, 9, 0)
klaviyo.pull = lambda: (_ for _ in ()).throw(klaviyo.KlaviyoError("down"))
assert klaviyo.run_if_due() == {"error": "down"}, "a failed pull never raises out of the poller"
db.record_feed_error("klaviyo", "down", "klaviyo")
db.CLOCK = lambda: datetime(2026, 11, 1, 9, 30)
assert klaviyo.run_if_due() == {"skipped": "tried less than an hour ago"}
db.CLOCK = lambda: datetime(2026, 11, 1, 10, 1)
assert klaviyo.run_if_due() == {"error": "down"}, "retried an hour later"
try:
    db.set_setting("klaviyo_pull_time", "6am")
    raise SystemExit("a bad time was accepted")
except db.DashboardError:
    pass
try:
    db.set_setting("klaviyo_metric_id", "bad id!")
    raise SystemExit("a bad id was accepted")
except db.DashboardError:
    pass
print("klaviyo ok")
