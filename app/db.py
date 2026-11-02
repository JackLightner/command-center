"""Single data layer for the dashboard.

Both the Flask API and the MCP server call these functions, so business rules
(Top 3 ranking, completed_at stamping, KPI comparisons) live in exactly one place.
"""
import contextvars
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
from contextlib import contextmanager
from datetime import date, datetime, timedelta

import boarddoc
import changelog
import notedoc

HERE = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.environ.get("DASHBOARD_DB", os.path.join(HERE, "..", "data", "dashboard.db"))
SCHEMA_PATH = os.path.join(HERE, "schema.sql")
SCHEMA_VERSION = 23
def _owners_sql(kind, table):
    """Subselect: the row's owners as a JSON list, primary owner first."""
    return ("(SELECT COALESCE(json_group_array(json_object('id', q.id, 'name', q.name, "
            "'initials', q.initials, 'active', q.active)), '[]') FROM "
            "(SELECT p.id, p.name, p.initials, p.active FROM task_owners o JOIN people p ON p.id=o.person_id "
            f"WHERE o.entity_type='{kind}' AND o.entity_id={table}.id ORDER BY o.position) q) AS owners_json")


TASK_SELECT = ("SELECT tasks.*, (SELECT COUNT(*) FROM comments WHERE entity_type='task' "
               "AND entity_id=tasks.id) AS comment_count, "
               "(SELECT COUNT(*) FROM attachments WHERE entity_type='task' "
               "AND entity_id=tasks.id) AS attachment_count, "
               "(SELECT COUNT(*) FROM subtasks WHERE task_id=tasks.id) AS subtask_count, "
               "(SELECT COUNT(*) FROM subtasks WHERE task_id=tasks.id AND status='Completed') AS subtasks_done, "
               + _owners_sql("task", "tasks") + " FROM tasks")
TEST_SELECT = ("SELECT tests.*, (SELECT COUNT(*) FROM comments WHERE entity_type='test' "
               "AND entity_id=tests.id) AS comment_count, " + _owners_sql("test", "tests") + " FROM tests")
SUBTASK_SELECT = ("SELECT subtasks.*, (SELECT COUNT(*) FROM comments WHERE entity_type='subtask' "
                  "AND entity_id=subtasks.id) AS comment_count, " + _owners_sql("subtask", "subtasks")
                  + " FROM subtasks")
TASK_STAR = "SELECT tasks.*, " + _owners_sql("task", "tasks") + " FROM tasks"
TEST_STAR = "SELECT tests.*, " + _owners_sql("test", "tests") + " FROM tests"
COMMENT_TYPES = ("task", "test", "subtask", "campaign")
COMMENT_TABLES = {"task": "tasks", "test": "tests", "subtask": "subtasks", "campaign": "campaigns"}
CAMPAIGN_STATUSES = ("Planning", "Open", "Closed")
CAMPAIGN_FIELDS = ("name", "objective", "success_metric", "target", "why", "start_date", "end_date",
                   "ready_by", "workstreams", "notes", "close_note", "project")
TEXT_CAMPAIGN = ("objective", "success_metric", "target", "why", "notes", "close_note")
SUB_FIELDS = ("title", "status", "priority", "due_date")

STATUSES = ("Planned", "In progress", "Review", "Engineering review", "Completed")
PRIORITIES = ("High", "Medium", "Low")
LOOPS = ("GL1", "GL2", "GL3", "GL4", "DL1", "OL1")   # OL1 = Other: a catch-all outside the growth loops
CHANNELS = ("SEO", "AI search", "Lifecycle", "CRO", "Campaigns", "Other")
TEST_STATUSES = ("Planned", "Running", "Won", "Lost", "Inconclusive")
TEST_OPEN = ("Planned", "Running")
TEST_CLOSED = ("Won", "Lost", "Inconclusive")
SOURCES = ("claude_sync", "csv", "manual")
GROUPS = ("Owned", "Earned")
AGGS = ("sum", "avg", "last", "ratio")
FMTS = ("int", "k", "pct", "usd", "score")
PANELS = ("organic", "ai", "klaviyo")
PERIODS = ("yesterday", "7d", "28d", "30d", "90d", "mtd", "ytd", "sem")
DEFAULT_PERIOD = "30d"
COMPARES = ("yoy", "sem", "prev")
CAL_KINDS = ("event", "proj", "test")
CAL_COLORS = ("blue", "sky", "teal", "mint", "green", "lime", "yellow", "sand", "rose", "red", "pink", "violet", "indigo", "grey")   # drawn by the front end; no orange (that is for actions)
COL_TYPES = ("name", "int", "intn", "txt", "delta", "dpt", "share", "money", "status")
SETTING_KEYS = ("semester_start", "prior_semester_start", "wrapup_time", "last_rollover",
                "weekly_day", "weekly_time", "weekly_since", "pdf_branding", "klaviyo_pull_time", "klaviyo_metric_id", "liftoff_chances")
LIFTOFF_ENDINGS = ("missile", "kaiju", "ufo")      # the rare endings of the Wrap up liftoff; the normal liftoff gets what is left
DEFAULT_LIFTOFF_CHANCES = {"missile": 3, "kaiju": 3, "ufo": 3}     # percent each
PDF_BRANDING = ("on", "off")       # the Command Center header on a Notebook page's PDF; no row = on
TIME_SETTINGS = ("wrapup_time", "weekly_time", "klaviyo_pull_time")
DEFAULT_WRAPUP_TIME = "17:00"
DEFAULT_KLAVIYO_PULL_TIME = "06:00"     # when the daily Klaviyo pull may first run
WEEKLY_DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
DEFAULT_WEEKLY_DAY, DEFAULT_WEEKLY_TIME = "Fri", "08:00"
WEEKLY_COLS = ("period_start", "period_end", "generated_at", "generated_by", "edited_at", "drafted_at")
GROWTH_COLS = ("headlines_doc", "plan_doc", "projects_shown", "growth_edited_at")   # v16: the Growth Update page
TOP3_MAX = 3
AUTO_RANK = "auto"   # internal marker: "put this task in the first free Top 3 slot"

TASK_FIELDS = ("title", "status", "loop", "channels", "project", "priority",
               "start_date", "end_date", "due_date", "est", "top3_rank", "revenue_linked",
               "revenue_note", "comment", "notes", "campaign_id", "workstream")
GROUP_KINDS = ("task", "test")
TEST_FIELDS = ("title", "hypothesis", "informing_data", "status", "loop", "channels", "project",
               "primary_metric", "design", "start_date", "end_date", "result",
               "result_note", "next_step", "writeup")
TEXT_TASK = ("project", "est", "revenue_note", "comment", "notes", "workstream")
TEXT_TEST = ("hypothesis", "informing_data", "project", "primary_metric", "design",
             "result", "result_note", "next_step")


class DashboardError(ValueError):
    """Invalid input; the API maps it to 400, MCP returns it as a tool error."""


# ------------------------------------------------------------ connection / setup

def connect():
    path = os.path.abspath(DB_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL")   # Flask + MCP processes share the file
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def tx():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _read_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return f.read()


def init_db():
    """Create or upgrade the database. Safe to call on every start."""
    conn = connect()
    try:
        ver = conn.execute("PRAGMA user_version").fetchone()[0]
        if ver >= SCHEMA_VERSION:
            return
        has_tasks = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='tasks'").fetchone()
        if has_tasks:
            backup(kind="upgrade")                      # an existing database is copied before any upgrade
            prune_backups()
        if has_tasks and ver < 2:
            _migrate_v1_to_v2(conn)
        else:
            conn.executescript(_read_schema())
            _add_missing_columns(conn)
        _migrate_v6_to_v7(conn)
        _migrate_v7_to_v8(conn)
        _migrate_v8_to_v9(conn)
        _migrate_v9_to_v10(conn)
        _migrate_v10_to_v11(conn)
        _migrate_v11_to_v12(conn)
        _migrate_v12_to_v13(conn)
        _migrate_v13_to_v14(conn)
        _migrate_v14_to_v15(conn)
        _migrate_v15_to_v16(conn)
        _migrate_v16_to_v17(conn)
        _migrate_v17_to_v18(conn)
        _migrate_v19_to_v20(conn)
        _migrate_v20_to_v21(conn)
        _migrate_v21_to_v22(conn)
        _migrate_v22_to_v23(conn)
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        conn.commit()
    finally:
        conn.close()


def _add_missing_columns(conn):
    """Columns added after version 2 (CREATE TABLE IF NOT EXISTS won't add them to old tables)."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(tasks)")}
    if "end_date" not in have:
        conn.execute("ALTER TABLE tasks ADD COLUMN end_date TEXT")
    if "revenue_linked" not in have:
        conn.execute("ALTER TABLE tasks ADD COLUMN revenue_linked INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE tasks SET revenue_linked=1 "
                     "WHERE revenue_note IS NOT NULL AND TRIM(revenue_note)!=''")
    # version 5: comments may now belong to subtasks; SQLite can't alter a CHECK, so rebuild the table
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='comments'").fetchone()
    if row and "subtask" not in row[0]:
        conn.executescript("DROP INDEX IF EXISTS idx_comments_entity;"
                           "ALTER TABLE comments RENAME TO comments_old;")
        conn.executescript(_read_schema())               # recreates comments with the new rule
        conn.execute("INSERT INTO comments (id,entity_type,entity_id,author,body,created_at) "
                     "SELECT id,entity_type,entity_id,author,body,created_at FROM comments_old")
        conn.execute("DROP TABLE comments_old")


def _table_ddl(table):
    """The CREATE TABLE statement for `table` as written in schema.sql."""
    m = re.search(r"CREATE TABLE IF NOT EXISTS " + table + r" \(.*?\n\);", _read_schema(), re.S)
    return m.group(0)


def _migrate_v6_to_v7(conn):
    """v7: loops are no longer limited by a database rule (so OL1 'Other' works, and any later loop
    needs no upgrade), and tasks/tests get a `position` for drag-to-reorder. SQLite can't loosen a
    rule in place, so each table is rebuilt: copy every row across, then swap. Existing rows keep their
    ids and every field; positions start from the order you were already seeing."""
    order = {"tasks": "top3_rank IS NULL, top3_rank, due_date IS NULL, due_date, id",
             "tests": "closed_at IS NOT NULL, opened_at DESC, id DESC"}
    todo = []
    for t in ("tasks", "tests", "kpi_defs", "calendar_items"):
        row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()
        if not row:
            continue
        cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
        if "loop IN (" in row[0] or (t in order and "position" not in cols):
            todo.append(t)
    if not todo:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")           # must be set outside a transaction
    try:
        conn.execute("BEGIN")
        for t in todo:
            old_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
            seq = conn.execute("SELECT seq FROM sqlite_sequence WHERE name=?", (t,)).fetchone()
            conn.execute(f"DROP TABLE IF EXISTS {t}_new")
            conn.execute(_table_ddl(t).replace(f"EXISTS {t} (", f"EXISTS {t}_new (", 1))
            new_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t}_new)")]
            common = ", ".join(c for c in new_cols if c in old_cols)
            conn.execute(f"INSERT INTO {t}_new ({common}) SELECT {common} FROM {t}")
            conn.execute(f"DROP TABLE {t}")
            conn.execute(f"ALTER TABLE {t}_new RENAME TO {t}")
            if seq:
                conn.execute("UPDATE sqlite_sequence SET seq=MAX(seq, ?) WHERE name=?", (seq[0], t))
            if t in order:
                for pos, (rid,) in enumerate(conn.execute(f"SELECT id FROM {t} ORDER BY {order[t]}").fetchall()):
                    conn.execute(f"UPDATE {t} SET position=? WHERE id=?", (pos, rid))
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise DashboardError("upgrade stopped: a link between tables would break; nothing was changed")
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(_read_schema())                  # recreates the indexes the rebuild dropped


def _migrate_v7_to_v8(conn):
    """v8: campaigns. Adds the `campaigns` table (from schema.sql), `campaign_id` / `workstream` on tasks
    and `campaign_id` on calendar_items, and lets comments belong to a campaign. SQLite can't change a
    CHECK in place, so comments is rebuilt: every row is copied across with its id and date."""
    conn.executescript(_read_schema())                  # creates `campaigns` on an older database
    for table, cols in (("tasks", ("campaign_id INTEGER", "workstream TEXT")),
                        ("calendar_items", ("campaign_id INTEGER",))):
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col in cols:
            if col.split()[0] not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col}")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tasks_campaign ON tasks(campaign_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cal_campaign ON calendar_items(campaign_id)")
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='comments'").fetchone()
    if row and "'campaign'" not in row[0]:
        conn.commit()
        try:
            conn.execute("BEGIN")
            conn.execute("DROP INDEX IF EXISTS idx_comments_entity")
            conn.execute("ALTER TABLE comments RENAME TO comments_old")
            conn.execute(_table_ddl("comments"))
            conn.execute("CREATE INDEX IF NOT EXISTS idx_comments_entity ON comments(entity_type, entity_id)")
            conn.execute("INSERT INTO comments (id,entity_type,entity_id,author,body,created_at) "
                         "SELECT id,entity_type,entity_id,author,body,created_at FROM comments_old")
            conn.execute("DROP TABLE comments_old")
            conn.commit()
        except Exception:
            conn.rollback()
            raise


def _migrate_v8_to_v9(conn):
    """v9: links attached to tasks, subtasks, tests and campaigns. Only adds the `attachments` table
    (from schema.sql); nothing existing is touched."""
    conn.executescript(_read_schema())


def _migrate_v9_to_v10(conn):
    """v10: people and multiple owners. Creates `people` / `task_owners` (from schema.sql), then turns every
    distinct existing owner text into a person and links each task, subtask and test to them. Names are
    matched ignoring case and spaces, and a trailing role such as "Priya (Design)" becomes the name plus a
    role. The old `owner` column is left as it is (it mirrors the primary owner from now on). Safe to re-run."""
    conn.executescript(_read_schema())
    if conn.execute("SELECT 1 FROM people LIMIT 1").fetchone():
        return
    by_name = {}
    for kind, table in (("task", "tasks"), ("subtask", "subtasks"), ("test", "tests")):
        for rid, raw in conn.execute(f"SELECT id, owner FROM {table} WHERE owner IS NOT NULL AND TRIM(owner)!='' "
                                     "ORDER BY id").fetchall():
            name, role = _split_person(raw)
            key = name.lower()
            if key not in by_name:
                ini = _free_initials(conn, name)
                cur = conn.execute("INSERT INTO people (name, initials, role) VALUES (?,?,?)", (name, ini, role))
                by_name[key] = cur.lastrowid
            elif role:
                conn.execute("UPDATE people SET role=COALESCE(role, ?) WHERE id=?", (role, by_name[key]))
            conn.execute("INSERT OR IGNORE INTO task_owners (entity_type, entity_id, person_id, position) "
                         "VALUES (?,?,?,0)", (kind, rid, by_name[key]))
            canon = conn.execute("SELECT name FROM people WHERE id=?", (by_name[key],)).fetchone()[0]
            conn.execute(f"UPDATE {table} SET owner=? WHERE id=?", (canon, rid))


def _migrate_v10_to_v11(conn):
    """v11: the Notebook. Only adds note_folders / notes / note_links / notes_fts (from schema.sql);
    nothing existing is touched."""
    conn.executescript(_read_schema())


def _migrate_v11_to_v12(conn):
    """v12: uploaded files (images in notes). Only adds the `files` table; nothing existing is touched."""
    conn.executescript(_read_schema())


def _migrate_v12_to_v13(conn):
    """v13: automated data feeds. Adds `data_feeds` and kpi_defs.mature_days; trial_to_paid reads the
    trials that have had 30 days to convert."""
    conn.executescript(_read_schema())
    if "mature_days" not in {r[1] for r in conn.execute("PRAGMA table_info(kpi_defs)")}:
        conn.execute("ALTER TABLE kpi_defs ADD COLUMN mature_days INTEGER NOT NULL DEFAULT 0")
    conn.execute("UPDATE kpi_defs SET mature_days=30 WHERE metric_key='trial_to_paid'")


def _migrate_v13_to_v14(conn):
    """v14: the weekly update builds itself on a schedule. Adds the period / generated / edited / drafted
    columns. Drafts of past weeks count as edited (kept as they are); a draft for this week or later is treated
    as an untouched build, because the old page saved its automatic draft on almost any click, so the schedule
    rebuilds it. The schedule starts now: no report is built for a cutoff that passed before the upgrade."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(weekly_updates)")}
    for col in WEEKLY_COLS:
        if col not in have:
            conn.execute(f"ALTER TABLE weekly_updates ADD COLUMN {col} TEXT")
    conn.execute("UPDATE weekly_updates SET edited_at=updated_at WHERE edited_at IS NULL AND generated_at IS NULL "
                 "AND week_start<?", (monday_of(_today()),))
    conn.execute("INSERT OR IGNORE INTO settings (key,value) VALUES ('weekly_since', ?)", (_now(),))


def _migrate_v14_to_v15(conn):
    """v15: Boards. A note can be a whiteboard: adds notes.kind ('page' for every existing note)."""
    if "kind" not in {r[1] for r in conn.execute("PRAGMA table_info(notes)")}:
        conn.execute("ALTER TABLE notes ADD COLUMN kind TEXT NOT NULL DEFAULT 'page'")


def _migrate_v15_to_v16(conn):
    """v16: the Growth Update page. Each week's row keeps your Growth Headlines and Next Week Plan (editor JSON)
    and which projects you chose to show. Adds the organic_key_events metric (no data until a feed sends it)."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(weekly_updates)")}
    for col in GROWTH_COLS:
        if col not in have:
            conn.execute(f"ALTER TABLE weekly_updates ADD COLUMN {col} TEXT")
    if conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='kpi_defs'").fetchone():
        conn.execute("INSERT OR IGNORE INTO kpi_defs (metric_key,label,grp,unit,sort_order,agg,fmt,panel) "
                     "VALUES ('organic_key_events','Organic key events','Earned','events',35,'sum','int','organic')")


def _migrate_v16_to_v17(conn):
    """v17: each campaign has a linked project. A campaign is linked to the project most of its tasks already use
    (else one named after it), and its tasks with no project are filed there."""
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='campaigns'").fetchone():
        return
    have = {r[1] for r in conn.execute("PRAGMA table_info(campaigns)")}
    if "project" not in have:
        conn.execute("ALTER TABLE campaigns ADD COLUMN project TEXT")
    if "project_own" not in have:
        conn.execute("ALTER TABLE campaigns ADD COLUMN project_own INTEGER NOT NULL DEFAULT 0")
    for cid, name in conn.execute("SELECT id, name FROM campaigns WHERE project IS NULL").fetchall():
        top = conn.execute("SELECT project FROM tasks WHERE campaign_id=? AND project IS NOT NULL AND TRIM(project)!='' "
                           "GROUP BY project ORDER BY COUNT(*) DESC, MIN(position) LIMIT 1", (cid,)).fetchone()
        _link_project(conn, cid, top[0] if top else name)

def _migrate_v17_to_v18(conn):
    """v18: focus sessions get their own table. Each 'focus_session' row already in the activity log becomes a
    finished session (no events; it started focused_seconds before it was logged, tags as the task has them now)."""
    if conn.execute("SELECT 1 FROM focus_sessions LIMIT 1").fetchone():
        return
    for r in conn.execute("SELECT at, day, entity_id, title, actor, detail FROM activity_log "
                          "WHERE kind='focus_session' ORDER BY id").fetchall():
        d = json.loads(r[5] or "{}")
        secs = int(d.get("focused_seconds") or 0)
        start = (datetime.strptime(r[0], "%Y-%m-%d %H:%M:%S") - timedelta(seconds=secs)).strftime("%Y-%m-%d %H:%M:%S")
        t = conn.execute("SELECT loop, channels, project, campaign_id, priority, status, revenue_linked FROM tasks "
                         "WHERE id=?", (r[2],)).fetchone()
        planned = int(d.get("planned_minutes") or 1)
        conn.execute("INSERT INTO focus_sessions (task_id,title,day,started_at,ended_at,last_seen_at,planned_minutes,"
                     "final_minutes,focused_seconds,outcome,picked,source,actor,loop,channels,project,campaign_id,"
                     "priority,status,revenue_linked) VALUES (?,?,?,?,?,?,?,?,?,?,?,'next',?,?,?,?,?,?,?,?)",
                     (r[2], r[3], start[:10], start, r[0], r[0], planned, planned, secs, d.get("outcome"),
                      d.get("picked") or "spin", r[4] or "ui", *(tuple(t) if t else (None, "[]", None, None, None, None, 0))))


def _migrate_v19_to_v20(conn):
    """v20: a calendar item can have a colour (a name from CAL_COLORS; none = the default white). Additive."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(calendar_items)")}
    if have and "color" not in have:
        conn.execute("ALTER TABLE calendar_items ADD COLUMN color TEXT")


def _migrate_v20_to_v21(conn):
    """v21: campaign notes. A note or folder with a campaign_id belongs to that campaign only and never shows in the
    Notebook (NULL = the Notebook, as every existing row). Additive."""
    for table, index in (("notes", "idx_notes_campaign"), ("note_folders", "idx_note_folders_campaign")):
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if have and "campaign_id" not in have:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN campaign_id INTEGER")
        if have:
            conn.execute(f"CREATE INDEX IF NOT EXISTS {index} ON {table}(campaign_id)")


def _migrate_v21_to_v22(conn):
    """v22: workstream leads, one person per workstream of a campaign. Additive (a new table; same as schema.sql)."""
    conn.execute("CREATE TABLE IF NOT EXISTS campaign_leads (campaign_id INTEGER NOT NULL, workstream TEXT NOT NULL, "
                 "person_id INTEGER NOT NULL, PRIMARY KEY (campaign_id, workstream))")


def _migrate_v22_to_v23(conn):
    """v23: editable comments. `edited_at` is NULL until a comment is changed after the grace period. Additive."""
    have = {r[1] for r in conn.execute("PRAGMA table_info(comments)")}
    if have and "edited_at" not in have:
        conn.execute("ALTER TABLE comments ADD COLUMN edited_at TEXT")


def _split_person(raw):
    m = re.match(r"^\s*(.*?)\s*\((.*)\)\s*$", str(raw))
    if m and m.group(1):
        return m.group(1).strip(), m.group(2).strip() or None
    return " ".join(str(raw).split()), None


def _free_initials(conn, name, exclude=None):
    """Shortest upper-case prefix of the name that no one else uses (J, then Ja, ...)."""
    taken = {r[0].lower() for r in conn.execute("SELECT initials FROM people WHERE id IS NOT ?", (exclude,))}
    base = re.sub(r"[^A-Za-z0-9]", "", name) or "X"
    for n in range(1, len(base) + 1):
        cand = base[:n].upper()
        if cand.lower() not in taken:
            return cand
    n = 2
    while f"{base.upper()}{n}".lower() in taken:
        n += 1
    return f"{base.upper()}{n}"


def _migrate_v1_to_v2(conn):
    """v1 -> v2: channel -> channels list, is_top3 -> top3_rank, est_minutes -> est text,
    test statuses to Won/Lost/Inconclusive, plus the new tables and columns."""
    conn.executescript("""
        DROP INDEX IF EXISTS idx_tasks_status;
        DROP INDEX IF EXISTS idx_tasks_loop;
        ALTER TABLE tasks RENAME TO tasks_v1;
        ALTER TABLE tests RENAME TO tests_v1;
    """)
    have = {r[1] for r in conn.execute("PRAGMA table_info(kpi_defs)")}
    for name, ddl in (("agg", "TEXT NOT NULL DEFAULT 'sum'"), ("numerator_key", "TEXT"),
                      ("denominator_key", "TEXT"), ("fmt", "TEXT NOT NULL DEFAULT 'int'"),
                      ("panel", "TEXT"), ("headline", "INTEGER NOT NULL DEFAULT 0")):
        if name not in have:
            conn.execute(f"ALTER TABLE kpi_defs ADD COLUMN {name} {ddl}")
    have = {r[1] for r in conn.execute("PRAGMA table_info(weekly_updates)")}
    if "options" not in have:
        conn.execute("ALTER TABLE weekly_updates ADD COLUMN options TEXT")
    conn.executescript(_read_schema())      # creates the new tasks/tests and new tables

    rank = 0
    for r in conn.execute("SELECT * FROM tasks_v1 ORDER BY id").fetchall():
        r = dict(r)
        is_rank = None
        if r["is_top3"] and r["status"] != "Completed" and rank < TOP3_MAX:
            rank += 1
            is_rank = rank
        conn.execute(
            """INSERT INTO tasks (id,title,status,loop,channels,est,due_date,top3_rank,revenue_linked,
               revenue_note,notes,created_at,updated_at,completed_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (r["id"], r["title"], r["status"], r["loop"],
             json.dumps([r["channel"]] if r["channel"] else []),
             f"{r['est_minutes']}m" if r["est_minutes"] else None, r["due_date"], is_rank,
             1 if (r["revenue_note"] or "").strip() else 0,
             r["revenue_note"], r["notes"], r["created_at"], r["updated_at"], r["completed_at"]))
    status_map = {"Planned": "Planned", "Running": "Running",
                  "Concluded": "Inconclusive", "Abandoned": "Inconclusive"}
    for r in conn.execute("SELECT * FROM tests_v1 ORDER BY id").fetchall():
        r = dict(r)
        conn.execute(
            """INSERT INTO tests (id,title,hypothesis,informing_data,status,loop,channels,result,
               opened_at,closed_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (r["id"], r["title"], r["hypothesis"], r["informing_data"],
             status_map.get(r["status"], "Planned"), r["loop"],
             json.dumps([r["channel"]] if r["channel"] else []), r["result"],
             r["opened_at"], r["closed_at"], r["updated_at"]))
    conn.executescript("DROP TABLE tasks_v1; DROP TABLE tests_v1;")


# ---------------------------------------------------------------------- helpers

def _rows(cur, fn=None):
    out = [dict(r) for r in cur.fetchall()]
    return [fn(r) for r in out] if fn else out


def _one(cur, fn=None):
    r = cur.fetchone()
    if not r:
        return None
    d = dict(r)
    return fn(d) if fn else d


CLOCK = datetime.now        # tests replace this to simulate other days and times


def _nowdt():
    return CLOCK()


def _now():
    return _nowdt().strftime("%Y-%m-%d %H:%M:%S")


def _today():
    return _nowdt().date().isoformat()


# Who made a change: 'ui' (the page), 'claude' (the MCP server), or 'system'. The API sets it per
# request and the MCP server sets it once at start-up; it is recorded in the activity log.
_ACTOR = contextvars.ContextVar("actor", default=None)
DEFAULT_ACTOR = "system"


def set_actor(name):
    """Tag changes made in the current request/thread (the API uses this per request)."""
    _ACTOR.set(name)


def set_default_actor(name):
    """Tag every change made by this process (the MCP server sets this to 'claude')."""
    global DEFAULT_ACTOR
    DEFAULT_ACTOR = name


def _log(c, kind, entity_type=None, entity_id=None, title=None, **detail):
    """Append one row to the activity log, inside the caller's transaction."""
    now = _now()
    c.execute("INSERT INTO activity_log (at,day,kind,entity_type,entity_id,title,actor,detail) "
              "VALUES (?,?,?,?,?,?,?,?)",
              (now, now[:10], kind, entity_type, entity_id, title, _ACTOR.get() or DEFAULT_ACTOR,
               json.dumps(detail) if detail else None))


EDIT_BURST = timedelta(minutes=2)     # edits to one thing by one actor this close together share one log row
LOG_TEXT_MAX = 120                    # longer short-text values are cut in the log
# Long text is logged as its length only ("notes": [120, 245]); a test's writeup as its length in characters of JSON.
LOG_LENGTH_ONLY = ("notes", "hypothesis", "informing_data", "design", "result_note", "next_step", "writeup",
                   "objective", "why", "close_note")
TASK_EDIT = ("title", "loop", "channels", "project", "workstream", "priority", "start_date", "end_date", "due_date",
             "est", "top3_rank", "revenue_linked", "revenue_note", "comment", "notes")
SUB_EDIT = ("title", "priority", "due_date")
TEST_EDIT = tuple(f for f in TEST_FIELDS if f != "status")
CAMPAIGN_EDIT = tuple(f for f in CAMPAIGN_FIELDS if f != "project")      # a new project is logged as campaign_project
CAL_EDIT = ("title", "kind", "start_date", "end_date", "loop", "notes", "campaign_id", "color")


def _logval(field, v):
    if field in LOG_LENGTH_ONLY:
        return len(v or "")
    if field in ("channels", "workstreams") and isinstance(v, str):
        return json.loads(v or "[]")
    if field == "revenue_linked":
        return bool(v)
    if isinstance(v, str) and len(v) > LOG_TEXT_MAX:
        return v[:LOG_TEXT_MAX - 1] + "…"
    return v


def _changes(old, new, fields):
    """{field: [before, after]} for each of `fields` that differs between two rows, as the log keeps values."""
    out = {}
    for f in fields:
        if f in old and f in new and _logval(f, old[f]) != _logval(f, new[f]):
            out[f] = [_logval(f, old[f]), _logval(f, new[f])]
    return out


def _log_changes(c, kind, entity_type, entity_id, title, changes, extra=None, **detail):
    """Log field changes ({field: [before, after]}) as one activity row, detail {changes, until, ...}. A row of the
    same kind for the same thing by the same actor whose last edit (`until`) is within EDIT_BURST takes these in
    instead: it keeps each field's first value, and a field that ends where it began drops out (a row left with no
    changes is removed, since nothing changed). Things without an id (groups) are matched by title.
    extra(changes) -> more detail worked out from the merged changes."""
    if not changes:
        return
    now, actor = _now(), _ACTOR.get() or DEFAULT_ACTOR
    q = ("SELECT id, detail FROM activity_log WHERE kind=? AND actor=? AND entity_type IS ? AND entity_id IS ? "
         "AND day=?")
    args = [kind, actor, entity_type, entity_id, now[:10]]
    if entity_id is None:
        q += " AND title IS ?"
        args.append(title)
    last = _one(c.execute(q + " ORDER BY id DESC LIMIT 1", args))
    cut = (_nowdt() - EDIT_BURST).strftime("%Y-%m-%d %H:%M:%S")
    if last:
        d = json.loads(last["detail"] or "{}")
        if d.get("until", "") >= cut:
            merged = d.get("changes") or {}
            for f, (a, b) in changes.items():
                merged[f] = [merged[f][0], b] if f in merged else [a, b]
            merged = {f: v for f, v in merged.items() if v[0] != v[1]}
            if not merged:
                c.execute("DELETE FROM activity_log WHERE id=?", (last["id"],))
                return
            d.update(detail, changes=merged, until=now, **(extra(merged) if extra else {}))
            c.execute("UPDATE activity_log SET detail=?, title=? WHERE id=?", (json.dumps(d), title, last["id"]))
            return
    _log(c, kind, entity_type, entity_id, title, **detail, changes=changes, until=now,
         **(extra(changes) if extra else {}))


def _days_moved(changes):
    a, b = changes["due_date"]
    return {"days": (_d(b) - _d(a)).days}


def _d(s):
    return datetime.strptime(s, "%Y-%m-%d").date()


def _check(value, allowed, name, nullable=True):
    if value is None or value == "":
        if nullable:
            return None
        raise DashboardError(f"{name} is required")
    if value not in allowed:
        raise DashboardError(f"invalid {name} '{value}'; allowed: {', '.join(allowed)}")
    return value


def _check_date(value, name="date"):
    if value in (None, ""):
        return None
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except (ValueError, TypeError):
        raise DashboardError(f"{name} must be YYYY-MM-DD, got '{value}'")
    return value


def _jlist(v):
    if v is None or v == "":
        return []
    if isinstance(v, str):
        s = v.strip()
        if s.startswith("["):
            try:
                return list(json.loads(s))
            except ValueError:
                raise DashboardError(f"bad list: {v!r}")
        return [p.strip() for p in s.split(",") if p.strip()]
    try:
        return list(v)
    except TypeError:
        raise DashboardError(f"expected a list, got {v!r}")


def _channels(v):
    out = []
    for ch in _jlist(v):
        _check(ch, CHANNELS, "channel")
        if ch not in out:
            out.append(ch)
    return out


def _text(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


# ----------------------------------------------------------------------- people / owners

OWNER_KINDS = ("task", "subtask", "test")
OWNER_TABLES = {"task": "tasks", "subtask": "subtasks", "test": "tests"}


def _person_out(r):
    r["active"] = bool(r["active"])
    return r


def _person_select():
    return ("SELECT people.*, (SELECT COUNT(*) FROM task_owners WHERE person_id=people.id) AS assigned "
            "FROM people")


def list_people(include_archived=False):
    q = _person_select() + ("" if include_archived else " WHERE active=1") + " ORDER BY LOWER(name)"
    with tx() as c:
        return _rows(c.execute(q), _person_out)


def get_person(person_id):
    with tx() as c:
        return _one(c.execute(_person_select() + " WHERE id=?", (person_id,)), _person_out)


def add_person(name, initials=None, role=None):
    """Add someone to the owner list. A name that was archived is brought back instead of duplicated."""
    name = _text(name)
    if not name:
        raise DashboardError("name is required")
    name = " ".join(name.split())
    with tx() as c:
        have = c.execute("SELECT id, active FROM people WHERE LOWER(name)=?", (name.lower(),)).fetchone()
        if have:
            if not have[1]:
                c.execute("UPDATE people SET active=1 WHERE id=?", (have[0],))
                _log(c, "person_restored", "person", have[0], name)
            return _one(c.execute(_person_select() + " WHERE id=?", (have[0],)), _person_out)
        ini = _text(initials)
        if ini:
            if c.execute("SELECT 1 FROM people WHERE LOWER(initials)=?", (ini.lower(),)).fetchone():
                raise DashboardError(f"initials '{ini}' are already used")
        else:
            ini = _free_initials(c, name)
        cur = c.execute("INSERT INTO people (name, initials, role) VALUES (?,?,?)", (name, ini, _text(role)))
        _log(c, "person_added", "person", cur.lastrowid, name)
        return _one(c.execute(_person_select() + " WHERE id=?", (cur.lastrowid,)), _person_out)


def update_person(person_id, name=None, initials=None, role=None):
    """Rename someone or change their initials / role. A new name is copied to the text owner column of
    every row they are the primary owner of, so older readers stay in step."""
    with tx() as c:
        row = _one(c.execute("SELECT * FROM people WHERE id=?", (person_id,)))
        if not row:
            raise DashboardError(f"person {person_id} not found")
        sets = {}
        if name is not None:
            n = " ".join((_text(name) or "").split())
            if not n:
                raise DashboardError("name is required")
            if c.execute("SELECT 1 FROM people WHERE LOWER(name)=? AND id!=?", (n.lower(), person_id)).fetchone():
                raise DashboardError(f"'{n}' is already on the list")
            sets["name"] = n
        if initials is not None:
            i = _text(initials)
            if not i:
                raise DashboardError("initials are required")
            if c.execute("SELECT 1 FROM people WHERE LOWER(initials)=? AND id!=?", (i.lower(), person_id)).fetchone():
                raise DashboardError(f"initials '{i}' are already used")
            sets["initials"] = i
        if role is not None:
            sets["role"] = _text(role)
        if not sets:
            raise DashboardError("nothing to update")
        c.execute(f"UPDATE people SET {', '.join(k + '=?' for k in sets)} WHERE id=?", [*sets.values(), person_id])
        if "name" in sets:
            for kind, table in OWNER_TABLES.items():
                c.execute(f"UPDATE {table} SET owner=? WHERE id IN (SELECT entity_id FROM task_owners "
                          "WHERE entity_type=? AND person_id=? AND position=0)", (sets["name"], kind, person_id))
            _log(c, "person_renamed", "person", person_id, sets["name"], frm=row["name"])
        return _one(c.execute(_person_select() + " WHERE id=?", (person_id,)), _person_out)


def archive_person(person_id):
    """Take someone off the list for new assignments. Their existing tasks keep them."""
    with tx() as c:
        row = c.execute("SELECT name FROM people WHERE id=?", (person_id,)).fetchone()
        if not row:
            raise DashboardError(f"person {person_id} not found")
        c.execute("UPDATE people SET active=0 WHERE id=?", (person_id,))
        _log(c, "person_archived", "person", person_id, row[0])
        return _one(c.execute(_person_select() + " WHERE id=?", (person_id,)), _person_out)


def restore_person(person_id):
    with tx() as c:
        row = c.execute("SELECT name FROM people WHERE id=?", (person_id,)).fetchone()
        if not row:
            raise DashboardError(f"person {person_id} not found")
        c.execute("UPDATE people SET active=1 WHERE id=?", (person_id,))
        _log(c, "person_restored", "person", person_id, row[0])
        return _one(c.execute(_person_select() + " WHERE id=?", (person_id,)), _person_out)


def delete_person(person_id, unassign=False):
    """Delete someone for good. Refused while they own anything or lead a workstream, unless unassign=True, which
    first removes them from every task, subtask and test (each keeps its other owners) and clears the workstreams
    they lead. Archiving is the gentler choice."""
    with tx() as c:
        row = c.execute("SELECT name FROM people WHERE id=?", (person_id,)).fetchone()
        if not row:
            raise DashboardError(f"person {person_id} not found")
        rows = c.execute("SELECT entity_type, entity_id FROM task_owners WHERE person_id=?", (person_id,)).fetchall()
        leads = c.execute("SELECT campaign_id, workstream FROM campaign_leads WHERE person_id=?", (person_id,)).fetchall()
        if (rows or leads) and not unassign:
            has = [f"owns {len(rows)} item(s)"] * bool(rows) + [f"leads {len(leads)} workstream(s)"] * bool(leads)
            raise DashboardError(f"{row[0]} {' and '.join(has)}; archive them instead, or pass "
                                 "unassign=true to remove them from those first")
        c.execute("DELETE FROM task_owners WHERE person_id=?", (person_id,))
        c.execute("DELETE FROM campaign_leads WHERE person_id=?", (person_id,))
        for kind, rid in rows:
            _renumber_owners(c, kind, rid)
        c.execute("DELETE FROM people WHERE id=?", (person_id,))
        _log(c, "person_deleted", "person", person_id, row[0], unassigned=len(rows), leads_cleared=len(leads))
    return {"deleted": person_id, "unassigned": len(rows), "leads_cleared": len(leads)}


def _renumber_owners(c, kind, entity_id):
    """Close gaps in positions and mirror the primary owner's name into the row's owner text."""
    ids = [r[0] for r in c.execute("SELECT person_id FROM task_owners WHERE entity_type=? AND entity_id=? "
                                   "ORDER BY position, person_id", (kind, entity_id))]
    for pos, pid in enumerate(ids):
        c.execute("UPDATE task_owners SET position=? WHERE entity_type=? AND entity_id=? AND person_id=?",
                  (pos, kind, entity_id, pid))
    first = c.execute("SELECT name FROM people WHERE id=?", (ids[0],)).fetchone() if ids else None
    c.execute(f"UPDATE {OWNER_TABLES[kind]} SET owner=? WHERE id=?", (first[0] if first else None, entity_id))


def _resolve_people(c, owners):
    """A list of person ids and/or names -> person ids (a new name creates a person; archived names are
    brought back). Order is kept, duplicates dropped."""
    ids = []
    for o in _jlist(owners):
        if isinstance(o, dict):
            o = o.get("id", o.get("name"))
        if isinstance(o, int) or (isinstance(o, str) and o.strip().isdigit()):
            pid = int(o)
            if not c.execute("SELECT 1 FROM people WHERE id=?", (pid,)).fetchone():
                raise DashboardError(f"person {pid} not found")
        else:
            name = " ".join((_text(o) or "").split())
            if not name:
                continue
            m, role = _split_person(name)
            r = c.execute("SELECT id, active FROM people WHERE LOWER(name)=?", (m.lower(),)).fetchone()
            if r:
                pid = r[0]
                if not r[1]:
                    c.execute("UPDATE people SET active=1 WHERE id=?", (pid,))
            else:
                pid = c.execute("INSERT INTO people (name, initials, role) VALUES (?,?,?)",
                                (m, _free_initials(c, m), role)).lastrowid
                _log(c, "person_added", "person", pid, m)
        if pid not in ids:
            ids.append(pid)
    return ids


def _split_owner_args(fields):
    """Pull `owners` (a list) or the older single `owner` out of a write's fields. Returns
    (fields_without_them, owners or None); None means "leave the owners alone"."""
    f = dict(fields)
    owners, given = None, False
    if "owners" in f:
        owners, given = f.pop("owners"), True
    if "owner" in f:
        single = f.pop("owner")
        if not given:
            owners, given = ([] if _text(single) is None else [single]), True
    return f, (owners if given else None)


def _set_owners(c, kind, entity_id, owners, title=None):
    """Replace the owners of one task / subtask / test (first one is primary) and log what changed."""
    ids = _resolve_people(c, owners)
    before = [r[0] for r in c.execute("SELECT person_id FROM task_owners WHERE entity_type=? AND entity_id=? "
                                      "ORDER BY position", (kind, entity_id))]
    if before == ids:
        return
    c.execute("DELETE FROM task_owners WHERE entity_type=? AND entity_id=?", (kind, entity_id))
    for pos, pid in enumerate(ids):
        c.execute("INSERT INTO task_owners (entity_type, entity_id, person_id, position) VALUES (?,?,?,?)",
                  (kind, entity_id, pid, pos))
    _renumber_owners(c, kind, entity_id)
    names = dict(c.execute("SELECT id, name FROM people").fetchall())
    for pid in ids:
        if pid not in before:
            _log(c, "owner_added", kind, entity_id, title, person=names[pid])
    for pid in before:
        if pid not in ids:
            _log(c, "owner_removed", kind, entity_id, title, person=names.get(pid))


def set_owners(kind, entity_id, owners):
    """Set the full owner list of a task, subtask or test. Returns the updated row."""
    if kind not in OWNER_KINDS:
        raise DashboardError(f"kind must be one of: {', '.join(OWNER_KINDS)}")
    sel = {"task": (TASK_SELECT, "tasks", _task_out), "subtask": (SUBTASK_SELECT, "subtasks", _sub_out),
           "test": (TEST_SELECT, "tests", _test_out)}[kind]
    with tx() as c:
        row = c.execute(f"SELECT title FROM {sel[1]} WHERE id=?", (entity_id,)).fetchone()
        if not row:
            raise DashboardError(f"{kind} {entity_id} not found")
        _set_owners(c, kind, entity_id, owners, row[0])
        return _one(c.execute(sel[0] + f" WHERE {sel[1]}.id=?", (entity_id,)), sel[2])


def _drop_owners(c, kind, entity_id):
    c.execute("DELETE FROM task_owners WHERE entity_type=? AND entity_id=?", (kind, entity_id))


def _owner_filter(q, args, table, kind, owner):
    """Add "has this owner" (a name, or a person id) to a list query, matching any of the row's owners."""
    q.append(f"AND EXISTS (SELECT 1 FROM task_owners o JOIN people p ON p.id=o.person_id "
             f"WHERE o.entity_type='{kind}' AND o.entity_id={table}.id AND (LOWER(p.name)=LOWER(?) OR p.id=?))")
    args.extend([str(owner), int(owner) if str(owner).isdigit() else -1])


# ------------------------------------------------------------------------ tasks

def _with_owners(d):
    d["owners"] = json.loads(d.pop("owners_json", None) or "[]")
    for o in d["owners"]:
        o["active"] = bool(o.get("active"))
    return d


def _task_out(d):
    _with_owners(d)
    d["channels"] = json.loads(d.get("channels") or "[]")
    d["is_top3"] = d.get("top3_rank") is not None
    d.setdefault("comment_count", 0)
    d["revenue_linked"] = bool(d.get("revenue_linked"))
    return d


def _prep_task_fields(fields):
    f = dict(fields)
    if "channel" in f:                         # convenience alias for a single channel
        ch = f.pop("channel")
        f.setdefault("channels", ch)
    if "is_top3" in f:                         # convenience: true = first free slot
        v = f.pop("is_top3")
        f.setdefault("top3_rank", AUTO_RANK if v else None)
    out = {}
    for k, v in f.items():
        if k not in TASK_FIELDS:
            raise DashboardError(f"unknown task field '{k}'")
        if k == "title":
            if not (v and str(v).strip()):
                raise DashboardError("title is required")
            v = str(v).strip()
        elif k == "status":
            v = _check(v, STATUSES, "status", nullable=False)
        elif k == "priority":
            v = _check(v, PRIORITIES, "priority", nullable=False)
        elif k == "loop":
            v = _check(v, LOOPS, "loop")
        elif k == "channels":
            v = json.dumps(_channels(v))
        elif k in ("start_date", "end_date", "due_date"):
            v = _check_date(v, k)
        elif k == "revenue_linked":
            v = 1 if v else 0
        elif k == "campaign_id":
            if v in (None, "", 0):
                v = None
            else:
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    raise DashboardError(f"campaign_id must be a campaign number, got {v!r}")
        elif k == "top3_rank":
            if v in (None, ""):
                v = None
            elif v != AUTO_RANK:
                try:
                    v = int(v)
                except (TypeError, ValueError):
                    raise DashboardError(f"top3_rank must be 1, 2 or 3, got {v!r}")
                if v not in (1, 2, 3):
                    raise DashboardError(f"top3_rank must be 1, 2 or 3, got {v}")
        elif k in TEXT_TASK:
            v = _text(v)
        out[k] = v
    s, e = out.get("start_date"), out.get("end_date") or out.get("due_date")
    if s and e and s > e:
        raise DashboardError("start_date is after the end/due date")
    return out


def _resolve_rank(c, rank, exclude_id):
    """Pick/validate a Top 3 slot. Only open tasks hold slots (finished ones keep their rank
    as a record of today's Top 3 but don't block it)."""
    taken = {r[0]: r[1] for r in c.execute(
        "SELECT top3_rank, id FROM tasks WHERE top3_rank IS NOT NULL AND status!='Completed' "
        "AND id IS NOT ?", (exclude_id,))}
    if rank == AUTO_RANK:
        for n in (1, 2, 3):
            if n not in taken:
                return n
        raise DashboardError(f"Top {TOP3_MAX} is full; remove one first")
    if rank in taken:
        raise DashboardError(f"Top 3 slot {rank} is taken by task {taken[rank]}; use set_top3 to reorder")
    return rank


def _apply_campaign_fields(c, f, current=None):
    """Validate campaign_id / workstream in `f` (a task's prepared fields, edited in place).
    Moving a task to another campaign, or out of one, clears its workstream unless a new one is given;
    a workstream the campaign doesn't have yet is added to its list."""
    old = current["campaign_id"] if current else None
    cid = f["campaign_id"] if "campaign_id" in f else old
    if cid is not None and not c.execute("SELECT 1 FROM campaigns WHERE id=?", (cid,)).fetchone():
        raise DashboardError(f"campaign {cid} not found")
    if "campaign_id" in f and cid != old and "workstream" not in f:
        f["workstream"] = None
    ws = f.get("workstream")
    if ws is not None:
        if cid is None:
            raise DashboardError("a workstream needs a campaign: set campaign_id as well")
        _ensure_workstream(c, cid, ws)


def get_task(task_id):
    with tx() as c:
        return _one(c.execute(TASK_SELECT + " WHERE tasks.id=?", (task_id,)), _task_out)


def add_task(title, **fields):
    fields["title"] = title
    fields, owners = _split_owner_args(fields)
    f = _prep_task_fields(fields)
    f.setdefault("status", "Planned")
    if f.get("revenue_note") and "revenue_linked" not in f:
        f["revenue_linked"] = 1                    # giving a revenue reason implies the link
    with tx() as c:
        rank = f.pop("top3_rank", None)
        if rank is not None and f["status"] != "Completed":
            rank = _resolve_rank(c, rank, None)
        elif rank == AUTO_RANK:
            rank = None
        f["top3_rank"] = rank
        _apply_campaign_project(c, f)
        _apply_campaign_fields(c, f)
        _ensure_group(c, "task", f.get("project"))
        f["position"] = c.execute("SELECT COALESCE(MAX(position)+1, 0) FROM tasks").fetchone()[0]   # new tasks go last
        cols = ", ".join(f)
        marks = ", ".join("?" for _ in f)
        cur = c.execute(f"INSERT INTO tasks ({cols}) VALUES ({marks})", list(f.values()))
        tid = cur.lastrowid
        if f["status"] == "Completed":
            c.execute("UPDATE tasks SET completed_at=? WHERE id=?", (_now(), tid))
        _log(c, "task_created", "task", tid, f["title"], loop=f.get("loop"), project=f.get("project"))
        if owners:
            _set_owners(c, "task", tid, owners, f["title"])
        if f["status"] == "Completed":
            _log(c, "task_completed", "task", tid, f["title"], loop=f.get("loop"))
        return _one(c.execute(TASK_SELECT + " WHERE tasks.id=?", (tid,)), _task_out)


def update_task(task_id, **fields):
    fields, owners = _split_owner_args(fields)
    f = _prep_task_fields(fields)
    if not f and owners is None:
        raise DashboardError("nothing to update")
    with tx() as c:
        cur_row = _one(c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)))
        if not cur_row:
            raise DashboardError(f"task {task_id} not found")
        new_status = f.get("status", cur_row["status"])
        was_done = cur_row["status"] == "Completed"
        if new_status == "Completed":
            if f.get("top3_rank") is not None and was_done:
                raise DashboardError("completed tasks can't be put in the Top 3")
            f.pop("top3_rank", None)               # a finished task keeps the rank it had
        elif f.get("top3_rank") is not None:
            f["top3_rank"] = _resolve_rank(c, f["top3_rank"], task_id)
        elif was_done and "top3_rank" not in f and cur_row["top3_rank"] is not None:
            # reopening: take the old slot back only if nobody else holds it
            try:
                _resolve_rank(c, cur_row["top3_rank"], task_id)
            except DashboardError:
                f["top3_rank"] = None
        sets = dict(f)
        if "status" in f:
            if f["status"] == "Completed" and cur_row["status"] != "Completed":
                sets["completed_at"] = _now()
            elif f["status"] != "Completed" and cur_row["status"] == "Completed":
                sets["completed_at"] = None        # reopened
        s = sets.get("start_date", cur_row["start_date"])
        e = sets.get("end_date", cur_row["end_date"]) or sets.get("due_date", cur_row["due_date"])
        if s and e and s > e:
            raise DashboardError("start_date is after the end/due date")
        _apply_campaign_project(c, f, cur_row)
        _apply_campaign_fields(c, f, cur_row)
        sets.update({k: f[k] for k in ("campaign_id", "workstream", "project") if k in f})
        _ensure_group(c, "task", f.get("project"))
        sets["updated_at"] = _now()
        assign = ", ".join(f"{k}=?" for k in sets)
        c.execute(f"UPDATE tasks SET {assign} WHERE id=?", [*sets.values(), task_id])
        if "status" in f and f["status"] != cur_row["status"]:
            kind = "task_completed" if f["status"] == "Completed" else \
                   "task_reopened" if was_done else "task_status"
            _log(c, kind, "task", task_id, cur_row["title"], loop=cur_row["loop"],
                 frm=cur_row["status"], to=f["status"])
        if owners is not None:
            _set_owners(c, "task", task_id, owners, cur_row["title"])
        if "campaign_id" in f and f["campaign_id"] != cur_row["campaign_id"]:
            _log(c, "task_campaign", "task", task_id, cur_row["title"],
                 frm=cur_row["campaign_id"], to=f["campaign_id"])
        new_row = _one(c.execute("SELECT * FROM tasks WHERE id=?", (task_id,)))
        ch = _changes(cur_row, new_row, [k for k in TASK_EDIT if k in sets and not (k == "top3_rank" and "status" in f)])
        due = ch.get("due_date")
        if due and due[0] and due[1]:                     # a due date moved (not set or cleared): its own record
            del ch["due_date"]
            _log_changes(c, "task_rescheduled", "task", task_id, new_row["title"], {"due_date": due},
                         extra=_days_moved, loop=new_row["loop"])
        _log_changes(c, "task_edited", "task", task_id, new_row["title"], ch, loop=new_row["loop"])
        return _one(c.execute(TASK_SELECT + " WHERE tasks.id=?", (task_id,)), _task_out)


