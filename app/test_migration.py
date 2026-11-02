"""Run: python app/test_migration.py -- builds a version-1 database (the schema we shipped
first), puts rows in it, and checks init_db() upgrades it without losing anything."""
import os
import sqlite3
import sys
import tempfile

path = os.path.join(tempfile.mkdtemp(), "v1.db")
os.environ["DASHBOARD_DB"] = path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import db  # noqa: E402

V1 = """
CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Planned', loop TEXT, channel TEXT, revenue_note TEXT,
  est_minutes INTEGER, due_date TEXT, is_top3 INTEGER NOT NULL DEFAULT 0, notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  completed_at TEXT);
CREATE INDEX idx_tasks_status ON tasks(status);
CREATE INDEX idx_tasks_loop ON tasks(loop);
CREATE TABLE tests (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, hypothesis TEXT,
  informing_data TEXT, status TEXT NOT NULL DEFAULT 'Planned', result TEXT, loop TEXT, channel TEXT,
  opened_at TEXT NOT NULL DEFAULT (datetime('now')), closed_at TEXT,
  updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE kpi_defs (metric_key TEXT PRIMARY KEY, label TEXT NOT NULL, grp TEXT NOT NULL DEFAULT 'Owned',
  loop TEXT, unit TEXT, target REAL, sort_order INTEGER NOT NULL DEFAULT 100);
CREATE TABLE kpi_snapshots (metric_key TEXT NOT NULL REFERENCES kpi_defs(metric_key), date TEXT NOT NULL,
  value REAL NOT NULL, source TEXT NOT NULL DEFAULT 'manual',
  updated_at TEXT NOT NULL DEFAULT (datetime('now')), PRIMARY KEY (metric_key, date));
CREATE TABLE schedule_events (id INTEGER PRIMARY KEY AUTOINCREMENT, date TEXT NOT NULL,
  start_time TEXT NOT NULL, end_time TEXT, title TEXT NOT NULL, source TEXT NOT NULL DEFAULT 'manual',
  external_id TEXT, UNIQUE (source, external_id));
CREATE TABLE weekly_updates (week_start TEXT PRIMARY KEY, summary TEXT, priorities TEXT,
  status TEXT NOT NULL DEFAULT 'draft', updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE sync_log (id INTEGER PRIMARY KEY AUTOINCREMENT, source TEXT NOT NULL, detail TEXT,
  rows INTEGER, created_at TEXT NOT NULL DEFAULT (datetime('now')));
INSERT INTO tasks (title,status,loop,channel,est_minutes,due_date,is_top3) VALUES
  ('A','Planned','GL1','SEO',45,'2026-10-09',1),
  ('B','Completed','GL2','CRO',NULL,NULL,1),
  ('C','Planned',NULL,NULL,NULL,NULL,1),
  ('D','Planned','GL3','Lifecycle',30,NULL,1),
  ('E','Planned','GL3','Lifecycle',30,NULL,1);
INSERT INTO tests (title,status,loop,channel,result) VALUES
  ('T1','Running','GL1','SEO',NULL), ('T2','Concluded','GL2','CRO','flat'), ('T3','Abandoned',NULL,NULL,NULL);
INSERT INTO kpi_defs (metric_key,label) VALUES ('organic_clicks','Clicks');
INSERT INTO kpi_snapshots (metric_key,date,value) VALUES ('organic_clicks','2026-10-07',50);
INSERT INTO weekly_updates (week_start,summary,priorities) VALUES ('2026-10-05','s','p');
"""
conn = sqlite3.connect(path)
conn.executescript(V1)
conn.close()

db.init_db()
db.init_db()   # second run is a no-op

with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION

