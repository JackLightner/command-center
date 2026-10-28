"""Pulls attributed revenue from Klaviyo's REST API into the `klaviyo` feed and the Reporting (Klaviyo) tables.

Read-only: it only POSTs to the reports endpoints (which are queries) and GETs lists. The key is the environment variable
KLAVIYO_API_KEY (a read-only private key: campaigns, flows, metrics); it is never stored or printed. No SQL here: every
check and write is in db.py (db.ingest_feed, db.replace_breakdown).

    python app/klaviyo.py check          is the key set and accepted, is the revenue metric found (writes nothing)
    python app/klaviyo.py pull           pull now (a first pull goes back BACKFILL_DAYS; later ones re-pull the last 30)
    python app/klaviyo.py pull --backfill   go back BACKFILL_DAYS again (to extend the history); safe to repeat

What it pulls (revenue is the "Placed Order" metric of the store, set once as klaviyo_metric_id):
  - daily revenue for flows and for campaigns (the feed: flow_revenue, campaign_revenue, revenue = both) from the metric
    aggregates API, split by the flow / message each order is attributed to (the reports API has no daily campaign view),
  - the last 30 days per flow (with the 30 days before, for the change) and per campaign from the reports API, for the tables.
The reports API allows only 2 calls a minute, so those calls are spaced REPORT_GAP seconds apart; a full pull takes a
couple of minutes and runs in the app's background. Klaviyo keeps crediting orders to a send for days afterwards, so the
recent days are re-sent every time (db.ingest_feed replaces days; a settled day may not halve). Days are counted in the
account's time zone and today is never sent. The daily figures use the aggregates' attribution, so they can differ a little
from the totals in Klaviyo's own reports.
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

API = "https://a.klaviyo.com/api"
REVISION = "2025-07-15"          # pinned: Klaviyo changes field names between revisions
KEY_VAR = "KLAVIYO_API_KEY"
REVENUE_METRIC = "Placed Order"
BACKFILL_DAYS = 760              # first pull: two years, so every period's same-weekday comparison with last year is there
RECENT_DAYS = 30
REPORT_GAP = 31                  # seconds between report calls (the limit is about 2 a minute)
TIMEOUT = 60
RETRIES = 3
POLL_SECONDS = 5 * 60
TABLE_FLOWS, TABLE_CAMPAIGNS = 12, 10

SLEEP = time.sleep               # tests replace this
_LOCK = threading.Lock()         # one pull at a time
_last_report = [0.0]


class KlaviyoError(Exception):
    pass


def _err(msg):
    print(f"[klaviyo] {msg}", file=sys.stderr, flush=True)    # logs/server.log


# ------------------------------------------------------------------------------------------- HTTP

def _detail(e):
    try:
        errs = json.loads(e.read().decode("utf-8")).get("errors") or []
        return " ".join(str(x.get("detail") or x.get("title") or "") for x in errs)[:300] or e.reason
    except Exception:
        return str(e.reason)


def _http(method, url, body=None):
    key = os.environ.get(KEY_VAR, "").strip()
    if not key:
        raise KlaviyoError(f"{KEY_VAR} is not set (set it as a Windows user environment variable and restart the app)")
    headers = {"Authorization": f"Klaviyo-API-Key {key}", "revision": REVISION, "accept": "application/vnd.api+json",
               "user-agent": "CommandCenter/1.0 (personal dashboard)"}
    where = urllib.parse.urlsplit(url).path            # named in errors so a failing call is easy to find (never the key)
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["content-type"] = "application/vnd.api+json"
    for attempt in range(RETRIES + 1):
        req = urllib.request.Request(url, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
                return json.loads(r.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as e:
            if e.code == 401:
                raise KlaviyoError(f"Klaviyo answered 401 on {where}: {_detail(e)} (the key may be incomplete, deleted or a public key)")
            if e.code == 403:
                raise KlaviyoError(f"Klaviyo answered 403 on {where}: {_detail(e)} (the key needs read access to "
                                   "campaigns, flows and metrics)")
            if e.code == 429 and attempt < RETRIES:
                try:
                    wait = int(e.headers.get("Retry-After", ""))
                except (TypeError, ValueError):
                    wait = 60
                SLEEP(min(wait, 300) + 1)
                continue
            if e.code >= 500 and attempt < RETRIES:
                SLEEP(10 * (attempt + 1))
                continue
            raise KlaviyoError(f"Klaviyo answered {e.code} on {where}: {_detail(e)}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if attempt < RETRIES:
                SLEEP(10 * (attempt + 1))
                continue
            raise KlaviyoError(f"could not reach Klaviyo: {getattr(e, 'reason', e)}")
        except ValueError:
            raise KlaviyoError("Klaviyo sent a reply that is not JSON")
    raise KlaviyoError("Klaviyo did not answer")


def _paged(url):
    """Every item of a list endpoint, following the next-page links."""
    out, seen = [], 0
    while url and seen < 50:
        r = _http("GET", url)
        out += r.get("data") or []
        url = (r.get("links") or {}).get("next")
        seen += 1
    return out


def _report(kind, mode, attrs):
    """One report call (kind campaign|flow, mode values|series), spaced from the one before."""
    wait = REPORT_GAP - (time.monotonic() - _last_report[0])
    if wait > 0:
        SLEEP(wait)
    try:
        r = _http("POST", f"{API}/{kind}-{mode}-reports",
                  {"data": {"type": f"{kind}-{mode}-report", "attributes": attrs}})
    finally:
        _last_report[0] = time.monotonic()
    a = (r.get("data") or {}).get("attributes")
    if not isinstance(a, dict) or not isinstance(a.get("results"), list):
        raise KlaviyoError(f"the {kind} {mode} report came back in a shape this app does not know")
    return a


# --------------------------------------------------------------------------------------- the metric

def metric_id():
    """Klaviyo's id for the revenue metric: the saved setting, else looked up once and saved."""
    saved = db.get_settings().get("klaviyo_metric_id")
    if saved:
        return saved
    found = [m for m in _paged(f"{API}/metrics/") if (m.get("attributes") or {}).get("name") == REVENUE_METRIC]
    if not found:
        raise KlaviyoError(f"no '{REVENUE_METRIC}' metric in Klaviyo; set klaviyo_metric_id to the metric to count as revenue")
    if len(found) > 1:
        opts = ", ".join(f"{m['id']} ({((m['attributes'].get('integration') or {}).get('name') or 'no integration')})"
                         for m in found)
        raise KlaviyoError(f"more than one '{REVENUE_METRIC}' metric: {opts}; set klaviyo_metric_id to the right one")
    db.set_setting("klaviyo_metric_id", found[0]["id"])
    return found[0]["id"]


