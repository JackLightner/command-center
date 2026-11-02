-- Schema version 8 (PRAGMA user_version). Fresh databases get this file as-is;
-- version-1 databases are upgraded by db._migrate_v1_to_v2; later versions add tables
-- and columns (db._add_missing_columns). Every statement here is safe to re-run.
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Planned'
                  CHECK (status IN ('Planned','In progress','Review','Engineering review','Completed')),
    loop          TEXT,
    channels      TEXT NOT NULL DEFAULT '[]',          -- JSON list of channels
    project       TEXT,                                -- project / group name
    campaign_id   INTEGER,                             -- campaigns.id (schema v8); one campaign per task
    workstream    TEXT,                                -- a name from that campaign's workstreams list
    priority      TEXT NOT NULL DEFAULT 'Medium' CHECK (priority IN ('High','Medium','Low')),
    owner         TEXT,
    start_date    TEXT,                                -- YYYY-MM-DD (timeline start)
    end_date      TEXT,                                -- YYYY-MM-DD (timeline end)
    due_date      TEXT,                                -- YYYY-MM-DD
    est           TEXT,                                -- free text: "90m", "2h", "Design"
    top3_rank     INTEGER CHECK (top3_rank IN (1,2,3) OR top3_rank IS NULL),
    revenue_linked INTEGER NOT NULL DEFAULT 0,         -- 1 = tied to revenue; 0 shows as a gap
    revenue_note  TEXT,                                -- the revenue "why"
    comment       TEXT,                                -- one-line status comment
    notes         TEXT,
    position      INTEGER NOT NULL DEFAULT 0,          -- manual order (drag to reorder)
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_loop ON tasks(loop);
-- Completed tasks keep their rank (so a finished Top 3 item still shows as done today);
-- uniqueness is only enforced among open tasks.
DROP INDEX IF EXISTS idx_tasks_top3;
CREATE UNIQUE INDEX idx_tasks_top3 ON tasks(top3_rank)
    WHERE top3_rank IS NOT NULL AND status != 'Completed';