tasks = {t["title"]: t for t in db.list_tasks(include_completed=True)}
assert tasks["A"]["channels"] == ["SEO"] and tasks["A"]["est"] == "45m" and tasks["A"]["top3_rank"] == 1
assert tasks["B"]["top3_rank"] is None, "completed tasks leave the Top 3"
assert tasks["C"]["channels"] == [] and tasks["C"]["top3_rank"] == 2
assert tasks["D"]["top3_rank"] == 3 and tasks["E"]["top3_rank"] is None, "only 3 ranks exist"
assert [t["title"] for t in db.list_tasks(top3=True)] == ["A", "C", "D"]
tests = {t["title"]: t for t in db.list_tests()}
assert tests["T1"]["status"] == "Running" and tests["T1"]["channels"] == ["SEO"]
assert tests["T2"]["status"] == "Inconclusive" and tests["T2"]["result"] == "flat"
assert tests["T3"]["status"] == "Inconclusive"
d = db.list_kpi_defs()[0]
assert d["agg"] == "sum" and d["fmt"] == "int" and d["headline"] == 0
assert db.get_kpi_series("organic_clicks", "2026-10-07", "2026-10-07")[0]["value"] == 50
assert db.get_weekly("2026-10-05")["summary"] == "s"
assert db.get_weekly("2026-10-05")["edited_at"], "a draft from before the schedule counts as yours: never replaced"
db.add_task("new one", channels=["SEO"])         # new schema is fully usable after upgrade
db.add_calendar_item("x", "2026-10-12")
assert tasks["A"]["revenue_linked"] is False and tasks["A"]["end_date"] is None
print("v1 -> latest migration passed")

# ---- a version-3 database (comments existed; no end_date / revenue_linked / groups yet)
path3 = os.path.join(tempfile.mkdtemp(), "v3.db")
conn = sqlite3.connect(path3)
conn.executescript("""
CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Planned', loop TEXT, channels TEXT NOT NULL DEFAULT '[]', project TEXT,
  priority TEXT NOT NULL DEFAULT 'Medium', owner TEXT, start_date TEXT, due_date TEXT, est TEXT,
  top3_rank INTEGER, revenue_note TEXT, comment TEXT, notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  completed_at TEXT);
CREATE UNIQUE INDEX idx_tasks_top3 ON tasks(top3_rank) WHERE top3_rank IS NOT NULL;
INSERT INTO tasks (title,status,top3_rank,revenue_note,project,completed_at) VALUES
  ('with note','Planned',1,'pricing is the last page before the form','Pricing',NULL),
  ('no note','Planned',NULL,NULL,NULL,NULL),
  ('finished','Completed',NULL,NULL,'Pricing','2026-10-09 10:00:00');
PRAGMA user_version = 3;
""")
conn.close()
db.DB_PATH = path3
db.init_db()
t3 = {t["title"]: t for t in db.list_tasks(include_completed=True)}
assert t3["with note"]["revenue_linked"] is True and t3["no note"]["revenue_linked"] is False
assert t3["with note"]["top3_rank"] == 1
db.complete_task(t3["with note"]["id"])                       # new rule: keeps its rank...
assert db.get_task(t3["with note"]["id"])["top3_rank"] == 1
assert db.add_task("takes slot one", top3_rank=1)["top3_rank"] == 1   # ...without blocking the slot
assert db.add_task("fresh", end_date="2026-10-20")["end_date"] == "2026-10-20"
assert [g["name"] for g in db.list_groups("task")] == ["Pricing"]
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
print("v3 -> latest migration passed")

# ---- a version-4 database: has comments (old rule: tasks and tests only) and no subtasks table
path4 = os.path.join(tempfile.mkdtemp(), "v4.db")
conn = sqlite3.connect(path4)
conn.executescript("""
CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Planned', loop TEXT, channels TEXT NOT NULL DEFAULT '[]', project TEXT,
  priority TEXT NOT NULL DEFAULT 'Medium', owner TEXT, start_date TEXT, end_date TEXT, due_date TEXT, est TEXT,
  top3_rank INTEGER, revenue_linked INTEGER NOT NULL DEFAULT 0, revenue_note TEXT, comment TEXT, notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  completed_at TEXT);
CREATE TABLE comments (id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_type TEXT NOT NULL CHECK (entity_type IN ('task','test')), entity_id INTEGER NOT NULL,
  author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX idx_comments_entity ON comments(entity_type, entity_id);
INSERT INTO tasks (title) VALUES ('keeps its comments');
INSERT INTO comments (entity_type,entity_id,author,body,created_at) VALUES
  ('task',1,'Jack','first','2026-10-01 09:00:00'), ('task',1,'Sam','second','2026-10-02 09:00:00');
PRAGMA user_version = 4;
""")
conn.close()
db.DB_PATH = path4
db.init_db()
assert [c["body"] for c in db.list_comments("task", 1)] == ["first", "second"], "existing comments survive the rebuild"
assert db.list_comments("task", 1)[0]["created_at"] == "2026-10-01 09:00:00"
sub = db.add_subtask(1, "first subtask")
assert db.add_comment("subtask", sub["id"], "Jack", "now allowed")["entity_type"] == "subtask"
assert db.get_task(1)["subtask_count"] == 1
db.init_db()   # second run is a no-op
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
print("v4 -> latest migration passed")

