"""Run: python app/test_backup.py -- daily backups, pruning and the safety checks (throwaway DB, fake clock)."""
import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "backup.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402
import seed  # noqa: E402


class Clock:
    now = datetime(2026, 10, 12, 9, 0, 0)

    def __call__(self):
        return self.now


clock = Clock()
db.CLOCK = clock
seed.main()
BK = db._backup_dir()


def files(prefix=""):
    return sorted(n for n in os.listdir(BK) if n.startswith(prefix)) if os.path.isdir(BK) else []


# ---- first use of the day makes one checked copy; later calls that day do nothing
db.add_task("Before backup", loop="GL1")
db.get_today()
assert files("daily-") == ["daily-20261012.db"], files()
c = sqlite3.connect(os.path.join(BK, "daily-20261012.db"))
assert c.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
assert c.execute("PRAGMA journal_mode").fetchone()[0] == "delete", "a backup is one self-contained file"
assert c.execute("SELECT COUNT(*) FROM tasks WHERE title='Before backup'").fetchone()[0] == 1
c.close()
clock.now = clock.now.replace(hour=16)
db.get_today()
assert db.daily_backup()["status"] == "exists" and files("daily-") == ["daily-20261012.db"]

# ---- only the newest 14 daily copies are kept, and other files in the folder are never touched
for name in ("notes.txt", "daily-old.db", "mydashboard.db", "daily-20261012.db.bak"):
    open(os.path.join(BK, name), "w").close()
for i in range(1, 20):
    clock.now = datetime(2026, 10, 12, 9, 0) + timedelta(days=i)
    db.get_today()
daily = [n for n in files("daily-") if db.BACKUP_KINDS["daily"][1].match(n)]
assert len(daily) == 14 and daily[0] == "daily-20261018.db" and daily[-1] == "daily-20261031.db", daily
for name in ("notes.txt", "daily-old.db", "mydashboard.db", "daily-20261012.db.bak"):
    assert os.path.exists(os.path.join(BK, name)), name
assert not [n for n in os.listdir(BK) if ".tmp-" in n], "no half-written copies left behind"

# ---- upgrade and manual copies keep their newest 10 each
for i in range(12):
    open(os.path.join(BK, f"dashboard-202609{i + 1:02d}-120000.db"), "w").close()
manual = db.backup()
assert os.path.basename(manual).startswith("manual-20261031-")
removed = db.prune_backups()
assert sorted(removed) == ["dashboard-20260901-120000.db", "dashboard-20260902-120000.db"], removed
assert len(files("dashboard-")) == 10 and files("manual-") == [os.path.basename(manual)]

# ---- a nearly full disk skips the copy and prunes nothing; the day still rolls over
clock.now = datetime(2026, 11, 2, 9, 0)
before = files()
db.BACKUP_MIN_FREE, saved = 10 ** 18, db.BACKUP_MIN_FREE
assert db.daily_backup()["status"] == "skipped_low_disk"
assert db.daily_backup()["status"] == "already_tried", "one attempt per day, not one per ping"
db.get_today()
assert files() == before and db.get_settings()["last_rollover"] == "2026-11-02"
db.BACKUP_MIN_FREE = saved

# ---- a failed copy never stops the app and never prunes the good copies
clock.now = datetime(2026, 11, 3, 9, 0)
real_backup = db.backup


def broken(*a, **k):
    raise db.DashboardError("backup copy failed its integrity check; nothing was replaced")


db.backup = broken
assert db.daily_backup()["status"] == "failed"
db.get_today()
assert files() == before and db.get_settings()["last_rollover"] == "2026-11-03"
db.backup = real_backup
db._DAILY_TRIED = None                                     # as if the app were restarted
assert db.daily_backup()["status"] == "made" and "daily-20261103.db" in files()

# ---- uploaded images are mirrored into backups/uploads/: new files copied, existing ones left, never deleted
import base64  # noqa: E402
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
f = db.save_upload(png, "dot.png")
mirror = os.path.join(BK, "uploads")
assert db.backup_uploads() == 1 and os.listdir(mirror) == [f["name"]]
assert db.backup_uploads() == 0, "already there: nothing to copy"
open(os.path.join(db.uploads_dir(), "a" * 64 + ".png"), "wb").write(b"not what the name says")
assert db.backup_uploads() == 0 and not os.path.exists(os.path.join(mirror, "a" * 64 + ".png")), "a damaged file is not backed up"
open(os.path.join(db.uploads_dir(), "notes.txt"), "w").close()
db.backup()
assert sorted(os.listdir(mirror)) == [f["name"]], "only files this app made are copied"
os.remove(os.path.join(db.uploads_dir(), f["name"]))
db.backup()
assert os.listdir(mirror) == [f["name"]], "the mirror keeps a file after it is pruned"
assert f["name"] not in db.prune_backups(), "pruning old backups never touches the uploads mirror"
pf = db.save_upload(b"%PDF-1.4\n%%EOF\n", "brief.pdf", pdf=True)
assert db.backup_uploads() == 1 and pf["name"] in os.listdir(mirror), "attached PDFs are mirrored like pictures"

print("backup tests passed")
