"""CHANGELOG.md -> release list. Pure: no SQL, no clock (the caller passes `today` to check dates).

Format (see the top of CHANGELOG.md):
    ## 0.12.0 — 2026-10-21 — Notebook — milestone
    Optional one-sentence summary.
    ### Added
    - a change
A date starting with `~` is approximate. Releases are newest first.
"""
import os
import re

PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "CHANGELOG.md")
KINDS = ("Added", "Changed", "Fixed", "Removed")
_HEAD = re.compile(r"^## (\d+)\.(\d+)\.(\d+) — (~?)(\d{4}-\d{2}-\d{2}) — (.+?)( — milestone)?\s*$")


class ChangelogError(ValueError):
    pass


def parse(text, today=None):
    """Releases newest first: {version, date, approx, title, milestone, summary, sections: [{kind, items}]}.
    Raises ChangelogError (with the line number) on anything that doesn't follow the format, so a typo
    fails the tests instead of quietly dropping a release. `today` (YYYY-MM-DD) refuses future dates."""
    out, cur, sec, prev = [], None, None, None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.rstrip()
        if line.startswith("## "):
            m = _HEAD.match(line)
            if not m:
                raise ChangelogError(f"line {n}: expected '## 1.2.3 — YYYY-MM-DD — Title', got {line!r}")
            ver = tuple(int(x) for x in m.group(1, 2, 3))
            day = m.group(5)
            if prev and ver >= prev["v"]:
                raise ChangelogError(f"line {n}: {_fmt(ver)} must be lower than {_fmt(prev['v'])} above it")
            if prev and day > prev["date"]:
                raise ChangelogError(f"line {n}: {day} is later than {prev['date']} above it")
            if today and day > today:
                raise ChangelogError(f"line {n}: {day} is in the future")
            cur = {"version": _fmt(ver), "date": day, "approx": bool(m.group(4)), "title": m.group(6).strip(),
                   "milestone": bool(m.group(7)), "summary": None, "sections": []}
            out.append(cur)
            prev, sec = {"v": ver, "date": day}, None
        elif cur is None or not line.strip():
            continue                                  # the intro above the first release, blank lines
        elif line.startswith("### "):
            kind = line[4:].strip()
            if kind not in KINDS:
                raise ChangelogError(f"line {n}: section must be one of {', '.join(KINDS)}, got {kind!r}")
            sec = {"kind": kind, "items": []}
            cur["sections"].append(sec)
        elif line.startswith("- "):
            if sec is None:
                raise ChangelogError(f"line {n}: a '- ' line needs a ### section above it")
            sec["items"].append(line[2:].strip())
        elif line.startswith("  ") and sec and sec["items"]:
            sec["items"][-1] += " " + line.strip()      # a wrapped bullet
        elif sec is None and cur["summary"] is None:
            cur["summary"] = line.strip()
        else:
            raise ChangelogError(f"line {n}: unexpected text {line!r}")
    for r in out:
        if not any(s["items"] for s in r["sections"]):
            raise ChangelogError(f"{r['version']} lists no changes")
    if not out:
        raise ChangelogError("no releases found")
    return out


def load(path=None, today=None):
    with open(path or PATH, encoding="utf-8") as f:
        return parse(f.read(), today=today)


def _fmt(v):
    return "%d.%d.%d" % v