# ---- a version-6 database: tasks/tests still carry the old loop rule and have no `position`
path6 = os.path.join(tempfile.mkdtemp(), "v6.db")
conn = sqlite3.connect(path6)
LOOPCK = "CHECK (loop IN ('GL1','GL2','GL3','GL4','DL1') OR loop IS NULL)"
conn.executescript(f"""
CREATE TABLE tasks (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'Planned', loop TEXT {LOOPCK}, channels TEXT NOT NULL DEFAULT '[]', project TEXT,
  priority TEXT NOT NULL DEFAULT 'Medium', owner TEXT, start_date TEXT, end_date TEXT, due_date TEXT, est TEXT,
  top3_rank INTEGER CHECK (top3_rank IN (1,2,3) OR top3_rank IS NULL), revenue_linked INTEGER NOT NULL DEFAULT 0,
  revenue_note TEXT, comment TEXT, notes TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')), updated_at TEXT NOT NULL DEFAULT (datetime('now')),
  completed_at TEXT);
CREATE TABLE tests (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, hypothesis TEXT, informing_data TEXT,
  status TEXT NOT NULL DEFAULT 'Planned', loop TEXT {LOOPCK}, channels TEXT NOT NULL DEFAULT '[]', project TEXT,
  owner TEXT, primary_metric TEXT, design TEXT, start_date TEXT, end_date TEXT, result TEXT, result_note TEXT,
  next_step TEXT, writeup TEXT, opened_at TEXT NOT NULL DEFAULT (datetime('now')), closed_at TEXT,
  updated_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE TABLE subtasks (id INTEGER PRIMARY KEY AUTOINCREMENT, task_id INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
  title TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'Planned', priority TEXT NOT NULL DEFAULT 'Medium', owner TEXT,
  due_date TEXT, position INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL DEFAULT (datetime('now')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')), completed_at TEXT);
INSERT INTO tasks (title, due_date, loop, project) VALUES ('late', '2026-10-20', 'GL1', 'P'), ('soon', '2026-10-10', 'GL2', 'P'),
  ('undated', NULL, 'DL1', 'Q'), ('ranked', '2026-10-30', 'GL3', 'Q');
UPDATE tasks SET top3_rank = 1 WHERE title = 'ranked';
INSERT INTO subtasks (task_id, title) VALUES (2, 'a step');
INSERT INTO tests (title, status, opened_at) VALUES ('older', 'Running', '2026-09-01'), ('newer', 'Planned', '2026-10-01');
PRAGMA user_version = 6;
""")
conn.close()
db.DB_PATH = path6
db.init_db()
names = [t["title"] for t in db.list_tasks(include_completed=True)]
assert names == ["ranked", "soon", "late", "undated"], "positions start from the order you were already seeing: " + str(names)
assert [t["title"] for t in db.list_tests()] == ["newer", "older"]
assert {t["title"]: t["loop"] for t in db.list_tasks()} == {"late": "GL1", "soon": "GL2", "undated": "DL1", "ranked": "GL3"}
assert db.list_subtasks(2)[0]["title"] == "a step", "subtasks stay linked to their task"
assert db.add_task("misc", loop="OL1", channels=["Other"])["loop"] == "OL1"
assert db.add_test("misc test", loop="OL1")["loop"] == "OL1"
assert db.add_task("new one")["position"] == 5, "new tasks go last"
db.delete_task(2)
assert db.list_subtasks(2) == [], "deleting a task still removes its subtasks after the rebuild"
assert os.path.isdir(os.path.join(os.path.dirname(path6), "backups")) and os.listdir(os.path.join(os.path.dirname(path6), "backups")), \
    "the database is copied before it is upgraded"