def complete_task(task_id):
    return update_task(task_id, status="Completed")


def delete_task(task_id):
    """Delete a task together with its subtasks and every comment attached to them."""
    with tx() as c:
        gone = c.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not gone:
            raise DashboardError(f"task {task_id} not found")
        _log(c, "task_deleted", "task", task_id, gone[0])
        for table in ("comments", "attachments"):
            c.execute(f"DELETE FROM {table} WHERE entity_type='subtask' AND entity_id IN "
                      "(SELECT id FROM subtasks WHERE task_id=?)", (task_id,))
        for (sid,) in c.execute("SELECT id FROM subtasks WHERE task_id=?", (task_id,)).fetchall():
            _drop_owners(c, "subtask", sid)
        _drop_owners(c, "task", task_id)
        c.execute("DELETE FROM subtasks WHERE task_id=?", (task_id,))
        c.execute("DELETE FROM tasks WHERE id=?", (task_id,))
        c.execute("DELETE FROM comments WHERE entity_type='task' AND entity_id=?", (task_id,))
        c.execute("DELETE FROM attachments WHERE entity_type='task' AND entity_id=?", (task_id,))
    return {"deleted": task_id}


# ---------------------------------------------------------------------- subtasks

def _sub_out(d):
    return _with_owners(d)


def _prep_sub_fields(fields):
    out = {}
    for k, v in fields.items():
        if k not in SUB_FIELDS:
            raise DashboardError(f"unknown subtask field '{k}'")
        if k == "title":
            if not (v and str(v).strip()):
                raise DashboardError("title is required")
            v = str(v).strip()
        elif k == "status":
            v = _check(v, STATUSES, "status", nullable=False)
        elif k == "priority":
            v = _check(v, PRIORITIES, "priority", nullable=False)
        elif k == "due_date":
            v = _check_date(v, "due_date")
        out[k] = v
    return out


def get_subtask(subtask_id):
    with tx() as c:
        return _one(c.execute(SUBTASK_SELECT + " WHERE subtasks.id=?", (subtask_id,)), _sub_out)


def add_subtask(task_id, title, **fields):
    """Add a subtask to a task. It goes at the end of that task's list."""
    fields["title"] = title
    fields, owners = _split_owner_args(fields)
    f = _prep_sub_fields(fields)
    f.setdefault("status", "Planned")
    with tx() as c:
        parent = c.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
        if not parent:
            raise DashboardError(f"task {task_id} not found")
        pos = c.execute("SELECT COALESCE(MAX(position)+1, 0) FROM subtasks WHERE task_id=?",
                        (task_id,)).fetchone()[0]
        f["task_id"], f["position"] = task_id, pos
        cols = ", ".join(f)
        marks = ", ".join("?" for _ in f)
        cur = c.execute(f"INSERT INTO subtasks ({cols}) VALUES ({marks})", list(f.values()))
        sid = cur.lastrowid
        if f["status"] == "Completed":
            c.execute("UPDATE subtasks SET completed_at=? WHERE id=?", (_now(), sid))
        _log(c, "subtask_created", "subtask", sid, f["title"], task_id=task_id, parent=parent[0])
        if owners:
            _set_owners(c, "subtask", sid, owners, f["title"])
        if f["status"] == "Completed":
            _log(c, "subtask_completed", "subtask", sid, f["title"], task_id=task_id, parent=parent[0])
        return _one(c.execute(SUBTASK_SELECT + " WHERE subtasks.id=?", (sid,)), _sub_out)


def update_subtask(subtask_id, **fields):
    fields, owners = _split_owner_args(fields)
    f = _prep_sub_fields(fields)
    if not f and owners is None:
        raise DashboardError("nothing to update")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM subtasks WHERE id=?", (subtask_id,)))
        if not row:
            raise DashboardError(f"subtask {subtask_id} not found")
        sets = dict(f)
        if "status" in f:
            if f["status"] == "Completed" and row["status"] != "Completed":
                sets["completed_at"] = _now()
            elif f["status"] != "Completed" and row["status"] == "Completed":
                sets["completed_at"] = None            # reopened
        sets["updated_at"] = _now()
        assign = ", ".join(f"{k}=?" for k in sets)
        c.execute(f"UPDATE subtasks SET {assign} WHERE id=?", [*sets.values(), subtask_id])
        if owners is not None:
            _set_owners(c, "subtask", subtask_id, owners, row["title"])
        if "status" in f and f["status"] != row["status"]:
            parent = c.execute("SELECT title FROM tasks WHERE id=?", (row["task_id"],)).fetchone()
            kind = "subtask_completed" if f["status"] == "Completed" else \
                   "subtask_reopened" if row["status"] == "Completed" else "subtask_status"
            _log(c, kind, "subtask", subtask_id, row["title"], task_id=row["task_id"],
                 parent=parent[0] if parent else None, frm=row["status"], to=f["status"])
        new_row = _one(c.execute("SELECT * FROM subtasks WHERE id=?", (subtask_id,)))
        _log_changes(c, "subtask_edited", "subtask", subtask_id, new_row["title"],
                     _changes(row, new_row, [k for k in SUB_EDIT if k in f]), task_id=row["task_id"])
        return _one(c.execute(SUBTASK_SELECT + " WHERE subtasks.id=?", (subtask_id,)), _sub_out)


def complete_subtask(subtask_id):
    return update_subtask(subtask_id, status="Completed")


def delete_subtask(subtask_id):
    with tx() as c:
        row = c.execute("SELECT title, task_id FROM subtasks WHERE id=?", (subtask_id,)).fetchone()
        if not row:
            raise DashboardError(f"subtask {subtask_id} not found")
        c.execute("DELETE FROM subtasks WHERE id=?", (subtask_id,))
        _drop_owners(c, "subtask", subtask_id)
        c.execute("DELETE FROM comments WHERE entity_type='subtask' AND entity_id=?", (subtask_id,))
        c.execute("DELETE FROM attachments WHERE entity_type='subtask' AND entity_id=?", (subtask_id,))
        _log(c, "subtask_deleted", "subtask", subtask_id, row[0], task_id=row[1])
    return {"deleted": subtask_id}


def list_subtasks(task_id=None, include_completed=True):
    """Subtasks in the order they were added; for one task, or for every task."""
    q, args = [SUBTASK_SELECT + " WHERE 1=1"], []
    if task_id is not None:
        q.append("AND task_id=?"); args.append(task_id)
    if not include_completed:
        q.append("AND status!='Completed'")
    q.append("ORDER BY task_id, position, id")
    with tx() as c:
        return _rows(c.execute(" ".join(q), args), _sub_out)


def reorder_subtasks(task_id, ids):
    """Put a task's subtasks in the given order (any not listed keep their order, after the listed ones)."""
    ids = list(dict.fromkeys(int(i) for i in ids))
    with tx() as c:
        have = [r[0] for r in c.execute("SELECT id FROM subtasks WHERE task_id=? ORDER BY position, id", (task_id,))]
        for i in ids:
            if i not in have:
                raise DashboardError(f"subtask {i} does not belong to task {task_id}")
        final = ids + [h for h in have if h not in ids]
        for pos, i in enumerate(final):
            c.execute("UPDATE subtasks SET position=? WHERE id=?", (pos, i))
        if final != have:
            t = c.execute("SELECT title FROM tasks WHERE id=?", (task_id,)).fetchone()
            _log_changes(c, "subtasks_reordered", "task", task_id, t[0] if t else None, {"order": [have, final]})
    return [s["id"] for s in list_subtasks(task_id)]


def list_all_subtasks():
    """Every subtask grouped by parent task id: {"12": [...], ...}."""
    out = {}
    for s in list_subtasks():
        out.setdefault(str(s["task_id"]), []).append(s)
    return out


def list_tasks(status=None, loop=None, channel=None, top3=None, include_completed=False,
               due_on_or_before=None, project=None, owner=None, priority=None, limit=500,
               campaign_id=None):
    q, args = [TASK_SELECT + " WHERE 1=1"], []
    if campaign_id:
        q.append("AND campaign_id=?"); args.append(int(campaign_id))
    if status:
        q.append("AND status=?"); args.append(_check(status, STATUSES, "status"))
    elif not include_completed:
        q.append("AND status!='Completed'")
    if loop:
        q.append("AND loop=?"); args.append(_check(loop, LOOPS, "loop"))
    if channel:
        q.append("AND EXISTS (SELECT 1 FROM json_each(tasks.channels) WHERE value=?)")
        args.append(_check(channel, CHANNELS, "channel"))
    if top3 is not None:
        q.append("AND top3_rank IS NOT NULL" if top3 else "AND top3_rank IS NULL")
    if project:
        q.append("AND project=?"); args.append(project)
    if owner:
        _owner_filter(q, args, "tasks", "task", owner)
    if priority:
        q.append("AND priority=?"); args.append(_check(priority, PRIORITIES, "priority"))
    if due_on_or_before:
        q.append("AND due_date IS NOT NULL AND due_date<=?")
        args.append(_check_date(due_on_or_before, "due_on_or_before"))
    q.append("ORDER BY top3_rank, position, id LIMIT ?" if top3 else "ORDER BY position, id LIMIT ?")
    args.append(int(limit))
    with tx() as c:
        return _rows(c.execute(" ".join(q), args), _task_out)


def _apply_top3(c, task_ids):
    """Validate and apply a ranked Top 3 inside a transaction. Returns the titles, in rank order."""
    ids = list(dict.fromkeys(int(i) for i in task_ids))
    if len(ids) > TOP3_MAX:
        raise DashboardError(f"Top {TOP3_MAX} accepts at most {TOP3_MAX} tasks, got {len(ids)}")
    titles = []
    for i in ids:
        r = _one(c.execute("SELECT status, title FROM tasks WHERE id=?", (i,)))
        if not r:
            raise DashboardError(f"task {i} not found")
        if r["status"] == "Completed":
            raise DashboardError(f"task {i} is already completed")
        titles.append(r["title"])
    c.execute("UPDATE tasks SET top3_rank=NULL, updated_at=? "
              "WHERE top3_rank IS NOT NULL AND status!='Completed'", (_now(),))
    for rank, i in enumerate(ids, start=1):
        c.execute("UPDATE tasks SET top3_rank=?, updated_at=? WHERE id=?", (rank, _now(), i))
    return ids, titles


def set_top3(task_ids):
    """Replace the Top 3 with exactly these task ids, ranked in the order given."""
    with tx() as c:
        ids, titles = _apply_top3(c, task_ids)
        _log(c, "top3_set", None, None, None, task_ids=ids, titles=titles)
    return list_tasks(top3=True)


# ------------------------------------------------------------------------ tests

def _test_out(d):
    _with_owners(d)
    d["channels"] = json.loads(d.get("channels") or "[]")
    d.setdefault("comment_count", 0)
    w = d.get("writeup")
    d["writeup"] = json.loads(w) if w else None
    d["progress"] = None
    if d["status"] == "Running" and d.get("start_date") and d.get("end_date"):
        s, e = _d(d["start_date"]), _d(d["end_date"])
        n = (e - s).days + 1
        day = min(max((_nowdt().date() - s).days + 1, 1), n)
        d["progress"] = f"Day {day} of {n}"
    return d


def _prep_test_fields(fields):
    f = dict(fields)
    if "channel" in f:
        ch = f.pop("channel")
        f.setdefault("channels", ch)
    out = {}
    for k, v in f.items():
        if k not in TEST_FIELDS:
            raise DashboardError(f"unknown test field '{k}'")
        if k == "title":
            if not (v and str(v).strip()):
                raise DashboardError("title is required")
            v = str(v).strip()
        elif k == "status":
            v = _check(v, TEST_STATUSES, "status", nullable=False)
        elif k == "loop":
            v = _check(v, LOOPS, "loop")
        elif k == "channels":
            v = json.dumps(_channels(v))
        elif k in ("start_date", "end_date"):
            v = _check_date(v, k)
        elif k == "writeup":
            if v in (None, ""):
                v = None
            elif isinstance(v, str):
                try:
                    json.loads(v)
                except ValueError:
                    raise DashboardError("writeup must be a JSON object")
            else:
                v = json.dumps(v)
        elif k in TEXT_TEST:
            v = _text(v)
        out[k] = v
    s, e = out.get("start_date"), out.get("end_date")
    if s and e and s > e:
        raise DashboardError("start_date is after end_date")
    return out


def get_test(test_id):
    with tx() as c:
        return _one(c.execute(TEST_SELECT + " WHERE tests.id=?", (test_id,)), _test_out)


def add_test(title, **fields):
    fields["title"] = title
    fields, owners = _split_owner_args(fields)
    f = _prep_test_fields(fields)
    f.setdefault("status", "Planned")
    with tx() as c:
        _ensure_group(c, "test", f.get("project"))
        f["position"] = c.execute("SELECT COALESCE(MAX(position)+1, 0) FROM tests").fetchone()[0]
        cols = ", ".join(f)
        marks = ", ".join("?" for _ in f)
        cur = c.execute(f"INSERT INTO tests ({cols}) VALUES ({marks})", list(f.values()))
        tid = cur.lastrowid
        if f["status"] in TEST_CLOSED:
            c.execute("UPDATE tests SET closed_at=? WHERE id=?", (_now(), tid))
        _log(c, "test_created", "test", tid, f["title"], loop=f.get("loop"))
        if owners:
            _set_owners(c, "test", tid, owners, f["title"])
        if f["status"] == "Running":
            _log(c, "test_started", "test", tid, f["title"], loop=f.get("loop"))
        elif f["status"] in TEST_CLOSED:
            _log(c, "test_closed", "test", tid, f["title"], loop=f.get("loop"), outcome=f["status"])
        return _one(c.execute(TEST_SELECT + " WHERE tests.id=?", (tid,)), _test_out)


def update_test(test_id, **fields):
    fields, owners = _split_owner_args(fields)
    f = _prep_test_fields(fields)
    if not f and owners is None:
        raise DashboardError("nothing to update")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM tests WHERE id=?", (test_id,)))
        if not row:
            raise DashboardError(f"test {test_id} not found")
        sets = dict(f)
        if "status" in f:
            if f["status"] in TEST_CLOSED and not row["closed_at"]:
                sets["closed_at"] = _now()
            elif f["status"] in TEST_OPEN:
                sets["closed_at"] = None
        s = sets.get("start_date", row["start_date"])
        e = sets.get("end_date", row["end_date"])
        if s and e and s > e:
            raise DashboardError("start_date is after end_date")
        _ensure_group(c, "test", f.get("project"))
        sets["updated_at"] = _now()
        assign = ", ".join(f"{k}=?" for k in sets)
        c.execute(f"UPDATE tests SET {assign} WHERE id=?", [*sets.values(), test_id])
        if owners is not None:
            _set_owners(c, "test", test_id, owners, row["title"])
        new = f.get("status")
        if new and new != row["status"]:
            if new == "Running":
                _log(c, "test_started", "test", test_id, row["title"], loop=row["loop"], frm=row["status"])
            elif new in TEST_CLOSED:
                _log(c, "test_closed", "test", test_id, row["title"], loop=row["loop"], outcome=new,
                     frm=row["status"])
            elif row["status"] in TEST_CLOSED:
                _log(c, "test_reopened", "test", test_id, row["title"], frm=row["status"], to=new)
        new_row = _one(c.execute("SELECT * FROM tests WHERE id=?", (test_id,)))
        _log_changes(c, "test_edited", "test", test_id, new_row["title"],
                     _changes(row, new_row, [k for k in TEST_EDIT if k in f]), loop=new_row["loop"])
        return _one(c.execute(TEST_SELECT + " WHERE tests.id=?", (test_id,)), _test_out)


def close_test(test_id, status, result=None, result_note=None, next_step=None):
    """Close a test as Won, Lost or Inconclusive."""
    if status not in TEST_CLOSED:
        raise DashboardError(f"status must be one of: {', '.join(TEST_CLOSED)}")
    extra = {k: v for k, v in (("result", result), ("result_note", result_note),
                               ("next_step", next_step)) if v is not None}
    return update_test(test_id, status=status, **extra)


def delete_test(test_id):
    with tx() as c:
        row = c.execute("SELECT title FROM tests WHERE id=?", (test_id,)).fetchone()
        if not row:
            raise DashboardError(f"test {test_id} not found")
        c.execute("DELETE FROM tests WHERE id=?", (test_id,))
        _drop_owners(c, "test", test_id)
        c.execute("DELETE FROM comments WHERE entity_type='test' AND entity_id=?", (test_id,))
        c.execute("DELETE FROM attachments WHERE entity_type='test' AND entity_id=?", (test_id,))
        _log(c, "test_deleted", "test", test_id, row[0])
    return {"deleted": test_id}


# ----------------------------------------------------------------------- groups

def _group_table(kind):
    _check(kind, GROUP_KINDS, "kind", nullable=False)
    return "tasks" if kind == "task" else "tests"


def _ensure_group(c, kind, name):
    """Make sure a named group exists (appended last). Called when a task/test gets a project."""
    if not name:
        return
    if not c.execute("SELECT 1 FROM project_groups WHERE kind=? AND name=?", (kind, name)).fetchone():
        pos = c.execute("SELECT COALESCE(MAX(position)+1, 0) FROM project_groups WHERE kind=?",
                        (kind,)).fetchone()[0]
        c.execute("INSERT INTO project_groups (kind,name,position) VALUES (?,?,?)", (kind, name, pos))
        _log(c, "group_created", "group", None, name, of=kind)


def list_groups(kind):
    """Ordered group names for tasks or tests. Includes empty groups and any project names
    that tasks/tests carry but the group list hasn't seen yet."""
    table = _group_table(kind)
    with tx() as c:
        for r in c.execute(f"SELECT DISTINCT project FROM {table} WHERE project IS NOT NULL").fetchall():
            _ensure_group(c, kind, r[0])
        return [{"name": r["name"], "position": r["position"],
                 "count": c.execute(f"SELECT COUNT(*) FROM {table} WHERE project=?", (r["name"],)).fetchone()[0]}
                for r in c.execute("SELECT * FROM project_groups WHERE kind=? ORDER BY position, name", (kind,))]


def set_groups(kind, names):
    """Create any missing groups and set the order to exactly `names` (groups not listed go last)."""
    _group_table(kind)
    names = [n.strip() for n in names if n and n.strip()]
    if len(set(names)) != len(names):
        raise DashboardError("duplicate group names")
    with tx() as c:
        before = [r[0] for r in c.execute("SELECT name FROM project_groups WHERE kind=? ORDER BY position, name", (kind,))]
        for n in names:
            _ensure_group(c, kind, n)
        rest = [r[0] for r in c.execute("SELECT name FROM project_groups WHERE kind=? ORDER BY position, name",
                                        (kind,)) if r[0] not in names]
        for pos, n in enumerate(names + rest):
            c.execute("UPDATE project_groups SET position=? WHERE kind=? AND name=?", (pos, kind, n))
        old = [n for n in before if n in names + rest]                  # new groups are logged as created, not moved
        new = [n for n in names + rest if n in before]
        if old != new:
            _log_changes(c, "groups_reordered", "group", None, kind, {"order": [old, new]}, of=kind)
    return list_groups(kind)


def reorder_items(kind, project, ids):
    """Put tasks (or tests) in the given order inside a project/group. An item listed here that
    was in another group moves into this one at that spot, so one call covers both a reorder and
    a move. Items already in the group but not listed keep their order, after the listed ones.
    `project` None/blank = no project."""
    table = _group_table(kind)
    project = _text(project)
    ids = list(dict.fromkeys(int(i) for i in ids))
    with tx() as c:
        was = {}
        for i in ids:
            r = c.execute(f"SELECT project, title FROM {table} WHERE id=?", (i,)).fetchone()
            if not r:
                raise DashboardError(f"{kind} {i} not found")
            was[i] = r
        _ensure_group(c, kind, project)
        members = [r[0] for r in c.execute(f"SELECT id FROM {table} WHERE project IS ? ORDER BY position, id",
                                           (project,))]
        final = ids + [m for m in members if m not in ids]
        base = c.execute(f"SELECT COALESCE(MIN(position), 0) FROM {table} WHERE id IN ({','.join('?' * len(final))})",
                         final).fetchone()[0] if final else 0
        for n, i in enumerate(final):
            c.execute(f"UPDATE {table} SET project=?, position=? WHERE id=?", (project, base + n, i))
        for i, (old, title) in was.items():                            # dragged in from another group
            if old != project:
                _log_changes(c, f"{kind}_edited", kind, i, title, {"project": [old, project]})
        if final != members:
            _log_changes(c, "items_reordered", "group", None, project, {"order": [members, final]}, of=kind)
    return final


def rename_group(kind, old, new):
    """Rename a group and everything in it."""
    table = _group_table(kind)
    new = (new or "").strip()
    if not new:
        raise DashboardError("new group name is required")
    with tx() as c:
        if not c.execute("SELECT 1 FROM project_groups WHERE kind=? AND name=?", (kind, old)).fetchone():
            raise DashboardError(f"group '{old}' not found")
        if new != old and c.execute("SELECT 1 FROM project_groups WHERE kind=? AND name=?", (kind, new)).fetchone():
            raise DashboardError(f"a group named '{new}' already exists")
        c.execute("UPDATE project_groups SET name=? WHERE kind=? AND name=?", (new, kind, old))
        c.execute(f"UPDATE {table} SET project=? WHERE project=?", (new, old))
        if kind == "task":                                # campaigns linked to it follow
            c.execute("UPDATE campaigns SET project=? WHERE project=?", (new, old))
        if new != old:
            _log(c, "group_renamed", "group", None, new, of=kind, frm=old, to=new)
    return list_groups(kind)


def delete_group(kind, name, move_to=None):
    """Delete a group; its tasks/tests move to `move_to` (required when it isn't empty)."""
    table = _group_table(kind)
    with tx() as c:
        if not c.execute("SELECT 1 FROM project_groups WHERE kind=? AND name=?", (kind, name)).fetchone():
            raise DashboardError(f"group '{name}' not found")
        n = c.execute(f"SELECT COUNT(*) FROM {table} WHERE project=?", (name,)).fetchone()[0]
        if n:
            if not move_to or move_to == name:
                raise DashboardError(f"'{name}' has {n} item(s); say where to move them (move_to)")
            if not c.execute("SELECT 1 FROM project_groups WHERE kind=? AND name=?", (kind, move_to)).fetchone():
                raise DashboardError(f"group '{move_to}' not found")
            c.execute(f"UPDATE {table} SET project=? WHERE project=?", (move_to, name))
        c.execute("DELETE FROM project_groups WHERE kind=? AND name=?", (kind, name))
        _log(c, "group_deleted", "group", None, name, of=kind, items=n, moved_to=move_to if n else None)
        if kind == "task":                                # a linked campaign follows its tasks (or links anew later)
            for (cid,) in c.execute("SELECT id FROM campaigns WHERE project=?", (name,)).fetchall():
                if move_to and n:
                    _link_project(c, cid, move_to)
                else:
                    c.execute("UPDATE campaigns SET project=NULL, project_own=0 WHERE id=?", (cid,))
    return list_groups(kind)


# ---------------------------------------------------------------------- campaigns

def _campaign_out(d):
    d["workstreams"] = json.loads(d.get("workstreams") or "[]")
    return d


def _prep_campaign_fields(fields):
    out = {}
    for k, v in fields.items():
        if k not in CAMPAIGN_FIELDS:
            raise DashboardError(f"unknown campaign field '{k}'")
        if k == "name":
            if not (v and str(v).strip()):
                raise DashboardError("name is required")
            v = str(v).strip()
        elif k in ("start_date", "end_date", "ready_by"):
            v = _check_date(v, k)
        elif k == "workstreams":
            names = []
            for n in _jlist(v):
                n = _text(n)
                if n and n not in names:
                    names.append(n)
            v = json.dumps(names)
        elif k == "project":
            v = _text(v)
        elif k in TEXT_CAMPAIGN:
            v = _text(v)
        out[k] = v
    return out