CREATE TABLE IF NOT EXISTS tests (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    title          TEXT NOT NULL,
    hypothesis     TEXT,
    informing_data TEXT,                               -- one item per line
    status         TEXT NOT NULL DEFAULT 'Planned'
                   CHECK (status IN ('Planned','Running','Won','Lost','Inconclusive')),
    loop           TEXT,
    channels       TEXT NOT NULL DEFAULT '[]',
    project        TEXT,                               -- test group
    owner          TEXT,
    primary_metric TEXT,
    design         TEXT,                               -- guardrail, split, sample size
    start_date     TEXT,
    end_date       TEXT,
    result         TEXT,                               -- short, e.g. "+0.9 pt"
    result_note    TEXT,                               -- e.g. "92% confident, not yet significant"
    next_step      TEXT,
    writeup        TEXT,                               -- JSON object, structured write-up
    position       INTEGER NOT NULL DEFAULT 0,         -- manual order (drag to reorder)
    opened_at      TEXT NOT NULL DEFAULT (datetime('now')),
    closed_at      TEXT,
    updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Metric catalog. Targets are nullable: they are still undecided.
-- agg: sum | avg | last (level metrics like a score) | ratio (numerator / denominator * 100)
CREATE TABLE IF NOT EXISTS kpi_defs (
    metric_key      TEXT PRIMARY KEY,
    label           TEXT NOT NULL,
    grp             TEXT NOT NULL DEFAULT 'Owned' CHECK (grp IN ('Owned','Earned')),
    loop            TEXT,
    unit            TEXT,
    target          REAL,
    sort_order      INTEGER NOT NULL DEFAULT 100,
    agg             TEXT NOT NULL DEFAULT 'sum' CHECK (agg IN ('sum','avg','last','ratio')),
    numerator_key   TEXT,
    denominator_key TEXT,
    fmt             TEXT NOT NULL DEFAULT 'int' CHECK (fmt IN ('int','k','pct','usd','score')),
    panel           TEXT,                              -- Reporting panel: organic | ai | klaviyo
    headline        INTEGER NOT NULL DEFAULT 0,        -- 1 = shown in the Today "at a glance" block
    mature_days     INTEGER NOT NULL DEFAULT 0         -- ratio of a cohort that needs time (trial_to_paid = 30): read that many days back
);

-- Long format: one row per metric per day. New metrics never need a migration.
-- Ratio metrics are never stored; they are computed from their two series.
CREATE TABLE IF NOT EXISTS kpi_snapshots (
    metric_key  TEXT NOT NULL REFERENCES kpi_defs(metric_key),
    date        TEXT NOT NULL,        -- YYYY-MM-DD
    value       REAL NOT NULL,
    source      TEXT NOT NULL DEFAULT 'manual'
                CHECK (source IN ('claude_sync','csv','manual')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    PRIMARY KEY (metric_key, date)
);

-- Reporting breakdown tables (top queries, pages, bots, flows, campaigns...).
CREATE TABLE IF NOT EXISTS breakdown_tables (
    panel       TEXT NOT NULL,
    table_key   TEXT NOT NULL,
    title       TEXT NOT NULL,
    columns     TEXT NOT NULL,        -- JSON [{key,label,type}]
    wide        INTEGER NOT NULL DEFAULT 0,
    sort_order  INTEGER NOT NULL DEFAULT 100,
    PRIMARY KEY (panel, table_key)
);

CREATE TABLE IF NOT EXISTS breakdown_rows (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    panel       TEXT NOT NULL,
    table_key   TEXT NOT NULL,
    as_of       TEXT NOT NULL,        -- YYYY-MM-DD snapshot date
    position    INTEGER NOT NULL,
    label       TEXT NOT NULL,
    vals        TEXT NOT NULL,        -- JSON {column_key: value}
    FOREIGN KEY (panel, table_key) REFERENCES breakdown_tables(panel, table_key)
);
CREATE INDEX IF NOT EXISTS idx_breakdown_rows ON breakdown_rows(panel, table_key, as_of);

-- Manual calendar items (date ranges). Tests and projects appear on the calendar
-- automatically from their own dates; they are not stored here.
CREATE TABLE IF NOT EXISTS calendar_items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    kind        TEXT NOT NULL DEFAULT 'event' CHECK (kind IN ('event','proj','test')),
    title       TEXT NOT NULL,
    start_date  TEXT NOT NULL,
    end_date    TEXT NOT NULL,
    loop        TEXT,
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    campaign_id INTEGER,               -- campaigns.id (schema v8): a milestone of that campaign
    color       TEXT                   -- schema v20: a name from db.CAL_COLORS; NULL = the default (white)
);

-- Timed meetings for a single day (the Today timeline; synced from Outlook).
CREATE TABLE IF NOT EXISTS schedule_events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    date        TEXT NOT NULL,
    start_time  TEXT NOT NULL,        -- HH:MM
    end_time    TEXT,
    title       TEXT NOT NULL,
    source      TEXT NOT NULL DEFAULT 'manual',
    external_id TEXT,
    UNIQUE (source, external_id)
);
CREATE INDEX IF NOT EXISTS idx_sched_date ON schedule_events(date);

CREATE TABLE IF NOT EXISTS weekly_updates (
    week_start  TEXT PRIMARY KEY,     -- Monday, YYYY-MM-DD
    summary     TEXT,
    priorities  TEXT,
    options     TEXT,                 -- JSON: included sections, length
    status      TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','reviewed','sent')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    -- schedule (v14): the report covers [period_start, period_end); period_end is the scheduled cutoff
    period_start TEXT,
    period_end   TEXT,
    generated_at TEXT,                -- last built from the week's facts
    generated_by TEXT,                -- schedule | ui | claude
    edited_at    TEXT,                -- first edit since the last build: the schedule leaves it alone from then on
    drafted_at   TEXT,                -- Create Outlook draft (or Copy) pressed: the nudges stop
    -- the Growth Update page (v16): what you wrote (editor JSON; NULL = not touched, the page shows its
    -- own pick) and which projects to show (JSON list of names; NULL = the ones with work done that week)
    headlines_doc    TEXT,
    plan_doc         TEXT,
    projects_shown   TEXT,
    growth_edited_at TEXT
);