# ----------------------------------------------------------------------------------------- daily revenue
# The reports API has no daily campaign breakdown, so the daily figures come from the metric aggregates API: revenue
# (sum_value of the revenue metric) by day, split by the message and the flow each order is attributed to. An order
# attributed to a flow is flow revenue; attributed to a message but no flow, campaign revenue; attributed to neither
# (a plain site order) is not Klaviyo's and is left out.

AGG_GAP = 0.5                    # seconds between aggregate calls (the limit is 3 a second, 60 a minute)
AGG_CHUNK = 120                  # days per query
_NONE = ("", "none", "null", "(none)", "nan")


def _has(x):
    return str(x if x is not None else "").strip().lower() not in _NONE


def account_timezone():
    """The account's time zone name (days are counted in it); UTC if the key cannot read the account."""
    try:
        a = ((_http("GET", f"{API}/accounts").get("data") or [{}])[0].get("attributes") or {})
        return a.get("timezone") or "UTC"
    except KlaviyoError:
        return "UTC"


def _aggregate(mid, tz, first, end):
    """Revenue by day for [first, end) (dates): {"flow": {date: $}, "campaign": {date: $}}, every page of the answer."""
    out = {"flow": {}, "campaign": {}}
    attrs = {"metric_id": mid, "measurements": ["sum_value"], "interval": "day", "timezone": tz, "page_size": 500,
             "by": ["$attributed_message", "$attributed_flow"],
             "filter": [f"greater-or-equal(datetime,{first.isoformat()}T00:00:00)",
                        f"less-than(datetime,{end.isoformat()}T00:00:00)"]}
    for _ in range(100):
        SLEEP(AGG_GAP)
        r = _http("POST", f"{API}/metric-aggregates", {"data": {"type": "metric-aggregate", "attributes": attrs}})
        a = (r.get("data") or {}).get("attributes")
        if not isinstance(a, dict) or not isinstance(a.get("dates"), list) or not isinstance(a.get("data"), list):
            raise KlaviyoError("the revenue-by-day query came back in a shape this app does not know")
        days = [datetime.fromisoformat(str(t)).date().isoformat() for t in a["dates"]]
        for row in a["data"]:
            dims, vals = row.get("dimensions") or [], (row.get("measurements") or {}).get("sum_value") or []
            if len(dims) != 2 or len(vals) != len(days):
                raise KlaviyoError(f"a revenue row has {len(dims)} labels and {len(vals)} values for {len(days)} days")
            kind = "flow" if _has(dims[1]) else "campaign" if _has(dims[0]) else None
            if kind:
                for d, v in zip(days, vals):
                    out[kind][d] = out[kind].get(d, 0.0) + float(v or 0)
        nxt = (r.get("links") or {}).get("next")
        cur = None
        if nxt:
            q = urllib.parse.parse_qs(urllib.parse.urlsplit(nxt).query)
            cur = (q.get("page[cursor]") or q.get("page_cursor") or [None])[0]
        if not cur:
            return out
        attrs = dict(attrs, page_cursor=cur)
    raise KlaviyoError("the revenue-by-day query has too many pages")