def _ensure_workstream(c, campaign_id, name):
    """Make sure `name` is on the campaign's workstream list (added at the end if it is new)."""
    row = c.execute("SELECT workstreams FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
    names = json.loads(row[0] or "[]")
    if name not in names:
        names.append(name)
        c.execute("UPDATE campaigns SET workstreams=?, updated_at=? WHERE id=?",
                  (json.dumps(names), _now(), campaign_id))


def _claims_project(c, campaign_id, project):
    """Can this campaign call `project` its own (so tasks added to it on Projects join the campaign)? Only when no
    other campaign already does, and the project is empty or more than half of its tasks are this campaign's.
    A busy shared project such as "Email" stays shared: a task typed there may not be campaign work."""
    if c.execute("SELECT 1 FROM campaigns WHERE project=? AND project_own=1 AND id!=?",
                 (project, campaign_id)).fetchone():
        return False
    total, mine = c.execute("SELECT COUNT(*), COALESCE(SUM(campaign_id=?), 0) FROM tasks WHERE project=?",
                            (campaign_id, project)).fetchone()
    return total == 0 or mine * 2 > total


def _link_project(c, campaign_id, project, old=None, old_own=False):
    """Point a campaign at `project`: the campaign's tasks that were on its old project (or had none) move with it.
    The old project's group goes if the campaign owned it and nothing is left in it."""
    own = 1 if _claims_project(c, campaign_id, project) else 0
    c.execute("UPDATE campaigns SET project=?, project_own=? WHERE id=?", (project, own, campaign_id))
    _ensure_group(c, "task", project)
    c.execute("UPDATE tasks SET project=?, updated_at=? WHERE campaign_id=? AND (project IS NULL OR TRIM(project)='' "
              "OR project IS ?)", (project, _now(), campaign_id, old))
    if old and old != project and old_own and not c.execute("SELECT 1 FROM tasks WHERE project=?", (old,)).fetchone() \
            and not c.execute("SELECT 1 FROM campaigns WHERE project=?", (old,)).fetchone():
        c.execute("DELETE FROM project_groups WHERE kind='task' AND name=?", (old,))


def _campaign_project(c, campaign_id):
    """The project a campaign's new tasks are filed under (linking one named after it if it has none)."""
    row = c.execute("SELECT name, project FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
    if not row:
        return None
    if not row["project"]:
        _link_project(c, campaign_id, row["name"])
        return row["name"]
    return row["project"]


def _apply_campaign_project(c, f, current=None):
    """The link both ways, for a task's prepared fields `f` (edited in place, before _apply_campaign_fields).
    A new task typed into a campaign's own project joins that campaign (unless it is Closed). A task that joins a
    campaign without a project given takes the campaign's project, unless it was filed somewhere of its own."""
    if current is None and f.get("campaign_id") is None and f.get("project"):
        r = c.execute("SELECT id FROM campaigns WHERE project=? AND project_own=1 AND status!='Closed'",
                      (f["project"],)).fetchone()
        if r:
            f["campaign_id"] = r[0]
    cid = f.get("campaign_id")
    old_cid = current["campaign_id"] if current else None
    if cid is None or cid == old_cid or (f.get("project") and (current is None or f["project"] != current["project"])):
        return                                     # no campaign change, or a project was chosen on purpose
    if not c.execute("SELECT 1 FROM campaigns WHERE id=?", (cid,)).fetchone():
        return                                     # _apply_campaign_fields says so
    was = current["project"] if current else None
    old_proj = c.execute("SELECT project FROM campaigns WHERE id=?", (old_cid,)).fetchone() if old_cid else None
    if not was or (old_proj and was == old_proj[0]):
        f["project"] = _campaign_project(c, cid)


def _campaign_health(c, camp):
    """Counts the Overview tab shows. Nothing is scored; these are the things worth a look."""
    today = _today()
    tasks = _rows(c.execute("SELECT * FROM tasks WHERE campaign_id=?", (camp["id"],)))
    open_ = [t for t in tasks if t["status"] != "Completed"]
    ready = camp.get("ready_by")
    streams = {}
    for t in tasks:
        s = streams.setdefault(t["workstream"], {"total": 0, "done": 0})
        s["total"] += 1
        s["done"] += t["status"] == "Completed"
    by_ws = [{"name": n, "total": streams.get(n, {}).get("total", 0), "done": streams.get(n, {}).get("done", 0),
              "lead": camp.get("leads", {}).get(n)}
             for n in camp["workstreams"]]
    if None in streams:
        by_ws.append({"name": None, "total": streams[None]["total"], "done": streams[None]["done"], "lead": None})
    miles = _rows(c.execute("SELECT * FROM calendar_items WHERE campaign_id=? ORDER BY start_date, id",
                            (camp["id"],)))
    for m in miles:
        m["days_until"] = (_d(m["start_date"]) - _d(today)).days
    nxt = next((m for m in miles if m["end_date"] >= today), None)
    return {
        "total": len(tasks), "done": len(tasks) - len(open_), "open": len(open_),
        "overdue": sum(1 for t in open_ if t["due_date"] and t["due_date"] < today),
        "no_owner": sum(1 for t in open_ if not t["owner"]),
        "no_date": sum(1 for t in open_ if not t["due_date"]),
        "no_revenue_note": sum(1 for t in open_ if not t["revenue_linked"]),
        "after_ready_by": sum(1 for t in open_ if ready and t["due_date"] and t["due_date"] > ready),
        "days_to_ready_by": (_d(ready) - _d(today)).days if ready else None,
        "days_to_start": (_d(camp["start_date"]) - _d(today)).days if camp.get("start_date") else None,
        "workstreams": by_ws, "milestones": miles,
        "next_milestone": ({"id": nxt["id"], "title": nxt["title"], "date": nxt["start_date"],
                            "days_until": nxt["days_until"]} if nxt else None),
    }


def _campaign_full(c, row):
    camp = _campaign_out(row)
    camp["leads"] = {n: p for n, p in c.execute("SELECT workstream, person_id FROM campaign_leads WHERE campaign_id=?",
                                                (camp["id"],)) if n in camp["workstreams"]}      # {workstream: person id}
    camp["health"] = _campaign_health(c, camp)
    return camp


def get_campaign(campaign_id):
    """One campaign with its health summary, milestones and every task tagged to it."""
    with tx() as c:
        row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        camp = _campaign_full(c, row)
        camp["comment_count"] = c.execute("SELECT COUNT(*) FROM comments WHERE entity_type='campaign' "
                                          "AND entity_id=?", (campaign_id,)).fetchone()[0]
    camp["tasks"] = list_tasks(include_completed=True, campaign_id=campaign_id)
    return camp


def list_campaigns(status=None):
    """Every campaign (Open first, then Planning, then Closed), each with its health summary."""
    _check(status, CAMPAIGN_STATUSES, "status")
    with tx() as c:
        rows = _rows(c.execute(
            "SELECT * FROM campaigns " + ("WHERE status=? " if status else "") +
            "ORDER BY CASE status WHEN 'Open' THEN 0 WHEN 'Planning' THEN 1 ELSE 2 END, "
            "COALESCE(start_date, created_at) DESC, id DESC", (status,) if status else ()))
        return [_campaign_full(c, r) for r in rows]


def add_campaign(name, **fields):
    """A new campaign. `project` = the project its tasks are filed under on Projects; left out, a project named
    after the campaign (made if it doesn't exist)."""
    fields["name"] = name
    f = _prep_campaign_fields(fields)
    if f.get("start_date") and f.get("end_date") and f["start_date"] > f["end_date"]:
        raise DashboardError("start_date is after end_date")
    project = f.pop("project", None) or f["name"]
    with tx() as c:
        cols = ", ".join(f)
        cur = c.execute(f"INSERT INTO campaigns ({cols}) VALUES ({', '.join('?' for _ in f)})", list(f.values()))
        cid = cur.lastrowid
        _link_project(c, cid, project)
        _log(c, "campaign_created", "campaign", cid, f["name"], project=project)
        return _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (cid,))))


def update_campaign(campaign_id, **fields):
    """Edit the descriptive fields. Status changes go through open/close/reopen_campaign.
    Dropping a workstream from the list clears it on the tasks that used it. A new `project` moves the campaign's
    tasks that were on the old one. Renaming the campaign renames its own project too while it still has the
    campaign's name (and the new name is free)."""
    f = _prep_campaign_fields(fields)
    if not f:
        raise DashboardError("nothing to update")
    if "project" in f and not f["project"]:
        raise DashboardError("a campaign needs a project")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        s = f.get("start_date", row["start_date"])
        e = f.get("end_date", row["end_date"])
        if s and e and s > e:
            raise DashboardError("start_date is after end_date")
        if "workstreams" in f:
            c.execute("UPDATE tasks SET workstream=NULL, updated_at=? WHERE campaign_id=? "
                      "AND workstream IS NOT NULL AND workstream NOT IN (SELECT value FROM json_each(?))",
                      (_now(), campaign_id, f["workstreams"]))
            c.execute("DELETE FROM campaign_leads WHERE campaign_id=? AND workstream NOT IN (SELECT value FROM json_each(?))",
                      (campaign_id, f["workstreams"]))
        project = f.pop("project", None)
        if (not project and "name" in f and f["name"] != row["name"] and row["project_own"]
                and row["project"] == row["name"]
                and not c.execute("SELECT 1 FROM project_groups WHERE kind='task' AND name=?", (f["name"],)).fetchone()):
            c.execute("UPDATE project_groups SET name=? WHERE kind='task' AND name=?", (f["name"], row["project"]))
            c.execute("UPDATE tasks SET project=? WHERE project=?", (f["name"], row["project"]))
            c.execute("UPDATE campaigns SET project=? WHERE project=?", (f["name"], row["project"]))
        f["updated_at"] = _now()
        c.execute(f"UPDATE campaigns SET {', '.join(k + '=?' for k in f)} WHERE id=?", [*f.values(), campaign_id])
        if project and project != row["project"]:
            _link_project(c, campaign_id, project, row["project"], row["project_own"])
            _log(c, "campaign_project", "campaign", campaign_id, row["name"], frm=row["project"], to=project)
        new_row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        _log_changes(c, "campaign_edited", "campaign", campaign_id, new_row["name"],
                     _changes(row, new_row, [k for k in CAMPAIGN_EDIT if k in f]))
        return _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,))))


def rename_workstream(campaign_id, old, new):
    """Rename a workstream everywhere: in the campaign's list (keeping its place) and on its tasks."""
    old, new = _text(old), _text(new)
    if not (old and new):
        raise DashboardError("old and new workstream names are required")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        names = json.loads(row["workstreams"] or "[]")
        if old not in names:
            raise DashboardError(f"workstream '{old}' not found")
        if new in names and new != old:
            raise DashboardError(f"workstream '{new}' already exists")
        names[names.index(old)] = new
        c.execute("UPDATE campaigns SET workstreams=?, updated_at=? WHERE id=?",
                  (json.dumps(names), _now(), campaign_id))
        c.execute("UPDATE tasks SET workstream=?, updated_at=? WHERE campaign_id=? AND workstream=?",
                  (new, _now(), campaign_id, old))
        c.execute("UPDATE campaign_leads SET workstream=? WHERE campaign_id=? AND workstream=?", (new, campaign_id, old))
        if new != old:
            _log(c, "workstream_renamed", "campaign", campaign_id, row["name"], frm=old, to=new)
        return _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,))))


def set_workstream_lead(campaign_id, workstream, person=None):
    """Who leads a workstream: one person, shown beside it on the campaign. `person` is a person id or a name (a new
    name adds them to the list); None or blank clears the lead. An archived person can't be picked."""
    ws = _text(workstream)
    with tx() as c:
        row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        if not ws or ws not in json.loads(row["workstreams"] or "[]"):
            raise DashboardError(f"workstream '{ws or ''}' not found")
        before = c.execute("SELECT person_id FROM campaign_leads WHERE campaign_id=? AND workstream=?",
                           (campaign_id, ws)).fetchone()
        ids = _resolve_people(c, [person]) if person is not None and str(person).strip() else []
        if ids:
            who = c.execute("SELECT name, active FROM people WHERE id=?", (ids[0],)).fetchone()
            if not who[1]:
                raise DashboardError(f"{who[0]} is archived; restore them first")
            c.execute("INSERT INTO campaign_leads (campaign_id, workstream, person_id) VALUES (?,?,?) "
                      "ON CONFLICT(campaign_id, workstream) DO UPDATE SET person_id=excluded.person_id",
                      (campaign_id, ws, ids[0]))
        else:
            c.execute("DELETE FROM campaign_leads WHERE campaign_id=? AND workstream=?", (campaign_id, ws))
        now = ids[0] if ids else None
        if (before[0] if before else None) != now:
            _log(c, "workstream_lead_set", "campaign", campaign_id, row["name"], workstream=ws,
                 lead=who[0] if ids else None)
        return _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,))))


def _set_campaign_status(campaign_id, allowed_from, to, kind, **extra):
    with tx() as c:
        row = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,)))
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        if row["status"] not in allowed_from:
            raise DashboardError(f"campaign is {row['status']}; it can only be {to.lower()} from "
                                 f"{' or '.join(allowed_from)}")
        now = _now()
        sets = {"status": to, "updated_at": now, **extra}
        if to == "Open" and not row["opened_at"]:
            sets["opened_at"] = now                       # the first time only
        if to == "Open":
            sets["closed_at"] = None                      # reopened
        if to == "Closed":
            sets["closed_at"] = now
        c.execute(f"UPDATE campaigns SET {', '.join(k + '=?' for k in sets)} WHERE id=?",
                  [*sets.values(), campaign_id])
        unfinished = c.execute("SELECT COUNT(*) FROM tasks WHERE campaign_id=? AND status!='Completed'",
                               (campaign_id,)).fetchone()[0]
        _log(c, kind, "campaign", campaign_id, row["name"], unfinished_tasks=unfinished)
        return _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (campaign_id,))))


def open_campaign(campaign_id):
    """Planning -> Open. Stamps opened_at the first time only."""
    return _set_campaign_status(campaign_id, ("Planning",), "Open", "campaign_opened")


def close_campaign(campaign_id, close_note=None):
    """Close a campaign with an optional close-out note (what happened, what to change). Closing with
    unfinished tasks is allowed; health.open in the result says how many were left."""
    return _set_campaign_status(campaign_id, ("Planning", "Open"), "Closed", "campaign_closed",
                                close_note=_text(close_note))


def reopen_campaign(campaign_id):
    """Closed -> Open again (clears closed_at; keeps opened_at and the close-out note)."""
    return _set_campaign_status(campaign_id, ("Closed",), "Open", "campaign_reopened")


def delete_campaign(campaign_id):
    """Delete the campaign and its milestones and comments. Its tasks are kept, just untagged."""
    with tx() as c:
        row = c.execute("SELECT name FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        n = c.execute("UPDATE tasks SET campaign_id=NULL, workstream=NULL, updated_at=? WHERE campaign_id=?",
                      (_now(), campaign_id)).rowcount
        c.execute("DELETE FROM calendar_items WHERE campaign_id=?", (campaign_id,))
        c.execute("DELETE FROM campaign_leads WHERE campaign_id=?", (campaign_id,))
        c.execute("DELETE FROM comments WHERE entity_type='campaign' AND entity_id=?", (campaign_id,))
        c.execute("DELETE FROM attachments WHERE entity_type='campaign' AND entity_id=?", (campaign_id,))
        pages = [r[0] for r in c.execute("SELECT id FROM notes WHERE campaign_id=?", (campaign_id,))]
        if pages:
            _purge_notes(c, pages)
        c.execute("DELETE FROM note_folders WHERE campaign_id=?", (campaign_id,))
        c.execute("DELETE FROM campaigns WHERE id=?", (campaign_id,))
        _log(c, "campaign_deleted", "campaign", campaign_id, row[0], tasks_untagged=n)
    return {"deleted": campaign_id, "tasks_untagged": n}


# ------------------------------------------------------------- campaign snapshot
# One campaign as its page shows it, frozen, for a file that carries the app's own front end (the export). The parts are
# picked one by one: a new kind of data added to the app later stays out of the file until it is added here.

SNAPSHOT_FILE = re.compile(r"[0-9a-f]{64}\.(?:png|jpg|gif|webp|pdf)")


def campaign_snapshot(campaign_id, include_notes=True):
    """Everything one campaign's page shows, in the shapes the page loads, and nothing else: the campaign, its tasks
    (your own Top 3 left off), their subtasks, comments, links and files, key dates, the people on it, its project and,
    unless include_notes is False, its Notes tab (pages, folders and the Decisions log). Reads only: no rollover, no
    weekly build. Returns campaign_id, today, bootstrap (the keys get_bootstrap has, scoped or emptied), calendar,
    notebook {folders, notes}, notes {id: note}, backlinks {id: [...]}, comments (the Decisions log), files [{name,
    mime, size, original_name}: the stored files it points at] and summary (counts for a confirm dialog).
    Whiteboards are left out (summary.boards_left_out): they can't be drawn without the board editor."""
    with tx() as c:
        cid = _check_campaign(c, campaign_id)
        if not cid:
            raise DashboardError("campaign_id is required")
        camp = _campaign_full(c, _one(c.execute("SELECT * FROM campaigns WHERE id=?", (cid,))))
        positions = {r[0]: r[1] for r in c.execute("SELECT name, position FROM project_groups WHERE kind='task'")}
    tasks = list_tasks(include_completed=True, campaign_id=cid)
    for t in tasks:
        t["top3_rank"] = None                         # your own Top 3 isn't the team's business
        if "is_top3" in t:
            t["is_top3"] = 0
    tids = {str(t["id"]) for t in tasks}
    subs = {k: v for k, v in list_all_subtasks().items() if k in tids}
    sids = {str(s["id"]) for v in subs.values() for s in v}
    keep = {"task": tids, "subtask": sids, "campaign": {str(cid)}, "test": set()}
    comments = {k: {i: v for i, v in list_all_comments(k).items() if i in keep[k]} for k in COMMENT_TYPES}
    attachments = {k: {i: v for i, v in list_all_attachments(k).items() if i in keep[k]} for k in COMMENT_TYPES}
    if include_notes:
        tree = get_notebook(cid)
        pages = [n for n in tree["notes"] if n["kind"] != "board"]
        boards = len(tree["notes"]) - len(pages)
        notebook = {"folders": tree["folders"], "notes": pages}
        notes = {str(n["id"]): get_note(n["id"]) for n in pages}
        backlinks = {i: get_backlinks(int(i)) for i in notes}
    else:
        boards, notebook, notes, backlinks = 0, {"folders": [], "notes": []}, {}, {}
        comments["campaign"] = {}                     # the Decisions log lives on the Notes tab
    on_it = {o["id"] for t in tasks for o in t.get("owners", [])} | {o["id"] for v in subs.values() for s in v for o in s.get("owners", [])}
    on_it |= set(camp["leads"].values())
    people = [p for p in list_people(include_archived=True) if p["id"] in on_it]
    for p in people:                                  # how many rows they own here, not across the whole app
        p["assigned"] = sum(any(o["id"] == p["id"] for o in r.get("owners", [])) for r in tasks + [s for v in subs.values() for s in v])
    projects = {t["project"] for t in tasks if t.get("project")} | ({camp["project"]} if camp.get("project") else set())
    groups = sorted(({"name": n, "position": positions.get(n, 0), "count": sum(1 for t in tasks if t.get("project") == n)}
                     for n in projects), key=lambda g: (g["position"], g["name"]))
    boot = {"today": _today(), "wrapup": None, "tasks": tasks, "subtasks": subs, "tests": [], "campaigns": [camp],
            "comments": comments, "attachments": attachments, "people": people, "groups": {"task": groups, "test": []},
            "notebook": {"folders": [], "notes": []}, "feeds": [], "weekly": None, "settings": {}}
    calendar = get_calendar("2000-01-01", "2100-01-01", include_closed=True, campaign_id=cid)
    decisions = comments["campaign"].get(str(cid), [])
    names = sorted(set(SNAPSHOT_FILE.findall(json.dumps([boot, calendar, notebook, notes, decisions], default=str))))
    files = []
    with tx() as c:
        for n in names:
            r = c.execute("SELECT mime, size, original_name FROM files WHERE name=?", (n,)).fetchone()
            if r and file_path(n):
                files.append({"name": n, "mime": r["mime"], "size": r["size"], "original_name": r["original_name"]})
    count = lambda d: sum(len(v) for v in d.values())
    summary = {"tasks": len(tasks), "subtasks": count(subs), "comments": sum(count(d) for d in comments.values()),
               "attachments": sum(count(d) for d in attachments.values()), "pages": len(notebook["notes"]),
               "boards_left_out": boards, "files": len(files), "file_bytes": sum(f["size"] for f in files)}
    return {"campaign_id": cid, "today": boot["today"], "bootstrap": boot, "calendar": calendar, "notebook": notebook,
            "notes": notes, "backlinks": backlinks, "comments": decisions, "files": files, "summary": summary}


def log_campaign_export(campaign_id, include_notes, size, summary):
    """Record that a campaign was exported as a file (what went in, how big). Nothing else changes."""
    with tx() as c:
        row = c.execute("SELECT name FROM campaigns WHERE id=?", (campaign_id,)).fetchone()
        if not row:
            raise DashboardError(f"campaign {campaign_id} not found")
        _log(c, "campaign_exported", "campaign", campaign_id, row[0], notes=bool(include_notes), bytes=size,
             tasks=summary.get("tasks"), pages=summary.get("pages"), files=summary.get("files"))


def _campaign_brief(camp):
    h = camp["health"]
    return {"id": camp["id"], "name": camp["name"], "status": camp["status"], "objective": camp["objective"],
            "done": h["done"], "total": h["total"], "overdue": h["overdue"],
            "next_milestone": h["next_milestone"], "close_note": camp["close_note"],
            "closed_at": camp["closed_at"]}


# --------------------------------------------------------------------- comments

def add_comment(entity_type, entity_id, author, body):
    """Add a comment to a task or test. Author is plain text (e.g. 'Jack')."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    body = _text(body)
    author = _text(author)
    if not body:
        raise DashboardError("comment text is required")
    if not author:
        raise DashboardError("author is required")
    table = COMMENT_TABLES[entity_type]
    with tx() as c:
        if not c.execute(f"SELECT 1 FROM {table} WHERE id=?", (entity_id,)).fetchone():
            raise DashboardError(f"{entity_type} {entity_id} not found")
        cur = c.execute("INSERT INTO comments (entity_type,entity_id,author,body,created_at) VALUES (?,?,?,?,?)",
                        (entity_type, entity_id, author, body, _now()))
        _log(c, "comment_added", entity_type, entity_id, None, author=author)
        return _one(c.execute("SELECT * FROM comments WHERE id=?", (cur.lastrowid,)))


def list_comments(entity_type, entity_id):
    """Comments on one task or test, oldest first."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    with tx() as c:
        return _rows(c.execute(
            "SELECT * FROM comments WHERE entity_type=? AND entity_id=? ORDER BY created_at, id",
            (entity_type, entity_id)))


def list_all_comments(entity_type):
    """Every comment on tasks (or tests), grouped by entity id: {"12": [..], ...}.
    One call for the whole board instead of one per row."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    out = {}
    with tx() as c:
        for r in c.execute("SELECT * FROM comments WHERE entity_type=? ORDER BY created_at, id",
                           (entity_type,)):
            out.setdefault(str(r["entity_id"]), []).append(dict(r))
    return out


COMMENT_GRACE = timedelta(minutes=5)    # fixing a typo this soon after posting is not marked "edited"


def update_comment(comment_id, body):
    """Change a comment's text. Within COMMENT_GRACE of posting (and never edited before) it is a quiet fix; after
    that, or once it has been marked, every real change sets `edited_at`. Same text = nothing happens."""
    body = _text(body)
    if not body:
        raise DashboardError("comment text is required")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM comments WHERE id=?", (comment_id,)))
        if not row:
            raise DashboardError(f"comment {comment_id} not found")
        if row["body"] == body:
            return row
        now = _nowdt()
        posted = datetime.strptime(row["created_at"], "%Y-%m-%d %H:%M:%S")
        marked = bool(row["edited_at"]) or now - posted > COMMENT_GRACE
        c.execute("UPDATE comments SET body=?, edited_at=? WHERE id=?",
                  (body, _now() if marked else None, comment_id))
        _log(c, "comment_edited", row["entity_type"], row["entity_id"], None, author=row["author"],
             comment_id=comment_id, before=len(row["body"]), after=len(body), marked=marked)
        return _one(c.execute("SELECT * FROM comments WHERE id=?", (comment_id,)))


def delete_comment(comment_id):
    with tx() as c:
        row = _one(c.execute("SELECT * FROM comments WHERE id=?", (comment_id,)))
        if not row:
            raise DashboardError(f"comment {comment_id} not found")
        c.execute("DELETE FROM comments WHERE id=?", (comment_id,))
        _log(c, "comment_deleted", row["entity_type"], row["entity_id"], None, author=row["author"],
             comment_id=comment_id, posted_at=row["created_at"])
    return {"deleted": comment_id}


# ------------------------------------------------------------------ attachments (links)

ATTACH_SCHEMES = ("http", "https")
NOTE_LINK = re.compile(r"^#notebook/(\d+)(?:/card/([\w-]{1,100}))?$")     # a Notebook page or board, or one card on a board


def _clean_url(url):
    """Only web links: `javascript:`, `data:` and the like are refused. A bare 'drive.google.com/x'
    gets https:// in front."""
    u = _text(url)
    if not u:
        raise DashboardError("url is required")
    if re.search(r"\s", u):
        raise DashboardError("a link can't contain spaces")
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", u)
    if m and not re.match(r"^[^/]+:\d+(/|$)", u):          # 'host:8080/x' is a host, not a scheme
        if m.group(1).lower() not in ATTACH_SCHEMES:
            raise DashboardError(f"only http and https links are allowed, got '{m.group(1)}:'")
        if not re.match(r"^[A-Za-z]+://[^/\s]", u):
            raise DashboardError("that link has no address")
    else:
        u = "https://" + u
    return u


def _host(u):
    m = re.match(r"^[A-Za-z]+://(?:[^/@]*@)?([^/:?#]+)", u)
    return re.sub(r"^www\.", "", m.group(1)) if m else u


def _note_link_title(c, m):
    """(title, note) for a link to a Notebook page / board / card: its current title and what it is."""
    row = c.execute("SELECT kind, title, doc FROM notes WHERE id=?", (int(m.group(1)),)).fetchone()
    if not row:
        raise DashboardError(f"note {m.group(1)} not found")
    title = row["title"] or "Untitled"
    if not m.group(2):
        return title, "Board" if row["kind"] == "board" else "Page"
    card = next((e for e in json.loads(row["doc"]).get("elements", []) if e.get("id") == m.group(2) and boarddoc.is_card(e)),
                None) if row["kind"] == "board" else None
    if not card:
        raise DashboardError(f"there is no code card {m.group(2)!r} on note {m.group(1)}")
    return (boarddoc.card_of(card).get("name") or "Code card") + " · " + title, "Code card"


def add_attachment(entity_type, entity_id, url, title=None, note=None):
    """Attach a link to a task, subtask, test or campaign. Title defaults to the site name. A link to a Notebook
    page or board (#notebook/<id>) or to one code card on a board (#notebook/<id>/card/<card id>) is kind 'note'
    and defaults to that page's title."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    m = NOTE_LINK.match((url or "").strip())
    if not m and (url or "").strip().startswith("#"):
        raise DashboardError("links inside the app look like #notebook/<page id> or #notebook/<board id>/card/<card id>")
    url = m.group(0) if m else _clean_url(url)
    note = _text(note)
    table = COMMENT_TABLES[entity_type]
    with tx() as c:
        if not c.execute(f"SELECT 1 FROM {table} WHERE id=?", (entity_id,)).fetchone():
            raise DashboardError(f"{entity_type} {entity_id} not found")
        if m:
            t, what = _note_link_title(c, m)
            title, note = _text(title) or t, note or what
        else:
            title = _text(title) or _host(url)
        cur = c.execute("INSERT INTO attachments (entity_type,entity_id,kind,title,url,note,created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (entity_type, entity_id, "note" if m else "link", title, url, note, _now()))
        _log(c, "attachment_added", entity_type, entity_id, title, url=url)
        return _one(c.execute("SELECT * FROM attachments WHERE id=?", (cur.lastrowid,)))


def _size_text(n):
    return "%d KB" % max(1, round(n / 1024)) if n < 1024 ** 2 else "%.1f MB" % (n / 1024 ** 2)


def add_file_attachment(entity_type, entity_id, data, filename=None, title=None, note=None):
    """Attach a picture or PDF (up to 10 MB) to a task, subtask, test or campaign: a screen capture, a finished
    deck, a signed-off creative. Stored like Notebook images (data/uploads/<hash>), kind 'file', its url is the
    file's own. Title defaults to the file's name; the note to its type and size."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    table = COMMENT_TABLES[entity_type]
    with tx() as c:
        if not c.execute(f"SELECT 1 FROM {table} WHERE id=?", (entity_id,)).fetchone():
            raise DashboardError(f"{entity_type} {entity_id} not found")
    f = save_upload(data, filename, pdf=True)
    kind = f["name"].rsplit(".", 1)[1].upper().replace("JPG", "JPEG")
    title = _text(title) or f["original_name"] or "File"
    note = _text(note) or f"{kind} · {_size_text(f['size'])}"
    with tx() as c:
        cur = c.execute("INSERT INTO attachments (entity_type,entity_id,kind,title,url,note,created_at) "
                        "VALUES (?,?,?,?,?,?,?)", (entity_type, entity_id, "file", title, f["url"], note, _now()))
        _log(c, "attachment_added", entity_type, entity_id, title, url=f["url"], file=True)
        return _one(c.execute("SELECT * FROM attachments WHERE id=?", (cur.lastrowid,)))


def list_attachments(entity_type, entity_id):
    """Links on one task, subtask, test or campaign, oldest first."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    with tx() as c:
        return _rows(c.execute(
            "SELECT * FROM attachments WHERE entity_type=? AND entity_id=? ORDER BY created_at, id",
            (entity_type, entity_id)))


def list_all_attachments(entity_type):
    """Every link on tasks (or subtasks, tests, campaigns), grouped by entity id: {"12": [..], ...}."""
    _check(entity_type, COMMENT_TYPES, "entity_type", nullable=False)
    out = {}
    with tx() as c:
        for r in c.execute("SELECT * FROM attachments WHERE entity_type=? ORDER BY created_at, id",
                           (entity_type,)):
            out.setdefault(str(r["entity_id"]), []).append(dict(r))
    return out


def delete_attachment(attachment_id):
    with tx() as c:
        row = c.execute("SELECT entity_type, entity_id, title FROM attachments WHERE id=?",
                        (attachment_id,)).fetchone()
        if not row:
            raise DashboardError(f"attachment {attachment_id} not found")
        c.execute("DELETE FROM attachments WHERE id=?", (attachment_id,))
        _log(c, "attachment_removed", row[0], row[1], row[2])
    return {"deleted": attachment_id}


def list_tests(status=None, loop=None, open_only=False, project=None, owner=None, channel=None):
    q, args = [TEST_SELECT + " WHERE 1=1"], []
    if status:
        q.append("AND status=?"); args.append(_check(status, TEST_STATUSES, "status"))
    if open_only:
        q.append("AND status IN ('Planned','Running')")
    if loop:
        q.append("AND loop=?"); args.append(_check(loop, LOOPS, "loop"))
    if channel:
        q.append("AND EXISTS (SELECT 1 FROM json_each(tests.channels) WHERE value=?)")
        args.append(_check(channel, CHANNELS, "channel"))
    if project:
        q.append("AND project=?"); args.append(project)
    if owner:
        _owner_filter(q, args, "tests", "test", owner)
    q.append("ORDER BY position, id")
    with tx() as c:
        return _rows(c.execute(" ".join(q), args), _test_out)


# --------------------------------------------------------------------- settings

def _settings(c):
    return {r[0]: r[1] for r in c.execute("SELECT key, value FROM settings")}


def get_settings():
    with tx() as c:
        return _settings(c)


def wrapup_time(c=None):
    """The time of day the wrap-up prompt appears (HH:MM, default 17:00)."""
    if c is None:
        with tx() as c2:
            return _settings(c2).get("wrapup_time") or DEFAULT_WRAPUP_TIME
    return _settings(c).get("wrapup_time") or DEFAULT_WRAPUP_TIME


def klaviyo_pull_time():
    """The time of day the daily Klaviyo pull may first run (HH:MM, default 06:00)."""
    with tx() as c:
        return _settings(c).get("klaviyo_pull_time") or DEFAULT_KLAVIYO_PULL_TIME


def _check_liftoff_chances(value):
    """The percent chance of each rare liftoff ending as a JSON object, e.g. {"missile": 3, "kaiju": 3, "ufo": 3}.
    A missing ending keeps its default; each is a whole number 0-100 and together they can't pass 100."""
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            raise DashboardError("liftoff_chances must be a JSON object like {\"missile\": 3, \"kaiju\": 3, \"ufo\": 3}")
    if not isinstance(value, dict):
        raise DashboardError("liftoff_chances must be an object with missile, kaiju and ufo")
    bad = sorted(set(value) - set(LIFTOFF_ENDINGS))
    if bad:
        raise DashboardError(f"unknown liftoff ending {bad[0]!r}; allowed: {', '.join(LIFTOFF_ENDINGS)}")
    out = dict(DEFAULT_LIFTOFF_CHANCES)
    for k, v in value.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != int(v) or not 0 <= v <= 100:
            raise DashboardError(f"the chance for {k} must be a whole number from 0 to 100")
        out[k] = int(v)
    total = sum(out.values())
    if total > 100:
        raise DashboardError(f"the three chances add up to {total}%; they can't go over 100%")
    return out


def liftoff_chances():
    """What the Wrap up liftoff uses: the percent chance of each rare ending, the chance of the normal one
    (whatever is left) and the defaults."""
    with tx() as c:
        raw = _settings(c).get("liftoff_chances")
    try:
        ch = _check_liftoff_chances(raw) if raw else dict(DEFAULT_LIFTOFF_CHANCES)
    except DashboardError:
        ch = dict(DEFAULT_LIFTOFF_CHANCES)
    return {"chances": ch, "normal": 100 - sum(ch.values()), "defaults": dict(DEFAULT_LIFTOFF_CHANCES)}


def pdf_branding():
    """True when a Notebook page's PDF carries the Command Center header (the default)."""
    with tx() as c:
        return _settings(c).get("pdf_branding") != "off"