db.init_db()   # second run is a no-op
print("v6 -> latest migration passed")
# ---- a version-7 database (what shipped before campaigns): no campaigns table, no campaign columns, and
# comments that may only belong to tasks, tests and subtasks. Built by taking a fresh database and undoing v8.
path7 = os.path.join(tempfile.mkdtemp(), "v7.db")
db.DB_PATH = path7
db.init_db()
conn = sqlite3.connect(path7)
conn.executescript("""
DROP INDEX idx_tasks_campaign; DROP INDEX idx_cal_campaign;
ALTER TABLE tasks DROP COLUMN campaign_id; ALTER TABLE tasks DROP COLUMN workstream;
ALTER TABLE calendar_items DROP COLUMN campaign_id;
DROP TABLE campaigns;
DROP INDEX idx_comments_entity; DROP TABLE comments;
CREATE TABLE comments (id INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_type TEXT NOT NULL CHECK (entity_type IN ('task','test','subtask')), entity_id INTEGER NOT NULL,
  author TEXT NOT NULL, body TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT (datetime('now')));
CREATE INDEX idx_comments_entity ON comments(entity_type, entity_id);
INSERT INTO tasks (title, due_date, project) VALUES ('before campaigns', '2026-10-20', 'P'), ('also before', NULL, NULL);
INSERT INTO calendar_items (kind, title, start_date, end_date) VALUES ('event', 'old item', '2026-10-21', '2026-10-21');
INSERT INTO comments (entity_type, entity_id, author, body, created_at) VALUES
  ('task', 1, 'Jack', 'first', '2026-10-01 09:00:00'), ('task', 1, 'Sam', 'second', '2026-10-02 09:00:00');
PRAGMA user_version = 7;
""")
cols = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
assert "campaign_id" not in cols and "workstream" not in cols, "the test database really is v7"
conn.close()
db.init_db()
assert [t["title"] for t in db.list_tasks()] == ["before campaigns", "also before"] and db.get_task(1)["campaign_id"] is None
assert db.get_task(1)["project"] == "P" and db.get_task(1)["due_date"] == "2026-10-20"
assert [c["body"] for c in db.list_comments("task", 1)] == ["first", "second"], "comments survive the rebuild"
assert db.list_comments("task", 1)[0]["created_at"] == "2026-10-01 09:00:00"
assert db.get_calendar("2026-10-21", "2026-10-21")[0]["campaign_id"] is None
camp = db.add_campaign("BFCM", workstreams=["Web"])
assert db.add_comment("campaign", camp["id"], "Jack", "now allowed")["entity_type"] == "campaign"
assert db.update_task(1, campaign_id=camp["id"], workstream="Web")["workstream"] == "Web"
assert db.add_comment("task", 1, "Jack", "still works")["id"] == 4, "comment ids carry on after the rebuild (3 went to the campaign comment)"
db.add_calendar_item("Preview", "2026-11-16", campaign_id=camp["id"])
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 23
    assert c.execute("SELECT 1 FROM sqlite_master WHERE name='idx_tasks_campaign'").fetchone()
    assert c.execute("SELECT 1 FROM sqlite_master WHERE name='attachments'").fetchone(), "v9 adds attachments"
al = db.add_attachment("task", 1, "https://example.com/work", "Finished work")
assert db.list_attachments("task", 1)[0]["id"] == al["id"] and db.list_comments("task", 1), "old data untouched"
assert os.listdir(os.path.join(os.path.dirname(path7), "backups")), "the database is copied before it is upgraded"
db.init_db()   # second run is a no-op
print("v7 -> latest migration passed")

