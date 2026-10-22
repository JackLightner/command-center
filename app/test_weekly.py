"""Run: python app/test_weekly.py -- the server-side weekly email (weekly.py) matches the browser version byte for byte.

app/fixtures/weekly_golden.json was captured from web/live.js `buildMail` (before it moved to the server) for every
fixture in weekly_facts.json, each length, all sections on, all off, and each one off. If you change the email on
purpose, regenerate the golden file from weekly.build and say so in the commit.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import weekly  # noqa: E402

FIX = os.path.join(HERE, "fixtures")
facts = json.load(open(os.path.join(FIX, "weekly_facts.json"), encoding="utf-8"))
golden = json.load(open(os.path.join(FIX, "weekly_golden.json"), encoding="utf-8"))

# the loop names and months are the mockup's own
assert golden["loops"] == weekly.LOOP_NAMES, golden["loops"]
assert tuple(golden["mon"]) == weekly.MON

bad = []
for c in golden["cases"]:
    got = weekly.build(json.loads(json.dumps(facts[c["fixture"]])), c["opt"])
    if got != c["html"]:
        i = next((k for k in range(min(len(got), len(c["html"]))) if got[k] != c["html"][k]), min(len(got), len(c["html"])))
        bad.append(f"{c['fixture']} {c['opt']}: differs at {i}\n  want ...{c['html'][max(0, i - 60):i + 60]!r}\n  got  ...{got[max(0, i - 60):i + 60]!r}")
assert not bad, "\n".join(bad)
assert len(golden["cases"]) == 33

# number formatting edges, the browser's way
m = lambda fmt, kind="pct": {"fmt": fmt, "delta_kind": kind}  # noqa: E731
assert weekly.fmt_val(m("pct"), 28.65) == "28.6%" and weekly.fmt_val(m("pct"), 2.25) == "2.3%"
assert weekly.fmt_val(m("int"), -2.5) == "-2" and weekly.fmt_val(m("int"), 1234567.5) == "1,234,568"
assert weekly.fmt_val(m("usd"), 999.5) == "$1,000" and weekly.fmt_val(m("usd"), 1000) == "$1.0k"
assert weekly.fmt_val(m("k"), None) == "—" and weekly.fmt_val(m("score"), 72.5) == "73"
assert weekly.fmt_delta({"delta": -1.25, "delta_kind": "pt"}) == "−1.3 pt" and weekly.fmt_delta({"delta": 0}) == "+0.0%"

# links: http(s) only, escaped
assert weekly.mail_links({"attachments": [{"title": "a<b", "url": "https://x.com/?a=1&b=2"}, {"title": "no", "url": "data:x"}]}) == \
    ' Links: <a href="https://x.com/?a=1&amp;b=2">a&lt;b</a>'

# section counts beside the Included checkboxes
c = weekly.counts(facts["full"])
assert c == {"Finished tasks": 9, "KPI snapshot": 15, "Tests": 6, "Next week's priorities": 3, "Wrap-up notes": 2, "Campaigns": 4}, c
assert weekly.counts(facts["trials_only"])["Campaigns"] == 0

assert weekly.subject("2026-10-12") == "Growth update: week of Oct 12, and priorities for Oct 19"
assert weekly.subject("2026-12-28 08:00:00") == "Growth update: week of Dec 28, and priorities for Jan 4"
print("test_weekly: all passed")