def set_setting(key, value):
    _check(key, SETTING_KEYS, "setting key", nullable=False)
    if key in TIME_SETTINGS:
        if value not in (None, ""):
            try:
                datetime.strptime(value, "%H:%M")
            except (ValueError, TypeError):
                raise DashboardError(f"{key} must be HH:MM (24 hour), got '{value}'")
    elif key == "weekly_day":
        value = _check(value, WEEKLY_DAYS, "weekly_day")
    elif key == "pdf_branding":
        value = _check(value, PDF_BRANDING, "pdf_branding")
    elif key == "liftoff_chances":
        if value in (None, ""):
            value = None                    # back to the defaults
        else:
            value = json.dumps(_check_liftoff_chances(value), sort_keys=True)
    elif key == "klaviyo_metric_id":        # Klaviyo's id for the revenue metric (Placed Order), found once by app/klaviyo.py
        if value not in (None, "") and not re.fullmatch(r"[A-Za-z0-9]{3,40}", str(value)):
            raise DashboardError(f"klaviyo_metric_id must be letters and digits, got '{value}'")
    elif key == "weekly_since":
        if value not in (None, ""):
            try:
                datetime.strptime(value, "%Y-%m-%d %H:%M:%S")
            except (ValueError, TypeError):
                raise DashboardError(f"weekly_since must be YYYY-MM-DD HH:MM:SS, got '{value}'")
    else:
        value = _check_date(value, key)
    with tx() as c:
        if value is None:
            c.execute("DELETE FROM settings WHERE key=?", (key,))
        else:
            c.execute("""INSERT INTO settings (key,value) VALUES (?,?)
                         ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (key, value))
        return _settings(c)


# ------------------------------------------------------------------- KPI catalog

def upsert_kpi_def(metric_key, label, grp="Owned", loop=None, unit=None, target=None,
                   sort_order=100, agg="sum", numerator_key=None, denominator_key=None,
                   fmt="int", panel=None, headline=False, mature_days=0):
    """mature_days (ratios only): read the ratio that many days back, for a cohort that needs time to
    convert (trial_to_paid = 30: the trials from 30 days earlier, which have all had 30 days to pay)."""
    _check(grp, GROUPS, "grp", nullable=False)
    _check(loop, LOOPS, "loop")
    _check(agg, AGGS, "agg", nullable=False)
    _check(fmt, FMTS, "fmt", nullable=False)
    _check(panel, PANELS, "panel")
    with tx() as c:
        if agg == "ratio":
            if not (numerator_key and denominator_key):
                raise DashboardError("ratio metrics need numerator_key and denominator_key")
            for k in (numerator_key, denominator_key):
                r = _one(c.execute("SELECT agg FROM kpi_defs WHERE metric_key=?", (k,)))
                if not r:
                    raise DashboardError(f"define '{k}' before using it in a ratio")
                if r["agg"] == "ratio":
                    raise DashboardError("a ratio can't be built from another ratio")
        else:
            numerator_key = denominator_key = None
        try:
            mature_days = int(mature_days or 0)
        except (TypeError, ValueError):
            raise DashboardError("mature_days must be a whole number of days")
        if mature_days < 0 or mature_days > 365 or (mature_days and agg != "ratio"):
            raise DashboardError("mature_days is 0-365 and only for ratio metrics")
        c.execute(
            """INSERT INTO kpi_defs (metric_key,label,grp,loop,unit,target,sort_order,agg,
               numerator_key,denominator_key,fmt,panel,headline,mature_days)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(metric_key) DO UPDATE SET label=excluded.label, grp=excluded.grp,
               loop=excluded.loop, unit=excluded.unit, target=excluded.target,
               sort_order=excluded.sort_order, agg=excluded.agg,
               numerator_key=excluded.numerator_key, denominator_key=excluded.denominator_key,
               fmt=excluded.fmt, panel=excluded.panel, headline=excluded.headline,
               mature_days=excluded.mature_days""",
            (metric_key, label, grp, loop, unit, target, sort_order, agg, numerator_key,
             denominator_key, fmt, panel, 1 if headline else 0, mature_days))
        return _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (metric_key,)))


def delete_kpi_def(metric_key):
    """Remove a metric definition. Refuses if it has data or another metric depends on it."""
    with tx() as c:
        if c.execute("SELECT 1 FROM kpi_snapshots WHERE metric_key=? LIMIT 1", (metric_key,)).fetchone():
            raise DashboardError(f"'{metric_key}' has data; refusing to delete")
        if c.execute("SELECT 1 FROM kpi_defs WHERE numerator_key=? OR denominator_key=?",
                     (metric_key, metric_key)).fetchone():
            raise DashboardError(f"another metric is built from '{metric_key}'")
        c.execute("DELETE FROM kpi_defs WHERE metric_key=?", (metric_key,))
    return {"deleted": metric_key}


def list_kpi_defs():
    with tx() as c:
        return _rows(c.execute("SELECT * FROM kpi_defs ORDER BY grp, sort_order, label"))


# ------------------------------------------------------------------ KPI values

def upsert_kpis(rows, source="claude_sync", log=True):
    """Batch write. rows: [{metric_key, date, value}]. Unknown metrics and ratio metrics
    (which are computed, not stored) are rejected so typos don't silently create junk."""
    _check(source, SOURCES, "source", nullable=False)
    clean = []
    for r in rows:
        try:
            key, d, v = r["metric_key"], _check_date(r["date"]), float(r["value"])
        except (KeyError, TypeError, ValueError):
            raise DashboardError(f"bad kpi row: {r!r}")
        if not d:
            raise DashboardError(f"missing date in row: {r!r}")
        clean.append((key, d, v, source, _now()))
    with tx() as c:
        _write_kpis(c, clean)
        if log:
            c.execute("INSERT INTO sync_log (source,detail,rows) VALUES (?,?,?)",
                      (source, "upsert_kpis", len(clean)))
            _log(c, "kpi_sync", None, None, None, source=source, rows=len(clean),
                 metrics=sorted({k for k, *_ in clean}))
    return {"written": len(clean)}


def _write_kpis(c, clean):
    """Upsert (metric_key, date, value, source, updated_at) rows inside the caller's transaction."""
    known = {r[0]: r[1] for r in c.execute("SELECT metric_key, agg FROM kpi_defs")}
    unknown = sorted({k for k, *_ in clean} - set(known))
    if unknown:
        raise DashboardError(f"unknown metric_key(s): {', '.join(unknown)}")
    ratios = sorted({k for k, *_ in clean if known[k] == "ratio"})
    if ratios:
        raise DashboardError(f"{', '.join(ratios)} is computed from other metrics; write its inputs instead")
    c.executemany(
        """INSERT INTO kpi_snapshots (metric_key,date,value,source,updated_at)
           VALUES (?,?,?,?,?)
           ON CONFLICT(metric_key,date) DO UPDATE SET value=excluded.value,
           source=excluded.source, updated_at=excluded.updated_at""", clean)


def import_kpis_csv(text, source="csv"):
    """Import long-format CSV with header: metric_key,date,value. Validates every row
    before writing anything, so a bad file changes nothing."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    need = {"metric_key", "date", "value"}
    if not reader.fieldnames or not need <= {h.strip() for h in reader.fieldnames}:
        raise DashboardError("CSV needs a header row: metric_key,date,value")
    rows = []
    for n, r in enumerate(reader, start=2):
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if not any(r.values()):
            continue
        try:
            float(r["value"])
        except ValueError:
            raise DashboardError(f"line {n}: value '{r['value']}' is not a number")
        rows.append({"metric_key": r["metric_key"], "date": r["date"], "value": r["value"]})
    if not rows:
        raise DashboardError("CSV has no data rows")
    return upsert_kpis(rows, source=source)


def get_kpi_series(metric_key, start, end):
    """Daily stored values (ratio metrics are computed per day from their two series)."""
    start, end = _check_date(start), _check_date(end)
    with tx() as c:
        d = _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (metric_key,)))
        if not d:
            raise DashboardError(f"unknown metric_key '{metric_key}'")
        if d["agg"] != "ratio":
            return _rows(c.execute(
                """SELECT date, value, source FROM kpi_snapshots
                   WHERE metric_key=? AND date BETWEEN ? AND ? ORDER BY date""",
                (metric_key, start, end)))
        out, day = [], _d(start)
        while day <= _d(end):
            v, n = _metric_value(c, d, day.isoformat(), day.isoformat())
            if v is not None:
                out.append({"date": day.isoformat(), "value": v, "source": "computed"})
            day += timedelta(days=1)
        return out


# -------------------------------------------------------------------- data feeds
# An automated fetcher (today a Claude routine reading Power BI, later a Redshift query) sends whole days
# for one feed. Everything is checked before anything is written, so a bad pull changes nothing, and every
# attempt is recorded in data_feeds so Today can say how fresh the numbers are and why a pull failed.

FEEDS = {
    "trials": {
        "label": "Free trials",
        "fields": {"trials": "free_trial_starts", "paid_30d": "paid_from_trials"},
        "nonzero": ("trials",),             # a day with no trials at all means the source is broken
        "at_most": (("paid_30d", "trials"),),
        "min_days": 7,                      # a pull covers at least this many days
        "max_value": 20000,                 # per day; far above any real day
        "settled_days": 7,                  # days older than this shouldn't halve between pulls
        "stale_after_days": 3,              # the source runs ~2 days behind; 4+ days behind = stale
    },
    # The morning run pulls these three itself (tools/morning-pull.md) and sends them with ingest_feed.
    "sales": {
        "label": "Sales",
        "fields": {"sales": "sales_usd"},   # Power BI Sales measure: net sales in dollars
        "nonzero": ("sales",),
        "at_most": (),
        "decimals": 2,                      # dollars and cents
        "min_days": 7,
        "max_value": 2000000,
        "settled_days": 7,
        "stale_after_days": 3,
    },
    "search": {
        "label": "Search Console",
        "fields": {"clicks": "organic_clicks", "impressions": "organic_impressions"},
        "nonzero": ("impressions",),
        "at_most": (("clicks", "impressions"),),
        "min_days": 7,
        "max_value": 50000000,
        "settled_days": 7,
        "stale_after_days": 4,              # Search Console runs 2-3 days behind
    },
    # Pulled by the app itself from Klaviyo's REST API once a day (app/klaviyo.py); attributed revenue by day.
    "klaviyo": {
        "label": "Klaviyo",
        "fields": {"flow_revenue": "klaviyo_flow_revenue", "campaign_revenue": "klaviyo_campaign_revenue",
                   "revenue": "klaviyo_revenue"},
        "nonzero": (),                      # a day can have no campaign send
        "at_most": (("flow_revenue", "revenue"), ("campaign_revenue", "revenue")),
        "decimals": 2,
        "min_days": 7,
        "max_value": 500000,
        "settled_days": 7,                  # Klaviyo credits orders to a send for days afterwards: revisions go up, not down
        "stale_after_days": 3,
    },
    "ai_traffic": {
        "label": "AI traffic",
        "fields": {"sessions": "ai_referral_sessions", "key_events": "ai_key_events"},
        "nonzero": (),                      # a quiet day can have no AI visits
        "at_most": (),                      # one session can fire several key events
        "min_days": 7,
        "max_value": 1000000,
        "settled_days": 7,
        "stale_after_days": 3,
    },
}
FEED_SYSTEMS = ("powerbi", "redshift", "gsc", "ga4", "klaviyo", "manual")
FEED_COLS = ("source_system", "data_through", "source_refreshed_at", "generated_at", "last_success_at",
             "last_attempt_at", "last_error", "rows")


def _feed_spec(feed):
    if feed not in FEEDS:
        raise DashboardError(f"unknown feed '{feed}'; known: {', '.join(FEEDS)}")
    return FEEDS[feed]


def _check_feed(spec, rows, data_through):
    """Shape and sanity of one pull: whole numbers, no gaps, nothing after data_through, which must be
    a finished day (before today)."""
    through = _check_date(data_through, "data_through")
    if not through:
        raise DashboardError("data_through is required")
    if through >= _today():
        raise DashboardError(f"data_through {through} is not a finished day yet; send days before today only")
    if not isinstance(rows, list) or not rows:
        raise DashboardError("rows must be a non-empty list of days")
    out = {}
    for r in rows:
        d = _check_date(r.get("date") if isinstance(r, dict) else None)
        if not d:
            raise DashboardError(f"row without a date: {r!r}")
        if d in out:
            raise DashboardError(f"{d} appears twice")
        if d > through:
            raise DashboardError(f"{d} is after data_through {through} (a day still filling in)")
        vals, dp = {}, spec.get("decimals", 0)
        for f in spec["fields"]:
            v = r.get(f)
            try:
                n = float(v)
            except (TypeError, ValueError):
                raise DashboardError(f"{d}: {f} '{v}' is not a number")
            kind = "whole number" if not dp else f"number with at most {dp} decimals"
            if isinstance(v, bool) or n != n or abs(n * 10 ** dp - round(n * 10 ** dp)) > 1e-6 \
                    or n < 0 or n > spec["max_value"]:
                raise DashboardError(f"{d}: {f} = {v} is not a {kind} between 0 and {spec['max_value']}")
            vals[f] = round(n, dp) if dp else int(n)
        for f in spec["nonzero"]:
            if vals[f] == 0:
                raise DashboardError(f"{d}: {f} is 0; the source is probably broken")
        for small, big in spec["at_most"]:
            if vals[small] > vals[big]:
                raise DashboardError(f"{d}: {small} ({vals[small]}) is more than {big} ({vals[big]})")
        out[d] = vals
    days = sorted(out)
    if days[-1] != through:
        raise DashboardError(f"the newest day sent is {days[-1]}, but data_through says {through}")
    if len(days) < spec["min_days"]:
        raise DashboardError(f"a pull needs at least {spec['min_days']} days; got {len(days)}")
    want = (_d(through) - _d(days[0])).days + 1
    if want != len(days):
        have, day = set(days), _d(days[0])
        while day.isoformat() in have:
            day += timedelta(days=1)
        raise DashboardError(f"{want - len(days)} day(s) missing between {days[0]} and {through}, first {day}")
    return out


def _check_feed_drop(c, spec, clean, through):
    """Settled days shouldn't halve between pulls; if they do, the source changed under us."""
    settled = (_d(through) - timedelta(days=spec["settled_days"])).isoformat()
    for f, key in spec["fields"].items():
        old = {r[0]: r[1] for r in c.execute(
            "SELECT date, value FROM kpi_snapshots WHERE metric_key=? AND date BETWEEN ? AND ?",
            (key, min(clean), settled))}
        for d, v in old.items():
            if v >= 20 and clean[d][f] < v * 0.5:
                raise DashboardError(f"{d}: {f} fell from {int(v)} to {clean[d][f]} since the last pull; "
                                     "nothing written (did the source change?)")


def ingest_feed(feed, rows, data_through, source_system="powerbi", source_refreshed_at=None,
                generated_at=None, restate=False):
    """Write one pull of a feed. rows: [{date, <field>: whole number, ...}] for every day up to
    data_through (FEEDS lists each feed's fields). Re-sending the same days is safe: they're replaced.
    A payload with the same generated_at as the last good one is skipped. A refused pull writes nothing
    and is recorded as the feed's last error. restate=True is a deliberate re-pull under a new definition:
    settled days may then fall by any amount (logged as restated)."""
    spec = _feed_spec(feed)
    try:
        _check(source_system, FEED_SYSTEMS, "source_system", nullable=False)
        clean = _check_feed(spec, rows, data_through)
        with tx() as c:
            prev = _one(c.execute("SELECT * FROM data_feeds WHERE feed=?", (feed,)))
            if generated_at and prev and prev["generated_at"] == generated_at and not prev["last_error"]:
                return {"feed": feed, "skipped": True, "reason": "already ingested",
                        "data_through": prev["data_through"]}
            if not restate:
                _check_feed_drop(c, spec, clean, data_through)
            now = _now()
            _write_kpis(c, [(key, d, float(clean[d][f]), "claude_sync", now)
                            for d in clean for f, key in spec["fields"].items()])
            n = len(clean) * len(spec["fields"])
            c.execute("""INSERT INTO data_feeds (feed, source_system, data_through, source_refreshed_at,
                         generated_at, last_success_at, last_attempt_at, last_error, rows)
                         VALUES (?,?,?,?,?,?,?,NULL,?)
                         ON CONFLICT(feed) DO UPDATE SET source_system=excluded.source_system,
                         data_through=excluded.data_through, source_refreshed_at=excluded.source_refreshed_at,
                         generated_at=excluded.generated_at, last_success_at=excluded.last_success_at,
                         last_attempt_at=excluded.last_attempt_at, last_error=NULL, rows=excluded.rows""",
                      (feed, source_system, data_through, source_refreshed_at, generated_at, now, now, n))
            c.execute("INSERT INTO sync_log (source,detail,rows) VALUES (?,?,?)", ("claude_sync", f"feed:{feed}", n))
            _log(c, "feed_sync", None, None, None, feed=feed, source_system=source_system,
                 days=len(clean), first=min(clean), data_through=data_through, **({"restated": True} if restate else {}))
    except DashboardError as e:
        record_feed_error(feed, str(e), source_system if source_system in FEED_SYSTEMS else None)
        raise
    return {"feed": feed, "written": n, "days": len(clean), "first": min(clean), "data_through": data_through}


def record_feed_error(feed, message, source_system=None):
    """A pull that couldn't happen (the source didn't refresh, a query failed): recorded so Today says so.
    The numbers already stored are left as they are."""
    _feed_spec(feed)
    msg = " ".join(str(message or "").split())[:500] or "unknown error"
    now = _now()
    with tx() as c:
        c.execute("""INSERT INTO data_feeds (feed, source_system, last_attempt_at, last_error) VALUES (?,?,?,?)
                     ON CONFLICT(feed) DO UPDATE SET last_attempt_at=excluded.last_attempt_at,
                     last_error=excluded.last_error,
                     source_system=COALESCE(excluded.source_system, data_feeds.source_system)""",
                  (feed, source_system, now, msg))
        _log(c, "feed_error", None, None, None, feed=feed, error=msg)
    return feed_status(feed)


def feed_status(feed=None):
    """Each feed's freshness. status: ok | error (the last attempt failed; the data is still recent) |
    stale (data_through is more than stale_after_days before today) | never."""
    if feed:
        _feed_spec(feed)
    with tx() as c:
        have = {r["feed"]: r for r in _rows(c.execute("SELECT * FROM data_feeds"))}
    today, out = _nowdt().date(), []
    for k, spec in FEEDS.items():
        if feed and k != feed:
            continue
        r = have.get(k, {})
        through = r.get("data_through")
        behind = (today - _d(through)).days if through else None
        status = ("never" if not through else "stale" if behind > spec["stale_after_days"]
                  else "error" if r.get("last_error") else "ok")
        out.append({"feed": k, "label": spec["label"], "metrics": list(spec["fields"].values()),
                    **{x: r.get(x) for x in FEED_COLS}, "days_behind": behind,
                    "stale_after_days": spec["stale_after_days"], "status": status})
    return out[0] if feed else out


# ------------------------------------------------------- KPI periods / comparisons

def _raw(c, key, start, end, how):
    fn = {"sum": "SUM(value)", "avg": "AVG(value)"}[how]
    r = c.execute(f"SELECT {fn}, COUNT(*) FROM kpi_snapshots WHERE metric_key=? AND date BETWEEN ? AND ?",
                  (key, start, end)).fetchone()
    return r[0], r[1]


def _metric_value(c, d, start, end):
    """Aggregate one metric over [start, end]. Returns (value or None, days_with_data)."""
    agg = d["agg"]
    if agg == "ratio":
        num, nn = _raw(c, d["numerator_key"], start, end, "sum")
        den, dn = _raw(c, d["denominator_key"], start, end, "sum")
        if num is None or not den:
            return None, min(nn, dn)
        return num / den * 100.0, min(nn, dn)
    if agg == "last":
        r = c.execute("""SELECT value FROM kpi_snapshots WHERE metric_key=? AND date BETWEEN ? AND ?
                         ORDER BY date DESC LIMIT 1""", (d["metric_key"], start, end)).fetchone()
        n = c.execute("SELECT COUNT(*) FROM kpi_snapshots WHERE metric_key=? AND date BETWEEN ? AND ?",
                      (d["metric_key"], start, end)).fetchone()[0]
        return (r[0] if r else None), n
    return _raw(c, d["metric_key"], start, end, agg)


def _comparable(d, cn, pn):
    """A total over fewer days than the window it is compared with (the data starts inside last year's
    window) would make a fake change, so there is none."""
    return d["agg"] != "sum" or pn >= cn


def _delta(d, cur, prior):
    kind = "pt" if (d["agg"] == "ratio" or d["fmt"] in ("pct", "score")) else "pct"
    if cur is None or prior is None:
        return None, kind
    if kind == "pt":
        return round(cur - prior, 2), kind
    if prior == 0:
        return None, kind
    return round((cur - prior) / prior * 100.0, 1), kind


def _latest_data_date(c):
    r = c.execute("SELECT MAX(date) FROM kpi_snapshots").fetchone()[0]
    return _d(r) if r else _nowdt().date() - timedelta(days=1)


def _latest_by_metric(c):
    return {r[0]: r[1] for r in c.execute("SELECT metric_key, MAX(date) FROM kpi_snapshots GROUP BY metric_key")}


def _metric_end(d, latest, fallback):
    """The newest day this metric has data (a ratio: its denominator's), so a source that runs behind
    doesn't cut another metric's window short. No data yet: the shared end."""
    e = latest.get(d["denominator_key"] if d["agg"] == "ratio" else d["metric_key"])
    return _d(e) if e else fallback


def _period_window(period, end_d, sem_start):
    if period == "yesterday":
        return end_d, end_d
    if period == "7d":
        return end_d - timedelta(days=6), end_d
    if period == "28d":
        return end_d - timedelta(days=27), end_d
    if period == "30d":
        return end_d - timedelta(days=29), end_d
    if period == "90d":
        return end_d - timedelta(days=89), end_d
    if period == "ytd":
        return end_d.replace(month=1, day=1), end_d
    if period == "mtd":
        return end_d.replace(day=1), end_d
    if not sem_start:
        raise DashboardError("set the 'semester_start' setting first (period 'sem')")
    s = _d(sem_start)
    if s > end_d:
        raise DashboardError(f"semester_start {sem_start} is after the data end {end_d}")
    return s, end_d


def _shift_days(compare, settings):
    """Days to shift back for yoy / sem. Returns (days, aligned). 364 = 52 weeks so weekdays line up;
    'sem' uses the real semester-start gap when both semester dates are set."""
    if compare == "sem":
        cur, prior = settings.get("semester_start"), settings.get("prior_semester_start")
        if cur and prior:
            return (_d(cur) - _d(prior)).days, True
        return 364, False
    return 364, True


def _months_back(d, months):
    """The same day `months` calendar months earlier, capped at that month's last day (Mar 31 -> Feb 28)."""
    y, m = divmod(d.year * 12 + d.month - 1 - months, 12)
    nxt = date(y + (m == 11), (m + 1) % 12 + 1, 1)
    return date(y, m + 1, min(d.day, (nxt - timedelta(days=1)).day))


# month to date compares the same dates: previous period = last month, last year = a calendar year back
MTD_MONTHS = {"prev": 1, "yoy": 12}


def _mtd_window(end_d, md):
    """Month to date for a metric whose window reads `md` days back: the 1st through the end of the month
    that day falls in, so trial-to-paid's matured trials are still a month to date (Sep 1-21, not Sep 2-22)."""
    return _period_window("mtd", end_d - md, None)


def _compare_window(compare, s, e, settings, period=None):
    if period == "mtd" and compare in MTD_MONTHS:
        n = MTD_MONTHS[compare]
        return _months_back(s, n), _months_back(e, n), compare == "prev"
    if compare == "prev":
        n = (e - s).days + 1
        return s - timedelta(days=n), s - timedelta(days=1), True
    shift, aligned = _shift_days(compare, settings)
    return s - timedelta(days=shift), e - timedelta(days=shift), aligned


def kpi_summary(period=DEFAULT_PERIOD, compare="yoy", end=None, panel=None, headline=None, loop=None):
    """Every (filtered) metric for a period with its comparison.
    period: yesterday|7d|28d|30d|mtd|sem. compare: yoy|sem|prev.
    Without `end`, each metric's window ends on its own newest day (its `as_of`), so one source running
    behind doesn't shorten another's; the top-level window ends on the newest day of any metric. A ratio
    with mature_days reads that many days further back (its `window` says which days: for trial_to_paid,
    the trials that have all had 30 days to pay). delta is a percent for counts and money, and
    percentage points for rates and scores (delta_kind tells which). Month to date compares the same dates:
    prev = those days of last month (capped at its end), yoy = a calendar year back (not weekday-aligned)."""
    _check(period, PERIODS, "period", nullable=False)
    _check(compare, COMPARES, "compare", nullable=False)
    with tx() as c:
        settings = _settings(c)
        end_d = _d(_check_date(end)) if end else _latest_data_date(c)
        s, e = _period_window(period, end_d, settings.get("semester_start"))
        ps, pe, aligned = _compare_window(compare, s, e, settings, period)
        q, args = ["SELECT * FROM kpi_defs WHERE 1=1"], []
        if panel:
            q.append("AND panel=?"); args.append(_check(panel, PANELS, "panel"))
        if headline is not None:
            q.append("AND headline=?"); args.append(1 if headline else 0)
        if loop:
            q.append("AND loop=?"); args.append(_check(loop, LOOPS, "loop"))
        q.append("ORDER BY grp, sort_order, label")
        metrics, latest = [], ({} if end else _latest_by_metric(c))
        for d in _rows(c.execute(" ".join(q), args)):
            m_end = end_d if end else _metric_end(d, latest, end_d)
            ms, me = s, e
            if m_end != end_d:
                try:
                    ms, me = _period_window(period, m_end, settings.get("semester_start"))
                except DashboardError:
                    pass                        # semester starts after this metric's data: use the shared window
            md = timedelta(days=d.get("mature_days") or 0)
            ms, me = _mtd_window(m_end, md) if period == "mtd" else (ms - md, me - md)
            mps, mpe, _a = _compare_window(compare, ms, me, settings, period)
            cur, cn = _metric_value(c, d, ms.isoformat(), me.isoformat())
            pri, pn = _metric_value(c, d, mps.isoformat(), mpe.isoformat())
            delta, kind = _delta(d, cur, pri if _comparable(d, cn, pn) else None)
            metrics.append({**d, "current": cur, "prior": pri, "delta": delta, "delta_kind": kind,
                            "days_with_data": {"current": cn, "prior": pn}, "as_of": m_end.isoformat(),
                            "window": [ms.isoformat(), me.isoformat()],
                            "prior_window": [mps.isoformat(), mpe.isoformat()]})
    return {"period": period, "compare": compare, "as_of": end_d.isoformat(),
            "window": [s.isoformat(), e.isoformat()], "window_days": (e - s).days + 1,
            "prior_window": [ps.isoformat(), pe.isoformat()], "aligned": aligned,
            "metrics": metrics}


def kpi_trend(metric_key, grain="weekly", buckets=None, end=None, compare="yoy"):
    """Chart series: weekly (Monday-start; the newest week may be partial) or daily buckets,
    each with the comparison value for the same days (so a partial week is compared fairly).
    Without `end` the series ends on the metric's own newest day. A ratio with mature_days: daily
    points end mature_days earlier (each point is the cohort of that day); weekly points keep the
    same weeks as every other metric, and a week whose cohort is still maturing has value None."""
    _check(grain, ("weekly", "daily"), "grain", nullable=False)
    _check(compare, COMPARES, "compare", nullable=False)
    n = int(buckets or (12 if grain == "weekly" else 28))
    with tx() as c:
        d = _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (metric_key,)))
        if not d:
            raise DashboardError(f"unknown metric_key '{metric_key}'")
        settings = _settings(c)
        end_d = _d(_check_date(end)) if end else _metric_end(d, _latest_by_metric(c), _latest_data_date(c))
        cutoff = end_d - timedelta(days=d.get("mature_days") or 0)   # newest day whose cohort has had time
        if grain == "daily":
            end_d = cutoff
        if grain == "weekly":
            last = _d(monday_of(end_d))
            wins = [(last - timedelta(days=7 * i), min(last - timedelta(days=7 * i) + timedelta(days=6), end_d))
                    for i in reversed(range(n))]
        else:
            wins = [(end_d - timedelta(days=i), end_d - timedelta(days=i)) for i in reversed(range(n))]
        out = []
        for s, e in wins:
            ps, pe, _ = _compare_window(compare, s, e, settings)
            cur, _n = _metric_value(c, d, s.isoformat(), e.isoformat()) if e <= cutoff else (None, 0)
            pri, _m = _metric_value(c, d, ps.isoformat(), pe.isoformat())
            out.append({"start": s.isoformat(), "end": e.isoformat(), "value": cur, "prior": pri})
    return {"metric_key": metric_key, "grain": grain, "compare": compare, "points": out}


def kpi_bars(metric_key, period=DEFAULT_PERIOD, end=None):
    """The small chart under a Today card: the same days as kpi_summary's window for this metric
    (its own newest day; a ratio with mature_days reads that far back), split into bars. Up to 31 days:
    one bar a day. Up to 120: 7-day bars counted back from the last day (the oldest may be shorter).
    Longer: calendar months. A sum's bar is its average per day (`per_day`), so a short bar isn't a
    partial one; rates are the rate over the bar's days. Each bar also has `prior` {yoy, sem, prev}: the
    same aggregate over its days shifted back the way kpi_summary shifts the window (the line view's
    comparison line), and `prior_windows` gives each comparison's whole window."""
    _check(period, PERIODS, "period", nullable=False)
    with tx() as c:
        d = _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (metric_key,)))
        if not d:
            raise DashboardError(f"unknown metric_key '{metric_key}'")
        settings = _settings(c)
        end_d = _d(_check_date(end)) if end else _metric_end(d, _latest_by_metric(c), _latest_data_date(c))
        s, e = _period_window(period, end_d, settings.get("semester_start"))
        md = timedelta(days=d.get("mature_days") or 0)
        s, e = _mtd_window(end_d, md) if period == "mtd" else (s - md, e - md)
        days = (e - s).days + 1
        if days <= 31:
            spans, grain = [(s + timedelta(days=i), s + timedelta(days=i)) for i in range(days)], "day"
        elif days <= 120:
            spans, grain, hi = [], "week", e
            while hi >= s:
                spans.insert(0, (max(s, hi - timedelta(days=6)), hi))
                hi -= timedelta(days=7)
        else:
            spans, grain, lo = [], "month", s
            while lo <= e:
                nxt = (lo.replace(day=1) + timedelta(days=32)).replace(day=1)
                spans.append((lo, min(e, nxt - timedelta(days=1))))
                lo = nxt
        per_day = d["agg"] == "sum" and grain != "day"
        shifts = {k: s - _compare_window(k, s, e, settings)[0] for k in COMPARES}

        def value(a, b):
            v, n = _metric_value(c, d, a.isoformat(), b.isoformat())
            if v is not None and per_day:
                v = v / n if n else None
            return v, n

        def prior(k, a, b):
            if period == "mtd" and k in MTD_MONTHS:      # the same date (a day bar); a day the month lacks is a gap
                p = _months_back(a, MTD_MONTHS[k])
                return value(p, p)[0] if p.day == a.day else None
            return value(a - shifts[k], b - shifts[k])[0]

        bars = []
        for a, b in spans:
            v, n = value(a, b)
            bars.append({"start": a.isoformat(), "end": b.isoformat(), "value": v, "days_with_data": n,
                         "prior": {k: prior(k, a, b) for k in COMPARES}})
        windows = {k: _compare_window(k, s, e, settings, period)[:2] for k in COMPARES}
    return {"metric_key": metric_key, "period": period, "grain": grain, "per_day": per_day,
            "window": [s.isoformat(), e.isoformat()], "bars": bars,
            "prior_windows": {k: [a.isoformat(), b.isoformat()] for k, (a, b) in windows.items()}}


def get_yoy(metric_key, end=None, days=7, offset_days=364):
    """Sum/aggregate of the last `days` ending `end` vs the same window `offset_days` earlier."""
    with tx() as c:
        d = _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (metric_key,)))
        if not d:
            raise DashboardError(f"unknown metric_key '{metric_key}'")
        end_d = _d(_check_date(end)) if end else _metric_end(d, _latest_by_metric(c), _latest_data_date(c))
        end_d -= timedelta(days=d.get("mature_days") or 0)
        start_d = end_d - timedelta(days=days - 1)
        p_end, p_start = end_d - timedelta(days=offset_days), start_d - timedelta(days=offset_days)
        cur, cn = _metric_value(c, d, start_d.isoformat(), end_d.isoformat())
        prior, pn = _metric_value(c, d, p_start.isoformat(), p_end.isoformat())
    delta, kind = _delta(d, cur, prior if _comparable(d, cn, pn) else None)
    return {"metric_key": metric_key, "window": [start_d.isoformat(), end_d.isoformat()],
            "current": cur, "prior": prior, "pct_change": delta if kind == "pct" else None,
            "delta": delta, "delta_kind": kind, "days_with_data": {"current": cn, "prior": pn}}


# -------------------------------------------------------------- AI search: do the proxies predict the outcome?

AI_PROXIES = [("ai_crawler_hits", "AI crawler activity"), ("ai_gsc_impressions", "GSC AI impressions"),
              ("bing_ai_citations", "Bing AI citations")]
AI_OUTCOMES = [("ai_referral_sessions", "AI referral sessions"), ("ai_key_events", "Key events from AI")]
AI_MIN_PAIRS, AI_EARLY_PAIRS, AI_T_MIN = 8, 20, 2.5


def _pearson(x, y):
    n = len(x)
    if n < 3:
        return None
    mx, my = sum(x) / n, sum(y) / n
    sxx = sum((a - mx) ** 2 for a in x)
    syy = sum((b - my) ** 2 for b in y)
    if sxx == 0 or syy == 0:
        return None
    return sum((a - mx) * (b - my) for a, b in zip(x, y)) / (sxx * syy) ** 0.5


def _pct_changes(vals):
    """Week-over-week % change; None where either week is missing or the earlier week is zero."""
    return [None if (a is None or b is None or a == 0) else (b - a) / a * 100.0
            for a, b in zip(vals, vals[1:])]


def _ai_pair(proxy, outcome, max_lag):
    """Best lag (the proxy leads the outcome by `lag` weeks) by |r| over week-over-week changes."""
    best = None
    for lag in range(0, max_lag + 1):
        xs, ys = [], []
        for t in range(lag, len(outcome)):
            x, y = proxy[t - lag], outcome[t]
            if x is not None and y is not None:
                xs.append(x)
                ys.append(y)
        r = _pearson(xs, ys)
        if r is None:
            continue
        if best is None or abs(r) > abs(best["r"]):
            moved = [(x > 0) == (y > 0) for x, y in zip(xs, ys) if x != 0 and y != 0]
            t = r * ((len(xs) - 2) / (1 - r * r)) ** 0.5 if abs(r) < 1 else 99.0 * (1 if r > 0 else -1)
            best = {"r": round(r, 3), "lag": lag, "n": len(xs), "t": round(t, 2),
                    "same_direction": sum(moved), "moved": len(moved)}
    return best


def _ai_weekly(keys, end, weeks):
    """Complete Monday-Sunday weekly totals (None where a week lacks 7 days of data), oldest first."""
    weeks = max(6, min(int(weeks), 104))
    with tx() as c:
        defs = {k: _one(c.execute("SELECT * FROM kpi_defs WHERE metric_key=?", (k,))) for k in keys}
        missing = [k for k, d in defs.items() if not d]
        if missing:
            raise DashboardError(f"missing metric definitions: {', '.join(missing)} (run seed)")
        end_d = _d(_check_date(end)) if end else _latest_data_date(c)
        last_monday = _d(monday_of(end_d))
        if end_d - last_monday < timedelta(days=6):      # newest week is partial: use the one before
            last_monday -= timedelta(days=7)
        starts = [last_monday - timedelta(days=7 * i) for i in reversed(range(weeks))]
        series = {}
        for k in keys:
            vals = []
            for s in starts:
                v, n = _metric_value(c, defs[k], s.isoformat(), (s + timedelta(days=6)).isoformat())
                vals.append(v if (v is not None and n >= 7) else None)
            series[k] = vals
    return starts, series


def _ai_verdict(b):
    if b["r"] >= 0.5 and b["t"] >= AI_T_MIN:
        return "tracks"
    if b["r"] <= -0.5 and b["t"] <= -AI_T_MIN:
        return "opposite"
    return "weak" if abs(b["r"]) >= 0.3 else "none"


def ai_predictiveness(end=None, weeks=26, max_lag=3):
    """Association between each AI proxy and each outcome (AI sessions, key events), on week-over-week
    changes of complete Monday-Sunday weeks. Not causation: a verdict is 'tracks' only with r >= 0.5 and
    t >= 2.5 (a high bar because the best of several lags is picked). Fewer than 8 usable weeks of change =
    'not_enough'; fewer than 20 = flagged 'early'. Also returns the weekly series for the chart."""
    max_lag = max(0, min(int(max_lag), 6))
    starts, series = _ai_weekly([k for k, _ in AI_PROXIES + AI_OUTCOMES], end, weeks)
    changes = {k: _pct_changes(v) for k, v in series.items()}
    labels = dict(AI_PROXIES + AI_OUTCOMES)
    rows = []
    for pk, _ in AI_PROXIES:
        cells = {}
        for ok, _ in AI_OUTCOMES:
            b = _ai_pair(changes[pk], changes[ok], max_lag)
            if not b or b["n"] < AI_MIN_PAIRS:
                cells[ok] = {"verdict": "not_enough", "n": b["n"] if b else 0}
                continue
            b.update(verdict=_ai_verdict(b), early=b["n"] < AI_EARLY_PAIRS)
            cells[ok] = b
        rows.append({"proxy": pk, "label": labels[pk], "outcomes": cells})
    return {"weeks": [s.isoformat() for s in starts], "basis": "week-over-week % change",
            "proxies": [{"key": k, "label": l} for k, l in AI_PROXIES],
            "outcomes": [{"key": k, "label": l} for k, l in AI_OUTCOMES],
            "rows": rows, "series": series, "note": "Association, not proof of cause."}


def ai_revenue_link(end=None, weeks=26, max_lag=3):
    """How week-over-week changes in total AI referral sessions go with changes in overall revenue
    (`sales_usd`), with revenue `lag` weeks after the traffic change (0..max_lag). Per lag: r, t, the weeks
    used, the regression slope, and `usd_per_10pct`: the weekly revenue that goes with a 10% rise in AI
    sessions (slope x average weekly revenue x 0.1). Overall revenue is mostly other channels, so expect
    weak links; 'best' is the lag with the strongest |r|. Association, not proof of cause."""
    max_lag = max(0, min(int(max_lag), 6))
    starts, series = _ai_weekly(["ai_referral_sessions", "sales_usd"], end, weeks)
    x, y = _pct_changes(series["ai_referral_sessions"]), _pct_changes(series["sales_usd"])
    known = [v for v in series["sales_usd"] if v is not None]
    avg_rev = sum(known) / len(known) if known else None
    lags = []
    for lag in range(0, max_lag + 1):
        xs, ys = [], []
        for t in range(lag, len(y)):
            if x[t - lag] is not None and y[t] is not None:
                xs.append(x[t - lag])
                ys.append(y[t])
        r = _pearson(xs, ys)
        if r is None or len(xs) < AI_MIN_PAIRS:
            lags.append({"lag": lag, "verdict": "not_enough", "n": len(xs)})
            continue
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        slope = sum((a - mx) * (b - my) for a, b in zip(xs, ys)) / sum((a - mx) ** 2 for a in xs)
        t = r * ((len(xs) - 2) / (1 - r * r)) ** 0.5 if abs(r) < 1 else 99.0 * (1 if r > 0 else -1)
        cell = {"lag": lag, "r": round(r, 3), "t": round(t, 2), "n": len(xs), "slope": round(slope, 4),
                "usd_per_10pct": None if avg_rev is None else round(avg_rev * slope * 0.1, 2),
                "early": len(xs) < AI_EARLY_PAIRS}
        cell["verdict"] = _ai_verdict(cell)
        lags.append(cell)
    scored = [c for c in lags if "r" in c]
    best = max(scored, key=lambda c: abs(c["r"]))["lag"] if scored else None
    return {"weeks": [s.isoformat() for s in starts], "basis": "week-over-week % change", "lags": lags,
            "best_lag": best, "avg_weekly_revenue": None if avg_rev is None else round(avg_rev, 2),
            "series": series, "note": "Association, not proof of cause."}


# -------------------------------------------------------------- Reporting tables

def define_breakdown(panel, table_key, title, columns, wide=False, sort_order=100):
    """Define a Reporting table. columns: [{"key","label","type"}]; type is one of
    name,int,intn (blank allowed, shown as a dash),txt,delta,dpt,share,money,status. Redefining keeps existing rows."""
    _check(panel, PANELS, "panel", nullable=False)
    cols = []
    for col in columns:
        try:
            key, label, typ = col["key"], col["label"], col.get("type", "txt")
        except (KeyError, TypeError, AttributeError):
            raise DashboardError(f"bad column: {col!r}")
        _check(typ, COL_TYPES, "column type", nullable=False)
        cols.append({"key": key, "label": label, "type": typ})
    if not cols:
        raise DashboardError("a table needs at least one column")
    with tx() as c:
        c.execute(
            """INSERT INTO breakdown_tables (panel,table_key,title,columns,wide,sort_order)
               VALUES (?,?,?,?,?,?) ON CONFLICT(panel,table_key) DO UPDATE SET title=excluded.title,
               columns=excluded.columns, wide=excluded.wide, sort_order=excluded.sort_order""",
            (panel, table_key, title, json.dumps(cols), 1 if wide else 0, sort_order))
    return {"panel": panel, "table_key": table_key, "title": title, "columns": cols}