# ---- a version-9 database (before people / multiple owners): owner is free text with inconsistent spelling.
path9 = os.path.join(tempfile.mkdtemp(), "v9.db")
db.DB_PATH = path9
db.init_db()
conn = sqlite3.connect(path9)
conn.executescript("""
DROP INDEX idx_people_name; DROP INDEX idx_people_initials; DROP INDEX idx_task_owners_person;
DROP TABLE people; DROP TABLE task_owners;
INSERT INTO tasks (title, owner) VALUES ('a', 'Jack'), ('b', 'jack '), ('c', 'Priya (Design)'), ('d', NULL), ('e', '  ');
INSERT INTO subtasks (task_id, title, owner) VALUES (1, 'step', 'Priya');
INSERT INTO tests (title, owner) VALUES ('t', 'Sam (BI)');
PRAGMA user_version = 9;
""")
conn.close()
db.init_db()
people = {p["name"]: p for p in db.list_people()}
assert sorted(people) == ["Jack", "Priya", "Sam"], "case, spaces and a trailing role collapse into one person"
assert people["Priya"]["role"] == "Design" and people["Sam"]["role"] == "BI"
assert len({p["initials"] for p in people.values()}) == 3
assert [o["name"] for o in db.get_task(1)["owners"]] == ["Jack"] and [o["name"] for o in db.get_task(2)["owners"]] == ["Jack"]
assert db.get_task(2)["owner"] == "Jack", "the text column is normalised to the person's name"
assert db.get_task(3)["owner"] == "Priya" and db.get_task(4)["owners"] == [] and db.get_task(5)["owners"] == []
assert [o["name"] for o in db.list_subtasks(1)[0]["owners"]] == ["Priya"]
assert [o["name"] for o in db.get_test(1)["owners"]] == ["Sam"]
assert people["Jack"]["assigned"] == 2
assert os.listdir(os.path.join(os.path.dirname(path9), "backups")), "the database is copied before it is upgraded"
db.init_db()   # second run is a no-op
assert len(db.list_people()) == 3
print("v9 -> latest migration passed")

# ---- a version-10 database (before the Notebook): existing work is untouched, the notebook tables appear.
path10 = os.path.join(tempfile.mkdtemp(), "v10.db")
db.DB_PATH = path10
db.init_db()
conn = sqlite3.connect(path10)
conn.executescript("""
DROP TABLE note_folders; DROP TABLE notes; DROP TABLE note_links; DROP TABLE notes_fts;
INSERT INTO tasks (title, owner) VALUES ('keep me', NULL);
PRAGMA user_version = 10;
""")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    have = {r[0] for r in c.execute("SELECT name FROM sqlite_master")}
assert {"note_folders", "notes", "note_links", "notes_fts", "idx_notes_folder"} <= have
assert db.get_task(1)["title"] == "keep me"
n = db.add_note("First note", markdown="hello **world**")
assert db.search_notes("world")[0]["id"] == n["id"]
assert os.listdir(os.path.join(os.path.dirname(path10), "backups")), "the database is copied before it is upgraded"
db.init_db()   # second run is a no-op
print("v10 -> latest migration passed")

# ---- a version-11 database (before uploaded files): notes are untouched, the files table appears.
path11 = os.path.join(tempfile.mkdtemp(), "v11.db")
db.DB_PATH = path11
db.init_db()
keep = db.add_note("Keep me", markdown="text")
conn = sqlite3.connect(path11)
conn.executescript("DROP TABLE files; PRAGMA user_version = 11;")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert c.execute("SELECT 1 FROM sqlite_master WHERE name='files'").fetchone()
assert db.get_note(keep["id"])["title"] == "Keep me" and db.list_files() == []
db.init_db()   # second run is a no-op
print("v11 -> latest migration passed")

# ---- a version-12 database (before data feeds): KPI values are untouched, trial_to_paid reads 30 days back.
path12 = os.path.join(tempfile.mkdtemp(), "v12.db")
db.DB_PATH = path12
db.init_db()
db.upsert_kpi_def("free_trial_starts", "Free trial starts")
db.upsert_kpi_def("paid_from_trials", "Paid")
db.upsert_kpi_def("trial_to_paid", "Trial to paid", agg="ratio", numerator_key="paid_from_trials",
                  denominator_key="free_trial_starts", fmt="pct")
