"""Run: python app/test_changelog.py -- CHANGELOG.md parses and follows its rules; the parser refuses bad input."""
import os
import sys
import tempfile
from datetime import date, datetime

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "changelog.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import changelog  # noqa: E402
import db  # noqa: E402

# the real file: parses, newest first, nothing dated in the future, starts on the day the project was stood up
rel = changelog.load(today=date.today().isoformat())
assert rel[-1]["version"] == "0.1.0" and rel[-1]["date"] == "2026-10-09" and rel[-1]["milestone"]
assert all(r["sections"] and r["title"] for r in rel)
assert rel[0]["date"] >= rel[-1]["date"]

GOOD = """# Changelog
Intro text is ignored.

## 0.2.0 — 2026-10-21 — Second — milestone
A summary line.
### Added
- one
- two that wraps
  onto a second line
### Fixed
- three

## 0.1.0 — ~2026-10-09 — First
### Added
- start
"""
r = changelog.parse(GOOD)
assert [x["version"] for x in r] == ["0.2.0", "0.1.0"]
assert r[0]["milestone"] and r[0]["summary"] == "A summary line." and not r[1]["milestone"]
assert r[0]["sections"][0] == {"kind": "Added", "items": ["one", "two that wraps onto a second line"]}
assert r[1]["approx"] and r[1]["date"] == "2026-10-09" and not r[0]["approx"]


def refused(text, word, today=None):
    try:
        changelog.parse(text, today=today)
    except changelog.ChangelogError as e:
        assert word in str(e), (word, str(e))
        return
    raise AssertionError("accepted: " + word)


refused(GOOD.replace("## 0.1.0", "## 0.3.0"), "must be lower")                        # versions go down
refused(GOOD.replace("~2026-10-09", "2026-10-22"), "later than")                        # dates go back in time
refused(GOOD, "in the future", today="2026-10-20")
refused(GOOD.replace("### Fixed", "### Improved"), "section must be")
refused(GOOD.replace("## 0.1.0 — ~2026-10-09 — First", "## v0.1 - Oct 9 - First"), "expected")
refused(GOOD.replace("### Added\n- start\n", "### Added\n"), "lists no changes")
refused("# Changelog\n", "no releases")
refused(GOOD.replace("A summary line.\n", "A summary line.\nA second loose line.\n"), "unexpected")

# lines added per release, from `git log --format=@@%s --shortstat`
LOG = """@@Channels chart follows the date range (0.34.2)

 3 files changed, 65 insertions(+), 3 deletions(-)
@@Changelog: write down what makes a release a milestone

 2 files changed, 6 insertions(+), 2 deletions(-)
@@Boards: hide the tips line (0.30.2)

 2 files changed, 5 insertions(+)
@@Drop dead code (0.30.1)

 1 file changed, 9 deletions(-)
"""
assert changelog.lines_added(LOG) == {"0.34.2": 65, "0.30.2": 5, "0.30.1": 0}
assert changelog.git_lines_added(tempfile.mkdtemp()) == {}                              # not a repo: nothing, no error

# a commit that only flips a file's line endings adds no lines; one real new line adds one (needs git)
import shutil  # noqa: E402
import subprocess  # noqa: E402
if shutil.which("git"):
    repo = tempfile.mkdtemp()
    def git(*a):
        return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.autocrlf=false", *a],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL)
    git("init", "-q")
    with open(os.path.join(repo, "a.txt"), "wb") as f:
        f.write(b"one\r\ntwo\r\nthree\r\n")
    git("add", "."); git("commit", "-q", "-m", "start (1.0.0)")
    with open(os.path.join(repo, "a.txt"), "wb") as f:
        f.write(b"one\ntwo\nthree\n")                                                       # endings only
    git("commit", "-qam", "flip (1.0.1)")
    with open(os.path.join(repo, "a.txt"), "wb") as f:
        f.write(b"one\ntwo\nthree\nfour\n")
    git("commit", "-qam", "one real line (1.1.0)")
    os.makedirs(os.path.join(repo, ".git", "logs"), exist_ok=True)
    got = changelog.git_lines_added(repo)
    assert got.get("1.0.1") == 0 and got.get("1.1.0") == 1, got

# db.get_changelog: what's running vs. what's on disk; a broken file is reported, not raised
out = db.get_changelog()
assert out["running"]["version"] == out["latest"] == rel[0]["version"] and not out["restart_needed"]
assert out["schema_version"] == db.SCHEMA_VERSION and out["first_date"] == "2026-10-09" and "error" not in out
assert len(db.get_changelog(limit=2)["releases"]) == 2
real = changelog.PATH
try:
    tmp = os.path.join(tempfile.mkdtemp(), "CHANGELOG.md")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(GOOD.replace("0.2.0", "99.0.0"))
    changelog.PATH = tmp
    out = db.get_changelog()
    assert out["latest"] == "99.0.0" and out["restart_needed"] and out["running"]["version"] == rel[0]["version"]
    with open(tmp, "w", encoding="utf-8") as f:
        f.write("## broken\n")
    out = db.get_changelog()
    assert out["error"] and out["releases"] == [] and not out["restart_needed"]
finally:
    changelog.PATH = real

# the future-date check uses the app clock, so tests can move it
db.CLOCK = lambda: datetime(2026, 10, 1)
try:
    assert "future" in db.get_changelog()["error"]
finally:
    db.CLOCK = datetime.now

print("changelog tests passed")