def replace_breakdown(panel, table_key, as_of, rows):
    """Replace the rows of one table for one snapshot date.
    rows: [{"label": "...", <column_key>: value, ...}] in display order."""
    as_of = _check_date(as_of)
    if not as_of:
        raise DashboardError("as_of is required")
    with tx() as c:
        n = _replace_breakdown(c, panel, table_key, as_of, rows)
    return {"panel": panel, "table_key": table_key, "as_of": as_of, "rows": n}


def _replace_breakdown(c, panel, table_key, as_of, rows):
    if not c.execute("SELECT 1 FROM breakdown_tables WHERE panel=? AND table_key=?",
                     (panel, table_key)).fetchone():
        raise DashboardError(f"define_breakdown for {panel}/{table_key} first")
    prepared = []
    for pos, r in enumerate(rows):
        if not isinstance(r, dict) or not r.get("label"):
            raise DashboardError(f"each row needs a 'label': {r!r}")
        prepared.append((panel, table_key, as_of, pos, str(r["label"]),
                         json.dumps({k: v for k, v in r.items() if k != "label"})))
    c.execute("DELETE FROM breakdown_rows WHERE panel=? AND table_key=? AND as_of=?",
              (panel, table_key, as_of))
    c.executemany("""INSERT INTO breakdown_rows (panel,table_key,as_of,position,label,vals)
                     VALUES (?,?,?,?,?,?)""", prepared)
    c.execute("INSERT INTO sync_log (source,detail,rows) VALUES (?,?,?)",
              ("claude_sync", f"breakdown {panel}/{table_key} {as_of}", len(prepared)))
    _log(c, "breakdown_sync", None, None, f"{panel}/{table_key}", rows=len(prepared), as_of=as_of)
    return len(prepared)


# The Organic search tables (top queries, top pages, brand and non-brand), written by the morning pull. The pull
# copies Search Console's raw clicks and impressions for a window and the same days last year; everything worked
# out from them (CTR, share, change vs last year) is done here, so the copy is the only thing the pull can get wrong
# and the checks below catch most of that.
BRAND_REGEX = r"simple ?nursing|simplenursing|nurse ?mike"     # which searches count as brand (Search Console RE2 syntax)
SEARCH_TABLE_ROWS = 25


def _search_count(v, what):
    try:
        n = float(v)
    except (TypeError, ValueError):
        raise DashboardError(f"{what} '{v}' is not a number")
    if isinstance(v, bool) or n != int(n) or n < 0:
        raise DashboardError(f"{what} = {v} is not a whole number")
    return int(n)


def _search_change(now, before):
    return None if not before else round((now / before - 1) * 100, 1)


def _search_label(label, page):
    """Pages show as their path (https://simplenursing.com/pricing -> /pricing)."""
    s = str(label or "").strip()
    if page:
        s = re.sub(r"^https?://[^/]+", "", s) or "/"
    return s


def ingest_search_tables(start, end, queries, pages, brand):
    """Replace the Organic search tables for the window start..end (a finished day).
    queries / pages: [{label, clicks, impressions, ly_clicks}] most clicks first (ly_clicks: the same days 364
    days earlier, None if it had none); brand: {"brand": {clicks, impressions, ly_clicks}, "nonbrand": {...}}
    for searches matching / not matching BRAND_REGEX. Checked first; a refused pull writes nothing and shows as
    the search feed's error on Today."""
    try:
        s, e = _check_date(start, "start"), _check_date(end, "end")
        if not s or not e or s > e:
            raise DashboardError("start and end are required, start first")
        if e >= _today():
            raise DashboardError(f"end {e} is not a finished day yet")
        if (_d(e) - _d(s)).days > 92:
            raise DashboardError("the window can be at most 93 days")
        tables = {}
        for key, rows, page in (("top_queries", queries, False), ("top_pages", pages, True)):
            if not isinstance(rows, list) or not rows:
                raise DashboardError(f"{key}: no rows")
            if len(rows) > SEARCH_TABLE_ROWS:
                raise DashboardError(f"{key}: at most {SEARCH_TABLE_ROWS} rows")
            out, seen, last = [], set(), None
            for r in rows:
                label = _search_label(r.get("label") if isinstance(r, dict) else None, page)
                if not label or label in seen:
                    raise DashboardError(f"{key}: a row is missing its label or repeats one ({label!r})")
                seen.add(label)
                cl = _search_count(r.get("clicks"), f"{key} {label} clicks")
                im = _search_count(r.get("impressions"), f"{key} {label} impressions")
                ly = None if r.get("ly_clicks") is None else _search_count(r.get("ly_clicks"), f"{key} {label} last year")
                if cl > im:
                    raise DashboardError(f"{key} {label}: more clicks ({cl}) than impressions ({im})")
                if last is not None and cl > last:
                    raise DashboardError(f"{key}: rows aren't in order of clicks")
                last = cl
                out.append({"label": label, "clicks": cl, "impressions": im,
                            "ctr": f"{cl / im * 100:.1f}%" if im else "—", "change": _search_change(cl, ly)})
            tables[key] = out
        if not isinstance(brand, dict):
            raise DashboardError("brand: needs brand and nonbrand totals")
        parts = {}
        for k in ("brand", "nonbrand"):
            b = brand.get(k)
            if not isinstance(b, dict):
                raise DashboardError(f"brand: no {k} totals")
            parts[k] = (_search_count(b.get("clicks"), f"{k} clicks"), _search_count(b.get("impressions"), f"{k} impressions"),
                        None if b.get("ly_clicks") is None else _search_count(b.get("ly_clicks"), f"{k} last year"))
            if parts[k][0] > parts[k][1]:
                raise DashboardError(f"{k}: more clicks than impressions")
        total = parts["brand"][0] + parts["nonbrand"][0]
        if not total:
            raise DashboardError("brand and non-brand searches have no clicks at all")
        if tables["top_queries"][0]["clicks"] > total:
            raise DashboardError("the top query has more clicks than all searches together: the copy is wrong")
        with tx() as c:
            site, days = c.execute("SELECT SUM(value), COUNT(*) FROM kpi_snapshots WHERE metric_key='organic_clicks' "
                                   "AND date BETWEEN ? AND ?", (s, e)).fetchone()
            # Search Console leaves rare searches out of query data, so brand + non-brand sits a little under the site
            # total; more than the site total means the numbers were mixed up
            if site and days == (_d(e) - _d(s)).days + 1 and total > site * 1.01 + 5:
                raise DashboardError(f"brand + non-brand clicks ({total}) are more than the site's clicks ({int(site)})")
            tables["brand_split"] = [
                {"label": name, "clicks": parts[k][0], "share": round(parts[k][0] / total * 100, 1),
                 "change": _search_change(parts[k][0], parts[k][2])}
                for name, k in (("Brand", "brand"), ("Non-brand", "nonbrand"))]
            for key in ("top_queries", "top_pages", "brand_split"):
                _replace_breakdown(c, "organic", key, e, tables[key])
            _log(c, "search_tables_sync", None, None, None, start=s, end=e,
                 queries=len(tables["top_queries"]), pages=len(tables["top_pages"]))
    except DashboardError as err:
        record_feed_error("search", f"Search tables: {err}", "gsc")
        raise
    return {"start": s, "end": e, "queries": len(tables["top_queries"]), "pages": len(tables["top_pages"]),
            "brand_share": tables["brand_split"][0]["share"]}


def get_breakdown(panel, as_of=None):
    """All tables of a Reporting panel, each with its newest rows (or the given as_of)."""
    _check(panel, PANELS, "panel", nullable=False)
    as_of = _check_date(as_of)
    out = []
    with tx() as c:
        for t in _rows(c.execute(
                "SELECT * FROM breakdown_tables WHERE panel=? ORDER BY sort_order, title", (panel,))):
            when = as_of or (c.execute(
                "SELECT MAX(as_of) FROM breakdown_rows WHERE panel=? AND table_key=?",
                (panel, t["table_key"])).fetchone()[0])
            rows = []
            if when:
                for r in c.execute(
                        """SELECT label, vals FROM breakdown_rows WHERE panel=? AND table_key=?
                           AND as_of=? ORDER BY position""", (panel, t["table_key"], when)):
                    rows.append({"label": r["label"], **json.loads(r["vals"])})
            out.append({"table_key": t["table_key"], "title": t["title"], "wide": bool(t["wide"]),
                        "columns": json.loads(t["columns"]), "as_of": when, "rows": rows})
    return {"panel": panel, "tables": out}


# -------------------------------------------------------------------- calendar

def _cal_item_check(kind, title, start, end):
    _check(kind, CAL_KINDS, "kind", nullable=False)
    if not (title and str(title).strip()):
        raise DashboardError("title is required")
    start = _check_date(start, "start_date")
    if not start:
        raise DashboardError("start_date is required")
    end = _check_date(end, "end_date") or start
    if end < start:
        raise DashboardError("end_date is before start_date")
    return start, end


def _check_color(color):
    if color is None or str(color).strip() == "":
        return None
    v = str(color).strip().lower()
    if v not in CAL_COLORS:
        raise DashboardError(f"color must be one of {', '.join(CAL_COLORS)} (or empty for the default), got {color!r}")
    return v


def _check_campaign(c, campaign_id):
    if campaign_id in (None, "", 0):
        return None
    try:
        cid = int(campaign_id)
    except (TypeError, ValueError):
        raise DashboardError(f"campaign_id must be a campaign number, got {campaign_id!r}")
    if not c.execute("SELECT 1 FROM campaigns WHERE id=?", (cid,)).fetchone():
        raise DashboardError(f"campaign {cid} not found")
    return cid