db.upsert_kpis([{"metric_key": "free_trial_starts", "date": "2026-10-07", "value": 200}])
conn = sqlite3.connect(path12)
conn.executescript("DROP TABLE data_feeds; ALTER TABLE kpi_defs DROP COLUMN mature_days; PRAGMA user_version = 12;")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert c.execute("SELECT 1 FROM sqlite_master WHERE name='data_feeds'").fetchone()
defs = {d["metric_key"]: d for d in db.list_kpi_defs()}
assert defs["trial_to_paid"]["mature_days"] == 30 and defs["free_trial_starts"]["mature_days"] == 0
assert db.get_kpi_series("free_trial_starts", "2026-10-07", "2026-10-07")[0]["value"] == 200, "old values kept"
assert db.feed_status("trials")["status"] == "never"
assert os.listdir(os.path.join(os.path.dirname(path12), "backups")), "the database is copied before it is upgraded"
db.init_db()   # second run is a no-op
print("v12 -> latest migration passed")

# ---- a version-13 database (before the weekly schedule): saved drafts are kept and count as edited, the
# schedule starts at the upgrade (no report is built for a cutoff that passed before it).
path13 = os.path.join(tempfile.mkdtemp(), "v13.db")
db.DB_PATH = path13
db.init_db()
conn = sqlite3.connect(path13)
conn.executescript("""
CREATE TABLE wu_old AS SELECT week_start, summary, priorities, options, status, updated_at FROM weekly_updates;
DROP TABLE weekly_updates;
CREATE TABLE weekly_updates (week_start TEXT PRIMARY KEY, summary TEXT, priorities TEXT, options TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','sent')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')));
DROP TABLE wu_old;
INSERT INTO weekly_updates (week_start,summary,priorities,options,updated_at)
  VALUES ('2026-10-12','mine','p','{"length":"Detailed","html":"<h2>Mine</h2>"}','2026-10-16 09:00:00'),
         ('2099-01-05','auto','p','{"length":"Short","html":"<h2>Auto</h2>"}','2026-10-16 09:00:00');
DELETE FROM settings WHERE key='weekly_since';
PRAGMA user_version = 13;
""")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    cols = {r[1] for r in c.execute("PRAGMA table_info(weekly_updates)")}
assert set(db.WEEKLY_COLS) <= cols
w = db.get_weekly("2026-10-12")
assert w["summary"] == "mine" and w["options"]["html"] == "<h2>Mine</h2>" and w["edited_at"] == "2026-10-16 09:00:00"
assert w["generated_at"] is None and w["drafted_at"] is None
assert db.get_weekly("2099-01-05")["edited_at"] is None, "this week's or a later draft is the old page's auto-save: rebuilt"
assert db.get_settings().get("weekly_since"), "the schedule starts at the upgrade"
assert db.get_weekly_schedule() == {"day": "Fri", "time": "08:00"}
db.init_db()   # second run is a no-op
print("v13 -> latest migration passed")

# ---- a version-14 database (before Boards): every existing note becomes a page and keeps its text
path14 = os.path.join(tempfile.mkdtemp(), "v14.db")
db.DB_PATH = path14
db.init_db()
old = db.add_note("Old note", markdown="Kept as it was")
conn = sqlite3.connect(path14)
conn.executescript("ALTER TABLE notes DROP COLUMN kind; PRAGMA user_version = 14;")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
got = db.get_note(old["id"], markdown=True)
assert got["kind"] == "page" and got["markdown"].strip() == "Kept as it was"
assert db.add_note("Flow", kind="board")["kind"] == "board"
db.init_db()   # second run is a no-op
print("v14 -> latest migration passed")

# ---- a version-15 database (before the Growth Update): weekly rows gain the page's columns, drafts are kept
path15 = os.path.join(tempfile.mkdtemp(), "v15.db")
db.DB_PATH = path15
db.init_db()
conn = sqlite3.connect(path15)
conn.executescript("""
DROP TABLE weekly_updates;
CREATE TABLE weekly_updates (week_start TEXT PRIMARY KEY, summary TEXT, priorities TEXT, options TEXT,
  status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','sent')),
  updated_at TEXT NOT NULL DEFAULT (datetime('now')), period_start TEXT, period_end TEXT, generated_at TEXT,
  generated_by TEXT, edited_at TEXT, drafted_at TEXT);
INSERT INTO weekly_updates (week_start, summary, priorities, edited_at) VALUES ('2026-10-12', 'kept', 'p', '2026-10-16 09:00:00');
DELETE FROM kpi_defs WHERE metric_key='organic_key_events';
PRAGMA user_version = 15;
""")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert set(db.GROWTH_COLS) <= {r[1] for r in c.execute("PRAGMA table_info(weekly_updates)")}
    assert c.execute("SELECT label FROM kpi_defs WHERE metric_key='organic_key_events'").fetchone()[0] == "Organic key events"