-- Ordered project / test groups. tasks.project and tests.project hold the group name;
-- this table adds ordering and lets a group exist while empty (schema version 4).
CREATE TABLE IF NOT EXISTS project_groups (
    kind      TEXT NOT NULL CHECK (kind IN ('task','test')),
    name      TEXT NOT NULL,
    position  INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (kind, name)
);

-- Subtasks (schema version 5): small tasks under a parent task. Kept apart from `tasks` so they
-- never appear in Top 3, counts, the weekly update or the calendar.
CREATE TABLE IF NOT EXISTS subtasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id       INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    title         TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Planned'
                  CHECK (status IN ('Planned','In progress','Review','Engineering review','Completed')),
    priority      TEXT NOT NULL DEFAULT 'Medium' CHECK (priority IN ('High','Medium','Low')),
    owner         TEXT,
    due_date      TEXT,
    position      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at    TEXT NOT NULL DEFAULT (datetime('now')),
    completed_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_subtasks_task ON subtasks(task_id);

-- Comment threads on tasks, tests and subtasks (schema versions 3 and 5).
CREATE TABLE IF NOT EXISTS comments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type  TEXT NOT NULL CHECK (entity_type IN ('task','test','subtask','campaign')),
    entity_id    INTEGER NOT NULL,
    author       TEXT NOT NULL,
    body         TEXT NOT NULL,
    created_at   TEXT NOT NULL DEFAULT (datetime('now')),
    edited_at    TEXT
);
CREATE INDEX IF NOT EXISTS idx_comments_entity ON comments(entity_type, entity_id);

-- Links attached to a task, subtask, test or campaign (schema version 9). `kind` is 'link' for now; no
-- CHECK on it or on entity_type so file attachments can be added later without rebuilding the table.
CREATE TABLE IF NOT EXISTS attachments (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type  TEXT NOT NULL,
    entity_id    INTEGER NOT NULL,
    kind         TEXT NOT NULL DEFAULT 'link',
    title        TEXT NOT NULL,
    url          TEXT NOT NULL,
    note         TEXT,
    created_at   TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_attachments_entity ON attachments(entity_type, entity_id);

-- ---- Daily wrap-up and usage record (schema version 6) ----

-- Append-only record of everything that happens in the command center: who did it (ui, claude,
-- system), when, and to what. The usage stats are computed from this, so history never changes.
CREATE TABLE IF NOT EXISTS activity_log (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    at           TEXT NOT NULL,        -- YYYY-MM-DD HH:MM:SS, local time
    day          TEXT NOT NULL,        -- YYYY-MM-DD, local
    kind         TEXT NOT NULL,        -- e.g. task_completed, test_started, wrapup_finished
    entity_type  TEXT,
    entity_id    INTEGER,
    title        TEXT,                 -- what it was called at the time
    actor        TEXT NOT NULL DEFAULT 'system',
    detail       TEXT                  -- JSON, extra context
);
CREATE INDEX IF NOT EXISTS idx_activity_day ON activity_log(day, kind);

-- When the app was open and in use. A page reload within 30 minutes continues the same session;
-- active_seconds only counts time while you were actually using it.
CREATE TABLE IF NOT EXISTS sessions (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    day             TEXT NOT NULL,
    started_at      TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL,
    active_seconds  INTEGER NOT NULL DEFAULT 0,
    source          TEXT NOT NULL DEFAULT 'ui'
);
CREATE INDEX IF NOT EXISTS idx_sessions_day ON sessions(day);

-- One row per day you wrapped up: the note to yourself and when you ended the day.
CREATE TABLE IF NOT EXISTS wrapups (
    day             TEXT PRIMARY KEY,
    note            TEXT,
    finished_at     TEXT,              -- set the first time you press "Finish the day"
    completed_json  TEXT,              -- what was finished that day, as it stood when you wrapped up
    updated_at      TEXT NOT NULL DEFAULT (datetime('now'))
);

-- kind 'plan'     = the Top 3 you chose for a future day (applied the morning it arrives);
-- kind 'snapshot' = who was in that day's Top 3 when the day closed (done / not done is worked
--                   out from the tasks themselves, so finishing one later that evening counts).
CREATE TABLE IF NOT EXISTS daily_plans (
    plan_date  TEXT NOT NULL,
    kind       TEXT NOT NULL CHECK (kind IN ('plan','snapshot')),
    position   INTEGER NOT NULL,
    task_id    INTEGER,
    title      TEXT NOT NULL,
    applied    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (plan_date, kind, position)
);