def add_calendar_item(title, start_date, end_date=None, kind="event", loop=None, notes=None,
                      campaign_id=None, color=None):
    """A manual calendar item. With campaign_id it is a milestone of that campaign. color: one of CAL_COLORS."""
    start, end = _cal_item_check(kind, title, start_date, end_date)
    _check(loop, LOOPS, "loop")
    color = _check_color(color)
    with tx() as c:
        cid = _check_campaign(c, campaign_id)
        cur = c.execute(
            "INSERT INTO calendar_items (kind,title,start_date,end_date,loop,notes,campaign_id,color) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (kind, str(title).strip(), start, end, loop, _text(notes), cid, color))
        _log(c, "calendar_item_added", "calendar_item", cur.lastrowid, str(title).strip(), type=kind,
             start_date=start, campaign_id=cid)
        return _one(c.execute("SELECT * FROM calendar_items WHERE id=?", (cur.lastrowid,)))


def update_calendar_item(item_id, **fields):
    allowed = ("title", "start_date", "end_date", "kind", "loop", "notes", "campaign_id", "color")
    for k in fields:
        if k not in allowed:
            raise DashboardError(f"unknown calendar field '{k}'")
    with tx() as c:
        row = _one(c.execute("SELECT * FROM calendar_items WHERE id=?", (item_id,)))
        if not row:
            raise DashboardError(f"calendar item {item_id} not found")
        merged = {**row, **fields}
        start, end = _cal_item_check(merged["kind"], merged["title"], merged["start_date"], merged["end_date"])
        _check(merged["loop"], LOOPS, "loop")
        cid = _check_campaign(c, merged["campaign_id"])
        color = _check_color(merged.get("color"))
        c.execute("""UPDATE calendar_items SET kind=?,title=?,start_date=?,end_date=?,loop=?,notes=?,campaign_id=?,color=?
                     WHERE id=?""", (merged["kind"], str(merged["title"]).strip(), start, end,
                                     merged["loop"], _text(merged["notes"]), cid, color, item_id))
        new_row = _one(c.execute("SELECT * FROM calendar_items WHERE id=?", (item_id,)))
        _log_changes(c, "calendar_item_edited", "calendar_item", item_id, new_row["title"],
                     _changes(row, new_row, [k for k in CAL_EDIT if k in fields]), campaign_id=new_row["campaign_id"])
        return new_row


def delete_calendar_item(item_id):
    with tx() as c:
        row = _one(c.execute("SELECT * FROM calendar_items WHERE id=?", (item_id,)))
        if not row:
            raise DashboardError(f"calendar item {item_id} not found")
        c.execute("DELETE FROM calendar_items WHERE id=?", (item_id,))
        _log(c, "calendar_item_deleted", "calendar_item", item_id, row["title"], type=row["kind"],
             start_date=row["start_date"], campaign_id=row["campaign_id"])
    return {"deleted": item_id}


def get_calendar(start, end, include_closed=False, campaign_id=None):
    """Items overlapping [start, end]: manual items, plus tests and projects derived from their
    own dates (so nothing is typed twice). Projects span their tasks' start..due dates. Open and
    planned campaigns with dates appear as bands (kind 'camp'). With campaign_id, only that
    campaign: its band, its milestones and its tasks' own dates."""
    start, end = _check_date(start), _check_date(end)
    if not (start and end):
        raise DashboardError("start and end are required")
    items = []
    with tx() as c:
        if campaign_id:
            cid = _check_campaign(c, campaign_id)
            camp = _one(c.execute("SELECT * FROM campaigns WHERE id=?", (cid,)), _campaign_out)
            if camp["start_date"] or camp["end_date"]:
                s = camp["start_date"] or camp["end_date"]
                items.append({"source": "campaign", "id": cid, "campaign_id": cid, "kind": "camp",
                              "title": camp["name"], "start": s, "end": max(s, camp["end_date"] or s),
                              "status": camp["status"]})
            for r in c.execute("SELECT * FROM calendar_items WHERE campaign_id=?", (cid,)):
                items.append({"source": "manual", "id": r["id"], "campaign_id": cid, "kind": r["kind"],
                              "title": r["title"], "start": r["start_date"], "end": r["end_date"],
                              "loop": r["loop"], "notes": r["notes"], "color": r["color"]})
            for t in _rows(c.execute(
                    TASK_STAR + " WHERE campaign_id=? AND (start_date IS NOT NULL OR due_date IS NOT NULL)",
                    (cid,)), _task_out):
                s = t["start_date"] or t["due_date"]
                e = t["end_date"] or t["due_date"] or t["start_date"]
                items.append({"source": "task", "id": t["id"], "campaign_id": cid, "kind": "task",
                              "title": t["title"], "start": s, "end": max(s, e), "loop": t["loop"],
                              "status": t["status"], "workstream": t["workstream"]})
        else:
            for r in c.execute("SELECT * FROM calendar_items"):
                items.append({"source": "manual", "id": r["id"], "kind": r["kind"], "title": r["title"],
                              "start": r["start_date"], "end": r["end_date"], "loop": r["loop"],
                              "notes": r["notes"], "campaign_id": r["campaign_id"], "color": r["color"]})
            banded = set()                                # a campaign's own project would just repeat its band
            for cp in _rows(c.execute("SELECT * FROM campaigns WHERE start_date IS NOT NULL "
                                      "OR end_date IS NOT NULL"), _campaign_out):
                if cp["status"] == "Closed" and not include_closed:
                    continue
                if cp["project_own"]:
                    banded.add(cp["project"])
                s = cp["start_date"] or cp["end_date"]
                items.append({"source": "campaign", "id": cp["id"], "campaign_id": cp["id"], "kind": "camp",
                              "title": cp["name"], "start": s, "end": max(s, cp["end_date"] or s),
                              "status": cp["status"]})
            for t in _rows(c.execute(TEST_STAR), _test_out):
                closed = t["status"] in TEST_CLOSED
                if closed and not include_closed:
                    continue
                s = t["start_date"] or t["opened_at"][:10]
                e = t["end_date"] or (t["closed_at"] or t["opened_at"])[:10]
                items.append({"source": "test", "id": t["id"], "kind": "test", "title": t["title"],
                              "start": s, "end": max(s, e), "loop": t["loop"], "status": t["status"]})
            projects = {}
            for t in _rows(c.execute(
                    TASK_STAR + " WHERE project IS NOT NULL AND status!='Completed' "
                    "AND (start_date IS NOT NULL OR due_date IS NOT NULL)"), _task_out):
                s = t["start_date"] or t["due_date"]
                e = t["end_date"] or t["due_date"] or t["start_date"]
                p = projects.setdefault(t["project"], {"start": s, "end": e, "loops": []})
                p["start"], p["end"] = min(p["start"], s), max(p["end"], e)
                if t["loop"]:
                    p["loops"].append(t["loop"])
            for name, p in projects.items():
                if name in banded:
                    continue
                loops = p["loops"]
                items.append({"source": "project", "id": None, "kind": "proj", "title": name,
                              "start": p["start"], "end": p["end"],
                              "loop": max(set(loops), key=loops.count) if loops else None})
    items = [i for i in items if i["start"] <= end and i["end"] >= start]
    items.sort(key=lambda i: (i["start"], i["kind"], i["title"]))
    return items


# --------------------------------------------------------------------- schedule

def replace_schedule(day, events, source="claude_sync"):
    """Replace one day's timed events from a source (the daily Outlook sync)."""
    day = _check_date(day)
    with tx() as c:
        c.execute("DELETE FROM schedule_events WHERE date=? AND source=?", (day, source))
        for e in events:
            c.execute(
                """INSERT INTO schedule_events (date,start_time,end_time,title,source,external_id)
                   VALUES (?,?,?,?,?,?)""",
                (day, e["start_time"], e.get("end_time"), e["title"], source, e.get("external_id")))
        c.execute("INSERT INTO sync_log (source,detail,rows) VALUES (?,?,?)",
                  (source, f"schedule {day}", len(events)))
        _log(c, "schedule_sync", None, None, day, rows=len(events))
    return get_schedule(day)


def add_event(day, start_time, title, end_time=None):
    with tx() as c:
        cur = c.execute(
            "INSERT INTO schedule_events (date,start_time,end_time,title,source) VALUES (?,?,?,?,'manual')",
            (_check_date(day), start_time, end_time, title))
        return _one(c.execute("SELECT * FROM schedule_events WHERE id=?", (cur.lastrowid,)))


def get_schedule(day=None):
    with tx() as c:
        return _rows(c.execute(
            "SELECT * FROM schedule_events WHERE date=? ORDER BY start_time",
            (_check_date(day) or _today(),)))


# ----------------------------------------------------------------------- weekly

def monday_of(d):
    d = _d(d) if isinstance(d, str) else d
    return (d - timedelta(days=d.weekday())).isoformat()


def week_facts(week_start=None, start=None, end=None):
    """Raw material for the weekly update: what finished, which tests closed, KPI deltas.
    `start` / `end` ('YYYY-MM-DD HH:MM:SS', end excluded) pick an exact report period, e.g. Friday 08:00 to
    Friday 08:00; without them it is the Monday-Sunday week containing `week_start` (default today)."""
    ws = monday_of(week_start or (start[:10] if start else _today()))
    we = (_d(ws) + timedelta(days=6)).isoformat()
    start = start or ws + " 00:00:00"
    end = end or (_d(ws) + timedelta(days=7)).isoformat() + " 00:00:00"
    first, last = start[:10], (_dt(end) - timedelta(seconds=1)).date().isoformat()
    span = (start, end)
    with tx() as c:
        done = _rows(c.execute(
            TASK_STAR + """ WHERE status='Completed'
               AND datetime(completed_at) >= ? AND datetime(completed_at) < ? ORDER BY completed_at""", span), _task_out)
        closed = _rows(c.execute(
            TEST_STAR + """ WHERE closed_at IS NOT NULL
               AND datetime(closed_at) >= ? AND datetime(closed_at) < ?""", span), _test_out)
        for etype, rows in (("task", done), ("test", closed)):          # attached links ride along for the update
            for r in rows:
                r["attachments"] = [{"title": a["title"], "url": a["url"]} for a in c.execute(
                    "SELECT title, url FROM attachments WHERE entity_type=? AND entity_id=? ORDER BY created_at, id",
                    (etype, r["id"]))]
        running = _rows(c.execute(TEST_STAR + " WHERE status='Running'"), _test_out)
        upcoming = _rows(c.execute(
            TASK_STAR + """ WHERE status!='Completed'
               ORDER BY top3_rank IS NULL, top3_rank, due_date IS NULL, due_date LIMIT 15"""), _task_out)
        subs_done = _rows(c.execute(
            "SELECT s.*, t.title AS parent_title FROM subtasks s JOIN tasks t ON t.id=s.task_id "
            "WHERE s.status='Completed' AND datetime(s.completed_at) >= ? AND datetime(s.completed_at) < ? "
            "ORDER BY s.completed_at", span))
        started = [t for t in (_one(c.execute(TEST_STAR + " WHERE id=?", (r[0],)), _test_out)
                               for r in c.execute("SELECT DISTINCT entity_id FROM activity_log "
                                                  "WHERE kind='test_started' AND at >= ? AND at < ?", span)) if t]
        created = _rows(c.execute(TEST_STAR + " WHERE datetime(opened_at) >= ? AND datetime(opened_at) < ?", span),
                        _test_out)
        # a day's note belongs to the report whose period holds the moment you wrapped up
        notes = [{"day": r["day"], "note": r["note"], "finished_at": r["finished_at"]} for r in c.execute(
            "SELECT day, note, finished_at FROM wrapups WHERE note IS NOT NULL AND TRIM(note)!='' "
            "AND COALESCE(finished_at, day || ' 23:59:59') >= ? AND COALESCE(finished_at, day || ' 23:59:59') < ? "
            "ORDER BY day", span)]
    usage = usage_stats(first, last)
    camps = list_campaigns()
    campaigns = {"active": [_campaign_brief(x) for x in camps if x["status"] != "Closed"],
                 "closed_this_week": [_campaign_brief(x) for x in camps
                                      if x["closed_at"] and start <= x["closed_at"] < end]}
    return {"week_start": ws, "week_end": we, "period_start": start, "period_end": end,
            "campaigns": campaigns, "completed_tasks": done, "completed_subtasks": subs_done,
            "closed_tests": closed, "running_tests": running, "started_tests": started,
            "new_tests": created, "wrapup_notes": notes, "open_tasks": upcoming,
            "usage": usage["totals"],
            "kpis": kpi_summary(period="7d", compare="yoy", end=_kpi_end(last))}


def _kpi_end(week_end):
    """The week's last day, or the newest day with data if that comes first, so days that
    haven't synced yet don't drag every comparison down."""
    with tx() as c:
        latest = _latest_data_date(c)
    return min(_d(week_end), latest).isoformat()


def _weekly_out(d):
    if d:
        d["options"] = json.loads(d["options"]) if d.get("options") else None
    return d


def get_weekly(week_start=None):
    with tx() as c:
        return _weekly_out(_one(c.execute("SELECT * FROM weekly_updates WHERE week_start=?",
                                          (monday_of(week_start or _today()),))))


# -------------------------------------------------- the weekly update on a schedule
# You pick a day and time (default Friday 08:00). At that moment the week's report window is fixed: it runs from
# the last report's cutoff to this one, so changing the day never skips or double counts anything. The Growth
# Update page reads the week live from that window; exporting its PDF stops the reminders. Nothing is ever sent.
# One report per calendar week, keyed by its Monday. run_weekly_if_due() is called every minute by the
# server, and on every weekly_status() / bootstrap, so a laptop that was off catches up on first open.


def get_weekly_schedule(c=None):
    """{"day": "Fri", "time": "08:00"}."""
    if c is None:
        with tx() as c2:
            return get_weekly_schedule(c2)
    s = _settings(c)
    return {"day": s.get("weekly_day") or DEFAULT_WEEKLY_DAY, "time": s.get("weekly_time") or DEFAULT_WEEKLY_TIME}


def set_weekly_schedule(day, time):
    """Choose when the weekly update builds itself: day Mon..Sun, time HH:MM (24 hour). If this week's report
    is already built, the new day applies from next week."""
    _check(day, WEEKLY_DAYS, "day", nullable=False)
    try:
        datetime.strptime(time or "", "%H:%M")
    except (ValueError, TypeError):
        raise DashboardError(f"time must be HH:MM (24 hour), got '{time}'")
    with tx() as c:
        old = get_weekly_schedule(c)
        for k, v in (("weekly_day", day), ("weekly_time", time)):
            c.execute("""INSERT INTO settings (key,value) VALUES (?,?)
                         ON CONFLICT(key) DO UPDATE SET value=excluded.value""", (k, v))
        if old != {"day": day, "time": time}:
            _log(c, "weekly_schedule_changed", None, None, None, day=day, time=time,
                 was_day=old["day"], was_time=old["time"])
    return weekly_status()


def _cutoff(ws, sched):
    """The moment week `ws` (a Monday) is reported: its chosen day at the chosen time."""
    h, m = (int(x) for x in sched["time"].split(":"))
    return datetime.combine(_d(ws) + timedelta(days=WEEKLY_DAYS.index(sched["day"])), datetime.min.time()).replace(hour=h, minute=m)


def _fmt_dt(d):
    return d.strftime("%Y-%m-%d %H:%M:%S")


def _weekly_since(c):
    """The schedule only builds reports for cutoffs after this moment (set when the feature arrived)."""
    since = _settings(c).get("weekly_since")
    if not since:
        since = _now()
        c.execute("INSERT OR IGNORE INTO settings (key,value) VALUES ('weekly_since', ?)", (since,))
    return since


def _weekly_week(c, ws, sched):
    """Week ws's report window: from the previous report's cutoff (or ws's Monday) to ws's cutoff. Once the
    schedule has built a week's report its window is fixed, so a later change of day applies from next week."""
    row = c.execute("SELECT period_start, period_end FROM weekly_updates WHERE week_start=? "
                    "AND generated_by='schedule' AND period_end IS NOT NULL", (ws,)).fetchone()
    if row:
        return row[0], row[1]
    end = _fmt_dt(_cutoff(ws, sched))
    row = c.execute("SELECT period_end FROM weekly_updates WHERE week_start<? AND period_end IS NOT NULL "
                    "ORDER BY week_start DESC LIMIT 1", (ws,)).fetchone()
    start = row[0] if row and row[0] < end else ws + " 00:00:00"
    return start, end


def run_weekly_if_due():
    """At the latest due cutoff, fix that week's report window (period_start / period_end) if it isn't yet.
    Never raises (problems go to stderr / logs/server.log). Returns {"status": not_due | generated | current |
    failed, "week"}."""
    tok = _ACTOR.set("system")
    try:
        now = _nowdt()
        with tx() as c:
            sched, since = get_weekly_schedule(c), _weekly_since(c)
            ws = monday_of(now.date())
            if now < _cutoff(ws, sched):
                ws = monday_of(now.date() - timedelta(days=7))
            if _fmt_dt(_cutoff(ws, sched)) <= since:
                return {"status": "not_due", "week": ws}
            row = _one(c.execute("SELECT generated_at FROM weekly_updates WHERE week_start=?", (ws,)))
            if row and row["generated_at"]:
                return {"status": "current", "week": ws}
            start, end = _weekly_week(c, ws, sched)
            c.execute("INSERT OR IGNORE INTO weekly_updates (week_start, updated_at) VALUES (?, ?)", (ws, _now()))
            c.execute("UPDATE weekly_updates SET period_start=?, period_end=?, generated_at=?, generated_by='schedule', "
                      "updated_at=? WHERE week_start=?", (start, end, _now(), _now(), ws))
            _log(c, "weekly_generated", None, None, ws, by="schedule", period_start=start, period_end=end)
            return {"status": "generated", "week": ws}
    except Exception as e:      # the schedule must never stop the dashboard
        print(f"[{_now()}] weekly update build failed: {e}", file=sys.stderr)
        return {"status": "failed", "error": str(e)}
    finally:
        _ACTOR.reset(tok)


def weekly_status(run=True):
    """Where the weekly update stands. `week` is the one the Weekly update page shows: the latest due report
    until you've drafted it, then next week's (a preview built from what has happened so far).
    `ready` = due, built and not yet drafted: Today and the wrap-up nudge you while it is true."""
    if run:
        run_weekly_if_due()
    now = _nowdt()
    with tx() as c:
        sched, since = get_weekly_schedule(c), _weekly_since(c)
        due = monday_of(now.date())
        if now < _cutoff(due, sched):
            due = monday_of(now.date() - timedelta(days=7))
        row = _one(c.execute("SELECT * FROM weekly_updates WHERE week_start=?", (due,)))
        # a report you drafted today stays on the page until tomorrow, then next week's preview takes over
        live = _fmt_dt(_cutoff(due, sched)) > since and row and (not row["drafted_at"] or row["drafted_at"][:10] == now.date().isoformat())
        ws = due if live else (_d(due) + timedelta(days=7)).isoformat()
        row = row if live else _one(c.execute("SELECT * FROM weekly_updates WHERE week_start=?", (ws,)))
        start, end = _weekly_week(c, ws, sched)
        nxt = _cutoff(due, sched) + timedelta(days=7)
    is_due = _fmt_dt(now) >= end
    return {"schedule": sched, "week": ws, "period_start": (row or {}).get("period_start") or start,
            "period_end": end, "due": is_due, "next_cutoff": _fmt_dt(nxt),
            "built": bool(row and row["generated_at"]), "ready": bool(is_due and row and not row["drafted_at"]),
            **{k: (row or {}).get(k) for k in ("generated_at", "generated_by", "edited_at", "drafted_at")}}


def mark_weekly_exported(week_start, how="pdf"):
    """You exported the week's Growth Update (how='pdf' from the server, 'print' from the print dialog): the
    reminders stop. Only the first time counts (stored in drafted_at)."""
    ws = monday_of(_check_date(week_start, "week_start") or _today())
    _check(how, ("pdf", "print"), "how", nullable=False)
    with tx() as c:
        c.execute("INSERT OR IGNORE INTO weekly_updates (week_start, updated_at) VALUES (?, ?)", (ws, _now()))
        row = _one(c.execute("SELECT drafted_at FROM weekly_updates WHERE week_start=?", (ws,)))
        if not row["drafted_at"]:
            c.execute("UPDATE weekly_updates SET drafted_at=? WHERE week_start=?", (_now(), ws))
            _log(c, "weekly_exported", None, None, ws, how=how)
        return _weekly_out(_one(c.execute("SELECT * FROM weekly_updates WHERE week_start=?", (ws,))))


# -------------------------------------------------- the Growth Update page
# The Weekly update page as you show it to Chad: key numbers (last 7 days against the 7 before), Growth
# Headlines and the Next Week Plan (both editable; until you edit them they are written from the week),
# projects that moved, tests, and everything finished. Stored on the week's weekly_updates row.

GROWTH_CARDS = (("free_trial_starts", None), ("trial_to_paid", None), ("sales_usd", None))
GROWTH_CARDS_2 = (("organic_clicks", "Organic clicks"), ("organic_impressions", "Impressions"),
                  ("organic_key_events", "Organic key events"), ("ai_referral_sessions", None),
                  ("ai_key_events", "AI conversions"))
# How the page picks its headlines: each candidate gets a weight and the top HEADLINE_MAX are written.
# A first guess, meant to be tuned: tasks finished in a project, a test that closed or started, and the
# key numbers that moved most week over week (the funnel counts more than the rest).
HEADLINE_WEIGHTS = {"revenue_task": 2.0, "other_task": 0.5, "test_closed": 30.0, "test_started": 12.0,
                    "kpi_funnel": 1.5, "kpi_other": 1.0, "kpi_min_pct": 5.0, "kpi_cap_pct": 30.0}
HEADLINE_MAX = 5
GROWTH_EDIT_GAP = timedelta(minutes=30)   # 'growth_edited' is logged at most once per week per actor in this gap


def _fmt_kpi(v, fmt):
    """A number as the page writes it: 4,905 · 14.4% · $134.8k · 3.25M."""
    if v is None:
        return "—"
    if fmt == "pct":
        return f"{v:.1f}%"
    if fmt == "usd":
        return f"${v / 1000:.1f}k" if abs(v) >= 1000 else f"${v:,.0f}"
    if fmt == "k" and abs(v) >= 1_000_000:
        return f"{v / 1_000_000:.2f}M"
    if fmt == "k" and abs(v) >= 100_000:
        return f"{v / 1000:.0f}k"
    return f"{round(v):,}"


def _growth_cards(end):
    """Key numbers: each metric's last 7 days (to `end`, else its own newest day) against the 7 days before.
    The change is a percent change for every card, rates too, as on Today."""
    summ = {m["metric_key"]: m for m in kpi_summary(period="7d", compare="prev", end=end)["metrics"]}
    out = []
    for keys in (GROWTH_CARDS, GROWTH_CARDS_2):
        row = []
        for key, label in keys:
            m = summ.get(key)
            if not m:
                continue
            cur, prior = m.get("current"), m.get("prior")
            card = {"key": key, "label": label or m["label"], "fmt": m.get("fmt"), "value": cur,
                    "text": _fmt_kpi(cur, m.get("fmt")), "prior": prior, "window": m.get("window"),
                    "pct": round((cur / prior - 1) * 100, 1) if cur is not None and prior else None,
                    "series": [], "prior_series": []}
            if cur is not None:
                bars = kpi_bars(key, "7d", end)["bars"]
                card["series"] = [b.get("value") for b in bars]
                card["prior_series"] = [(b.get("prior") or {}).get("prev") for b in bars]
            row.append(card)
        out.append(row)
    return out


def _growth_projects(c, done_tasks):
    """Every project: its tasks, how many are done, and how many were finished in the report period."""
    wk = {}
    for t in done_tasks:
        if t.get("project"):
            wk[t["project"]] = wk.get(t["project"], 0) + 1
    out = []
    for r in c.execute("SELECT project, COUNT(*), SUM(status='Completed') FROM tasks "
                       "WHERE project IS NOT NULL AND TRIM(project)!='' GROUP BY project"):
        out.append({"name": r[0], "total": r[1], "done": r[2] or 0, "week": wk.get(r[0], 0)})
    out.sort(key=lambda p: (-p["week"], -p["done"], p["name"].lower()))
    return out


def _growth_tests(f, ref):
    """Running tests and the ones closed in the period: day N of M (from their dates, as of `ref`) and days left."""
    out, seen = [], set()
    for t in f["running_tests"] + f["closed_tests"]:
        if t["id"] in seen:
            continue
        seen.add(t["id"])
        closed = t["status"] in ("Won", "Lost", "Inconclusive")
        s, e = t.get("start_date"), t.get("end_date")
        x = {"id": t["id"], "title": t["title"], "status": t["status"], "result": t.get("result"),
             "closed": closed, "start_date": s, "end_date": e, "day": None, "of": None, "left": None}
        if s and e:
            of = (_d(e) - _d(s)).days + 1
            day = of if closed else max(1, min(of, (ref - _d(s)).days + 1))
            x.update(of=of, day=day, left=max(0, of - day))
        out.append(x)
    out.sort(key=lambda x: (x["closed"], x["left"] is None, x["left"] or 0))
    return out


def _growth_log(done_tasks):
    """Everything finished in the period, by the day it was finished."""
    days = []
    for t in done_tasks:
        d = (t.get("completed_at") or "")[:10]
        if not d:
            continue
        if not days or days[-1]["date"] != d:
            days.append({"date": d, "day": WEEKLY_DAYS[_d(d).weekday()], "items": []})
        days[-1]["items"].append({"id": t["id"], "title": t["title"], "project": t.get("project"),
                                  "revenue": bool(t.get("revenue_linked"))})
    return days


def _md_esc(s):
    return re.sub(r"([\\*_`\[\]~=])", r"\\\1", str(s or "")).strip()


def _growth_headlines_md(f, cards, projects):
    """The page's own pick of the week's biggest talking points, weighted by HEADLINE_WEIGHTS."""
    w, cand = HEADLINE_WEIGHTS, []
    done = f["completed_tasks"]
    for p in projects:
        if p["week"]:
            mine = [t for t in done if t.get("project") == p["name"]]
            names, more = [t["title"] for t in mine][:3], p["week"] - min(3, len(mine))
            score = sum(w["revenue_task"] if t.get("revenue_linked") else w["other_task"] for t in mine)
            cand.append((score,
                         f"**{_md_esc(p['name'])}: {p['week']} {'task' if p['week'] == 1 else 'tasks'} done this week** "
                         f"({p['done']} of {p['total']}). " + "; ".join(_md_esc(n) for n in names)
                         + (f"; and {more} more" if more > 0 else "") + "."))
    for t in f["closed_tests"]:
        res = t.get("result") or t["status"]
        note = re.split(r"(?<=[.!?])\s", (t.get("result_note") or "").strip(), maxsplit=1)[0][:220]
        cand.append((w["test_closed"], f"**Test closed: {_md_esc(t['title'])}.** {_md_esc(res)}."
                     + (f" {_md_esc(note)}" if note else "")))
    for t in f["started_tests"]:
        cand.append((w["test_started"], f"**Test started: {_md_esc(t['title'])}**"
                     + (f", runs to {_md_date(t['end_date'])}." if t.get("end_date") else ".")))
    for i, row in enumerate(cards):
        for k in row:
            if k["pct"] is not None and abs(k["pct"]) >= w["kpi_min_pct"]:
                cand.append((min(abs(k["pct"]), w["kpi_cap_pct"]) * (w["kpi_funnel"] if i == 0 else w["kpi_other"]),
                             f"**{_md_esc(k['label'])} {'up' if k['pct'] > 0 else 'down'} {abs(k['pct']):.1f}%** "
                             f"week over week, to {_md_esc(k['text'])}."))
    cand.sort(key=lambda x: -x[0])
    lines = [f"- {t}" for _, t in cand[:HEADLINE_MAX]]
    return "\n".join(lines) or "- Nothing finished yet this week."


def _md_date(v):
    """'2026-10-26' -> 'Oct 26'."""
    d = _d(v[:10])
    return f"{d.strftime('%b')} {d.day}"


def _growth_plan_md(c, first):
    """Next Week Plan: open tasks due in the 7 days from `first`, by project, then Top 3 tasks with no date,
    then tests that end in those days."""
    last = first + timedelta(days=6)
    rows = _rows(c.execute(TASK_STAR + " WHERE status!='Completed' AND due_date IS NOT NULL AND due_date<=? "
                           "ORDER BY due_date, position", (last.isoformat(),)), _task_out)
    top = _rows(c.execute(TASK_STAR + " WHERE status!='Completed' AND due_date IS NULL AND top3_rank IS NOT NULL "
                          "ORDER BY top3_rank"), _task_out)
    tests = _rows(c.execute(TEST_STAR + " WHERE status='Running' AND end_date>=? AND end_date<=? ORDER BY end_date",
                            (first.isoformat(), last.isoformat())), _test_out)
    groups = {}
    for t in rows + top:
        groups.setdefault(t.get("project") or "Other", []).append(t)
    out = []
    for name, items in groups.items():
        out.append(f"### {_md_esc(name)}")
        for t in items:
            when = (("overdue, " if _d(t["due_date"]) < first else "") + WEEKLY_DAYS[_d(t["due_date"]).weekday()]
                    + " " + _md_date(t["due_date"])) if t.get("due_date") else "Top 3"
            out.append(f"- {'**' + _md_esc(t['title']) + '**' if t['status'] == 'In progress' else _md_esc(t['title'])} · *{when}*")
    if tests:
        out.append("### Tests")
        for t in tests:
            out.append(f"- {_md_esc(t['title'])} ends: decide what's next · *{WEEKLY_DAYS[_d(t['end_date']).weekday()]} {_md_date(t['end_date'])}*")
    return "\n".join(out) or "- Nothing due next week."


def _growth_person(c):
    """The pill under the title: whoever owns the most work."""
    r = c.execute("SELECT p.name, p.initials FROM people p JOIN task_owners o ON o.person_id=p.id "
                  "WHERE p.active=1 GROUP BY p.id ORDER BY COUNT(*) DESC, p.id LIMIT 1").fetchone()
    return {"name": r[0], "initials": r[1]} if r else None


def _growth_label(start, end):
    """A report's days, e.g. 'Oct 19 – 23' or 'Oct 30 – Nov 6' (end is the cutoff, excluded)."""
    s, e = _dt(start).date(), (_dt(end) - timedelta(seconds=1)).date()
    return (f"{s.strftime('%b')} {s.day} – {e.day}" if s.month == e.month
            else f"{s.strftime('%b')} {s.day} – {e.strftime('%b')} {e.day}")


def _growth_weeks(c, current, sched):
    """The weeks the page's week picker offers: this one and the twelve before it that have a report,
    each labelled with the days its report covers."""
    have = [r[0] for r in c.execute("SELECT week_start FROM weekly_updates WHERE week_start<? "
                                    "ORDER BY week_start DESC LIMIT 12", (current,))]
    return [{"week": ws, "label": _growth_label(*_weekly_week(c, ws, sched)), "current": ws == current}
            for ws in [current] + have]
    return out


def growth_update(week_start=None):
    """Everything the Growth Update page shows for one week (default: the week the Weekly update page is on).
    headlines / plan are your saved editor documents (None until you edit), auto_headlines / auto_plan what
    the page writes itself from the week; *_md are the same as markdown."""
    status = weekly_status()
    current = status["week"]
    ws = monday_of(_check_date(week_start) or current)
    with tx() as c:
        sched = get_weekly_schedule(c)
        start, end = _weekly_week(c, ws, sched)
        row = _one(c.execute("SELECT * FROM weekly_updates WHERE week_start=?", (ws,))) or {}
        weeks = _growth_weeks(c, current, sched)
        latest = _latest_data_date(c)
        person = _growth_person(c)
    upto = min(end, _fmt_dt(_nowdt() + timedelta(seconds=1)))      # up to and including this moment
    f = week_facts(ws, start, upto if upto > start else end)
    last_day = (_dt(end) - timedelta(seconds=1)).date()
    is_current = ws >= current
    # each metric to its own newest day, unless the week ended before the data does
    cards = _growth_cards(None if is_current or last_day >= latest else last_day.isoformat())
    with tx() as c:
        projects = _growth_projects(c, f["completed_tasks"])
        plan_first = _nowdt().date() if is_current else _dt(end).date()
        auto_plan_md = _growth_plan_md(c, plan_first)
    auto_head_md = _growth_headlines_md(f, cards, projects)
    shown = json.loads(row["projects_shown"]) if row.get("projects_shown") else None
    head = json.loads(row["headlines_doc"]) if row.get("headlines_doc") else None
    plan = json.loads(row["plan_doc"]) if row.get("plan_doc") else None
    return {"week": ws, "current_week": current, "is_current": is_current, "weeks": weeks,
            "label": _growth_label(start, end), "schedule": sched, "exported_at": row.get("drafted_at"),
            "period_start": start, "period_end": end, "person": person, "cards": cards,
            "headlines": head, "plan": plan,
            "auto_headlines": notedoc.markdown_to_doc(auto_head_md), "auto_plan": notedoc.markdown_to_doc(auto_plan_md),
            "headlines_md": notedoc.doc_to_markdown(head) if head else auto_head_md,
            "plan_md": notedoc.doc_to_markdown(plan) if plan else auto_plan_md,
            "projects": projects, "projects_shown": shown,
            "tests": _growth_tests(f, min(_nowdt().date(), last_day)),
            "log": _growth_log(f["completed_tasks"]), "done_count": len(f["completed_tasks"]),
            "edited_at": row.get("growth_edited_at")}


def save_growth(week_start, headlines=None, plan=None, projects_shown=None, headlines_md=None, plan_md=None,
                reset=()):
    """Save what you wrote on the Growth Update page for a week. headlines / plan: editor documents (or
    headlines_md / plan_md as markdown, how Claude writes them). projects_shown: the project names to show.
    Only what you pass changes. reset: any of 'headlines', 'plan', 'projects' goes back to the page's own pick."""
    ws = monday_of(_check_date(week_start, "week_start") or weekly_status(run=False)["week"])
    sets = {}
    if headlines_md is not None:
        headlines = notedoc.markdown_to_doc(headlines_md)
    if plan_md is not None:
        plan = notedoc.markdown_to_doc(plan_md)
    try:
        if headlines is not None:
            sets["headlines_doc"] = json.dumps(notedoc.clean_doc(headlines))
        if plan is not None:
            sets["plan_doc"] = json.dumps(notedoc.clean_doc(plan))
    except notedoc.DocError as e:
        raise DashboardError(str(e))
    if projects_shown is not None:
        if not isinstance(projects_shown, list) or len(projects_shown) > 500 or \
                any(not isinstance(p, str) or len(p) > 300 for p in projects_shown):
            raise DashboardError("projects_shown must be a list of project names")
        sets["projects_shown"] = json.dumps(list(dict.fromkeys(projects_shown)))
    for r in reset or ():
        col = {"headlines": "headlines_doc", "plan": "plan_doc", "projects": "projects_shown"}.get(r)
        if not col:
            raise DashboardError(f"reset takes headlines, plan or projects, not '{r}'")
        sets[col] = None
    if not sets:
        raise DashboardError("nothing to save")
    now = _now()
    with tx() as c:
        c.execute("INSERT OR IGNORE INTO weekly_updates (week_start, updated_at) VALUES (?, ?)", (ws, now))
        c.execute("UPDATE weekly_updates SET " + ", ".join(f"{k}=?" for k in sets) + ", growth_edited_at=? "
                  "WHERE week_start=?", (*sets.values(), now, ws))
        since = (_nowdt() - GROWTH_EDIT_GAP).strftime("%Y-%m-%d %H:%M:%S")
        if not c.execute("SELECT 1 FROM activity_log WHERE kind='growth_edited' AND title=? AND actor=? AND at>=?",
                         (ws, _ACTOR.get() or DEFAULT_ACTOR, since)).fetchone():
            _log(c, "growth_edited", None, None, ws, parts=sorted(k.split("_")[0] for k in sets))
        row = _one(c.execute("SELECT headlines_doc, plan_doc, projects_shown, growth_edited_at FROM weekly_updates "
                             "WHERE week_start=?", (ws,)))
    return {"week": ws, "headlines": json.loads(row["headlines_doc"]) if row["headlines_doc"] else None,
            "plan": json.loads(row["plan_doc"]) if row["plan_doc"] else None,
            "projects_shown": json.loads(row["projects_shown"]) if row["projects_shown"] else None,
            "edited_at": row["growth_edited_at"]}


# =========================================================== sessions and activity

SESSION_GAP = timedelta(minutes=30)     # a reload inside this gap continues the same session
PING_CAP_SECONDS = 120                  # a ping counts at most this much active time


def _dt(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")


def _hm(s):
    return s[11:16] if s else None


def session_ping(session_id=None, source="ui"):
    """Record that the app is open and in use. Call on page load and then about once a minute
    while you are actually using it. Returns the session and today's first-open time."""
    rollover()
    now = _nowdt()
    nows = now.strftime("%Y-%m-%d %H:%M:%S")
    with tx() as c:
        row = None
        if session_id:
            row = _one(c.execute("SELECT * FROM sessions WHERE id=?", (session_id,)))
        if not row:
            row = _one(c.execute("SELECT * FROM sessions WHERE source=? ORDER BY id DESC LIMIT 1", (source,)))
        new = False
        if row and row["day"] == nows[:10] and now - _dt(row["last_seen_at"]) <= SESSION_GAP:
            gap = (now - _dt(row["last_seen_at"])).total_seconds()
            c.execute("UPDATE sessions SET last_seen_at=?, active_seconds=active_seconds+? WHERE id=?",
                      (nows, int(min(max(gap, 0), PING_CAP_SECONDS)), row["id"]))
            sid = row["id"]
        else:
            sid = c.execute("INSERT INTO sessions (day,started_at,last_seen_at,source) VALUES (?,?,?,?)",
                            (nows[:10], nows, nows, source)).lastrowid
            new = True
            _log(c, "session_start", "session", sid, None, source=source)
        first = c.execute("SELECT MIN(started_at) FROM sessions WHERE day=?", (nows[:10],)).fetchone()[0]
        s = _one(c.execute("SELECT * FROM sessions WHERE id=?", (sid,)))
    return {**s, "new": new, "first_open_today": first}


FOCUS_OUTCOMES = ("done", "skipped", "stopped", "switched", "respun")   # how a session can be ended
FOCUS_PICKS = ("spin", "chosen", "direct")
FOCUS_SOURCES = ("next", "row", "card")
FOCUS_EVENTS = ("pause", "resume", "add_time", "set_time", "time_up", "more", "keep_going", "minimize", "restore",
                "ping")
FOCUS_STALE = timedelta(hours=2)       # a session the page hasn't checked in on for this long is closed as abandoned
_TASK_TAGS = ("loop", "channels", "project", "campaign_id", "priority", "status", "top3_rank", "revenue_linked")


class FocusEndedError(DashboardError):
    """The focus session already ended (finished, or closed as abandoned). API 409: the page starts a new one."""


def _focus_minutes(v, name):
    v = _whole(v, name)
    if not 1 <= v <= 240:
        raise DashboardError(f"{name} must be between 1 and 240")
    return v


def _focus_seconds(v, name="focused_seconds"):
    if v is None:
        return None
    v = _whole(v, name)
    if not 0 <= v <= 86400:
        raise DashboardError(f"{name} must be between 0 and 86400")
    return v


def _focus_out(r):
    return {**r, "channels": json.loads(r["channels"] or "[]")} if r else None


def _focus_event(c, sid, kind, at=None, minutes=None, left_seconds=None, focused_seconds=None):
    c.execute("INSERT INTO focus_events (session_id,at,kind,minutes,left_seconds,focused_seconds) VALUES (?,?,?,?,?,?)",
              (sid, at or _now(), kind, minutes, left_seconds, focused_seconds))


def _end_focus(c, s, outcome, focused=None, final=None, at=None):
    """Close session row `s` (a dict) and log it as 'focus_session' in the activity record."""
    at = at or _now()
    focused = s["focused_seconds"] if focused is None else focused
    final = s["final_minutes"] if final is None else final
    cur = c.execute("UPDATE focus_sessions SET ended_at=?, outcome=?, focused_seconds=?, final_minutes=?, last_seen_at=? "
                    "WHERE id=? AND ended_at IS NULL", (at, outcome, focused, final, max(at, s["last_seen_at"]), s["id"]))
    if not cur.rowcount:                    # ended meanwhile by another request
        raise FocusEndedError(f"focus session {s['id']} already ended")
    _focus_event(c, s["id"], outcome, at, focused_seconds=focused)
    _log(c, "focus_session", "task", s["task_id"], s["title"], planned_minutes=final, focused_seconds=focused,
         outcome=outcome, picked=s["picked"], session_id=s["id"])


def _close_stale_focus(c):
    cut = (_nowdt() - FOCUS_STALE).strftime("%Y-%m-%d %H:%M:%S")
    for s in _rows(c.execute("SELECT * FROM focus_sessions WHERE ended_at IS NULL AND last_seen_at < ?", (cut,))):
        _abandon(c, s, s["last_seen_at"])


def _abandon(c, s, at=None):
    try:
        _end_focus(c, s, "abandoned", at=at)
    except FocusEndedError:                 # it ended on its own meanwhile; nothing was written
        pass


def _open_focus(c, session_id):
    s = _one(c.execute("SELECT * FROM focus_sessions WHERE id=?", (session_id,)))
    if not s:
        raise DashboardError(f"focus session {session_id} not found")
    if s["ended_at"]:
        raise FocusEndedError(f"focus session {session_id} already ended ({s['outcome']})")
    return s


def _focus_task(c, task_id):
    t = _one(c.execute("SELECT id, title, " + ", ".join(_TASK_TAGS) + " FROM tasks WHERE id=?", (task_id,)))
    if not t:
        raise DashboardError(f"task {task_id} not found")
    return t


def _insert_focus(c, t, start, seen, planned, picked, source, focused=0):
    c.execute("INSERT INTO focus_sessions (task_id,title,day,started_at,last_seen_at,planned_minutes,final_minutes,"
              "focused_seconds,picked,source,actor," + ",".join(_TASK_TAGS) + ") VALUES (?,?,?,?,?,?,?,?,?,?,?," +
              ",".join("?" * len(_TASK_TAGS)) + ")",
              (t["id"], t["title"], start[:10], start, seen, planned, planned, focused, picked, source,
               _ACTOR.get() or DEFAULT_ACTOR, *(t[k] for k in _TASK_TAGS)))
    return _one(c.execute("SELECT * FROM focus_sessions WHERE id=last_insert_rowid()"))


def start_focus(task_id, planned_minutes, picked="direct", source="row"):
    """Start a focus session on a task: the clock is set to planned_minutes (1-240). picked: spin | chosen (Next
    action) | direct (started from the task itself). source: next | row | card. The task's tags are copied now.
    Only one session runs at a time: any other still open was left behind and is closed as abandoned."""
    planned = _focus_minutes(planned_minutes, "planned_minutes")
    _check(picked, FOCUS_PICKS, "picked", nullable=False)
    _check(source, FOCUS_SOURCES, "source", nullable=False)
    with tx() as c:
        t = _focus_task(c, task_id)
        _close_stale_focus(c)
        for s in _rows(c.execute("SELECT * FROM focus_sessions WHERE ended_at IS NULL")):
            _abandon(c, s)
        now = _now()
        s = _insert_focus(c, t, now, now, planned, picked, source)
        _focus_event(c, s["id"], "start", now, minutes=planned, left_seconds=planned * 60, focused_seconds=0)
        _log(c, "focus_started", "task", t["id"], t["title"], session_id=s["id"], planned_minutes=planned,
             picked=picked, source=source)
        return _focus_out(s)


def focus_event(session_id, kind, minutes=None, left_seconds=None, focused_seconds=None, final_minutes=None):
    """Record something done with the clock during a running session. kind: pause | resume | add_time (minutes
    added, negative = taken off) | set_time (minutes = the new length) | time_up | more (+5 after time's up) |
    keep_going | minimize | restore | ping (only says the page is still there; no event row). left_seconds: what the
    clock showed; focused_seconds: time on the clock so far; final_minutes: the clock's whole length now.
    A session that already ended raises FocusEndedError."""
    _check(kind, FOCUS_EVENTS, "kind", nullable=False)
    if minutes is not None:
        minutes = _whole(minutes, "minutes")
        if not -240 <= minutes <= 240:
            raise DashboardError("minutes must be between -240 and 240")
    left = _focus_seconds(left_seconds, "left_seconds")
    focused = _focus_seconds(focused_seconds)
    final = None if final_minutes is None else _focus_minutes(final_minutes, "final_minutes")
    with tx() as c:
        s = _open_focus(c, session_id)
        now = _now()
        cur = c.execute("UPDATE focus_sessions SET last_seen_at=?, focused_seconds=COALESCE(?, focused_seconds), "
                        "final_minutes=COALESCE(?, final_minutes) WHERE id=? AND ended_at IS NULL",
                        (now, focused, final, s["id"]))
        if not cur.rowcount:
            raise FocusEndedError(f"focus session {s['id']} already ended")
        if kind != "ping":
            _focus_event(c, s["id"], kind, now, minutes, left, focused)
        return _focus_out(_one(c.execute("SELECT * FROM focus_sessions WHERE id=?", (s["id"],))))


def end_focus(session_id, outcome, focused_seconds=None, final_minutes=None):
    """End a running session. outcome: done | skipped | stopped | switched (you started another task) | respun
    (Next action spun again). focused_seconds: time on the clock, pauses left out; final_minutes: the clock's whole
    length by the end. Logged as 'focus_session' in the activity record. Ending twice raises FocusEndedError."""
    _check(outcome, FOCUS_OUTCOMES, "outcome", nullable=False)
    focused = _focus_seconds(focused_seconds)
    final = None if final_minutes is None else _focus_minutes(final_minutes, "final_minutes")
    with tx() as c:
        s = _open_focus(c, session_id)
        _end_focus(c, s, outcome, focused, final)
        return _focus_out(_one(c.execute("SELECT * FROM focus_sessions WHERE id=?", (s["id"],))))


def log_focus(task_id, planned_minutes, focused_seconds, outcome, picked="spin"):
    """Record a focus session after the fact, in one go (no clock events). planned_minutes: what the clock was set
    to, 1-240. focused_seconds: time actually on the clock, 0-86400. outcome: done | skipped | stopped | switched |
    respun. picked: spin | chosen | direct. Returns its 'focus_session' activity row."""
    planned = _focus_minutes(planned_minutes, "planned_minutes")
    focused = _focus_seconds(_whole(focused_seconds, "focused_seconds"))
    _check(outcome, FOCUS_OUTCOMES, "outcome", nullable=False)
    _check(picked, FOCUS_PICKS, "picked", nullable=False)
    with tx() as c:
        t = _focus_task(c, task_id)
        now = _now()
        start = (_nowdt() - timedelta(seconds=focused)).strftime("%Y-%m-%d %H:%M:%S")
        s = _insert_focus(c, t, start, now, planned, picked, "log", focused)
        _end_focus(c, s, outcome, at=now)
        row = _one(c.execute("SELECT * FROM activity_log WHERE id=last_insert_rowid()"))
    return {**row, "detail": json.loads(row["detail"])}


LOG_TIME_MAX = 720                     # minutes one entry can log
LOG_TIME_BACK = 60                     # days back an entry may end


def log_time(task_id, minutes, ended_at=None):
    """Log time spent on a task by hand (the timer wasn't running): `minutes` (1-720) that ended at `ended_at`
    ('YYYY-MM-DD HH:MM', default now; not in the future, at most 60 days back). Saved as a finished focus session with
    source 'manual', picked 'direct' and outcome 'logged' (the task's tags copied as they are now), so it counts in
    Usage like timed focus; timer habits leave it out. Logged as 'focus_session' in the activity record."""
    mins = _whole(minutes, "minutes")
    if not 1 <= mins <= LOG_TIME_MAX:
        raise DashboardError(f"minutes must be between 1 and {LOG_TIME_MAX}")
    now = _nowdt().replace(microsecond=0)
    if ended_at in (None, ""):
        end = now
    else:
        try:
            end = datetime.strptime(str(ended_at).strip().replace("T", " ")[:16], "%Y-%m-%d %H:%M")
        except ValueError:
            raise DashboardError("ended_at must look like 2026-10-27 14:30")
        if end > now + timedelta(minutes=1):
            raise DashboardError("ended_at can't be in the future")
        if end < now - timedelta(days=LOG_TIME_BACK):
            raise DashboardError(f"ended_at can be at most {LOG_TIME_BACK} days back")
    start = end - timedelta(minutes=mins)
    fmt = "%Y-%m-%d %H:%M:%S"
    with tx() as c:
        t = _focus_task(c, task_id)
        s = _insert_focus(c, t, start.strftime(fmt), end.strftime(fmt), mins, "direct", "manual", mins * 60)
        _end_focus(c, s, "logged", at=end.strftime(fmt))
        return _focus_out(_one(c.execute("SELECT * FROM focus_sessions WHERE id=?", (s["id"],))))


def list_focus_sessions(start=None, end=None, task_id=None, events=True):
    """Focus sessions that started between start and end (YYYY-MM-DD, default the last 7 days), oldest first, each
    with the task's tags as they were and (events=True) everything done with the clock. Closes any session the
    page stopped checking in on as abandoned first."""
    end = _check_date(end) or _today()
    start = _check_date(start) or (_d(end) - timedelta(days=6)).isoformat()
    if start > end:
        raise DashboardError("start is after end")
    q, args = "SELECT * FROM focus_sessions WHERE day BETWEEN ? AND ?", [start, end]
    if task_id is not None:
        q += " AND task_id=?"
        args.append(task_id)
    with tx() as c:
        _close_stale_focus(c)
        out = _rows(c.execute(q + " ORDER BY started_at, id", args), _focus_out)
        if events and out:
            ev = {}
            marks = ",".join("?" * len(out))
            for e in _rows(c.execute(f"SELECT * FROM focus_events WHERE session_id IN ({marks}) ORDER BY id",
                                     [s["id"] for s in out])):
                ev.setdefault(e.pop("session_id"), []).append(e)
            for s in out:
                s["events"] = ev.get(s["id"], [])
    return out


# ------------------------------------------------------------------- page events

# kind -> {detail key: (type, required)}. slug = a short name from the page's own code (a-z, 0-9, - _ .),
# text = what you typed (Ctrl K) or a short label, int = a whole number.
UI_EVENTS = {
    "view": {"seconds": ("int", True)},                                  # a page was on screen for this long
    "search": {"query": ("text", False), "picked": ("slug", False),      # Ctrl K: what you typed, what you picked
               "results": ("int", False), "seconds": ("int", False),     # (task, test, note, page...) or nothing
               "target": ("text", False)},                               # which one: its address, e.g. #projects/K12
    "board": {"board": ("slug", True), "change": ("slug", True),         # board view / sort / group / filter changes
              "value": ("slug", False)},
    "open": {"what": ("slug", True), "on": ("slug", False), "field": ("slug", False)},   # comment drawer, field picker
    "undo": {"what": ("text", False)},
    "action": {"area": ("slug", True), "action": ("slug", True)},       # a named button (notebook menu, format, ...)
}
UI_BATCH_MAX = 500
UI_SLUG = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,39}$", re.I)
UI_VIEW = re.compile(r"^[a-z0-9][a-z0-9_/-]{0,59}$")


def _ui_value(key, kind, v):
    if v is None:
        return None
    if kind == "int":
        v = _whole(v, key)
        if not 0 <= v <= 1000000:
            raise DashboardError(f"{key} must be between 0 and 1000000")
        return v
    if not isinstance(v, str):
        raise DashboardError(f"{key} must be text")
    if kind == "slug":
        if not UI_SLUG.match(v):
            raise DashboardError(f"{key} must be a short name (letters, digits, - _ .), got {v[:50]!r}")
        return v.lower()
    v = " ".join(v.split())
    return v[:200] or None


def log_ui_events(events):
    """Save a batch of page events (from web/track.js): a list of {kind, view, ago_ms, ...detail}. kind and its
    detail keys must be in UI_EVENTS; view = the page (e.g. 'reporting/organic'); ago_ms = how long before this call
    it happened (0 to 1 day). All or nothing: one bad event refuses the batch."""
    if not isinstance(events, list) or not events:
        raise DashboardError("events must be a non-empty list")
    if len(events) > UI_BATCH_MAX:
        raise DashboardError(f"at most {UI_BATCH_MAX} events at a time")
    now, rows = _nowdt(), []
    for e in events:
        if not isinstance(e, dict):
            raise DashboardError("each event must be an object")
        kind = e.get("kind")
        spec = UI_EVENTS.get(kind)
        if not spec:
            raise DashboardError(f"unknown event kind {kind!r}; allowed: {', '.join(UI_EVENTS)}")
        view = e.get("view")
        if view is not None and not (isinstance(view, str) and UI_VIEW.match(view)):
            raise DashboardError(f"view must be a page name like 'reporting/organic', got {str(view)[:60]!r}")
        ago = _whole(e.get("ago_ms", 0), "ago_ms")
        if not 0 <= ago <= 86400000:
            raise DashboardError("ago_ms must be between 0 and 86400000")
        detail = {}
        for k, v in e.items():
            if k in ("kind", "view", "ago_ms"):
                continue
            if k not in spec:
                raise DashboardError(f"{kind} events have no field {k!r}")
            v = _ui_value(k, spec[k][0], v)
            if v is not None:
                detail[k] = v
        for k, (_, required) in spec.items():
            if required and k not in detail:
                raise DashboardError(f"{kind} events need {k}")
        at = (now - timedelta(milliseconds=ago)).strftime("%Y-%m-%d %H:%M:%S")
        rows.append((at, at[:10], kind, view, json.dumps(detail) if detail else None))
    with tx() as c:
        c.executemany("INSERT INTO ui_events (at,day,kind,view,detail) VALUES (?,?,?,?,?)", rows)
    return {"saved": len(rows)}


def list_ui_events(start=None, end=None, kind=None, limit=1000):
    """Page events between start and end (YYYY-MM-DD, default the last 7 days), newest first."""
    end = _check_date(end) or _today()
    start = _check_date(start) or (_d(end) - timedelta(days=6)).isoformat()
    if start > end:
        raise DashboardError("start is after end")
    _check(kind, tuple(UI_EVENTS), "kind")
    q, args = "SELECT * FROM ui_events WHERE day BETWEEN ? AND ?", [start, end]
    if kind:
        q += " AND kind=?"
        args.append(kind)
    with tx() as c:
        rows = _rows(c.execute(q + " ORDER BY at DESC, id DESC LIMIT ?", args + [int(limit)]))
    for r in rows:
        r["detail"] = json.loads(r["detail"]) if r["detail"] else {}
    return rows


# ---------------------------------------------------------------- before and after a release

IMPACT_DAYS = 14                       # days compared on each side of a release
# key -> (label, better: 'up' | 'down' | None). Pages and buttons are added per release as page:<view> / action:<area/action>.
IMPACT_FIGURES = {
    "focus_minutes": ("Focused minutes", "up"), "focus_sessions": ("Focus sessions", "up"),
    "app_minutes": ("Minutes in the app", None), "tasks_completed": ("Tasks finished", "up"),
    "tasks_created": ("Tasks created", None), "edits": ("Edits", None), "reschedules": ("Due dates moved", "down"),
    "searches": ("Searches", None), "search_misses": ("Searches with nothing opened", "down"),
    "board_changes": ("Board changes", None), "drawers": ("Comment drawers opened", None), "undo": ("Undo", "down"),
}


def release_impact(version=None, days=IMPACT_DAYS):
    """Usage per day in the `days` before a release against the `days` from its date on (today at most), from the
    same records as the Usage page. version: e.g. '0.48.0' (default the newest release dated today or earlier).
    Returns release {version, title, date, milestone}, before / after {start, end, days}, figures [{key, label,
    before, after, change (percent, None when before is 0 or not recorded), better}], with the top pages (minutes)
    and buttons of both windows added; a figure whose record started after the before window opened has before
    None. `overlaps` = other releases inside either window; `releases` = what can be picked (newest first)."""
    days = _whole(days, "days")
    if not 3 <= days <= 60:
        raise DashboardError("days must be between 3 and 60")
    rels, _ = _changelog_now()
    today = _today()
    dated = [r for r in rels if not r["approx"] and r["date"] <= today]
    if not dated:
        raise DashboardError("no releases to compare yet")
    rel = dated[0] if version in (None, "") else next((r for r in dated if r["version"] == version), None)
    if not rel:
        raise DashboardError(f"release {version} not found (or not out yet)")
    d = _d(rel["date"])
    b0, b1 = (d - timedelta(days=days)).isoformat(), (d - timedelta(days=1)).isoformat()
    a0, a1 = d.isoformat(), min(today, (d + timedelta(days=days - 1)).isoformat())
    nb, na = days, (_d(a1) - d).days + 1

    def counts(c, s, e):
        f = c.execute("SELECT COALESCE(SUM(focused_seconds), 0), COUNT(*) FROM focus_sessions WHERE day BETWEEN ? AND ?",
                      (s, e)).fetchone()
        k = dict(c.execute("SELECT kind, COUNT(*) FROM activity_log WHERE day BETWEEN ? AND ? GROUP BY kind", (s, e)).fetchall())
        app = c.execute("SELECT COALESCE(SUM(active_seconds), 0) FROM sessions WHERE day BETWEEN ? AND ?", (s, e)).fetchone()[0]
        out = {"focus_minutes": f[0] / 60, "focus_sessions": f[1], "app_minutes": app / 60,
               "tasks_completed": k.get("task_completed", 0), "tasks_created": k.get("task_created", 0),
               "edits": sum(v for kk, v in k.items() if kk.endswith("_edited")), "reschedules": k.get("task_rescheduled", 0),
               "searches": 0, "search_misses": 0, "board_changes": 0, "drawers": 0, "undo": 0}
        for kind, view, det in c.execute("SELECT kind, view, detail FROM ui_events WHERE day BETWEEN ? AND ?", (s, e)):
            det = json.loads(det) if det else {}
            if kind == "view":
                key = "page:" + (view or "other")
                out[key] = out.get(key, 0) + det.get("seconds", 0) / 60
            elif kind == "search":
                out["searches"] += 1
                out["search_misses"] += det.get("picked") in (None, "none")
            elif kind == "board":
                out["board_changes"] += 1
            elif kind == "open" and det.get("what") == "thread":
                out["drawers"] += 1
            elif kind == "undo":
                out["undo"] += 1
            elif kind == "action":
                key = f"action:{det.get('area')}/{det.get('action')}"
                out[key] = out.get(key, 0) + 1
        return out

    with tx() as c:
        since = {"focus": c.execute("SELECT MIN(day) FROM focus_sessions").fetchone()[0],
                 "activity": c.execute("SELECT MIN(day) FROM activity_log").fetchone()[0],
                 "app": c.execute("SELECT MIN(day) FROM sessions").fetchone()[0],
                 "ui": c.execute("SELECT MIN(day) FROM ui_events").fetchone()[0]}
        # what each figure is counted from: the page records only exist since 0.50, edits since 0.49
        edits_since = c.execute("SELECT MIN(day) FROM activity_log WHERE kind LIKE '%\\_edited' ESCAPE '\\'").fetchone()[0]
        bef, aft = counts(c, b0, b1), counts(c, a0, a1)
    src = {"focus_minutes": "focus", "focus_sessions": "focus", "app_minutes": "app", "tasks_completed": "activity",
           "tasks_created": "activity", "edits": "edits", "reschedules": "edits"}
    since["edits"] = edits_since

    def top(prefix, n):
        keys = {k for k in list(bef) + list(aft) if k.startswith(prefix)}
        return sorted(keys, key=lambda k: -(bef.get(k, 0) / nb + aft.get(k, 0) / na))[:n]

    figures = []
    for key in list(IMPACT_FIGURES) + top("page:", 6) + top("action:", 6):
        label, better = IMPACT_FIGURES[key] if key in IMPACT_FIGURES else (key.split(":", 1)[1], None)
        first = since.get(src.get(key, "ui"))
        recorded = first is not None and first <= b0
        b = round(bef.get(key, 0) / nb, 1) if recorded else None
        a = round(aft.get(key, 0) / na, 1) if na else None
        figures.append({"key": key, "label": label, "better": better, "before": b, "after": a,
                        "change": round((a - b) / b * 100) if b and a is not None else None})
    overlaps = [r["version"] for r in dated if r["version"] != rel["version"] and b0 <= r["date"] <= a1]
    return {"release": {k: rel[k] for k in ("version", "title", "date", "milestone")},
            "before": {"start": b0, "end": b1, "days": nb}, "after": {"start": a0, "end": a1, "days": na},
            "figures": figures, "overlaps": overlaps,
            "releases": [{k: r[k] for k in ("version", "title", "date", "milestone")} for r in dated[:60]]}


# ---------------------------------------------------------------- usage report (Admin > Usage)

USAGE_WEEKS = 12                       # weeks of focused time in the trend
USAGE_TOP = 10                         # rows in each top list


def _monday(d):
    return d - timedelta(days=d.weekday())


def _week_label(ws, we):
    return (f"{ws:%b} {ws.day} – {we.day}" if ws.month == we.month else f"{ws:%b} {ws.day} – {we:%b} {we.day}")


def _dt(s):
    return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")


def _spread_hours(heat, start, end, seconds):
    """Add `seconds` to heat[weekday][hour] across the wall-clock span start..end, in proportion to each hour's share."""
    if seconds <= 0:
        return
    span = (end - start).total_seconds()
    if span <= 0:
        heat[start.weekday()][start.hour] += seconds
        return
    t = start
    while t < end:
        nxt = min(end, t.replace(minute=0, second=0) + timedelta(hours=1))
        heat[t.weekday()][t.hour] += seconds * (nxt - t).total_seconds() / span
        t = nxt


def _top(counts, key="key", n=USAGE_TOP):
    return [{key: k, "n": v} for k, v in sorted(counts.items(), key=lambda kv: (-kv[1], str(kv[0])))[:n]]


def usage_report(week_start=None):
    """How a week went (Monday to Sunday; default this week; any day picks its week), from the focus sessions, the
    activity record and the page events. Returns week {start, end, label, prev, next, current}; focus {seconds,
    sessions, task_count, done, revenue_seconds, prior_seconds, prior_sessions, by_loop, by_channel (a session's time
    split evenly over its task's channels), by_project, tasks (top tasks), trend (focused seconds per week, last 12),
    heat (7 x 24 seconds, Monday first), habits (planned / final / focused averages, time added, pauses, time's up,
    outcomes, picked)}; work {created, completed, prior_created, prior_completed, subtasks_completed, tests_started,
    tests_closed, comments, edits, fields (most edited), reschedules, rescheduled_days, slipping (tasks moved most),
    actors (ui / claude)}; app {active_seconds, prior_active_seconds, days_used, pages (seconds and visits per page),
    searches, misses, missed (queries that found nothing or were left), picked, board (changes by kind), threads,
    fields, undo, actions}; releases (dated releases inside the 12 trend weeks, with their week_start). Tags are as
    they were when each session started; time logged by hand counts as focus but not in the timer habits."""
    ws = _monday(_d(_check_date(week_start) or _today()))
    we = ws + timedelta(days=6)
    S, E = ws.isoformat(), we.isoformat()
    PS, PE = (ws - timedelta(days=7)).isoformat(), (ws - timedelta(days=1)).isoformat()
    this_monday = _monday(_nowdt().date())
    with tx() as c:
        _close_stale_focus(c)
        sess = _rows(c.execute("SELECT * FROM focus_sessions WHERE day BETWEEN ? AND ? ORDER BY started_at, id", (S, E)),
                     _focus_out)
        prior = c.execute("SELECT COALESCE(SUM(focused_seconds), 0), COUNT(*) FROM focus_sessions WHERE day BETWEEN ? AND ?",
                          (PS, PE)).fetchone()
        ids = [s["id"] for s in sess]
        events = _rows(c.execute(f"SELECT * FROM focus_events WHERE session_id IN ({','.join('?' * len(ids))}) ORDER BY id",
                                 ids)) if ids else []
        t0 = (ws - timedelta(weeks=USAGE_WEEKS - 1)).isoformat()
        weekly = {}
        for d, secs in c.execute("SELECT day, focused_seconds FROM focus_sessions WHERE day BETWEEN ? AND ?", (t0, E)):
            k = _monday(_d(d)).isoformat()
            weekly[k] = weekly.get(k, 0) + secs
        acts = _rows(c.execute("SELECT kind, actor, entity_id, title, detail FROM activity_log WHERE day BETWEEN ? AND ?",
                               (S, E)))
        prior_kinds = dict(c.execute("SELECT kind, COUNT(*) FROM activity_log WHERE day BETWEEN ? AND ? AND kind IN "
                                     "('task_created','task_completed') GROUP BY kind", (PS, PE)).fetchall())
        app_now = c.execute("SELECT COALESCE(SUM(active_seconds), 0), COUNT(DISTINCT day) FROM sessions "
                            "WHERE day BETWEEN ? AND ?", (S, E)).fetchone()
        app_prior = c.execute("SELECT COALESCE(SUM(active_seconds), 0) FROM sessions WHERE day BETWEEN ? AND ?",
                              (PS, PE)).fetchone()[0]
        ui = _rows(c.execute("SELECT kind, view, detail FROM ui_events WHERE day BETWEEN ? AND ?", (S, E)))

    # ---- focus
    by_loop, by_channel, by_project, tasks, outcomes, picked = {}, {}, {}, {}, {}, {}
    heat = [[0.0] * 24 for _ in range(7)]
    for s in sess:
        secs = s["focused_seconds"]
        by_loop[s["loop"]] = by_loop.get(s["loop"], 0) + secs
        by_project[s["project"]] = by_project.get(s["project"], 0) + secs
        chans = s["channels"] or [None]
        for ch in chans:
            by_channel[ch] = by_channel.get(ch, 0) + secs / len(chans)
        t = tasks.setdefault(s["task_id"], {"task_id": s["task_id"], "title": s["title"], "loop": s["loop"],
                                            "sessions": 0, "seconds": 0, "done": False})
        t["sessions"] += 1
        t["seconds"] += secs
        t["title"] = s["title"] or t["title"]
        t["done"] = t["done"] or s["outcome"] == "done"
        outcomes[s["outcome"] or "running"] = outcomes.get(s["outcome"] or "running", 0) + 1
        picked[s["picked"]] = picked.get(s["picked"], 0) + 1
        end = _dt(s["ended_at"] or s["last_seen_at"])
        _spread_hours(heat, _dt(s["started_at"]), end, secs)
    timed = [s for s in sess if s["source"] != "manual"]
    ev_kinds, added_sessions, added_min, paused_sessions = {}, set(), 0, set()
    for e in events:
        ev_kinds[e["kind"]] = ev_kinds.get(e["kind"], 0) + 1
        if e["kind"] in ("add_time", "more") and (e["minutes"] or 0) > 0:
            added_sessions.add(e["session_id"])
            added_min += e["minutes"]
        if e["kind"] == "pause":
            paused_sessions.add(e["session_id"])
    n = len(sess)
    avg = (lambda xs: round(sum(xs) / len(xs), 1) if xs else None)

    def rank(d, key):
        return [{key: k, "seconds": round(v)} for k, v in sorted(d.items(), key=lambda kv: (-kv[1], str(kv[0])))]

    focus = {
        "seconds": sum(s["focused_seconds"] for s in sess), "sessions": n, "task_count": len(tasks),
        "done": outcomes.get("done", 0),
        "revenue_seconds": sum(s["focused_seconds"] for s in sess if s["revenue_linked"]),
        "prior_seconds": prior[0], "prior_sessions": prior[1],
        "by_loop": rank(by_loop, "loop"), "by_channel": rank(by_channel, "channel"),
        "by_project": rank(by_project, "project")[:USAGE_TOP],
        "tasks": sorted(tasks.values(), key=lambda t: -t["seconds"])[:USAGE_TOP],
        "trend": [{"week_start": (ws - timedelta(weeks=i)).isoformat(),
                   "seconds": weekly.get((ws - timedelta(weeks=i)).isoformat(), 0)} for i in range(USAGE_WEEKS - 1, -1, -1)],
        "heat": [[round(v) for v in row] for row in heat],
        "habits": {
            "timed": len(timed), "manual_sessions": n - len(timed),
            "manual_seconds": sum(s["focused_seconds"] for s in sess if s["source"] == "manual"),
            "planned_minutes": avg([s["planned_minutes"] for s in timed]),
            "final_minutes": avg([s["final_minutes"] for s in timed]),
            "focused_minutes": avg([s["focused_seconds"] / 60 for s in timed]),
            "added_sessions": len(added_sessions), "added_minutes": added_min,
            "set_time": ev_kinds.get("set_time", 0),
            "pauses": ev_kinds.get("pause", 0), "paused_sessions": len(paused_sessions),
            "time_up": ev_kinds.get("time_up", 0), "keep_going": ev_kinds.get("keep_going", 0),
            "more": ev_kinds.get("more", 0), "stepped_away": ev_kinds.get("minimize", 0),
            "outcomes": outcomes, "picked": picked,
        },
    }

    # ---- work, from the activity record
    kinds, fields, slipping, actors = {}, {}, {}, {}
    days_moved = 0
    for a in acts:
        kinds[a["kind"]] = kinds.get(a["kind"], 0) + 1
        if a["actor"] in ("ui", "claude"):
            actors[a["actor"]] = actors.get(a["actor"], 0) + 1
        d = json.loads(a["detail"]) if a["detail"] else {}
        if a["kind"].endswith("_edited"):
            for f in d.get("changes") or {}:
                fields[f] = fields.get(f, 0) + 1
        if a["kind"] == "task_rescheduled":
            days_moved += d.get("days", 0)
            t = slipping.setdefault(a["entity_id"], {"task_id": a["entity_id"], "title": a["title"], "times": 0, "days": 0})
            t["times"] += 1
            t["days"] += d.get("days", 0)
            t["title"] = a["title"]
    work = {
        "created": kinds.get("task_created", 0), "completed": kinds.get("task_completed", 0),
        "prior_created": prior_kinds.get("task_created", 0), "prior_completed": prior_kinds.get("task_completed", 0),
        "subtasks_completed": kinds.get("subtask_completed", 0), "tests_started": kinds.get("test_started", 0),
        "tests_closed": kinds.get("test_closed", 0), "comments": kinds.get("comment_added", 0),
        "edits": sum(v for k, v in kinds.items() if k.endswith("_edited")),
        "fields": _top(fields, "field"),
        "reschedules": kinds.get("task_rescheduled", 0), "rescheduled_days": days_moved,
        "slipping": sorted(slipping.values(), key=lambda t: (-t["times"], -t["days"]))[:USAGE_TOP],
        "actors": actors,
    }

    # ---- the app, from the sessions and the page events
    pages, misses, picks, board, flds, actions = {}, {}, {}, {}, {}, {}
    searches = threads = undo = 0
    for u in ui:
        d = json.loads(u["detail"]) if u["detail"] else {}
        k = u["kind"]
        if k == "view":
            p = pages.setdefault(u["view"] or "other", {"page": u["view"] or "other", "seconds": 0, "visits": 0})
            p["seconds"] += d.get("seconds", 0)
            p["visits"] += 1
        elif k == "search":
            searches += 1
            got = d.get("picked") or "none"
            picks[got] = picks.get(got, 0) + 1
            if got == "none" and d.get("query"):
                q = d["query"].lower()
                misses[q] = misses.get(q, 0) + 1
        elif k == "board":
            board[d.get("change")] = board.get(d.get("change"), 0) + 1
        elif k == "open":
            if d.get("what") == "thread":
                threads += 1
            elif d.get("field"):
                flds[d["field"]] = flds.get(d["field"], 0) + 1
        elif k == "undo":
            undo += 1
        elif k == "action":
            key = f"{d.get('area')}/{d.get('action')}"
            actions[key] = actions.get(key, 0) + 1
    app = {
        "active_seconds": app_now[0], "days_used": app_now[1], "prior_active_seconds": app_prior,
        "pages": sorted(pages.values(), key=lambda p: -p["seconds"]),
        "searches": searches, "misses": sum(misses.values()), "missed": _top(misses, "query"), "picked": picks,
        "board": board, "threads": threads, "fields": _top(flds, "field"), "undo": undo,
        "actions": _top(actions, "action", 15),
    }
    rels, _ = _changelog_now()
    releases = [{"version": r["version"], "title": r["title"], "date": r["date"], "milestone": r["milestone"],
                 "week_start": _monday(_d(r["date"])).isoformat()}
                for r in rels if not r["approx"] and t0 <= r["date"] <= E]
    return {
        "releases": releases,
        "week": {"start": S, "end": E, "label": _week_label(ws, we), "prev": (ws - timedelta(days=7)).isoformat(),
                 "next": (ws + timedelta(days=7)).isoformat() if ws < this_monday else None,
                 "current": ws == this_monday},
        "focus": focus, "work": work, "app": app,
    }


def _whole(v, name):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or int(v) != v:
        raise DashboardError(f"{name} must be a whole number")
    return int(v)


def get_activity(start=None, end=None, kind=None, limit=200):
    """The activity record, newest first."""
    end = _check_date(end) or _today()
    start = _check_date(start) or (_d(end) - timedelta(days=6)).isoformat()
    q, args = ["SELECT * FROM activity_log WHERE day BETWEEN ? AND ?"], [start, end]
    if kind:
        q.append("AND kind=?"); args.append(kind)
    q.append("ORDER BY id DESC LIMIT ?"); args.append(int(limit))
    with tx() as c:
        rows = _rows(c.execute(" ".join(q), args))
    for r in rows:
        r["detail"] = json.loads(r["detail"]) if r["detail"] else None
    return rows


# ===================================================== the daily plan and wrap-up

def next_working_day(d):
    """The next Monday-to-Friday day after d (Friday's wrap-up plans Monday)."""
    d = _d(d) if isinstance(d, str) else d
    n = d + timedelta(days=1)
    while n.weekday() >= 5:
        n += timedelta(days=1)
    return n


def _snapshot_day(c, day):
    """Remember who was in this day's Top 3: ranked tasks that are open, or finished on that day."""
    rows = c.execute(
        """SELECT id, title FROM tasks WHERE top3_rank IS NOT NULL
           AND (status!='Completed' OR date(completed_at)=?) ORDER BY top3_rank, id""", (day,)).fetchall()
    c.execute("DELETE FROM daily_plans WHERE plan_date=? AND kind='snapshot'", (day,))
    for pos, r in enumerate(rows):
        c.execute("INSERT INTO daily_plans (plan_date,kind,position,task_id,title,applied) VALUES (?,?,?,?,?,1)",
                  (day, "snapshot", pos, r["id"], r["title"]))


def _day_top3(c, day):
    """That day's Top 3 with done / not done. Done = the task was completed on that very day."""
    rows = c.execute(
        """SELECT p.task_id, p.title, t.status, t.completed_at FROM daily_plans p
           LEFT JOIN tasks t ON t.id = p.task_id WHERE p.plan_date=? AND p.kind='snapshot'
           ORDER BY p.position""", (day,)).fetchall()
    if not rows and day == _today():                    # today isn't closed yet: use the live ranks
        rows = c.execute(
            """SELECT id AS task_id, title, status, completed_at FROM tasks WHERE top3_rank IS NOT NULL
               AND (status!='Completed' OR date(completed_at)=?) ORDER BY top3_rank, id""", (day,)).fetchall()
    return [{"task_id": r["task_id"], "title": r["title"],
             "done": bool(r["status"] == "Completed" and (r["completed_at"] or "")[:10] == day)} for r in rows]


def rollover():
    """Start of a new day, run once per day on first use: close out the last day you used the app,
    drop finished items from yesterday's Top 3, then put tomorrow's plan (from the wrap-up) in place.
    With no plan, unfinished Top 3 items simply carry over."""
    today = _today()
    daily_backup()              # cheap once today's copy exists: a single file check
    with tx() as c:
        if _settings(c).get("last_rollover") == today:
            return None
        used = c.execute(
            "SELECT MAX(d) FROM (SELECT MAX(day) AS d FROM sessions WHERE day<? "
            "UNION ALL SELECT MAX(day) FROM activity_log WHERE day<?)", (today, today)).fetchone()[0]
        info = {"closed_day": None, "applied_plan": None, "carried": []}
        if used and not c.execute("SELECT 1 FROM day_closes WHERE day=?", (used,)).fetchone():
            _snapshot_day(c, used)
            c.execute("INSERT INTO day_closes (day,closed_at,via) VALUES (?,?,'rollover')", (used, _now()))
            info["closed_day"] = used
        c.execute("UPDATE tasks SET top3_rank=NULL WHERE status='Completed' AND top3_rank IS NOT NULL "
                  "AND date(completed_at)<?", (today,))
        plan = c.execute("SELECT plan_date FROM daily_plans WHERE kind='plan' AND applied=0 AND plan_date<=? "
                         "ORDER BY plan_date DESC LIMIT 1", (today,)).fetchone()
        if plan:
            ids = [r["task_id"] for r in c.execute(
                "SELECT p.task_id FROM daily_plans p JOIN tasks t ON t.id=p.task_id "
                "WHERE p.kind='plan' AND p.plan_date=? AND t.status!='Completed' ORDER BY p.position",
                (plan[0],))]
            if ids:
                _apply_top3(c, ids)
            c.execute("UPDATE daily_plans SET applied=1 WHERE kind='plan' AND applied=0 AND plan_date<=?", (today,))
            info["applied_plan"] = plan[0]
        info["carried"] = [r["title"] for r in c.execute(
            "SELECT title FROM tasks WHERE top3_rank IS NOT NULL AND status!='Completed' ORDER BY top3_rank")]
        c.execute("INSERT INTO settings (key,value) VALUES ('last_rollover',?) "
                  "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (today,))
        _log(c, "rollover", None, None, None, **info)
        return info


def wrapup_candidates(for_day=None, limit=8):
    """Suggested tasks for the next day's Top 3, each with a plain-language reason."""
    for_day = _check_date(for_day) or next_working_day(_d(_today())).isoformat()
    fd = _d(for_day)
    out = []
    for t in list_tasks():
        score, why = 0, []
        if t["is_top3"]:
            score += 50; why.append("Carried over from today's Top 3")
        if t["due_date"]:
            dd, today = _d(t["due_date"]), _nowdt().date()
            if dd < today:
                score += 45; why.append("Overdue")
            elif dd == today and today < fd:
                score += 45; why.append("Due today")
            elif dd == fd:
                score += 40; why.append("Due " + fd.strftime("%a"))
            elif dd <= fd + timedelta(days=3):
                score += 15; why.append("Due soon")
        if t["priority"] == "High":
            score += 20; why.append("High priority")
        elif t["priority"] == "Medium":
            score += 8
        if t["status"] in ("In progress", "Review", "Engineering review"):
            score += 6; why.append("Already in progress")
        if t["revenue_linked"]:
            score += 10; why.append("Tied to revenue")
        elif score:
            why.append("No revenue link yet")
        if t["start_date"] and t["start_date"] <= for_day and not t["due_date"]:
            score += 4; why.append("Planned to start")
        out.append({**t, "score": score, "reasons": why})
    out.sort(key=lambda t: (-t["score"], t["due_date"] or "9999", t["id"]))
    return out[:int(limit)]


def _plan_rows(c, plan_date):
    """The picks for a day, each with the task's own status / project / due date / priority as it is now."""
    return _rows(c.execute(
        "SELECT p.task_id, p.title, p.position, t.status, t.project, t.due_date, t.priority "
        "FROM daily_plans p LEFT JOIN tasks t ON t.id=p.task_id "
        "WHERE p.kind='plan' AND p.plan_date=? ORDER BY p.position", (plan_date,)))


def _session_summary(c, day):
    r = c.execute("SELECT MIN(started_at), MAX(last_seen_at), COALESCE(SUM(active_seconds),0), COUNT(*) "
                  "FROM sessions WHERE day=?", (day,)).fetchone()
    return {"first_open": r[0], "last_seen": r[1], "active_minutes": round(r[2] / 60), "sessions": r[3]}


def _done_titles(c, day):
    """What got finished on a day, as plain lists of titles."""
    tasks = [r["title"] for r in c.execute(
        "SELECT title FROM tasks WHERE status='Completed' AND date(completed_at)=? ORDER BY completed_at", (day,))]
    subs = [{"title": r["title"], "task": r["parent"]} for r in c.execute(
        "SELECT s.title, t.title AS parent FROM subtasks s JOIN tasks t ON t.id=s.task_id "
        "WHERE s.status='Completed' AND date(s.completed_at)=? ORDER BY s.completed_at", (day,))]
    tests = [{"title": r["title"], "outcome": r["status"]} for r in c.execute(
        "SELECT title, status FROM tests WHERE closed_at IS NOT NULL AND date(closed_at)=? ORDER BY closed_at", (day,))]
    return {"tasks": tasks, "subtasks": subs, "tests_closed": tests}


def wrapup_facts(day=None):
    """Everything the wrap-up screen (or Claude) needs for a day: what got done, how the Top 3 went,
    what is still in progress, suggestions for the next working day, and the note so far."""
    rollover()
    day = _check_date(day) or _today()
    nd = next_working_day(_d(day)).isoformat()
    cands = wrapup_candidates(nd, 15)
    with tx() as c:
        completed_tasks = _rows(c.execute(
            TASK_SELECT + " WHERE tasks.status='Completed' AND date(tasks.completed_at)=? ORDER BY tasks.completed_at",
            (day,)), _task_out)
        focus = {r[0]: r[1] for r in c.execute(
            "SELECT task_id, COALESCE(SUM(focused_seconds),0) FROM focus_sessions "
            "WHERE day=? AND task_id IS NOT NULL GROUP BY task_id", (day,))}
        for t in completed_tasks:
            t["focus_seconds"] = int(focus.get(t["id"], 0))
        subs_done = _rows(c.execute(
            "SELECT s.*, t.title AS parent_title FROM subtasks s JOIN tasks t ON t.id=s.task_id "
            "WHERE s.status='Completed' AND date(s.completed_at)=? ORDER BY s.completed_at", (day,)))
        tests_closed = _rows(c.execute(
            TEST_SELECT + " WHERE tests.closed_at IS NOT NULL AND date(tests.closed_at)=?", (day,)), _test_out)
        started_ids = [r[0] for r in c.execute(
            "SELECT DISTINCT entity_id FROM activity_log WHERE kind='test_started' AND day=?", (day,))]
        tests_started = [t for t in (_one(c.execute(TEST_SELECT + " WHERE tests.id=?", (i,)), _test_out)
                                     for i in started_ids) if t]
        in_progress = _rows(c.execute(
            TASK_SELECT + " WHERE tasks.status!='Completed' AND (tasks.status IN ('In progress','Review','Engineering review') "
            "OR tasks.top3_rank IS NOT NULL OR (tasks.due_date IS NOT NULL AND tasks.due_date<=?)) "
            "ORDER BY tasks.top3_rank IS NULL, tasks.top3_rank, tasks.due_date IS NULL, tasks.due_date", (day,)), _task_out)
        top3 = _day_top3(c, day)
        row = _one(c.execute("SELECT * FROM wrapups WHERE day=?", (day,)))
        plan = _plan_rows(c, nd)
        session = _session_summary(c, day)
        cutoff = wrapup_time(c)
    n = len(top3)
    return {"day": day, "next_day": nd, "next_day_label": _d(nd).strftime("%A"),
            "completed": {"tasks": completed_tasks, "subtasks": subs_done, "tests_closed": tests_closed,
                          "tests_started": tests_started},
            "top3": top3, "top3_done": sum(1 for t in top3 if t["done"]),
            "top3_perfect": bool(n and sum(1 for t in top3 if t["done"]) >= min(3, n)),
            "in_progress": in_progress, "candidates": cands, "next_plan": plan,
            "wrapup": _wrapup_out(row), "note": row["note"] if row else None,
            "session": session, "wrapup_time": cutoff}


def _wrapup_out(row):
    if not row:
        return None
    d = dict(row)
    d["completed"] = json.loads(d.pop("completed_json")) if d.get("completed_json") else None
    return d


def get_wrapup(day=None):
    day = _check_date(day) or _today()
    with tx() as c:
        return _wrapup_out(_one(c.execute("SELECT * FROM wrapups WHERE day=?", (day,))))


def list_wrapups(limit=30):
    """Past wrap-ups, newest first: when you ended the day and the note you left yourself."""
    with tx() as c:
        return [_wrapup_out(r) for r in _rows(c.execute("SELECT * FROM wrapups ORDER BY day DESC LIMIT ?",
                                                        (int(limit),)))]


def save_wrapup(day=None, note=None, next_top3=None, complete_task_ids=None, finish=False):
    """Save the wrap-up. note: your note to yourself. next_top3: task ids for the next working day,
    in rank order (max 3). complete_task_ids: tasks you finished but hadn't ticked off.
    finish=True stamps the time you ended the day (first time only) and closes the day out."""
    rollover()
    day = _check_date(day) or _today()
    to_complete = list(dict.fromkeys(int(i) for i in (complete_task_ids or [])))
    # check everything before changing anything, so a rejected save never leaves half of it done
    for tid in to_complete:
        if not get_task(tid):
            raise DashboardError(f"task {tid} not found")
    if next_top3 is not None:
        for i in dict.fromkeys(int(i) for i in next_top3):
            t = get_task(i)
            if not t:
                raise DashboardError(f"task {i} not found")
            if i in to_complete:
                raise DashboardError(f"'{t['title']}' is being marked done, so it can't be in the next top 3")
            if t["status"] == "Completed":
                raise DashboardError(f"task {i} is already completed")
        if len(set(int(i) for i in next_top3)) > TOP3_MAX:
            raise DashboardError(f"Top {TOP3_MAX} accepts at most {TOP3_MAX} tasks, got {len(set(int(i) for i in next_top3))}")
    for tid in to_complete:
        if get_task(tid)["status"] != "Completed":
            complete_task(tid)
    nd = next_working_day(_d(day)).isoformat()
    with tx() as c:
        if next_top3 is not None:
            ids = list(dict.fromkeys(int(i) for i in next_top3))
            if len(ids) > TOP3_MAX:
                raise DashboardError(f"Top {TOP3_MAX} accepts at most {TOP3_MAX} tasks, got {len(ids)}")
            titles = []
            for i in ids:
                r = c.execute("SELECT title, status FROM tasks WHERE id=?", (i,)).fetchone()
                if not r:
                    raise DashboardError(f"task {i} not found")
                if r["status"] == "Completed":
                    raise DashboardError(f"task {i} is already completed")
                titles.append(r["title"])
            c.execute("DELETE FROM daily_plans WHERE kind='plan' AND plan_date=?", (nd,))
            for pos, (i, t) in enumerate(zip(ids, titles)):
                c.execute("INSERT INTO daily_plans (plan_date,kind,position,task_id,title,applied) VALUES (?,?,?,?,?,0)",
                          (nd, "plan", pos, i, t))
            _log(c, "plan_set", None, None, None, plan_date=nd, task_ids=ids, titles=titles)
        row = _one(c.execute("SELECT * FROM wrapups WHERE day=?", (day,)))
        note_val = (row["note"] if row else None) if note is None else _text(note)
        finished = row["finished_at"] if row else None
        done_json = row["completed_json"] if row else None
        first_finish = bool(finish and not finished)
        if finish:
            done_json = json.dumps(_done_titles(c, day))
            finished = finished or _now()
        c.execute("""INSERT INTO wrapups (day,note,finished_at,completed_json,updated_at) VALUES (?,?,?,?,?)
                     ON CONFLICT(day) DO UPDATE SET note=excluded.note, finished_at=excluded.finished_at,
                     completed_json=excluded.completed_json, updated_at=excluded.updated_at""",
                  (day, note_val, finished, done_json, _now()))
        if finish:
            _snapshot_day(c, day)
            c.execute("INSERT INTO day_closes (day,closed_at,via) VALUES (?,?,'wrapup') "
                      "ON CONFLICT(day) DO UPDATE SET closed_at=excluded.closed_at, via='wrapup'", (day, _now()))
            _log(c, "wrapup_finished" if first_finish else "wrapup_updated", None, None, day,
                 has_note=bool(note_val), next_day=nd)
        return _wrapup_out(_one(c.execute("SELECT * FROM wrapups WHERE day=?", (day,))))


def _wrapup_state(c, day):
    """The small wrap-up block that rides along with Today."""
    row = _one(c.execute("SELECT * FROM wrapups WHERE day=?", (day,)))
    last = _one(c.execute("SELECT day, note, finished_at FROM wrapups WHERE day<? AND note IS NOT NULL "
                          "AND TRIM(note)!='' ORDER BY day DESC LIMIT 1", (day,)))
    t = wrapup_time(c)
    now = _nowdt()
    finished = bool(row and row["finished_at"])
    return {"time": t, "due": bool(day == _today() and now.strftime("%H:%M") >= t and not finished),
            "finished_at": row["finished_at"] if row else None, "note": row["note"] if row else None,
            "last_note": last, "next_plan": _plan_rows(c, next_working_day(_d(day)).isoformat())}


# ============================================================== usage statistics

def usage_stats(start=None, end=None):
    """Day-by-day usage record plus totals: when you opened the app and ended the day, how long you
    were active, and what you got done. Computed from the activity record, so it never changes."""
    end = _check_date(end) or _today()
    start = _check_date(start) or (_d(end) - timedelta(days=13)).isoformat()
    if start > end:
        raise DashboardError("start is after end")
    days, counts = [], {}
    with tx() as c:
        for r in c.execute("SELECT day, kind, actor, COUNT(*) n FROM activity_log WHERE day BETWEEN ? AND ? "
                           "GROUP BY day, kind, actor", (start, end)):
            counts.setdefault(r["day"], {}).setdefault(r["kind"], {})[r["actor"]] = r["n"]
        sess = {r["day"]: r for r in c.execute(
            "SELECT day, MIN(started_at) f, MAX(last_seen_at) l, SUM(active_seconds) a, COUNT(*) n "
            "FROM sessions WHERE day BETWEEN ? AND ? GROUP BY day", (start, end))}
        wraps = {r["day"]: r for r in c.execute("SELECT day, finished_at FROM wrapups WHERE day BETWEEN ? AND ?",
                                                (start, end))}
        d = _d(start)
        while d <= _d(end):
            iso = d.isoformat()
            k = counts.get(iso, {})
            n = lambda kind: sum(k.get(kind, {}).values())
            s, w = sess.get(iso), wraps.get(iso)
            top3 = _day_top3(c, iso)
            done = sum(1 for t in top3 if t["done"])
            days.append({
                "day": iso, "weekday": d.strftime("%a"),
                "first_open": _hm(s["f"]) if s else None, "last_active": _hm(s["l"]) if s else None,
                "active_minutes": round((s["a"] or 0) / 60) if s else 0, "sessions": s["n"] if s else 0,
                "wrapup_done": bool(w and w["finished_at"]), "wrapup_at": _hm(w["finished_at"]) if w else None,
                "tasks_created": n("task_created"), "tasks_completed": n("task_completed"),
                "tasks_completed_by_claude": k.get("task_completed", {}).get("claude", 0),
                "subtasks_completed": n("subtask_completed"),
                "tests_started": n("test_started"), "tests_closed": n("test_closed"),
                "tests_won": 0, "tests_lost": 0, "comments": n("comment_added"),
                "top3_total": len(top3), "top3_done": done,
                "top3_perfect": bool(top3 and done >= min(3, len(top3))), "events": sum(sum(v.values()) for v in k.values())})
            d += timedelta(days=1)
        for r in c.execute("SELECT day, json_extract(detail,'$.outcome') o, COUNT(*) n FROM activity_log "
                           "WHERE kind='test_closed' AND day BETWEEN ? AND ? GROUP BY day, o", (start, end)):
            row = next(x for x in days if x["day"] == r["day"])
            if r["o"] == "Won":
                row["tests_won"] = r["n"]
            elif r["o"] == "Lost":
                row["tests_lost"] = r["n"]
    active = [x for x in days if x["sessions"] or x["events"]]

    def avg_time(vals):
        if not vals:
            return None
        m = sum(int(v[:2]) * 60 + int(v[3:]) for v in vals) // len(vals)
        return f"{m // 60:02d}:{m % 60:02d}"
    totals = {
        "days": len(days), "days_active": len(active),
        "wrapups": sum(1 for x in days if x["wrapup_done"]),
        "perfect_top3_days": sum(1 for x in days if x["top3_perfect"]),
        "days_with_top3": sum(1 for x in days if x["top3_total"]),
        "top3_done": sum(x["top3_done"] for x in days), "top3_total": sum(x["top3_total"] for x in days),
        "tasks_completed": sum(x["tasks_completed"] for x in days),
        "tasks_completed_by_claude": sum(x["tasks_completed_by_claude"] for x in days),
        "subtasks_completed": sum(x["subtasks_completed"] for x in days),
        "tasks_created": sum(x["tasks_created"] for x in days),
        "tests_started": sum(x["tests_started"] for x in days), "tests_closed": sum(x["tests_closed"] for x in days),
        "tests_won": sum(x["tests_won"] for x in days), "tests_lost": sum(x["tests_lost"] for x in days),
        "comments": sum(x["comments"] for x in days),
        "active_minutes": sum(x["active_minutes"] for x in days),
        "avg_first_open": avg_time([x["first_open"] for x in days if x["first_open"]]),
        "avg_wrapup_time": avg_time([x["wrapup_at"] for x in days if x["wrapup_at"]]),
    }
    return {"start": start, "end": end, "days": days, "totals": totals}


# ------------------------------------------------------------------- loops, today

def get_loop(loop, period=DEFAULT_PERIOD, compare="yoy", days=30):
    """One loop's view: its metrics with comparison, open work and revenue-link gaps,
    and what recently moved it (finished tasks, closed tests)."""
    _check(loop, LOOPS, "loop", nullable=False)
    since = (_nowdt().date() - timedelta(days=days)).isoformat()
    open_tasks = list_tasks(loop=loop)
    with tx() as c:
        done = _rows(c.execute(
            TASK_STAR + """ WHERE loop=? AND status='Completed' AND date(completed_at)>=?
               ORDER BY completed_at DESC""", (loop, since)), _task_out)
        closed = _rows(c.execute(
            TEST_STAR + """ WHERE loop=? AND closed_at IS NOT NULL AND date(closed_at)>=?
               ORDER BY closed_at DESC""", (loop, since)), _test_out)
    return {"loop": loop,
            "kpis": kpi_summary(period=period, compare=compare, loop=loop),
            "open_tasks": open_tasks,
            "open_without_revenue_link": [t for t in open_tasks if not t["revenue_linked"]],
            "open_tests": list_tests(loop=loop, open_only=True),
            "recently_completed_tasks": done, "recently_closed_tests": closed}


def get_today(day=None, period=DEFAULT_PERIOD, compare="yoy"):
    """One call that feeds the whole Today screen (and Claude's morning check-in)."""
    rollover()
    day = _check_date(day) or _today()
    loop_counts = {}
    with tx() as c:
        for r in c.execute(
                "SELECT COALESCE(loop,'untagged') l, COUNT(*) n FROM tasks WHERE status!='Completed' GROUP BY l"):
            loop_counts[r["l"]] = r["n"]
        last_sync = _one(c.execute("SELECT * FROM sync_log ORDER BY id DESC LIMIT 1"))
        wrap = _wrapup_state(c, day)
        session = _session_summary(c, day)
    open_tasks = list_tasks()
    done_today = [t for t in list_tasks(top3=True, include_completed=True)
                  if t["status"] == "Completed" and (t["completed_at"] or "")[:10] == day]
    top3 = sorted([t for t in open_tasks if t["is_top3"]] + done_today,
                  key=lambda t: (t["top3_rank"], t["status"] == "Completed"))
    return {
        "date": day,
        "top3": top3,                      # rank order; includes today's finished Top 3 items
        "tasks_due": [t for t in open_tasks if t["due_date"] and t["due_date"] <= day],
        "no_revenue_link": [t for t in open_tasks if not t["revenue_linked"]],
        "untagged_tasks": [t for t in open_tasks if not t["loop"]],
        "open_task_counts_by_loop": loop_counts,
        "schedule": get_schedule(day),
        "kpis": kpi_summary(period=period, compare=compare),
        "open_tests": list_tests(open_only=True),
        "campaigns": [_campaign_brief(x) for x in list_campaigns() if x["status"] != "Closed"],
        "last_sync": last_sync,
        "feeds": feed_status(),            # how fresh each automated feed is (stale / failed shows on Today)
        "wrapup": wrap,                    # prompt time, whether it's due, last night's note, tomorrow's plan
        "session": session,                # when you first opened the app today, active minutes
    }


def get_bootstrap():
    """Everything the board screens need in one call: tasks (including finished), tests, all
    comments, ordered groups, settings."""
    rollover()
    with tx() as c:
        wrap = _wrapup_state(c, _today())
    return {"today": _today(), "wrapup": wrap,
            "tasks": list_tasks(include_completed=True),
            "subtasks": list_all_subtasks(),
            "tests": list_tests(),
            "campaigns": list_campaigns(),
            "comments": {"task": list_all_comments("task"), "test": list_all_comments("test"),
                         "subtask": list_all_comments("subtask"), "campaign": list_all_comments("campaign")},
            "attachments": {k: list_all_attachments(k) for k in COMMENT_TYPES},
            "people": list_people(include_archived=True),
            "groups": {"task": list_groups("task"), "test": list_groups("test")},
            "notebook": get_notebook(),     # the folder / note tree only; bodies load one note at a time
            "feeds": feed_status(),
            "weekly": weekly_status(),      # builds the update if it is due (the page's catch-up)
            "settings": get_settings()}


# ---------------------------------------------------------------------- notebook
# Folders nest; a note lives in a folder (or at the top level) and can be a sub-page of another note,
# sharing its folder. The body is the editor's JSON document (notedoc.py checks and reads it). Every
# save bumps `version`; a save that names an older base_version is refused (ConflictError -> 409) so
# Claude's edit and the page's edit never silently overwrite each other. A note of kind 'board' is a whiteboard:
# its doc is the board's scene, checked and read by boarddoc.py (same function names as notedoc.py).

NOTE_FONTS = ("default", "serif", "mono")
NOTE_KINDS = ("page", "board")
NOTE_FIELDS = ("title", "icon", "cover", "font", "small_text", "full_width", "favorite", "doc", "markdown")
NOTE_FLAGS = ("small_text", "full_width", "favorite")
NOTE_META = ("SELECT id, folder_id, parent_id, campaign_id, kind, title, icon, cover, font, small_text, full_width, favorite, "
             "version, position, created_at, updated_at, trashed_at, substr(body_text, 1, 160) AS preview "
             "FROM notes")
NOTE_EDIT_GAP = timedelta(minutes=30)     # 'note_edited' is logged at most once per note per actor in this gap


class ConflictError(DashboardError):
    """The note changed since the caller loaded it. `current` is the note as it is now."""

    def __init__(self, msg, current):
        super().__init__(msg)
        self.current = current


def _docmod(kind):
    """The module that checks and reads this kind of note's doc."""
    return boarddoc if kind == "board" else notedoc


def _note_meta(d):
    for k in NOTE_FLAGS:
        if k in d:
            d[k] = bool(d[k])
    return d


def _note_or_fail(c, note_id):
    row = c.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
    if not row:
        raise DashboardError(f"note {note_id} not found")
    return row


def _folder_or_fail(c, folder_id):
    row = c.execute("SELECT * FROM note_folders WHERE id=?", (folder_id,)).fetchone()
    if not row:
        raise DashboardError(f"folder {folder_id} not found")
    return row


def _place(c, table, where, args, item_id, position=None):
    """Put item_id at `position` (0-based; None = last) among the rows matching `where`, renumbering them."""
    ids = [r[0] for r in c.execute(f"SELECT id FROM {table} WHERE {where} AND id!=? ORDER BY position, id",
                                   (*args, item_id))]
    pos = len(ids) if position is None else max(0, min(int(position), len(ids)))
    ids.insert(pos, item_id)
    for i, x in enumerate(ids):
        c.execute(f"UPDATE {table} SET position=? WHERE id=?", (i, x))


def _sibling_notes(folder_id, parent_id, campaign_id=None):
    return "folder_id IS ? AND parent_id IS ? AND campaign_id IS ? AND trashed_at IS NULL", (folder_id, parent_id, campaign_id)


def _scope_for(c, folder_id, parent_id, campaign_id=None):
    """The campaign (None = the Notebook) a place in the tree belongs to: its parent page's or folder's, else the
    campaign_id given. A given campaign that disagrees with the folder or page is refused."""
    given = _check_campaign(c, campaign_id) if campaign_id not in (None, "", 0) else None
    if parent_id is not None:
        found = _note_or_fail(c, parent_id)["campaign_id"]
    elif folder_id is not None:
        found = _folder_or_fail(c, folder_id)["campaign_id"]
    else:
        return given
    if given is not None and found != given:
        raise DashboardError("that folder or page belongs to a different campaign")
    return found


def _folder_subtree(c, folder_id):
    return [r[0] for r in c.execute(
        "WITH RECURSIVE t(id) AS (SELECT ? UNION SELECT f.id FROM note_folders f JOIN t ON f.parent_id=t.id) "
        "SELECT id FROM t", (folder_id,))]


def _note_descendants(c, note_id):
    """Sub-pages of a note, at any depth (not the note itself)."""
    return [r[0] for r in c.execute(
        "WITH RECURSIVE t(id) AS (SELECT id FROM notes WHERE parent_id=? "
        "UNION SELECT n.id FROM notes n JOIN t ON n.parent_id=t.id) SELECT id FROM t", (note_id,))]


def _note_links_out(c, note_id):
    return _rows(c.execute("SELECT n.id, n.title, n.icon FROM note_links l JOIN notes n ON n.id=l.to_id "
                           "WHERE l.from_id=? AND n.trashed_at IS NULL ORDER BY n.title, n.id", (note_id,)))


def _note_backlinks(c, note_id):
    """Pages that link here, with `context`: the linking sentence, the link itself marked « »."""
    out = []
    me = c.execute("SELECT title, campaign_id FROM notes WHERE id=?", (note_id,)).fetchone()
    for r in c.execute("SELECT n.id, n.kind, n.title, n.icon, n.folder_id, n.parent_id, n.doc FROM note_links l "
                       "JOIN notes n ON n.id=l.from_id WHERE l.to_id=? AND n.trashed_at IS NULL AND n.campaign_id IS ? "
                       "ORDER BY n.updated_at DESC, n.id", (note_id, me[1] if me else None)):      # a Notebook page never lists a campaign page
        d = dict(r)
        doc, mod = json.loads(d.pop("doc")), _docmod(d["kind"])
        if me:
            doc = mod.retitle(doc, {note_id: me[0]})              # quote the link with this page's current title
        d["context"] = mod.link_context(doc, note_id)
        out.append(d)
    return out


def _current_titles(c, doc, kind="page"):
    ids = _docmod(kind).note_ids(doc)
    if not ids:
        return {}
    return {r[0]: r[1] for r in c.execute(f"SELECT id, title FROM notes WHERE id IN ({','.join('?' * len(ids))})", ids)}


def _note_full(c, row, markdown=False):
    d = _note_meta(dict(row))
    d["doc"] = json.loads(d["doc"])
    text = d.pop("body_text")
    d["words"] = len(text.split())
    d["links"] = _note_links_out(c, d["id"])
    d["backlinks"] = _note_backlinks(c, d["id"])
    d["subpages"] = _rows(c.execute("SELECT id, title, icon FROM notes WHERE parent_id=? AND trashed_at IS NULL "
                                    "ORDER BY position, id", (d["id"],)))
    if markdown:
        mod = _docmod(d["kind"])                                  # links read with today's titles
        d["markdown"] = mod.doc_to_markdown(mod.retitle(d["doc"], _current_titles(c, d["doc"], d["kind"])))
    return d


def _resolve_note_links(c, doc, scope=None):
    """[[Title]] links from markdown arrive with no id: match a note by title (ignoring case), or turn
    the link back into plain text if there is no such note."""
    def fix(nodes):
        out = []
        for n in nodes:
            if n.get("type") == "noteLink" and not (n.get("attrs") or {}).get("id"):
                title = ((n.get("attrs") or {}).get("title") or "").strip()
                r = c.execute("SELECT id, title FROM notes WHERE LOWER(title)=LOWER(?) AND trashed_at IS NULL "
                              "AND (campaign_id IS NULL OR campaign_id IS ?) "
                              "ORDER BY campaign_id IS NULL, updated_at DESC LIMIT 1", (title, scope)).fetchone() if title else None
                if r:
                    out.append({"type": "noteLink", "attrs": {"id": r[0], "title": r[1]}})
                elif title:
                    out.append({"type": "text", "text": "[[" + title + "]]"})
                continue
            if n.get("content"):
                n["content"] = fix(n["content"])
            out.append(n)
        return out
    doc["content"] = fix(doc.get("content") or [])
    return doc


def _save_note_body(c, note_id, title, doc, kind="page"):
    """Store the document, its plain text, its outgoing links and the search index entry."""
    mod = _docmod(kind)
    text = mod.doc_to_text(doc)
    c.execute("UPDATE notes SET doc=?, body_text=? WHERE id=?", (json.dumps(doc, ensure_ascii=False), text, note_id))
    c.execute("DELETE FROM note_links WHERE from_id=?", (note_id,))
    mine = c.execute("SELECT campaign_id FROM notes WHERE id=?", (note_id,)).fetchone()
    mine = mine[0] if mine else None
    for to in mod.note_ids(doc):
        r = c.execute("SELECT campaign_id FROM notes WHERE id=?", (to,)).fetchone() if to != note_id else None
        if not r:
            continue
        if r[0] is not None and r[0] != mine:               # campaign pages are only reachable from their own campaign
            raise DashboardError("a Notebook page can't link to a campaign page" if mine is None
                                 else "a campaign page can only link to its own pages and to Notebook pages")
        c.execute("INSERT OR IGNORE INTO note_links (from_id, to_id) VALUES (?,?)", (note_id, to))
    c.execute("DELETE FROM notes_fts WHERE rowid=?", (note_id,))
    c.execute("INSERT INTO notes_fts (rowid, title, body) VALUES (?,?,?)", (note_id, title or "", text))


def _parse_body(c, doc=None, markdown=None, kind="page", scope=None):
    if doc is not None and markdown is not None:
        raise DashboardError("send doc or markdown, not both")
    if kind == "board" and markdown is not None:
        raise DashboardError("a board can't be written as markdown; send its doc")
    try:
        if kind == "board":
            return boarddoc.clean_doc(doc)
        if markdown is not None:
            return _resolve_note_links(c, notedoc.clean_doc(notedoc.markdown_to_doc(markdown)), scope)
        return notedoc.clean_doc(doc)
    except notedoc.DocError as e:
        raise DashboardError(str(e))


def _prep_note_fields(fields):
    bad = set(fields) - set(NOTE_FIELDS)
    if bad:
        raise DashboardError(f"unknown note field(s): {', '.join(sorted(bad))}")
    f = dict(fields)
    if "title" in f:
        f["title"] = (str(f["title"]).strip() if f["title"] is not None else "")[:500]
    for k in ("icon", "cover"):
        if k in f:
            f[k] = _text(f[k])
    if "font" in f:
        f["font"] = _check(f["font"] or "default", NOTE_FONTS, "font", nullable=False)
    for k in NOTE_FLAGS:
        if k in f:
            f[k] = 1 if f[k] in (True, 1, "1", "true", "yes") else 0
    return f


def _log_note_edit(c, note_id, title):
    since = (_nowdt() - NOTE_EDIT_GAP).strftime("%Y-%m-%d %H:%M:%S")
    if not c.execute("SELECT 1 FROM activity_log WHERE kind='note_edited' AND entity_type='note' AND entity_id=? "
                     "AND actor=? AND at>=?", (note_id, _ACTOR.get() or DEFAULT_ACTOR, since)).fetchone():
        _log(c, "note_edited", "note", note_id, title)


# ---- folders

def list_note_folders(campaign_id=None):
    """Every folder, in tree order (parent_id NULL = top level), with how many notes sit directly in it. The
    Notebook's folders unless campaign_id names a campaign (its own notes have their own folders)."""
    with tx() as c:
        return _rows(c.execute(
            "SELECT f.*, (SELECT COUNT(*) FROM notes n WHERE n.folder_id=f.id AND n.trashed_at IS NULL) AS note_count "
            "FROM note_folders f WHERE f.campaign_id IS ? ORDER BY f.parent_id IS NOT NULL, f.parent_id, f.position, f.id",
            (_check_campaign(c, campaign_id),)))


def add_note_folder(name, parent_id=None, icon=None, campaign_id=None):
    name = _text(name)
    if not name:
        raise DashboardError("folder name is required")
    with tx() as c:
        scope = (_check_campaign(c, campaign_id) if campaign_id not in (None, "", 0) else None) if parent_id is None else _folder_or_fail(c, parent_id)["campaign_id"]
        if parent_id is not None and campaign_id not in (None, "", 0) and _check_campaign(c, campaign_id) != scope:
            raise DashboardError("that folder belongs to a different campaign")
        now = _now()
        cur = c.execute("INSERT INTO note_folders (parent_id, name, icon, position, created_at, updated_at, campaign_id) "
                        "VALUES (?,?,?,?,?,?,?)", (parent_id, name[:200], _text(icon), 1 << 30, now, now, scope))
        _place(c, "note_folders", "parent_id IS ? AND campaign_id IS ?", (parent_id, scope), cur.lastrowid)
        _log(c, "folder_created", "note_folder", cur.lastrowid, name)
        return _one(c.execute("SELECT * FROM note_folders WHERE id=?", (cur.lastrowid,)))


def update_note_folder(folder_id, name=None, icon=None):
    """Rename a folder or change its icon ('' clears the icon)."""
    if name is None and icon is None:
        raise DashboardError("nothing to change")
    with tx() as c:
        row = _folder_or_fail(c, folder_id)
        new_name = row["name"]
        if name is not None:
            new_name = _text(name)
            if not new_name:
                raise DashboardError("folder name is required")
        new_icon = row["icon"] if icon is None else _text(icon)
        c.execute("UPDATE note_folders SET name=?, icon=?, updated_at=? WHERE id=?",
                  (new_name[:200], new_icon, _now(), folder_id))
        if new_name != row["name"]:
            _log(c, "folder_renamed", "note_folder", folder_id, new_name, old=row["name"])
        return _one(c.execute("SELECT * FROM note_folders WHERE id=?", (folder_id,)))


def _check_folder_parent(c, folder_id, parent_id):
    if parent_id is None:
        return
    if _folder_or_fail(c, parent_id)["campaign_id"] != _folder_or_fail(c, folder_id)["campaign_id"]:
        raise DashboardError("a folder can't move between the Notebook and a campaign, or to another campaign")
    if parent_id in _folder_subtree(c, folder_id):
        raise DashboardError("a folder can't go inside itself")


def move_note_folder(folder_id, parent_id=None, position=None):
    """Move a folder under another (None = top level), at `position` among its new siblings (None = last)."""
    with tx() as c:
        row = _folder_or_fail(c, folder_id)
        _check_folder_parent(c, folder_id, parent_id)
        c.execute("UPDATE note_folders SET parent_id=?, updated_at=? WHERE id=?", (parent_id, _now(), folder_id))
        _place(c, "note_folders", "parent_id IS ? AND campaign_id IS ?", (parent_id, row["campaign_id"]), folder_id, position)
        if row["parent_id"] != parent_id:
            _log(c, "folder_moved", "note_folder", folder_id, row["name"], parent_id=parent_id)
        return _one(c.execute("SELECT * FROM note_folders WHERE id=?", (folder_id,)))


def reorder_note_folders(parent_id, ids, campaign_id=None):
    """Order the folders inside `parent_id` (None = top level). A listed folder from elsewhere moves in;
    folders not listed keep their order after the listed ones."""
    ids = [int(i) for i in _jlist(ids)]
    with tx() as c:
        scope = _folder_or_fail(c, parent_id)["campaign_id"] if parent_id is not None else (
            _check_campaign(c, campaign_id) if campaign_id not in (None, "", 0) else None)
        for fid in ids:
            if _folder_or_fail(c, fid)["campaign_id"] != scope:
                raise DashboardError("a folder can't move between the Notebook and a campaign, or to another campaign")
            _check_folder_parent(c, fid, parent_id)
            c.execute("UPDATE note_folders SET parent_id=? WHERE id=?", (parent_id, fid))
        rest = [r[0] for r in c.execute("SELECT id FROM note_folders WHERE parent_id IS ? AND campaign_id IS ? ORDER BY position, id",
                                        (parent_id, scope)) if r[0] not in ids]
        for i, fid in enumerate(ids + rest):
            c.execute("UPDATE note_folders SET position=? WHERE id=?", (i, fid))
        return _rows(c.execute("SELECT * FROM note_folders WHERE parent_id IS ? AND campaign_id IS ? ORDER BY position, id", (parent_id, scope)))


def delete_note_folder(folder_id):
    """Delete a folder and the folders inside it. Their notes are moved to Trash, never deleted;
    restoring one puts it back at the top level."""
    with tx() as c:
        row = _folder_or_fail(c, folder_id)
        tree = _folder_subtree(c, folder_id)
        marks = ",".join("?" * len(tree))
        now = _now()
        trashed = c.execute(f"UPDATE notes SET trashed_at=? WHERE folder_id IN ({marks}) AND trashed_at IS NULL",
                            (now, *tree)).rowcount
        c.execute(f"DELETE FROM note_folders WHERE id IN ({marks})", tree)
        _log(c, "folder_deleted", "note_folder", folder_id, row["name"], folders=len(tree), notes_trashed=trashed)
    return {"deleted": folder_id, "folders_deleted": len(tree), "notes_trashed": trashed}


# ---- notes

def get_notebook(campaign_id=None):
    """The whole tree for the sidebar: folders and every note's details (no bodies). A campaign's own notes are
    never part of the Notebook: pass campaign_id for that campaign's tree."""
    return {"folders": list_note_folders(campaign_id), "notes": list_notes(campaign_id=campaign_id)}


def get_campaign_notebook(campaign_id):
    """One campaign's own folders and pages (no bodies), laid out like the Notebook."""
    with tx() as c:
        if not _check_campaign(c, campaign_id):
            raise DashboardError("campaign_id is required")
    return get_notebook(campaign_id)


def list_notes(folder_id=None, trashed=False, favorites=False, campaign_id=None):
    """Note details without bodies (`preview` = the first 160 characters). folder_id: only that folder
    (sub-pages included). trashed: the Trash instead. favorites: only starred notes."""
    q, args = [NOTE_META + " WHERE campaign_id IS ? AND trashed_at IS " + ("NOT NULL" if trashed else "NULL")], [campaign_id]
    if folder_id is not None:
        q.append("AND folder_id=?")
        args.append(folder_id)
    if favorites:
        q.append("AND favorite=1")
    q.append("ORDER BY trashed_at DESC, position, id" if trashed else "ORDER BY position, id")
    with tx() as c:
        return _rows(c.execute(" ".join(q), args), _note_meta)


def get_note(note_id, markdown=False, include_doc=True):
    """One note: details, the document, outgoing links, backlinks, sub-pages; plus `markdown` if asked.
    include_doc=False leaves the editor JSON out (markdown is usually enough to read a note)."""
    with tx() as c:
        row = c.execute("SELECT * FROM notes WHERE id=?", (note_id,)).fetchone()
        if not row:
            return None
        d = _note_full(c, row, markdown)
        if not include_doc:
            d.pop("doc")
        return d


def add_note(title=None, folder_id=None, parent_id=None, doc=None, markdown=None, position=None, kind="page",
             campaign_id=None, **fields):
    """Create a note in a folder (None = top level), or as a sub-page of parent_id (it takes the parent's
    folder). The body is `doc` (editor JSON) or `markdown`. kind='board' makes a whiteboard instead of a
    text page (its doc is a board scene, empty if not given). campaign_id puts it among that campaign's own
    notes (never shown in the Notebook); a folder or parent page decides it on its own."""
    f = _prep_note_fields({**fields, "title": title})
    f.pop("doc", None), f.pop("markdown", None)
    kind = _check(kind or "page", NOTE_KINDS, "kind", nullable=False)
    with tx() as c:
        scope = _scope_for(c, folder_id, parent_id, campaign_id)
        if parent_id is not None:
            parent = _note_or_fail(c, parent_id)
            if parent["trashed_at"]:
                raise DashboardError("that page is in the Trash; restore it first")
            folder_id = parent["folder_id"]
        body = _parse_body(c, doc, markdown, kind, scope)
        now = _now()
        cur = c.execute(
            "INSERT INTO notes (folder_id, parent_id, kind, title, icon, cover, font, small_text, full_width, favorite, "
            "position, created_at, updated_at, campaign_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (folder_id, parent_id, kind, f["title"], f.get("icon"), f.get("cover"), f.get("font", "default"),
             f.get("small_text", 0), f.get("full_width", 0), f.get("favorite", 0), 1 << 30, now, now, scope))
        nid = cur.lastrowid
        _place(c, "notes", *_sibling_notes(folder_id, parent_id, scope), nid, position)
        _save_note_body(c, nid, f["title"], body, kind)
        _log(c, "note_created", "note", nid, f["title"] or None, folder_id=folder_id, parent_id=parent_id,
             **({"note_kind": kind} if kind != "page" else {}))
        return _note_full(c, _note_or_fail(c, nid))


def update_note(note_id, base_version=None, **fields):
    """Change a note: title, icon, cover, font (default|serif|mono), small_text, full_width, favorite, and
    the body as `doc` (editor JSON, or a board's scene) or `markdown` (pages only; replaces the whole body).
    base_version = the version
    you loaded; if the note has moved on since, nothing is saved and ConflictError carries the current note."""
    f = _prep_note_fields(fields)
    if not f:
        raise DashboardError("nothing to change")
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if row["trashed_at"]:
            raise DashboardError("that note is in the Trash; restore it first")
        if base_version is not None and int(base_version) != row["version"]:
            raise ConflictError(f"note {note_id} changed since version {base_version} (now {row['version']})",
                                _note_full(c, row))
        body = None
        if "doc" in f or "markdown" in f:
            body = _parse_body(c, f.pop("doc", None), f.pop("markdown", None), row["kind"], row["campaign_id"])
        sets = [f"{k}=?" for k in f] + ["version=version+1", "updated_at=?"]
        c.execute(f"UPDATE notes SET {', '.join(sets)} WHERE id=?", (*f.values(), _now(), note_id))
        title = f.get("title", row["title"])
        if body is not None or "title" in f:
            _save_note_body(c, note_id, title, body if body is not None else json.loads(row["doc"]), row["kind"])
            _log_note_edit(c, note_id, title or None)
        return _note_full(c, _note_or_fail(c, note_id))


def append_to_note(note_id, markdown, base_version=None):
    """Add markdown to the end of a note, keeping everything already there (formatting included)."""
    if not _text(markdown):
        raise DashboardError("nothing to append")
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if row["kind"] == "board":
            raise DashboardError("that note is a board; text can only be appended to a page")
        doc = json.loads(row["doc"])
        extra = _parse_body(c, markdown=markdown, scope=row["campaign_id"])
    doc["content"] = (doc.get("content") or []) + extra["content"]
    return update_note(note_id, base_version=base_version if base_version is not None else row["version"], doc=doc)


def _check_note_parent(c, note_id, parent_id):
    if parent_id is None:
        return None
    parent = _note_or_fail(c, parent_id)
    if parent["trashed_at"]:
        raise DashboardError("that page is in the Trash; restore it first")
    if parent_id == note_id or parent_id in _note_descendants(c, note_id):
        raise DashboardError("a page can't go inside itself")
    return parent


def _set_note_home(c, note_id, folder_id, parent_id):
    """Move a note (and its sub-pages, which follow its folder)."""
    mine = _note_or_fail(c, note_id)["campaign_id"]
    if _scope_for(c, folder_id, parent_id, mine) != mine:
        raise DashboardError("a page can't move between the Notebook and a campaign, or to another campaign")
    parent = _check_note_parent(c, note_id, parent_id)
    if parent is not None:
        folder_id = parent["folder_id"]
    c.execute("UPDATE notes SET folder_id=?, parent_id=?, updated_at=? WHERE id=?", (folder_id, parent_id, _now(), note_id))
    kids = _note_descendants(c, note_id)
    if kids:
        c.execute(f"UPDATE notes SET folder_id=? WHERE id IN ({','.join('?' * len(kids))})", (folder_id, *kids))
    return folder_id


def move_note(note_id, folder_id=None, parent_id=None, position=None):
    """Move a note to a folder (None = top level) or under another page (parent_id), at `position`
    among its new siblings (None = last). Its sub-pages come with it."""
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if row["trashed_at"]:
            raise DashboardError("that note is in the Trash; restore it first")
        folder_id = _set_note_home(c, note_id, folder_id, parent_id)
        _place(c, "notes", *_sibling_notes(folder_id, parent_id, row["campaign_id"]), note_id, position)
        if (row["folder_id"], row["parent_id"]) != (folder_id, parent_id):
            _log(c, "note_moved", "note", note_id, row["title"] or None, folder_id=folder_id, parent_id=parent_id)
        return _note_full(c, _note_or_fail(c, note_id))


def reorder_notes(folder_id, parent_id, ids, campaign_id=None):
    """Order the notes in one place (folder_id / parent_id; both None = top level). A listed note from
    elsewhere moves in; notes not listed keep their order after the listed ones."""
    ids = [int(i) for i in _jlist(ids)]
    with tx() as c:
        scope = _scope_for(c, folder_id, parent_id, campaign_id)
        if parent_id is not None:
            folder_id = _note_or_fail(c, parent_id)["folder_id"]
        for nid in ids:
            row = _note_or_fail(c, nid)
            if row["trashed_at"]:
                raise DashboardError(f"note {nid} is in the Trash")
            if row["campaign_id"] != scope:
                raise DashboardError("a page can't move between the Notebook and a campaign, or to another campaign")
            if (row["folder_id"], row["parent_id"]) != (folder_id, parent_id):
                _set_note_home(c, nid, folder_id, parent_id)
                _log(c, "note_moved", "note", nid, row["title"] or None, folder_id=folder_id, parent_id=parent_id)
        where, args = _sibling_notes(folder_id, parent_id, scope)
        rest = [r[0] for r in c.execute(f"SELECT id FROM notes WHERE {where} ORDER BY position, id", args)
                if r[0] not in ids]
        for i, nid in enumerate(ids + rest):
            c.execute("UPDATE notes SET position=? WHERE id=?", (i, nid))
        return _rows(c.execute(f"{NOTE_META} WHERE {where} ORDER BY position, id", args), _note_meta)


def duplicate_note(note_id):
    """Copy a note (not its sub-pages) right below the original, titled '... (copy)'."""
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if row["trashed_at"]:
            raise DashboardError("that note is in the Trash; restore it first")
        now = _now()
        title = ((row["title"] or "Untitled") + " (copy)")[:500]
        cur = c.execute(
            "INSERT INTO notes (folder_id, parent_id, kind, title, icon, cover, font, small_text, full_width, favorite, "
            "position, created_at, updated_at, campaign_id) VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?,?)",
            (row["folder_id"], row["parent_id"], row["kind"], title, row["icon"], row["cover"], row["font"],
             row["small_text"], row["full_width"], 1 << 30, now, now, row["campaign_id"]))
        nid = cur.lastrowid
        _place(c, "notes", *_sibling_notes(row["folder_id"], row["parent_id"], row["campaign_id"]), nid, row["position"] + 1)
        _save_note_body(c, nid, title, json.loads(row["doc"]), row["kind"])
        _log(c, "note_created", "note", nid, title, copied_from=note_id)
        return _note_full(c, _note_or_fail(c, nid))


def trash_note(note_id):
    """Move a note and its sub-pages to the Trash (restore_note brings them back)."""
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if row["trashed_at"]:
            return {"trashed": []}
        ids = [note_id] + _note_descendants(c, note_id)
        now = _now()
        c.execute(f"UPDATE notes SET trashed_at=? WHERE trashed_at IS NULL AND id IN ({','.join('?' * len(ids))})",
                  (now, *ids))
        _log(c, "note_trashed", "note", note_id, row["title"] or None, subpages=len(ids) - 1)
    return {"trashed": ids}


def restore_note(note_id):
    """Bring a note back from the Trash with the sub-pages trashed along with it. If its folder or parent
    page is gone (or still in the Trash) it comes back at the top level."""
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if not row["trashed_at"]:
            raise DashboardError("that note isn't in the Trash")
        folder_id, parent_id = row["folder_id"], row["parent_id"]
        if parent_id is not None:
            p = c.execute("SELECT folder_id, trashed_at FROM notes WHERE id=?", (parent_id,)).fetchone()
            if not p or p["trashed_at"]:
                parent_id = None
            else:
                folder_id = p["folder_id"]
        if folder_id is not None and not c.execute("SELECT 1 FROM note_folders WHERE id=?", (folder_id,)).fetchone():
            folder_id = None
        kids = [k for k in _note_descendants(c, note_id)
                if c.execute("SELECT trashed_at FROM notes WHERE id=?", (k,)).fetchone()[0] == row["trashed_at"]]
        for nid in [note_id] + kids:
            c.execute("UPDATE notes SET trashed_at=NULL, folder_id=? WHERE id=?", (folder_id, nid))
        c.execute("UPDATE notes SET parent_id=? WHERE id=?", (parent_id, note_id))
        _place(c, "notes", *_sibling_notes(folder_id, parent_id, row["campaign_id"]), note_id)
        _log(c, "note_restored", "note", note_id, row["title"] or None, subpages=len(kids))
        return _note_full(c, _note_or_fail(c, note_id))


def _purge_notes(c, ids):
    marks = ",".join("?" * len(ids))
    c.execute(f"DELETE FROM note_links WHERE from_id IN ({marks}) OR to_id IN ({marks})", (*ids, *ids))
    c.execute(f"DELETE FROM notes_fts WHERE rowid IN ({marks})", ids)
    c.execute(f"DELETE FROM notes WHERE id IN ({marks})", ids)


def delete_note(note_id):
    """Permanently delete a note that is already in the Trash, with its sub-pages. Links to it from other
    notes stay in their text but no longer open anything."""
    with tx() as c:
        row = _note_or_fail(c, note_id)
        if not row["trashed_at"]:
            raise DashboardError("move the note to the Trash first; only trashed notes can be deleted for good")
        ids = [note_id] + _note_descendants(c, note_id)
        _purge_notes(c, ids)
        _log(c, "note_deleted", "note", note_id, row["title"] or None, subpages=len(ids) - 1)
    return {"deleted": ids}


def empty_note_trash(campaign_id=None):
    """Permanently delete every note in the Trash (the Notebook's, or one campaign's own)."""
    with tx() as c:
        ids = [r[0] for r in c.execute("SELECT id FROM notes WHERE trashed_at IS NOT NULL AND campaign_id IS ?",
                                       (_check_campaign(c, campaign_id),))]
        ids += [k for i in ids for k in _note_descendants(c, i) if k not in ids]
        if ids:
            _purge_notes(c, ids)
            _log(c, "note_trash_emptied", "note", None, None, notes=len(ids))
    return {"deleted": ids}


def search_notes(q, limit=20, folder_id=None, campaign_id=None):
    """Search note titles and text (every word must appear; word starts match, so 'camp' finds
    'campaign'). Title hits rank first. snippet marks matches with « »."""
    words = re.findall(r"\w+", q or "")
    if not words:
        return []
    match = " ".join('"%s"*' % w for w in words)
    sql = ("SELECT n.id, n.title, n.icon, n.folder_id, n.parent_id, n.updated_at, "
           "snippet(notes_fts, 1, '«', '»', '…', 14) AS snippet FROM notes_fts JOIN notes n ON n.id=notes_fts.rowid "
           "WHERE notes_fts MATCH ? AND n.trashed_at IS NULL")
    args = [match]
    if folder_id is not None:
        sql += " AND n.folder_id=?"
        args.append(folder_id)
    sql += " AND n.campaign_id IS ?"                  # the Notebook never finds a campaign's notes
    args.append(campaign_id or None)
    sql += " ORDER BY bm25(notes_fts, 8.0, 1.0), n.updated_at DESC LIMIT ?"
    args.append(max(1, min(int(limit), 100)))
    with tx() as c:
        return _rows(c.execute(sql, args))


def get_backlinks(note_id):
    """Notes that link to this one (most recently edited first)."""
    with tx() as c:
        _note_or_fail(c, note_id)
        return _note_backlinks(c, note_id)


# ---- code cards on boards (boarddoc.py does the work; saving goes through update_note, so versions protect them)

def _board_doc(note_id):
    with tx() as c:
        row = _note_or_fail(c, note_id)
    if row["kind"] != "board":
        raise DashboardError(f"note {note_id} is a page, not a board")
    if row["trashed_at"]:
        raise DashboardError("that board is in the Trash; restore it first")
    return json.loads(row["doc"]), row["version"]


def get_card(note_id, card_id):
    """One code card on a board: {id, name, html, css, js, width} plus the board's `version`."""
    doc, version = _board_doc(note_id)
    e = next((x for x in doc["elements"] if x["id"] == card_id and boarddoc.is_card(x)), None)
    if not e:
        raise DashboardError(f"there is no code card {card_id!r} on board {note_id}")
    return dict(boarddoc.card_out(e), note_id=note_id, version=version)


def set_card_code(note_id, card_id, base_version=None, html=None, css=None, js=None, name=None, width=None):
    """Change a card's HTML, CSS, JS, name or page width (only what's given). base_version = the board version you
    read; if the board changed since, nothing is saved (ConflictError)."""
    doc, version = _board_doc(note_id)
    try:
        e = boarddoc.set_card(doc, card_id, html=html, css=css, js=js, name=name, width=width)
    except notedoc.DocError as err:
        raise DashboardError(str(err))
    n = update_note(note_id, base_version=version if base_version is None else base_version, doc=doc)
    return dict(boarddoc.card_out(e), note_id=note_id, version=n["version"])


def add_card(note_id, html="", css="", js="", name="", width=1440, beside=None, base_version=None):
    """Add a code card to a board, to the right of element `beside` (e.g. the frame it was made from), else to the
    right of everything. Returns the card and the board's new version."""
    doc, version = _board_doc(note_id)
    try:
        e = boarddoc.new_card(doc, {"html": html, "css": css, "js": js, "name": name, "width": width}, beside)
    except notedoc.DocError as err:
        raise DashboardError(str(err))
    doc["elements"].append(e)
    n = update_note(note_id, base_version=version if base_version is None else base_version, doc=doc)
    return dict(boarddoc.card_out(e), note_id=note_id, version=n["version"])


# ---------------------------------------------------------------------- files (images in notes)
# Stored by content: data/uploads/<sha256>.<ext>, so the same picture pasted twice is kept once and a name never
# changes meaning (the browser may cache it forever). The type comes from the file's own bytes, never its name;
# SVG is refused (it can carry scripts).

UPLOAD_MAX = 10 * 1024 ** 2
FILE_NAME = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp|pdf)$")
MIME_OF = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "pdf": "application/pdf"}