assert db.get_weekly("2026-10-12")["summary"] == "kept"
assert db.save_growth("2026-10-12", projects_shown=["P"])["projects_shown"] == ["P"]
db.init_db()   # second run is a no-op
print("v15 -> latest migration passed")

# ---- a version-16 database: campaigns have no project. One campaign's tasks mostly sit in a project of their own
# (plus two loose ones), another campaign has no tasks with a project at all.
path16 = os.path.join(tempfile.mkdtemp(), "v16.db")
db.DB_PATH = path16
db.init_db()
conn = sqlite3.connect(path16)
conn.executescript("""
ALTER TABLE campaigns DROP COLUMN project; ALTER TABLE campaigns DROP COLUMN project_own;
INSERT INTO campaigns (id, name) VALUES (1, 'Black Friday'), (2, 'Spring');
INSERT INTO project_groups (kind, name, position) VALUES ('task', 'BF/CM Campaign', 0), ('task', 'Other', 1);
INSERT INTO tasks (title, project, campaign_id) VALUES ('a', 'BF/CM Campaign', 1), ('b', 'BF/CM Campaign', 1),
  ('c', 'BF/CM Campaign', 1), ('loose', 'BF/CM Campaign', NULL), ('no project', NULL, 1), ('elsewhere', 'Other', 1),
  ('spring task', NULL, 2), ('plain', NULL, NULL);
PRAGMA user_version = 16;
""")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
camps = {x["name"]: x for x in db.list_campaigns()}
assert camps["Black Friday"]["project"] == "BF/CM Campaign" and camps["Black Friday"]["project_own"] == 1, "the project most of its tasks use"
assert camps["Spring"]["project"] == "Spring" and camps["Spring"]["project_own"] == 1, "else one named after it"
proj = {t["title"]: t["project"] for t in db.list_tasks()}
assert proj["no project"] == "BF/CM Campaign" and proj["spring task"] == "Spring", "tasks with no project are filed"
assert proj["elsewhere"] == "Other" and proj["loose"] == "BF/CM Campaign" and proj["plain"] is None, "nothing else moves"
assert db.get_task(4)["campaign_id"] is None, "a loose task in the project is not pulled into the campaign"
assert "Spring" in [g["name"] for g in db.list_groups("task")]
db.init_db()   # second run is a no-op
print("v16 -> latest migration passed")

# ---- a version-17 database: focus sessions only in the activity log
path17 = os.path.join(tempfile.mkdtemp(), "v17.db")
db.DB_PATH = path17
db.init_db()
conn = sqlite3.connect(path17)
conn.executescript("""
DROP TABLE focus_sessions; DROP TABLE focus_events;
INSERT INTO tasks (id, title, loop, channels, project, priority, revenue_linked)
  VALUES (7, 'Rewrite pricing page', 'GL2', '["CRO"]', 'Site', 'High', 1);
INSERT INTO activity_log (at, day, kind, entity_type, entity_id, title, actor, detail) VALUES
  ('2026-10-20 10:25:00', '2026-10-20', 'focus_session', 'task', 7, 'Pricing page', 'ui',
   '{"planned_minutes": 25, "focused_seconds": 1500, "outcome": "done", "picked": "spin"}'),
  ('2026-10-21 09:05:00', '2026-10-21', 'focus_session', 'task', 99, 'Gone task', 'ui',
   '{"planned_minutes": 15, "focused_seconds": 300, "outcome": "stopped", "picked": "chosen"}');
PRAGMA user_version = 17;
""")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
got = db.list_focus_sessions("2026-10-19", "2026-10-25")
assert len(got) == 2 and all(x["source"] == "next" and x["events"] == [] for x in got)
a, b = got
assert a["started_at"] == "2026-10-20 10:00:00" and a["ended_at"] == "2026-10-20 10:25:00" and a["title"] == "Pricing page"
assert a["loop"] == "GL2" and a["channels"] == ["CRO"] and a["revenue_linked"] == 1 and a["outcome"] == "done"
assert b["loop"] is None and b["channels"] == [] and b["picked"] == "chosen" and b["focused_seconds"] == 300
db.init_db()   # second run is a no-op
assert len(db.list_focus_sessions("2026-10-19", "2026-10-25")) == 2
print("v17 -> latest migration passed")