-- Days that have been closed out, either by wrapping up or by the next morning's rollover.
CREATE TABLE IF NOT EXISTS day_closes (
    day        TEXT PRIMARY KEY,
    closed_at  TEXT NOT NULL,
    via        TEXT NOT NULL            -- wrapup | rollover
);

-- semester_start / prior_semester_start drive the "sem" period and comparison.
CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

-- Automated data feeds (v13): one row per feed (e.g. 'trials'), so Today can say how fresh it is and
-- why the last attempt failed. The numbers themselves go to kpi_snapshots.
CREATE TABLE IF NOT EXISTS data_feeds (
    feed                TEXT PRIMARY KEY,
    source_system       TEXT,                  -- powerbi now, redshift later
    data_through        TEXT,                  -- last complete day written
    source_refreshed_at TEXT,                  -- when the source itself last refreshed, as it reports it
    generated_at        TEXT,                  -- when the fetcher built the payload (a re-sent payload is skipped)
    last_success_at     TEXT,
    last_attempt_at     TEXT,
    last_error          TEXT,                  -- NULL after a good run
    rows                INTEGER
);

CREATE TABLE IF NOT EXISTS sync_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    source      TEXT NOT NULL,
    detail      TEXT,
    rows        INTEGER,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---- Campaigns (schema version 8) ----