def uploads_dir():
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "uploads")


def _sniff_image(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data[:3] == b"\xff\xd8\xff":
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    return None


def _file_out(d):
    d["url"] = "/api/files/" + d["name"]
    return d


def save_upload(data, filename=None, pdf=False):
    """Keep an image (PNG, JPG, GIF or WebP, up to 10 MB), or with pdf=True a PDF too (what a task's attachments
    take; the Notebook's images never do). Returns {id, name, url, mime, size, original_name}."""
    if not data:
        raise DashboardError("the file is empty")
    if len(data) > UPLOAD_MAX:
        raise DashboardError("files can be up to 10 MB")
    ext = _sniff_image(data) or ("pdf" if pdf and data.startswith(b"%PDF-") else None)
    if not ext:
        raise DashboardError("only PNG, JPG, GIF, WebP and PDF files can be attached" if pdf
                             else "only PNG, JPG, GIF and WebP images can be added")
    name = hashlib.sha256(data).hexdigest() + "." + ext
    folder = uploads_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    if not os.path.exists(path):
        tmp = f"{path}.tmp-{os.getpid()}"
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, path)
    original = (_text(os.path.basename(filename or "")) or None)
    with tx() as c:
        if not c.execute("SELECT 1 FROM files WHERE name=?", (name,)).fetchone():
            cur = c.execute("INSERT INTO files (name, mime, size, original_name, created_at) VALUES (?,?,?,?,?)",
                            (name, MIME_OF[ext], len(data), original and original[:200], _now()))
            _log(c, "file_uploaded", "file", cur.lastrowid, original, size=len(data))
        return _one(c.execute("SELECT * FROM files WHERE name=?", (name,)), _file_out)


