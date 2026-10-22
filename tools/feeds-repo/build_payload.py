"""Turn the saved Power BI query's result into trials.json, or record why it couldn't.

The morning routine runs queries/trials.dax, saves the one result row unchanged as
incoming/trials_result.json, then runs:

    python build_payload.py --result incoming/trials_result.json --refreshed 2026-10-22T00:09:04Z
    python build_payload.py --error "Power BI dataset has not refreshed since 2026-10-20T00:09Z"

--out DIR writes the files there instead of next to this script (the morning pull on Jack's PC uses
data/local-pull, then `python app/feeds.py ingest-dir data/local-pull`).

The first writes trials.json (and exits 0) only when the copy is complete and sane; otherwise it writes
trials.error.json and exits 1. The dashboard on Jack's PC pulls this repository, checks everything again
and stores the numbers; the newer of trials.json / trials.error.json is what it shows. Standard library only.
"""
import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = HERE                                              # --out changes where trials.json / trials.error.json go
MIN_DAYS = 7


def now_utc():
    # microseconds, so a failure written right after a good pull still sorts after it ("newer file wins")
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def today_eastern():
    try:
        from zoneinfo import ZoneInfo
        return datetime.now(ZoneInfo("America/New_York")).date()
    except Exception:                                   # no tz database: Eastern is UTC-4/-5; -5 is the safe side
        return (datetime.now(timezone.utc) - timedelta(hours=5)).date()


def write(name, obj):
    os.makedirs(OUT, exist_ok=True)
    path = os.path.join(OUT, name)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1)
        f.write("\n")
    return path


def fail(msg):
    write("trials.error.json", {"feed": "trials", "source_system": "powerbi", "generated_at": now_utc(), "error": msg})
    print(f"FAILED: {msg}", file=sys.stderr)
    sys.exit(1)


def field(row, name):
    """The query row as the Power BI tool returns it: keys like "[csv]" (brackets optional)."""
    for k in (name, f"[{name}]"):
        if k in row:
            return row[k]
    raise ValueError(f"the result has no '{name}' column")


def build(row, refreshed, today=None):
    """Checks the copied row and returns the trials.json payload. Raises ValueError on anything off."""
    if isinstance(row, dict) and "results" in row:      # the whole tool response was saved: dig out the row
        row = row["results"][0]["tables"][0]["rows"][0]
    if isinstance(row, list):
        row = row[0]
    through = str(field(row, "data_through"))
    date.fromisoformat(through)
    if through >= (today or today_eastern()).isoformat():
        raise ValueError(f"data_through {through} is not a finished day")
    rows = []
    for part in str(field(row, "csv")).split(";"):
        bits = part.strip().split(",")
        if len(bits) != 3:
            raise ValueError(f"bad csv entry '{part}'")
        d, t, p = bits
        date.fromisoformat(d)
        rows.append({"date": d, "trials": int(t), "paid_30d": int(p)})
    totals = {"days": int(field(row, "days")), "trials": int(field(row, "trials")), "paid_30d": int(field(row, "paid_30d"))}
    if len(rows) != totals["days"]:
        raise ValueError(f"{len(rows)} days copied, the query counted {totals['days']}")
    for f in ("trials", "paid_30d"):
        got = sum(r[f] for r in rows)
        if got != totals[f]:
            raise ValueError(f"{f} adds up to {got}, the query's total is {totals[f]}: the copy is wrong")
    dates = [r["date"] for r in rows]
    if dates != sorted(set(dates)) or len(rows) < MIN_DAYS:
        raise ValueError("days are out of order, repeated, or fewer than 7")
    if dates[-1] != through:
        raise ValueError(f"newest day is {dates[-1]} but data_through is {through}")
    if (date.fromisoformat(through) - date.fromisoformat(dates[0])).days + 1 != len(rows):
        raise ValueError("a day is missing (a day with no trials at all means the model is broken)")
    for r in rows:
        if r["trials"] <= 0 or not 0 <= r["paid_30d"] <= r["trials"]:
            raise ValueError(f"{r['date']}: {r['trials']} trials, {r['paid_30d']} paid makes no sense")
    return {"feed": "trials", "source_system": "powerbi", "generated_at": now_utc(),
            "source_refreshed_at": refreshed, "data_through": through, "rows": rows, "totals": totals}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--result", help="the saved query result (JSON)")
    ap.add_argument("--refreshed", help="when the Power BI dataset last refreshed successfully (ISO time)")
    ap.add_argument("--error", help="record that the pull failed, with this reason")
    ap.add_argument("--out", help="folder for trials.json / trials.error.json (default: next to this script)")
    a = ap.parse_args(argv)
    global OUT
    OUT = os.path.abspath(a.out) if a.out else HERE
    if a.error:
        fail(a.error)
    if not a.result:
        fail("build_payload.py ran without --result or --error")
    try:
        with open(a.result, encoding="utf-8-sig") as f:
            payload = build(json.load(f), a.refreshed)
    except (OSError, ValueError, KeyError, IndexError, TypeError) as e:
        fail(f"the query result didn't check out: {e}")
    write("trials.json", payload)
    print(f"ok: {len(payload['rows'])} days through {payload['data_through']}, "
          f"{payload['totals']['trials']} trials, {payload['totals']['paid_30d']} paid within 30 days")


if __name__ == "__main__":
    main()
