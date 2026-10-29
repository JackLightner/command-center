"""CHANGELOG.md -> release list. Pure: no SQL, no clock (the caller passes `today` to check dates);
git_lines_added() is the one helper that runs something (git log, for lines added per release).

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


_SUBJ_VER = re.compile(r"\((\d+\.\d+\.\d+)\)\s*$")
_INS = re.compile(r"(\d+) insertions?\(\+\)")


def lines_added(log):
    """`git log --format=@@%s --shortstat` output -> {version: lines added}, from commits whose subject
    ends "(1.2.3)". Pure. Commits without a version (and releases from before Git) are simply absent."""
    out, ver = {}, None
    for line in log.splitlines():
        if line.startswith("@@"):
            m = _SUBJ_VER.search(line)
            ver = m.group(1) if m else None
            if ver:
                out.setdefault(ver, 0)
        elif ver and line.strip():
            m = _INS.search(line)
            out[ver] += int(m.group(1)) if m else 0
    return out


_GIT_CACHE = {}


def git_lines_added(root=None):
    """lines_added() for the repo beside CHANGELOG.md, cached until the next commit. The one impure helper
    here: it runs git. {} when there is no git or no repo, so the page just leaves the numbers off.
    Lines that only changed their line ending (CRLF <-> LF) are not counted, so a tool that re-saves a file
    in the other style can't make a small release look huge."""
    import subprocess
    root = root or os.path.dirname(PATH)
    try:
        stamp = os.path.getmtime(os.path.join(root, ".git", "logs", "HEAD"))
    except OSError:
        return {}
    if _GIT_CACHE.get("stamp") != (root, stamp):
        try:
            # stdin=DEVNULL: under the MCP server, stdin is the protocol pipe and git must not inherit it
            r = subprocess.run(["git", "-C", root, "log", "--format=@@%s", "--shortstat", "--ignore-space-at-eol"], capture_output=True,
                               stdin=subprocess.DEVNULL, text=True, encoding="utf-8", timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            found = lines_added(r.stdout) if r.returncode == 0 else {}
        except (OSError, subprocess.TimeoutExpired):
            found = {}
        _GIT_CACHE.update(stamp=(root, stamp), found=found)
    return _GIT_CACHE["found"]


def _fmt(v):
    return "%d.%d.%d" % v
