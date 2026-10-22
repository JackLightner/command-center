"""Picks up feed files that a fetcher left in the drop folder and hands them to db.ingest_feed.

The drop folder (data/feeds, or DASHBOARD_FEEDS_DIR) is a clone of the private feeds repository that the
Claude routine pushes to every morning. Each feed has two files there:
  <feed>.json        the newest good pull: {feed, source_system, generated_at, source_refreshed_at,
                     data_through, rows: [{date, ...}], totals: {days, <field>: sum, ...}}
  <feed>.error.json  the newest failed run: {feed, generated_at, error}
Only the newer of the two counts. No SQL here: every check and write is in db.py. Later a Redshift query
can write the same <feed>.json (or call db.ingest_feed directly) and nothing else changes.

    python app/feeds.py sync            pull the folder and ingest what's new
    python app/feeds.py ingest FILE     ingest one payload file (backfill, testing)
    python app/feeds.py ingest-dir DIR  ingest what's new in another folder (the morning pull on this PC)
"""
import json
import os
import subprocess
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

FEEDS_DIR = os.environ.get("DASHBOARD_FEEDS_DIR",
                           os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data", "feeds"))
POLL_SECONDS = 15 * 60


def _err(msg):
    print(f"[feeds] {msg}", file=sys.stderr, flush=True)    # logs/server.log


def check_totals(p):
    """The fetcher copies the query's own totals next to the rows; if they disagree, rows were lost or
    changed on the way, so nothing is written."""
    spec = db.FEEDS.get(p.get("feed"))
    rows, totals = p.get("rows"), p.get("totals")
    if not spec or not isinstance(rows, list) or not isinstance(totals, dict):
        raise db.DashboardError("payload needs feed, rows and totals")
    if totals.get("days") != len(rows):
        raise db.DashboardError(f"totals say {totals.get('days')} days but {len(rows)} rows arrived")
    for f in spec["fields"]:
        try:
            got = round(sum(float(r.get(f)) for r in rows), spec.get("decimals", 0))
            want = float(totals.get(f))
        except (TypeError, ValueError):
            raise db.DashboardError(f"a row or the totals have a missing or non-numeric {f}")
        if abs(got - want) > 0.005:
            raise db.DashboardError(f"{f} adds up to {got}, but the source's total is {totals.get(f)}")


def ingest_payload(p):
    """One good-pull payload -> db.ingest_feed. A totals mismatch is recorded as the feed's error."""
    feed = p.get("feed")
    try:
        check_totals(p)
    except db.DashboardError as e:
        if feed in db.FEEDS:
            db.record_feed_error(feed, str(e), p.get("source_system") if p.get("source_system") in db.FEED_SYSTEMS else None)
        raise
    return db.ingest_feed(feed, p["rows"], p.get("data_through"), p.get("source_system", "powerbi"),
                          p.get("source_refreshed_at"), p.get("generated_at"))


def _read(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8-sig") as f:
        return json.load(f)


def ingest_dir(folder=None):
    """Ingest what's new for every feed in the folder. Never raises: problems land in the feed's status."""
    folder = folder or FEEDS_DIR
    out = {}
    for feed in db.FEEDS:
        try:
            good = _read(os.path.join(folder, f"{feed}.json"))
            bad = _read(os.path.join(folder, f"{feed}.error.json"))
        except (OSError, ValueError) as e:
            out[feed] = {"error": f"unreadable feed file: {e}"}
            db.record_feed_error(feed, out[feed]["error"])
            continue
        status = db.feed_status(feed)
        if bad and (not good or str(bad.get("generated_at", "")) > str(good.get("generated_at", ""))):
            msg = f"{bad.get('error') or 'the fetch failed'} (run {bad.get('generated_at', '?')})"
            if status["last_error"] != msg:
                db.record_feed_error(feed, msg, bad.get("source_system") if bad.get("source_system") in db.FEED_SYSTEMS else None)
            out[feed] = {"error": msg}
            continue
        if not good:
            out[feed] = {"skipped": True, "reason": "no file yet"}
            continue
        try:
            out[feed] = ingest_payload(good)
        except db.DashboardError as e:
            out[feed] = {"error": str(e)}
    return out


def pull(folder=None):
    """git pull the drop folder when it is a clone. Returns None, or what went wrong."""
    folder = folder or FEEDS_DIR
    if not os.path.isdir(os.path.join(folder, ".git")):
        return None if os.path.isdir(folder) else f"no feeds folder at {os.path.abspath(folder)}"
    try:
        r = subprocess.run(["git", "-C", folder, "pull", "--ff-only", "--quiet"], capture_output=True,
                           text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"git pull failed: {e}"
    return None if r.returncode == 0 else f"git pull failed: {(r.stderr or r.stdout).strip()[:300]}"


def sync(folder=None):
    problem = pull(folder)
    if problem:
        _err(problem)                # the files already there are still read; a long outage shows as stale
    return {"pull_error": problem, "feeds": ingest_dir(folder)}


def start_poller(interval=POLL_SECONDS):
    """Background thread for the API server: sync now, then every `interval` seconds."""
    def run():
        while True:
            try:
                res = sync()
                for feed, r in res["feeds"].items():
                    if r.get("error"):
                        _err(f"{feed}: {r['error']}")
            except Exception as e:                                  # keep polling whatever happens
                _err(f"sync crashed: {e!r}")
            time.sleep(interval)
    t = threading.Thread(target=run, name="feeds", daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    db.init_db()
    if len(sys.argv) == 2 and sys.argv[1] == "sync":
        print(json.dumps(sync(), indent=2))
    elif len(sys.argv) == 3 and sys.argv[1] == "ingest-dir":
        print(json.dumps(ingest_dir(sys.argv[2]), indent=2))
    elif len(sys.argv) == 3 and sys.argv[1] == "ingest":
        print(json.dumps(ingest_payload(_read(sys.argv[2])), indent=2))
    else:
        sys.exit(__doc__)