# ---- a version-18 database: no page events yet
path18 = os.path.join(tempfile.mkdtemp(), "v18.db")
db.DB_PATH = path18
db.init_db()
conn = sqlite3.connect(path18)
conn.executescript("DROP TABLE ui_events; PRAGMA user_version = 18;")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
assert db.log_ui_events([{"kind": "view", "view": "today", "seconds": 3}]) == {"saved": 1}
print("v18 -> latest migration passed")

# ---- a version-19 database: calendar items have no colour column; they keep their rows and get a null colour
path19 = os.path.join(tempfile.mkdtemp(), "v19.db")
db.DB_PATH = path19
db.init_db()
db.add_calendar_item("Phase 1", "2026-11-02", "2026-11-06")
conn = sqlite3.connect(path19)
conn.executescript("ALTER TABLE calendar_items DROP COLUMN color; PRAGMA user_version = 19;")
conn.close()
db.init_db()
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert tuple(c.execute("SELECT title, color FROM calendar_items").fetchone()) == ("Phase 1", None)
assert db.update_calendar_item(1, color="blue")["color"] == "blue"
print("v19 -> latest migration passed")

# ---- a version-20 database: notes and folders have no campaign_id; every existing one stays in the Notebook
path20 = os.path.join(tempfile.mkdtemp(), "v20.db")
db.DB_PATH = path20
db.init_db()
db.add_note("Old page")
db.add_note_folder("Old folder")
conn = sqlite3.connect(path20)
conn.executescript("DROP INDEX idx_notes_campaign; DROP INDEX idx_note_folders_campaign; "
                   "ALTER TABLE notes DROP COLUMN campaign_id; ALTER TABLE note_folders DROP COLUMN campaign_id; "
                   "PRAGMA user_version = 20;")
conn.close()
db.init_db()
assert [n["title"] for n in db.get_notebook()["notes"]] == ["Old page"] and len(db.get_notebook()["folders"]) == 1
assert db.get_notebook()["notes"][0]["campaign_id"] is None
print("v20 -> latest migration passed")

# ---- a version-21 database: no workstream leads table; a campaign and its workstreams carry over untouched
path21 = os.path.join(tempfile.mkdtemp(), "v21.db")
db.DB_PATH = path21
db.init_db()
old_c = db.add_campaign("BFCM", workstreams=["Email", "Video"])
conn = sqlite3.connect(path21)
conn.executescript("DROP TABLE campaign_leads; PRAGMA user_version = 21;")
conn.close()
db.init_db()
assert db.get_campaign(old_c["id"])["workstreams"] == ["Email", "Video"] and db.get_campaign(old_c["id"])["leads"] == {}
lead = db.add_person("Sam")
assert db.set_workstream_lead(old_c["id"], "Video", lead["id"])["leads"] == {"Video": lead["id"]}
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 23
print("v21 -> latest migration passed")

# ---- a version-22 database: comments have no edited_at; every existing one reads as never edited
path22 = os.path.join(tempfile.mkdtemp(), "v22.db")
db.DB_PATH = path22
db.init_db()
t22 = db.add_task("Has a comment")
old_cm = db.add_comment("task", t22["id"], "Jack", "written before")
conn = sqlite3.connect(path22)
conn.executescript("ALTER TABLE comments DROP COLUMN edited_at; PRAGMA user_version = 22;")
conn.close()
db.init_db()
got = db.list_comments("task", t22["id"])[0]
assert got["body"] == "written before" and got["edited_at"] is None, "old comments keep their text, unmarked"
assert db.update_comment(old_cm["id"], "changed")["body"] == "changed"
with db.tx() as c:
    assert c.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION == 23
print("v22 -> latest migration passed")

print("migration test passed")