def pull_days(mid, backfill, tz):
    """The feed's rows: [{date, flow_revenue, campaign_revenue, revenue}] for every finished day (today is not)."""
    end = date.fromisoformat(db._today())
    start = end - timedelta(days=BACKFILL_DAYS if backfill else RECENT_DAYS)
    by = {"flow": {}, "campaign": {}}
    a = start
    while a < end:
        b = min(a + timedelta(days=AGG_CHUNK), end)
        got = _aggregate(mid, tz, a, b)
        for k in by:
            by[k].update(got[k])
        a = b
    rows, d = [], start
    while d < end:
        c, f = by["campaign"].get(d.isoformat(), 0.0), by["flow"].get(d.isoformat(), 0.0)
        rows.append({"date": d.isoformat(), "campaign_revenue": round(c, 2), "flow_revenue": round(f, 2),
                     "revenue": round(c + f, 2)})
        d += timedelta(days=1)
    return rows


# ------------------------------------------------------------------------------------------ tables

def _pct(x):
    return "—" if x is None else f"{float(x) * 100:.1f}%"


def _day(s):
    try:
        d = datetime.fromisoformat(str(s))
        return d.strftime("%b ") + str(d.day)
    except (TypeError, ValueError):
        return "—"


def _values(kind, mid, timeframe):
    """Per campaign / flow id: revenue, recipients, and open / click rates weighted by recipients."""
    a = _report(kind, "values", {"timeframe": timeframe, "conversion_metric_id": mid,
                                 "statistics": ["conversion_value", "recipients", "open_rate", "click_rate"]})
    out = {}
    for res in a["results"]:
        g, s = res.get("groupings") or {}, res.get("statistics") or {}
        k = g.get(f"{kind}_id")
        if not k:
            continue
        n = float(s.get("recipients") or 0)
        o = out.setdefault(k, {"revenue": 0.0, "recipients": 0.0, "opens": 0.0, "clicks": 0.0})
        o["revenue"] += float(s.get("conversion_value") or 0)
        o["recipients"] += n
        o["opens"] += float(s.get("open_rate") or 0) * n
        o["clicks"] += float(s.get("click_rate") or 0) * n
    for o in out.values():
        n = o["recipients"]
        o["open_rate"], o["click_rate"] = (o["opens"] / n, o["clicks"] / n) if n else (None, None)
    return out


def _frame(first, end):
    return {"start": f"{first.isoformat()}T00:00:00", "end": f"{end.isoformat()}T00:00:00"}   # the company's time zone


def tables(mid, as_of):
    """Rewrite the Flows and Campaigns tables from the 30 days up to as_of (flows are compared with the 30 before)."""
    end = date.fromisoformat(as_of) + timedelta(days=1)
    start = end - timedelta(days=RECENT_DAYS)
    flows_now = _values("flow", mid, _frame(start, end))
    flows_before = _values("flow", mid, _frame(start - timedelta(days=RECENT_DAYS), start))
    camps_now = _values("campaign", mid, _frame(start, end))
    flow_info = {f["id"]: f.get("attributes") or {} for f in _paged(f"{API}/flows/")}
    camp_info = {}
    for ch in ("email", "sms"):
        for c in _paged(f"{API}/campaigns/?filter=equals(messages.channel,'{ch}')"):
            camp_info[c["id"]] = c.get("attributes") or {}

    flows = []
    for fid in set(flows_now) | set(flow_info):
        v = flows_now.get(fid) or {"revenue": 0.0, "recipients": 0.0, "open_rate": None, "click_rate": None}
        info = flow_info.get(fid, {})
        live = info.get("status") == "live"
        if not (live or v["revenue"] or v["recipients"]):
            continue
        before = (flows_before.get(fid) or {}).get("revenue") or 0.0
        flows.append({"label": info.get("name") or "(unnamed flow)", "status": "Live" if live else "Paused",
                      "recipients": int(v["recipients"]), "open_rate": _pct(v["open_rate"]),
                      "click_rate": _pct(v["click_rate"]), "revenue": int(round(v["revenue"])),
                      "change": round((v["revenue"] - before) / before * 100, 1) if before else None})
    flows.sort(key=lambda r: (-r["revenue"], -r["recipients"], r["label"]))

    camps = []
    for cid, v in camps_now.items():
        if not v["recipients"]:
            continue
        info = camp_info.get(cid, {})
        camps.append({"label": info.get("name") or "(unnamed campaign)",
                      "sent": _day(info.get("send_time") or info.get("scheduled_at")),
                      "recipients": int(v["recipients"]), "open_rate": _pct(v["open_rate"]),
                      "click_rate": _pct(v["click_rate"]), "revenue": int(round(v["revenue"]))})
    camps.sort(key=lambda r: (-r["revenue"], r["label"]))
    db.replace_breakdown("klaviyo", "flows", as_of, flows[:TABLE_FLOWS])
    db.replace_breakdown("klaviyo", "campaigns", as_of, camps[:TABLE_CAMPAIGNS])
    return {"flows": min(len(flows), TABLE_FLOWS), "campaigns": min(len(camps), TABLE_CAMPAIGNS)}