-- A campaign (e.g. BFCM) is a record plus a tag: tasks carry campaign_id / workstream and milestones
-- are calendar_items with a campaign_id, so nothing is copied and nothing can drift out of sync.
CREATE TABLE IF NOT EXISTS campaigns (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    status         TEXT NOT NULL DEFAULT 'Planning' CHECK (status IN ('Planning','Open','Closed')),
    objective      TEXT,
    success_metric TEXT,
    target         TEXT,                  -- free text, left blank until Jack sets it
    why            TEXT,                  -- why it matters to revenue
    start_date     TEXT,
    end_date       TEXT,
    ready_by       TEXT,                  -- "everything built and scheduled by" date
    workstreams    TEXT NOT NULL DEFAULT '[]',   -- JSON list of names, in order
    project        TEXT,                  -- (v17) the project its tasks are filed under on Projects
    project_own    INTEGER NOT NULL DEFAULT 0,   -- 1 = that project is the campaign's own: tasks added to it join the campaign
    notes          TEXT,
    close_note     TEXT,                  -- what happened and what to change, written at close
    opened_at      TEXT,                  -- stamped the first time it opens
    closed_at      TEXT,                  -- cleared if it is reopened
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Who leads each workstream of a campaign (schema v22): one person per workstream, picked from `people`.
-- Renaming a workstream moves its row, dropping it deletes the row, and deleting a campaign deletes its rows.
CREATE TABLE IF NOT EXISTS campaign_leads (
    campaign_id INTEGER NOT NULL,         -- campaigns.id
    workstream  TEXT NOT NULL,            -- a name on that campaign's workstreams list
    person_id   INTEGER NOT NULL,         -- people.id (an archived person stays, greyed)
    PRIMARY KEY (campaign_id, workstream)
);

-- ---- People and owners (schema version 10) ----
-- `people` is the list owners are picked from. Removing someone archives them (active=0) so past
-- assignments, comments and the activity record stay intact; they only vanish from new pickers.
-- `task_owners` assigns one or more people to a task, subtask or test; `position` 0 is the primary
-- owner, whose name is mirrored into the row's old `owner` text column so older readers still work.
CREATE TABLE IF NOT EXISTS people (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    initials    TEXT NOT NULL,
    role        TEXT,
    active      INTEGER NOT NULL DEFAULT 1,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_people_name ON people(LOWER(name));
CREATE UNIQUE INDEX IF NOT EXISTS idx_people_initials ON people(LOWER(initials));

CREATE TABLE IF NOT EXISTS task_owners (
    entity_type TEXT NOT NULL,            -- task | subtask | test
    entity_id   INTEGER NOT NULL,
    person_id   INTEGER NOT NULL,
    position    INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (entity_type, entity_id, person_id)
);
CREATE INDEX IF NOT EXISTS idx_task_owners_person ON task_owners(person_id);

-- ---- Notebook (schema version 11) ----
-- Folders nest to any depth (parent_id NULL = top level). A note sits in a folder (or at the top level)
-- and may be a sub-page of another note (parent_id); a sub-page always shares its parent's folder.
-- `doc` is the editor's document as JSON (the source of truth); `body_text` is its plain text for search
-- and for Claude. `version` goes up on every save so two editors can't silently overwrite each other.
-- Trash is soft (trashed_at); only delete_note / empty_note_trash remove a note for good.
-- A note of kind 'board' is a whiteboard: `doc` holds its scene (app/boarddoc.py) instead of text.
CREATE TABLE IF NOT EXISTS note_folders (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    parent_id   INTEGER,
    name        TEXT NOT NULL,
    icon        TEXT,
    position    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    campaign_id INTEGER                   -- schema v21: a folder of a campaign's own notes (NULL = the Notebook)
);
CREATE INDEX IF NOT EXISTS idx_note_folders_parent ON note_folders(parent_id);

CREATE TABLE IF NOT EXISTS notes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    folder_id   INTEGER,
    parent_id   INTEGER,                  -- sub-page of this note
    title       TEXT NOT NULL DEFAULT '',
    icon        TEXT,                     -- an emoji
    cover       TEXT,                     -- image URL or a colour name
    font        TEXT NOT NULL DEFAULT 'default',   -- default | serif | mono (the app checks)
    small_text  INTEGER NOT NULL DEFAULT 0,
    full_width  INTEGER NOT NULL DEFAULT 0,
    favorite    INTEGER NOT NULL DEFAULT 0,
    kind        TEXT NOT NULL DEFAULT 'page',      -- page | board (schema v15; the app checks)
    doc         TEXT NOT NULL DEFAULT '{"type":"doc","content":[]}',
    body_text   TEXT NOT NULL DEFAULT '',
    version     INTEGER NOT NULL DEFAULT 1,
    position    INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at  TEXT NOT NULL DEFAULT (datetime('now')),
    trashed_at  TEXT,
    campaign_id INTEGER                   -- schema v21: a page of a campaign's own notes, never shown in the Notebook (NULL = the Notebook)
);
CREATE INDEX IF NOT EXISTS idx_notes_folder ON notes(folder_id);
CREATE INDEX IF NOT EXISTS idx_notes_parent ON notes(parent_id);

-- Links between notes, rebuilt from the document on every save (gives each note its backlinks).
CREATE TABLE IF NOT EXISTS note_links (
    from_id  INTEGER NOT NULL,
    to_id    INTEGER NOT NULL,
    PRIMARY KEY (from_id, to_id)
);
CREATE INDEX IF NOT EXISTS idx_note_links_to ON note_links(to_id);

-- Full-text search over title + body_text; rowid = notes.id, kept in step by db.py.
CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(title, body, tokenize='unicode61 remove_diacritics 2');

-- ---- Files (schema version 12): images pasted, dropped or uploaded into notes ----
-- The bytes live in data/uploads/<sha256>.<ext> (same content = same file, stored once); notes point at
-- /api/files/<name>. Backups mirror the folder into data/backups/uploads/.
CREATE TABLE IF NOT EXISTS files (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL UNIQUE,
    mime           TEXT NOT NULL,
    size           INTEGER NOT NULL,
    original_name  TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

-- ---- Focus sessions (schema version 18) ----
-- One row per focus session on a task, written when the clock starts (so a closed laptop still leaves a
-- record). The task's tags are copied at the start, so re-tagging a task later never changes old weeks.
-- outcome: done | skipped | stopped | switched (started another task) | respun (spun again) |
--          abandoned (the page stopped checking in) | NULL while it runs. The app checks the values.
-- picked: spin | chosen (Next action) | direct (started from a task). source: next | row | card | log.
CREATE TABLE IF NOT EXISTS focus_sessions (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id          INTEGER,
    title            TEXT,                 -- what the task was called at the start
    person_id        INTEGER,              -- who focused; NULL = the app's one user (kept for later)
    day              TEXT NOT NULL,        -- YYYY-MM-DD the session started, local
    started_at       TEXT NOT NULL,
    ended_at         TEXT,
    last_seen_at     TEXT NOT NULL,        -- the page's last check-in
    planned_minutes  INTEGER NOT NULL,     -- what the clock was set to at the start
    final_minutes    INTEGER NOT NULL,     -- what it was set to by the end (every change counted)
    focused_seconds  INTEGER NOT NULL DEFAULT 0,   -- time on the clock, pauses left out
    outcome          TEXT,
    picked           TEXT NOT NULL,
    source           TEXT NOT NULL,
    actor            TEXT NOT NULL DEFAULT 'ui',
    loop             TEXT,
    channels         TEXT NOT NULL DEFAULT '[]',
    project          TEXT,
    campaign_id      INTEGER,
    priority         TEXT,
    status           TEXT,
    top3_rank        INTEGER,
    revenue_linked   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS idx_focus_sessions_day ON focus_sessions(day);
CREATE INDEX IF NOT EXISTS idx_focus_sessions_task ON focus_sessions(task_id);

-- Everything you did with the clock during a session, in order. left_seconds = what the clock showed then.
CREATE TABLE IF NOT EXISTS focus_events (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id       INTEGER NOT NULL,
    at               TEXT NOT NULL,
    kind             TEXT NOT NULL,        -- start, pause, resume, add_time, set_time, time_up, more, keep_going,
                                           -- minimize, restore, then the outcome (done, skipped, ...)
    minutes          INTEGER,              -- add_time: minutes added (negative = taken off); set_time / more: the new length
    left_seconds     INTEGER,
    focused_seconds  INTEGER
);
CREATE INDEX IF NOT EXISTS idx_focus_events_session ON focus_events(session_id);

-- ---- Page events (schema version 19) ----
-- What you do in the page that never reaches the server otherwise: which page is on screen and for how long,
-- board view / sort / group / filter changes, Ctrl K searches, drawers and field pickers opened, Undo, and the
-- named buttons of the notebook, Growth Update, cards and Admin. Sent in batches by web/track.js. The kinds
-- and their detail keys are fixed in db.UI_EVENTS. No task titles or note text, except what you type into Ctrl K.
CREATE TABLE IF NOT EXISTS ui_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    at         TEXT NOT NULL,          -- local time it happened (the page says how long ago, the server stamps it)
    day        TEXT NOT NULL,
    kind       TEXT NOT NULL,          -- view | search | board | open | undo | action
    view       TEXT,                   -- the page it happened on: today, projects, reporting/organic, campaign, ...
    detail     TEXT,                   -- JSON, keys per kind
    person_id  INTEGER                 -- NULL = the app's one user (kept for later)
);
CREATE INDEX IF NOT EXISTS idx_ui_events_day ON ui_events(day, kind);