def file_path(name):
    """(path, mime) of a stored file, or None. Only names this app made are ever served."""
    if not FILE_NAME.match(name or ""):
        return None
    path = os.path.join(uploads_dir(), name)
    return (path, MIME_OF[name.rsplit(".", 1)[1]]) if os.path.isfile(path) else None


def file_original_name(name):
    """The name a stored file had when it was uploaded (None if unknown)."""
    with tx() as c:
        row = c.execute("SELECT original_name FROM files WHERE name=?", (name,)).fetchone()
        return row[0] if row else None


def _file_uses(c, name):
    """How many notes (Trash included) and attached files point at a stored file."""
    return (c.execute("SELECT COUNT(*) FROM notes WHERE instr(doc, ?) > 0", (name,)).fetchone()[0]
            + c.execute("SELECT COUNT(*) FROM attachments WHERE kind='file' AND instr(url, ?) > 0", (name,)).fetchone()[0])


def list_files():
    """Every stored file with `used`: how many notes (Trash included) and attachments show it."""
    with tx() as c:
        out = _rows(c.execute("SELECT * FROM files ORDER BY created_at DESC, id DESC"), _file_out)
        for f in out:
            f["used"] = _file_uses(c, f["name"])
        return out


def prune_files(min_age_days=7):
    """Delete stored files no note and no attachment uses any more (Trash included) and that are older than
    min_age_days, so a file you just removed (and might Undo) is safe. Copies in data/backups/uploads/ are kept."""
    cutoff = (_nowdt() - timedelta(days=max(0, int(min_age_days)))).strftime("%Y-%m-%d %H:%M:%S")
    removed = []
    with tx() as c:
        for r in c.execute("SELECT id, name FROM files WHERE created_at < ?", (cutoff,)).fetchall():
            if _file_uses(c, r["name"]):
                continue
            c.execute("DELETE FROM files WHERE id=?", (r["id"],))
            path = os.path.join(uploads_dir(), r["name"])
            if os.path.isfile(path):
                os.remove(path)
            removed.append(r["name"])
        if removed:
            _log(c, "files_pruned", "file", None, None, count=len(removed))
    return {"deleted": removed}


# ------------------------------------------------------------- export / backup

EXPORT_TABLES = ("tasks", "subtasks", "tests", "campaigns", "campaign_leads", "project_groups", "comments", "attachments", "people", "task_owners", "kpi_defs", "kpi_snapshots", "data_feeds", "breakdown_tables",
                 "breakdown_rows", "calendar_items", "schedule_events", "weekly_updates",
                 "settings", "sync_log", "activity_log", "sessions", "wrapups", "daily_plans", "day_closes",
                 "focus_sessions", "focus_events", "ui_events", "note_folders", "notes", "note_links", "files")


def export_all():
    with tx() as c:
        return {t: _rows(c.execute(f"SELECT * FROM {t}")) for t in EXPORT_TABLES}


# Backups live in data/backups/, one naming pattern per kind, and each kind keeps its newest N copies.
# 'dashboard-' is the pre-upgrade name (older files already use it), so it stays.
BACKUP_KINDS = {
    "upgrade": ("dashboard-{:%Y%m%d-%H%M%S}.db", re.compile(r"^dashboard-\d{8}-\d{6}\.db$"), 10),
    "manual":  ("manual-{:%Y%m%d-%H%M%S}.db",    re.compile(r"^manual-\d{8}-\d{6}\.db$"),    10),
    "daily":   ("daily-{:%Y%m%d}.db",            re.compile(r"^daily-\d{8}\.db$"),           14),
}
BACKUP_MIN_FREE = 1024 ** 3     # skip the daily copy (and say so in the log) below 1 GB free
_DAILY_TRIED = None             # day this process last attempted a daily copy that didn't land


def _backup_dir():
    return os.path.join(os.path.dirname(os.path.abspath(DB_PATH)), "backups")


def backup(dest_dir=None, kind="manual"):
    """Consistent copy of the live DB (SQLite online backup; safe while in use). The copy is written
    under a temporary name, checked with integrity_check, then renamed into place, so a half-written
    or broken file never carries a backup name. Raises DashboardError if the copy fails the check."""
    pattern = BACKUP_KINDS[kind][0]
    dest_dir = dest_dir or _backup_dir()
    os.makedirs(dest_dir, exist_ok=True)
    dest = os.path.join(dest_dir, pattern.format(_nowdt()))
    tmp = f"{dest}.tmp-{os.getpid()}"
    ok = False
    src = connect()
    try:
        out = sqlite3.connect(tmp)
        try:
            src.backup(out)
            out.execute("PRAGMA journal_mode = DELETE")     # a self-contained file: no -wal/-shm beside it
            ok = out.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        finally:
            out.close()
    finally:
        src.close()
        if not ok and os.path.exists(tmp):
            os.remove(tmp)
    if not ok:
        raise DashboardError("backup copy failed its integrity check; nothing was replaced")
    os.replace(tmp, dest)       # atomic; if two processes race, both wrote a good copy of the same data
    backup_uploads(dest_dir)
    return dest


def backup_uploads(dest_dir=None):
    """Mirror data/uploads/ into <backups>/uploads/. Files are named by their content, so a file already there is
    the same file: only new ones are copied (and checked against their name), nothing is ever deleted from the
    mirror. Returns how many were copied."""
    src = uploads_dir()
    if not os.path.isdir(src):
        return 0
    names = [n for n in os.listdir(src) if FILE_NAME.match(n)]
    if not names:
        return 0
    dest = os.path.join(dest_dir or _backup_dir(), "uploads")
    os.makedirs(dest, exist_ok=True)
    copied = 0
    for n in names:
        target = os.path.join(dest, n)
        if os.path.exists(target):
            continue
        tmp = f"{target}.tmp-{os.getpid()}"
        shutil.copyfile(os.path.join(src, n), tmp)
        with open(tmp, "rb") as f:
            good = hashlib.sha256(f.read()).hexdigest() == n.split(".")[0]
        if not good:                                    # a damaged source file: don't put it in the backup
            os.remove(tmp)
            continue
        os.replace(tmp, target)
        copied += 1
    return copied


def prune_backups(dest_dir=None):
    """Delete all but the newest N copies of each backup kind. Only touches files whose names match
    a backup pattern exactly, so nothing else in the folder is ever removed."""
    dest_dir = dest_dir or _backup_dir()
    if not os.path.isdir(dest_dir):
        return []
    names = os.listdir(dest_dir)
    removed = []
    for _pattern, rx, keep in BACKUP_KINDS.values():
        mine = sorted(n for n in names if rx.match(n))      # timestamped names sort oldest first
        for n in mine[:-keep]:
            os.remove(os.path.join(dest_dir, n))
            removed.append(n)
    return removed


def daily_backup():
    """Today's copy, made once per day on first use (rollover calls this before changing anything).
    Never raises: a failure or a nearly full disk is written to stderr (logs/server.log) and the app
    carries on. Old copies are pruned only after today's copy passed its check."""
    global _DAILY_TRIED
    dest_dir = _backup_dir()
    name = BACKUP_KINDS["daily"][0].format(_nowdt())
    if os.path.exists(os.path.join(dest_dir, name)):
        return {"status": "exists", "path": os.path.join(dest_dir, name)}
    if _DAILY_TRIED == _today():
        return {"status": "already_tried"}  # skipped or failed earlier today: don't retry on every ping
    _DAILY_TRIED = _today()
    try:
        os.makedirs(dest_dir, exist_ok=True)
        free = shutil.disk_usage(dest_dir).free
        if free < BACKUP_MIN_FREE:
            print(f"[{_now()}] daily backup skipped: only {free // 1024 ** 2} MB free", file=sys.stderr)
            return {"status": "skipped_low_disk", "free_bytes": free}
        path = backup(dest_dir, kind="daily")
        return {"status": "made", "path": path, "pruned": prune_backups(dest_dir)}
    except Exception as e:      # a backup problem must never stop the dashboard from opening
        print(f"[{_now()}] daily backup failed: {e}", file=sys.stderr)
        return {"status": "failed", "error": str(e)}

# ------------------------------------------------------------- changelog
# CHANGELOG.md travels with the code (not the database), so a rollback or a restored backup never puts
# them out of step. The version this process started with is what's running; the file can be newer
# until the app is restarted.

def _changelog_now():
    try:
        return changelog.load(today=_today()), None
    except (OSError, changelog.ChangelogError) as e:
        return [], str(e)


_RUNNING = (_changelog_now()[0][:1] or [None])[0]
_STARTED_AT = _now()


def get_changelog(limit=None):
    """Every release, newest first, plus what's running: {running, latest, restart_needed, started_at,
    schema_version, releases[, error]}. A broken CHANGELOG.md comes back as `error`, never an exception.
    Each release has `added`: lines added in its commit (from git log), None before Git or without git."""
    releases, err = _changelog_now()
    added = changelog.git_lines_added()
    for r in releases:
        r["added"] = added.get(r["version"])
    latest = releases[0]["version"] if releases else None
    running = {"version": _RUNNING["version"], "date": _RUNNING["date"]} if _RUNNING else None
    out = {"running": running, "latest": latest, "started_at": _STARTED_AT, "schema_version": SCHEMA_VERSION,
           "restart_needed": bool(running and latest and latest != running["version"]),
           "first_date": releases[-1]["date"] if releases else None,
           "releases": releases[:limit] if limit else releases}
    if err:
        out["error"] = err
    return out