# ------------------------------------------------------------------------------------------ the pull

def pull(backfill=False):
    """One full pull: the feed first (so a failing table call cannot lose the numbers), then the tables.
    Failures are recorded as the feed's error and raised."""
    try:
        mid = metric_id()
        backfill = backfill or db.feed_status("klaviyo")["data_through"] is None
        rows = pull_days(mid, backfill, account_timezone())
    except KlaviyoError as e:
        db.record_feed_error("klaviyo", str(e), "klaviyo")
        raise
    result = db.ingest_feed("klaviyo", rows, rows[-1]["date"], "klaviyo")     # a refusal records itself
    try:
        result["tables"] = tables(mid, rows[-1]["date"])
    except (KlaviyoError, db.DashboardError) as e:
        db.record_feed_error("klaviyo", f"Klaviyo tables: {e}", "klaviyo")
        raise
    return result


def run_if_due():
    """Pull once a day, after the pull time, retrying hourly after a failure. Never raises. Called by the poller."""
    try:
        if not os.environ.get(KEY_VAR, "").strip():
            return {"skipped": "no key"}                 # not set up yet: sample data stays, no warning
        now = db._nowdt()
        hh, mm = map(int, db.klaviyo_pull_time().split(":"))
        if now < now.replace(hour=hh, minute=mm, second=0, microsecond=0):
            return {"skipped": "not time yet"}
        st = db.feed_status("klaviyo")
        today = now.date().isoformat()
        if (st["last_success_at"] or "")[:10] == today:
            return {"skipped": "done today"}
        tried = st["last_attempt_at"]
        if tried and tried[:10] == today and now - datetime.strptime(tried, "%Y-%m-%d %H:%M:%S") < timedelta(hours=1):
            return {"skipped": "tried less than an hour ago"}
        if not _LOCK.acquire(blocking=False):
            return {"skipped": "already running"}
        try:
            return pull()
        finally:
            _LOCK.release()
    except Exception as e:                               # the poller must survive anything
        _err(f"pull failed: {e}")
        return {"error": str(e)}


def pull_in_background():
    """Start a pull now (the API's pull-now route). False when one is already running."""
    if _LOCK.locked():
        return False

    def run():
        if not _LOCK.acquire(blocking=False):
            return
        try:
            pull()
        except Exception as e:
            _err(f"pull failed: {e}")
        finally:
            _LOCK.release()
    threading.Thread(target=run, name="klaviyo-pull", daemon=True).start()
    return True


def start_poller(interval=POLL_SECONDS):
    def run():
        while True:
            run_if_due()
            time.sleep(interval)
    t = threading.Thread(target=run, name="klaviyo", daemon=True)
    t.start()
    return t


def check():
    """Key set and accepted, revenue metric found. Writes nothing but the saved metric id."""
    mid = metric_id()
    out = {"key": "accepted", "revenue_metric": mid}
    try:                                    # nice to have; a key without account access still works for the pull
        a = ((_http("GET", f"{API}/accounts").get("data") or [{}])[0].get("attributes") or {})
        out.update(account=(a.get("contact_information") or {}).get("organization_name"), timezone=a.get("timezone"))
    except KlaviyoError as e:
        out["account"] = f"not readable with this key ({e})"
    return out


if __name__ == "__main__":
    db.init_db()
    try:
        if len(sys.argv) == 2 and sys.argv[1] == "check":
            print(json.dumps(check(), indent=2))
        elif len(sys.argv) in (2, 3) and sys.argv[1] == "pull" and sys.argv[2:] in ([], ["--backfill"]):
            with _LOCK:
                print(json.dumps(pull(backfill=len(sys.argv) == 3), indent=2))
        else:
            sys.exit(__doc__)
    except (KlaviyoError, db.DashboardError) as e:
        sys.exit(f"FAILED: {e}")
