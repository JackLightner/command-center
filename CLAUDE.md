# Jack's daily dashboard

Read PRODUCT.md first (users, loops, principles). This file is how the code is organized.

## Architecture
- `app/db.py` is the ONLY place that touches SQLite or holds business rules (Top 3 cap of 3,
  completed_at stamping, weekday-aligned YoY = 364 days). Do not write SQL anywhere else.
- `app/api.py` (Flask, 127.0.0.1:5000) and `app/mcp_server.py` (stdio MCP) are thin wrappers:
  one route/tool per db.py function, no logic of their own. Add a feature by adding a db.py
  function first, then expose it in both wrappers.
- `app/schema.sql` is the schema (CREATE IF NOT EXISTS). Schema changes need a migration step
  in `db.init_db()`; the DB at `data/dashboard.db` holds real data once Jack starts using it.
- Front end: `mockups/board.html` is where Jack designs (still in flux). `build_web.py` copies it
  to `web/index.html` (generated, gitignored) and adds `web/live.js` + `web/live.css`. Re-run it
  (the server does on start) after any mockup change. Never edit `web/index.html` by hand.
- `web/live.js` loads real data into the mockup's own globals (TASKS, TESTS, GROUPS, EVENTS,
  GLANCE, WEEKLY...) and watches them: every 500 ms it diffs tracked fields against what the server
  last confirmed and POST/PATCH/DELETEs only the differences (removals wait out the mockup's 7 s
  Undo). It re-pulls every 20 s and on window focus, and never swaps data while you are editing.
  The adapters (mkTask/taskBody, mkTest/testBody, buildGlance) are the only place mockup shapes
  meet API shapes: if the mockup gains a field, add it there and to `FT`/`FS`.
  `test_web.py` fails loudly if a redesign renames a global that live.js hooks.
- Organic search is real (Reporting's Organic search tab and the Organic view of Today's Channels block): live.js
  `setOrganic` marks the mockup's `REPORT.organic` metrics `live` with each period's value / change (`applyOrganic`)
  and the real 12-week line (same weeks as `WEEKS`), and replaces `RPAN.organic` with the `organic` breakdown tables
  once they have rows; it wraps `rVal` / `rSeries` / `cmpSeries` / `rDelta` / `rPanel` / `rFmt` / `renderKpis`.
  The tables come from the morning pull's part E (tools/morning-pull.md): Claude saves raw Search Console replies
  (top 10 queries / pages for the last 30 finished days, the same queries / pages and brand / non-brand totals for
  this year and the same weekdays last year) to `data/local-pull/search_*.json`; `feeds.py search-regex` builds the
  exact-match filters for last year and `feeds.py search-tables DIR START END` hands them to
  `db.ingest_search_tables`, which works out CTR, share and change, checks them (order, clicks <= impressions,
  brand + non-brand <= the site's clicks) and writes all three tables or nothing (a refusal is the `search` feed's
  error). `BRAND_REGEX` in db.py says what a brand search is. API `POST /api/search-tables`, MCP `ingest_search_tables`.
- AI Search on Today's Channels block is real too: live.js `setAiChannel` runs the same `setLivePanel` as Organic
  over `REPORT.ai` with `AICH_MAP` (a_sess / a_keys = the GA4 feed's ai_referral_sessions / ai_key_events); the other
  REPORT.ai metrics stay sample. The headline chart (`CH_LEAD`: organic_clicks, ai_referral_sessions) is drawn by
  `drawSpan` from `kpi_bars` for the chosen period (`m.bars[curP]`, same bars as the At A Glance cards); other live
  metrics keep the 12-week line, where a comparison week with no data is a gap (`drawLine` wrapper, `priorRaw`).
- The beat (0.59): `web/beat.js` + `beat.css` (injected after focus.js) wrap `renderGlance` (after live.js's wrapper) and, when a
  Today At A Glance card's number changed with the same period / comparison / trend switch (or on first sight after
  `live:ready`), roll the number up the last 12%, wipe the `.ln` / `.la` paths in with a clip-path, and on a card whose
  `.dl` is `up` add a ring from the end dot (`.lpt:last-of-type`) and the arrow nudge. Classes are put on the card and
  taken off again after the animations; reduced motion plays nothing. No server or database part.
- Still sample data (labeled in the UI): Channels block on Today (Lifecycle), Reporting (Klaviyo), Loops, the metric
  page splits. No UI yet to pick the Top 3 (Claude can via MCP).
- Wrap-up and usage record (schema v6): `activity_log` is an append-only record of everything
  (task/subtask/test created, completed, reopened, deleted; comments; Top 3 changes; syncs; wrap-ups;
  rollovers) with the actor (`ui` = the page, `claude` = the MCP server, `system`). Every `_log(...)`
  call sits inside the same transaction as the change it records. `sessions` holds when the app was
  Edits (0.49): field changes go through `_log_changes(c, kind, entity_type, entity_id, title, {field: [before, after]})`,
  worked out by `_changes(old_row, new_row, fields)` after the UPDATE, so only real changes are logged. Kinds:
  `task_edited` (`TASK_EDIT`; status, campaign and owners keep their own kinds), `task_rescheduled` (a due date moved
  from one date to another, `days`; setting or clearing one is an edit), `subtask_edited`, `test_edited`,
  `campaign_edited`, `calendar_item_edited`, `subtasks_reordered`, `items_reordered` / `groups_reordered` (group rows
  have entity_type `group`, no id, title = the project, or task|test for the group order; detail `of`). Rows merge:
  the same kind on the same thing by the same actor within `EDIT_BURST` (2 min of its `until`) updates that row,
  keeping each field's first value; a field back where it began drops out and an emptied row is deleted. Long text
  (`LOG_LENGTH_ONLY`) is logged as its length, other text cut to 120 chars. Single events: `group_created` (in
  `_ensure_group`), `group_renamed`, `group_deleted`, `workstream_renamed`, `comment_deleted`, `calendar_item_added` /
  `_deleted` (detail `type`). A task dragged into another group logs `task_edited` project.
  Page events (schema v19, 0.50): `ui_events` (at, day, kind, view, detail JSON, person_id NULL) holds what never
  reaches the server otherwise. `web/track.js` (injected after focus.js, no visible change) queues and POSTs batches
  (`/api/ui-events`, every 10 s, on hide, keepalive on pagehide); `db.log_ui_events` checks each against `UI_EVENTS`
  (kind -> detail keys: slug / text / int; all or nothing; `ago_ms` dates it back) and `list_ui_events` reads them
  (API `GET /api/ui-events`, MCP `get_ui_events`). Kinds: `view` (seconds on screen while visible, focused and touched
  in the last 10 min; `viewOf` drops ids: projects, test, campaign/tasks, reporting/ai), `board` (diffs of the
  mockup's `P` / `pMode` after each `renderToolbar`, per board context; campaign boards via `CMP_SCOPE`), `search`
  (Ctrl K: query, picked task|test|note|campaign|report|page|none, results), `open` (wraps `openThread` / `cpOpen`),
  `undo` (`#toast .tundo`, quoted titles cut), `action` (capture clicks on `.nb-tb [data-mark|turn|...]`, `#v-notebook
  [data-act]`, `#v-weekly [data-gu]`, `[data-cardact]`, `#v-admin [data-adm]`; notebook.js `slashRun` calls
  `window.track('action', {area: 'slash'})`). Today is only counted as a view. test_web.py checks the hooks exist.
- Usage page (0.51, Admin › Usage, `#admin/usage`): `db.usage_report(week_start)` (API `GET /api/usage?week=`, MCP
  `get_usage_report`) computes one Monday-Sunday week from `focus_sessions` / `focus_events` (tags as copied at the
  start; channel time split evenly; `heat` 7 x 24 seconds spread over each session's wall-clock span; 12-week `trend`;
  `habits`), `activity_log` (work: created / completed vs last week, `*_edited` fields, `task_rescheduled` = slipping,
  ui vs claude) and `sessions` + `ui_events` (app: active time, pages, searches and `missed` queries, board, opens,
  undo, actions). Admin has sub-pages now: each is a `.adm-page[data-page]` in `#v-admin`; admin.js `onRoute` shows the
  one in the address (`#admin` -> usage), fires `admin:page`, and `__admin.route()` lets a later script re-route.
  `web/usage.js` + `usage.css` (classes `us-`, injected after admin.js) add the usage page: Today's `.score .sc` cards,
  HTML bars (`bars`, `trend`), the heatmap (`heat`), one neutral ink (loops share one colour, orange is for actions).
  0.52: `db.log_time(task_id, minutes, ended_at)` (API `POST /api/focus/log`, MCP `log_time`) saves a finished
  session with source `manual`, outcome `logged` (1-720 min, up to 60 days back, never future); usage_report counts it
  as focus but `habits` averages only timed sessions (`timed`, `manual_sessions`, `manual_seconds`) and returns
  `releases` (dated ones in the 12 weeks, with `week_start`). focus.js puts a `.fo-log` clock button beside play and
  opens `lp` (a fixed form, re-anchored by `logPlace` after each board redraw and on scroll). `db.release_impact(version,
  days=14)` (API `GET /api/usage/release`, MCP `get_release_impact`): per-day figures for the days before a release
  against the days from its date (to today), `IMPACT_FIGURES` (label, better up/down/None) plus top `page:` minutes and
  `action:` buttons; a figure whose record began after the before window opened has before None; `overlaps` lists
  other releases in the windows. usage.js `loadImpact` / `drawImpact` (`.us-impact`, picker `data-us-rel`); the dots
  over the trend (`.us-rm`, `data-us="rel"`) pick a release.
  open and active (page pings once a minute while you are using it; a reload within 30 minutes
  continues the session). `wrapups` has the note and `finished_at` (set the first time only).
  `daily_plans` has kind `plan` (tomorrow's Top 3 chosen at wrap-up) and kind `snapshot` (who was in a
  day's Top 3 when it closed; done/not done is derived from the tasks, so finishing at 6 pm counts).
  `rollover()` runs once per day on first use: closes out the last used day, drops finished items
  from the Top 3, applies the plan, otherwise unfinished Top 3 items carry over. Perfect Top 3 day =
  done >= min(3, planned). `usage_stats()` computes everything from the record, so history never
  changes. The wrap-up prompt time is the `wrapup_time` setting (default 17:00).
- Tests can simulate other days: set `db.CLOCK` to a function returning a datetime (see test_wrapup.py).
  Never call `datetime.now()` / `date.today()` in db.py; use `_nowdt()`.
- `web/wrapup.js` + `wrapup.css` (injected by build_web.py after live.js): the Wrap up screen, the
  shared Top 3 picker (inline, no modal), the gentle prompt, last night's note and "Choose your top 3"
  on Today. live.js pings sessions and dispatches `live:ready` / `live:render` events it listens to.
- The weekly report (schema v14, the email removed in 0.41): each week (keyed by its Monday) has a report window that
  closes at the weekly cutoff, settings `weekly_day` (Mon..Sun) / `weekly_time` (HH:MM), default Fri 08:00
  (`set_weekly_schedule`). Its period runs from the previous report's `period_end` (else Monday 00:00) to the cutoff, so
  a change of day never skips or double counts; once a week's window is fixed it stays (a later change of day applies
  next week). `run_weekly_if_due()` (never raises) fixes the latest due week's window (row `period_start` / `period_end`,
  `generated_at`, `generated_by='schedule'`, logged `weekly_generated`); it runs every 60 s in api.py's thread and inside
  `weekly_status()` (also in the bootstrap as `weekly`), so a laptop that was off catches up on first open. `weekly_since`
  (set by the v14 upgrade) stops it fixing cutoffs from before the feature. `week_facts(ws, start, end)` takes exact
  timestamps (end excluded); without them it is Mon-Sun. `mark_weekly_exported(ws, how pdf|print)` stamps `drafted_at`
  (first time only, logged `weekly_exported`): exporting the Growth Update PDF stops the reminders. `weekly_status()` picks
  the week the page shows: the latest due report until it's exported (and for the rest of that day), then next week's.
  `ready` = due and not exported: wrapup.js nudges on Today (dismissable per day) and on the Wrap up screen. Nothing is
  ever sent. The old email columns (`summary`, `priorities`, `options`, `edited_at`) stay in `weekly_updates` unused.
  API `/api/weekly/status|schedule|facts`; MCP `get_weekly_status`, `get_weekly_schedule`, `set_weekly_schedule`,
  `get_week_facts`.
- Growth Update (schema v16): the Weekly update page as Jack shows it to Chad. `db.growth_update(ws)` (API `GET /api/growth`,
  MCP `get_growth_update`) returns, for the week the page is on (`weekly_status().week`) or any listed week: `weeks` (this
  one + up to 12 earlier rows, labelled with the days their report covers, `_growth_label`), `label`, `schedule`,
  `exported_at`, `person` (whoever owns the most work), `cards` (two rows, `GROWTH_CARDS` / `GROWTH_CARDS_2`: last 7 days
  to each metric's own newest day vs the 7 before, a percent change for every card, `series` / `prior_series` from
  `kpi_bars`; a past week ends on its last day), `projects` (total / done / done in the period), `tests` (running + closed
  in the period, day N of M), `log` (finished tasks by day, `revenue` = revenue_linked), and the two editor parts:
  `headlines` / `plan` (what Jack wrote, TipTap JSON cleaned by `notedoc.clean_doc`; None = untouched) beside
  `auto_headlines` / `auto_plan` (the page's own pick, written as markdown then `markdown_to_doc`). Headlines are scored by
  `HEADLINE_WEIGHTS` (revenue tasks per project, a test closed or started, the biggest week-over-week moves, capped; top
  `HEADLINE_MAX`), a first guess meant to be tuned. The plan is open tasks due in the 7 days from today (a past week: from
  its cutoff) by project, Top 3 tasks with no date, and tests ending. `db.save_growth(ws, headlines, plan, projects_shown,
  headlines_md=, plan_md=, reset=)` (API `PUT /api/growth`, MCP `save_growth_update` with markdown) stores them in
  `weekly_updates.headlines_doc` / `plan_doc` / `projects_shown` (+ `growth_edited_at`), only what is passed. Logged
  `growth_edited` at most once per week per actor per 30 min. v16 also adds the `organic_key_events` metric (no feed yet,
  so its card says No data yet).
  Front end: `web/growth.js` (ES module, imports TipTap like notebook.js) + `growth.css` (classes `gu-`), injected last by
  build_web.py; it fills the mockup's empty `#v-weekly`. Cards and test rows reuse Today's classes (`.score .sc .sc-l
  .sc-v .sc-d .dl .flow`, `.live .lt .lt-n .lt-p .lt-m`; test_web.py checks they exist). Editors save 0.8 s after typing
  (PUT, keepalive on unload); Refresh puts the page's pick back (asks first if you edited). Projects are brick towers, one
  brick per task (earlier / this week on top / to do); the picker saves `projects_shown`. The clock button sets the cutoff
  (PUT `/api/weekly/schedule`). It re-pulls every 60 s and on focus and only swaps an editor's text when you haven't
  edited it and aren't in it. `window.__growth`.
  PDF: Export PDF calls `GET /api/growth/pdf?week_start=` -> `app/pdfexport.py` (no SQL) runs Edge (else Chrome;
  `DASHBOARD_BROWSER` overrides) headless with a throwaway profile, `--window-size=1280,2400`, `--print-to-pdf` of
  `web/print.html?week=` and returns one tall page (file name `pdfexport.filename`: "Growth Update – Jack – Oct 19–23.pdf"),
  then marks the week exported. api.py runs `threaded=True` because Edge loads the server's own page meanwhile.
  `web/print.html` is generated by build_web.py (`build_print`, gitignored): the mockup's `<style>` and icon sprite,
  growth.css, a starting `@page` of 1280px and growth.js, none of the app's other scripts (no session pings, no
  rollover). There growth.js runs in print mode (`body.gu-print`): one week from `?week=`, editors read-only, no
  controls, the wide layout pinned (`.gu-print` rules), and once fonts and drawing settle it sets `@page{size:1280px
  <height>px}` so the PDF is a single page. If the server can't make the PDF (503 with `fallback: print`), the page opens
  `print.html?week=..&dialog=1`, which calls `window.print()` and on `afterprint` POSTs `/api/growth/<ws>/exported`
  (how=print). MCP `export_growth_pdf(week_start, folder)` saves the same PDF (default ~/Downloads); it needs the app
  running.
- Schema v7: `tasks.position` / `tests.position` hold the manual order (drag to reorder); lists come back
  in that order. `db.reorder_items(kind, project, ids)` orders one group (and moves any listed item in
  from another group), `db.reorder_subtasks`, and `set_groups` orders the groups. The loop rule is no
  longer a database CHECK (the app validates `LOOPS`, so adding a loop needs no upgrade); OL1 "Other" is
  the catch-all loop and is left off the Loops reporting page. The channel list has "Other" too.
  `init_db()` copies an existing database to `data/backups/` before any upgrade.
- Backups (`data/backups/`, local only): `db.backup(kind=)` writes to a temp name, runs integrity_check,
  switches the copy to journal_mode DELETE (one self-contained file), then renames it into place.
  Kinds and how many are kept (`BACKUP_KINDS`): `daily-YYYYMMDD.db` 14, `dashboard-YYYYMMDD-HHMMSS.db`
  (pre-upgrade) 10, `manual-...` (API `/api/backup`, MCP `backup_db`) 10. `rollover()` calls
  `daily_backup()` first, so the day's copy is taken before anything changes; it never raises, skips
  below 1 GB free, writes problems to stderr (logs/server.log), tries once per process per day, and
  prunes only after a good copy. `prune_backups()` deletes only exact pattern matches. Every backup also
  mirrors `data/uploads/` into `data/backups/uploads/` (`backup_uploads`: copies new files only, checks each against
  its hash name, never deletes from the mirror). Restore = stop the app, copy a backup over `data/dashboard.db`
  (delete any `-wal`/`-shm` beside it), copy `data/backups/uploads/*` into `data/uploads/`, start again.
- `web/reorder.js` + `reorder.css` (injected after wrapup.js): grips on task/subtask/test rows and group
  headers, pointer + keyboard dragging in Project view (no sort/filter). It only rearranges TASKS / TESTS /
  SUBS / GROUPS / TG; live.js (`orderNow` / `syncOrder`) notices and saves the new order.
- Subtasks live in their own `subtasks` table (title, status, priority, owner, due_date, position;
  comments allowed) and never appear in Top 3, counts, the weekly update or the calendar. Deleting
  a task deletes its subtasks and their comments. UI ids are 'K<task>.s<id>'.
- Ids: tasks 'K<id>', tests 'T-<id>', events 'E<id>' in the UI; new rows keep their local id for
  the session. Owner is plain text on the server, initials in the UI.

- Campaigns (schema v8, e.g. BFCM): a `campaigns` row (name, status Planning/Open/Closed, objective,
  success_metric, target, why, start/end dates, `ready_by`, `workstreams` JSON list, notes, `close_note`,
  `opened_at` stamped the first time only, `closed_at` cleared on reopen) plus a tag, nothing copied:
  `tasks.campaign_id` / `tasks.workstream` and `calendar_items.campaign_id` (a calendar item with a campaign
  is a key date / milestone). No loop, no tests, no sends. Status moves only through
  `open_campaign` / `close_campaign(note)` / `reopen_campaign` (closing with open tasks is allowed, `health.open`
  says how many). `get_campaign` / `list_campaigns` return a `health` summary (done/overdue/no owner/no date/
  after ready_by/no revenue link, per-workstream progress, milestones, next milestone). A workstream a task names
  is added to its campaign's list; leaving a campaign or moving to another clears the workstream; dropping a
  workstream clears it on its tasks. Deleting a campaign untags its tasks and deletes its key dates and comments.
  Workstream leads (schema v22, 0.64): `campaign_leads` (campaign_id, workstream, person_id; one row per workstream) names who leads
  each workstream. A campaign returns `leads` {workstream: person id} (only workstreams still on its list) and each
  `health.workstreams` row a `lead`. `db.set_workstream_lead(campaign_id, workstream, person)` (API `POST
  /api/campaigns/<id>/workstreams/lead` {workstream, person}, MCP `set_workstream_lead`; person = id or name, None clears; an
  archived person can't be picked, but one who already leads stays) is logged `workstream_lead_set`. `rename_workstream` moves the
  row, dropping a workstream from the list and deleting the campaign delete it, and `delete_person` is refused while someone leads a
  workstream unless `unassign` (which clears those leads: `leads_cleared`). UI: campaigns.js `leadHTML(w)` puts the lead's initials
  (a dashed person, hover only, when empty) in each Workstreams row, opening the mockup's own `.dBtn` / `.dpop.tpop` menu of the people list.
  Campaign snapshot (0.65, the data for the shareable export): `db.campaign_snapshot(campaign_id, include_notes=True)` (API `GET
  /api/campaigns/<id>/snapshot?notes=0|1`; no MCP tool, the export tool comes with the export) returns one campaign as its page shows
  it, in the shapes the page loads: `bootstrap` (every key `get_bootstrap` has, scoped or emptied: only this campaign's tasks with your own
  Top 3 left off, their subtasks / comments / links / files, the people on it with `assigned` counted here, its project group; tests,
  feeds, weekly, wrapup, settings and the Notebook emptied), `calendar` (`get_calendar(campaign_id=)`), `notebook` / `notes` / `backlinks`
  (its Notes tab: pages only, no boards (`summary.boards_left_out`), no Trash), `comments` (the Decisions log), `files` (stored files it
  points at: name, mime, size, original_name; bytes stay on disk) and `summary` (counts for a confirm dialog). `include_notes=False`
  drops the Notes tab, its pages' pictures and the Decisions log. It reads only (no rollover, no weekly build, no group rows made), and it
  builds from a fixed list of parts, so data added to the app later stays out until it is added there; test_snapshot.py fails when
  `get_bootstrap` gains a key (decide: scoped or emptied) and when any text from another campaign, the Notebook or the wrap-up gets in.
  A link in a campaign page to a Notebook page keeps its link text (the export can't open that page).
  The campaign file (0.67, no button yet): `app/snapshot.build(campaign_id, include_notes=True)` -> `{filename, html (bytes), summary,
  warnings}`: ONE .html that is the app's own campaign page running on embedded data. `build_web.build_snapshot` makes the template
  `web/snapshot.html` (gitignored; the mockup + `live.css campaigns.css notebook.css snapshot.css` + `snapshot.js live.js campaigns.js
  notebook.js`, nothing else; two placeholders: `<!--SNAPSHOT-DATA-->`, `<!--SNAPSHOT-TEST-->`); snapshot.py puts every style and script
  inline (`</script` and `<!--` escaped), the data in `<script type="application/json" id="snap-data">` (`<` escaped) and each stored file
  as base64 in `id="snap-files"` (`FILE_CAP` 25 MB: a file that doesn't fit becomes a link-less row "Too large to include", with a
  warning), notebook.js as a module whose TipTap imports go through an import map of `data:` URLs (`./vendor/tiptap/x.js` -> `tt/x.js`;
  a module with a path to a sibling can't load from a file on disk), and a Content-Security-Policy meta (`default-src 'none'`,
  `connect-src 'none'`, scripts inline or data:, images blob:/data:), so the file can't reach a network. `web/snapshot.js` runs first: it
  replaces `window.fetch` (GET answered from the data; any write answered 405 and pushed to `__blocked`; unknown reads to `__unhandled`),
  keeps the day the file was made (`SNAPSHOT.today`; live.js uses it for `realNow` / `TODAY`), turns `/api/files/<name>` in images and
  links into blob URLs (a MutationObserver), prefixes localStorage keys per snapshot (memory when storage is refused), keeps the page on
  `#campaigns/<id>`, shows the "As of <time>" chip in `#gbar`, and is DEFAULT-DENY: capture listeners on window stop every click,
  key, input, drop, paste and submit unless the nearest interactive element matches `ALLOW` (or sits in `ALLOW_IN`: the notes editor) or the
  field is `#tbSearch`; also F2 / Delete / Backspace / Ctrl+K,D,/,Up,Down. The app's scripts carry small `window.SNAPSHOT` switches (live.js:
  no ping, pull, push timer; notebook.js: editor `editable: false`, title readonly). `web/snapshot.css` hides what would do nothing
  (search, Next action, the campaign switcher's menu, Add / Edit / Delete, composers, New page ...) and `INERT` controls (`.tt .ed .stp
  [data-km]`) lose their tab stop. Search and Next action are not in the file (Ctrl K would reach pages that aren't there).
  Export (0.68): the campaign toolbar's Export button (`data-act="export"`, campaigns.js `C.exp`, state tied to its campaign so it stays
  up across tabs; `exportHTML` / `exportCount` / `exportGo`) opens a panel above the tab: counts (tasks, comments, attachments, pages,
  files), the file's size, a "Leave out Notes" checkbox (re-counts) and Export, which fetches the file and saves it through an anchor
  (`Campaign exported.`). Server: `snapshot.summary(id, include_notes)` (API `GET /api/campaigns/<id>/snapshot/summary?notes=`: builds
  the file to count it, nothing written) and `snapshot.export(id, include_notes)` = build + `db.log_campaign_export` (activity
  `campaign_exported`: notes, bytes, tasks, pages, files), used by API `GET /api/campaigns/<id>/snapshot.html?notes=` (a download named
  "<campaign> – Snapshot – <date time>.html") and MCP `export_campaign_html(campaign_id, folder=~/Downloads, include_notes=True)`
  (writes the file, never over an existing one: " (2)"; no running app needed). The file itself hides the button and panel.
  To let a new control work in the file: add it to `ALLOW`; to take a dead one away: `snapshot.css`. `app/test_snapshot_page.py` is the
  guard: it builds a file (`selftest=True` adds `web/snapshot-test.js`, never in a real file), opens it in headless Edge and walks
  Overview / Tasks (table, board, timeline, filter, search, drawer) / Notes, lists every visible control the guard would ignore
  (`dead`, must be empty), then clicks everything in 5 views (about 1,400 clicks; no data may change, no write attempted), and repeats
  with storage refused. test_web.py checks the template and the switches. Not covered: Firefox / Safari, popups from a sandboxed host.
  Pictures and PDFs (0.69): snapshot.js turns `/api/files/<name>` into blob URLs and remembers each one's file (`BY_URL`); a click on a picture
  (an attachment thumbnail or an image in a note) opens `.snap-lb` over the page (Esc closes it, before the drawer behind it), a PDF opens
  with `window.open` in a new tab, or downloads when no tab is allowed. `app/test_snapshot_links.py` checks this with REAL mouse and key events in
  headless Edge over the DevTools protocol (`app/cdp_client.py`, stdlib only; --dump-dom runs can't make a trusted click or see a new tab).
  `snapshot.build(..., dry=True)` is the quick count (no stored file read; `bytes` = file without them + 4/3 of their size, an upper bound,
  used by `summary`). `_shrink` makes a picture over `SHRINK_OVER` (300 KB) smaller when Pillow imports (longest side `SHRINK_PX` 1600, a PNG
  without transparency becomes a JPEG, kept only if 10% smaller, never fatal; `build()["shrunk"]` counts them); Pillow is optional and is NOT
  installed on the work machine, so the logic is tested with a stand-in (test_snapshot_page.py), not against the real library. docs/campaign-export.md
  is the how-to.
  Comments allow entity_type `campaign` (the v8 migration rebuilds `comments`, CHECK can't be altered).
  `get_calendar(campaign_id=)` returns just that campaign's band (kind `camp`), key dates and task dates.
  Bootstrap, today, weekly facts and export all include campaigns.
  Linked project (schema v17): `campaigns.project` (the Projects group its tasks are filed under; default = the
  campaign's name, `add_campaign(project=)`) and `project_own` (set at link time by `_claims_project`: no other campaign
  owns it and it is empty or mostly this campaign's tasks). `_apply_campaign_project` runs in add_task / update_task:
  a task joining a campaign with no project chosen takes the campaign's project (unless it already had a project of
  its own); a NEW task in an own project of a campaign that isn't Closed joins it. `update_campaign(project=)` moves the
  campaign's tasks from the old project (`_link_project`; an emptied own group is removed); renaming a campaign renames
  its own project while it still has the campaign's name; `rename_group` / `delete_group` carry campaigns along (a
  campaign left with no project links one named after it on its next task). The calendar skips the project bar of a
  campaign's own project when the campaign's band shows. UI: campaigns.js `campGroup(c)` / `ownerOf(gid)`, the Project
  field in Details (datalist of groups; saving re-pulls), a neutral `.cmp-gtag` link on the Projects group header;
  live.js `adoptTask` takes `cid` / `ws` / `g` from the server's answer when you haven't changed them meanwhile.
- `web/campaigns.js` + `campaigns.css` (injected last by build_web.py; classes all start `cmp-`): the Campaigns
  page (Overview, Tasks, Notes). The Tasks tab IS the Projects board: campaigns.js moves the real Projects
  toolbar/table (`#ptb`, `#ptable`, `#pboard`, `#pgantt`) into the tab and scopes it with `window.CMP_SCOPE`
  (wrappers around visibleTasks / groupsFor / visCols / renderTable / renderToolbar / addTask / cpBody /
  renderGantt; groups are the campaign's workstreams by default), then moves it all back and restores Projects'
  own filters when you leave. Keep those mockup function and element names stable (test_web.py checks them).
  Dragging uses reorder.js unchanged: in the campaign view it asks `window.RD_WS` (from campaigns.js) which workstream a task
  is in and saves a new workstream order on the campaign; "No workstream" is fixed last and renaming it turns it into a real one.
  The section tabs sit on their own row (`.cmp-tabs`) under the toolbar. Overview is laid out like Today (`.cmp-ovg`, a 340px
  side column) from Today's own classes (`.score .sc .sc-l .sc-v`, `.live .live-h .lt .lt-m .lt-p`): At A Glance (task
  completion, finished in the last 14 days, due in the next 7, each with a day-bar chart), then a calendar of whole weeks
  (`calendarHTML` / `calRange`, max 12, arrows move 4 weeks; key dates = `keyDates()`: Ready by + the campaign's calendar
  items, white chips; open tasks on their due day; finished tasks as dots on their `dd` day; every item has a hover `.cmp-tip`),
  Details (objective lives here) and Delete; down the right Key dates (add / edit / remove = the campaign's calendar items),
  Workstreams and In progress. Orange there only marks a task due tomorrow or sooner (`soon()`).
  Calendar (0.60): single-day chips (`.cmp-ev`, task chips end in the owner's initials `ownChip`), and key dates with
  `end > start` drawn by `calendarHTML` as one bar per week row (`.cmp-rg`, lanes packed per week, hung in a `.cmp-lane`
  spacer in the first cell it covers, `pv` / `nx` = continues over the week's edge). `+N more` and the day number open
  `dayPanel` (`C.dayOpen`, an in-cell `.cmp-pop`: owner, then workstream; survives redraws, Esc / outside click closes).
  Anything with `data-task` jumps to the board: `jumpTo` sets `#campaigns/<id>/tasks/<task id>` (`parseHash` -> `C.focusTask`),
  `draw` calls `revealTask` once the board is mounted, which opens the task's group (`gSet`), turns off Hide completed,
  clears filters and the Timeline view only if the row isn't showing, then scrolls and flashes `.cmp-hl`. `data-km` edits a
  key date; the Key dates form has an optional last day (`end_date`; no server change, calendar items always had one).
  Colour (schema v20, 0.61): `calendar_items.color` is a name from `db.CAL_COLORS` (blue teal green violet rose yellow grey; NULL = white,
  no orange: that is for actions), checked by `_check_color` (empty clears it), carried by `add_/update_calendar_item`, `get_calendar`,
  health.milestones, API `color` and MCP `color`. campaigns.js `COLORS` / `cc()` / `swatchesHTML` draw the picker (`.cmp-sw`, in the
  key date form and edit row) and the classes `cmp-c cmp-c-<name>` set `--kc` / `--kt` (fill, text); `paintEvents` wraps
  `renderCalendar` to colour the main Calendar page's event pills from `EVENTS[].col` (live.js `mkEvent`, read-only, not in `FE`).
  Plus a campaign tag on task rows / Today's Top 3 / a Today strip.
  Tasks live in the board's TASKS global with `cid` / `ws` (tracked in live.js `FT`, so edits save like any
  task field); campaign details, key dates and notes go straight to the API, then `settle()` + `pull(true)`.
  The weekly update has a Campaigns section (`weekly.build`).

- Attached links (schema v9): `attachments` (entity_type task/subtask/test/campaign, `kind` = 'link', title, url, note,
  created_at; no CHECKs so file uploads can be added later without a rebuild). `db.add_attachment` accepts http(s) only
  (a bare address gets https://; `javascript:`, `data:`, `file:` are refused) and defaults the title to the site name.
  Logged as `attachment_added` / `attachment_removed`; deleting the task / subtask / test / campaign deletes its links.
  Tasks carry `attachment_count`; bootstrap has `attachments` grouped like comments; export includes the table. API
  `/api/<entity>s/<id>/attachments` + `DELETE /api/attachments/<id>`; MCP `add_attachment` / `list_attachments` /
  `delete_attachment`. UI: a Links section at the top of the comment drawer (mockup `renderThread` / `postLink`, items in
  `x.at`) and a link count on the row's comment cell. live.js `mkAt` / `withAts` / `syncAttachments`: new links save
  at once, removals wait out the 7 s Undo like row deletes. `week_facts` adds `attachments` to `completed_tasks` and
  `closed_tests`.
  File attachments (0.63): `db.add_file_attachment(entity_type, id, data, filename, title, note)` (API: the same POST as a multipart
  form, field `file`; MCP `add_file_attachment(path)`) keeps a PNG / JPG / GIF / WebP / PDF (10 MB) through `save_upload(pdf=True)`
  (Notebook uploads never take a PDF), attachment `kind` 'file', url `/api/files/<name>`, note "PNG · 183 KB" unless given. A PDF is
  served under its original name. `_file_uses` makes `prune_files` and `list_files.used` count attachments as well as notes, so a
  screenshot on a task is never pruned. The drawer (mockup `lkRow` / `attachFiles`: paperclip, drop, paste; heading "Attachments")
  calls live.js `window.liveAttachFile(x, file)`, which waits for the row to exist, POSTs the form and adds the answer to `x.at`;
  `mkAt` carries `k` (link | note | file) and the mockup's `safeHref` also allows `/api/files/<hash>.<ext>`.
- Completion moment (mockup, all project boards): `P.hideDone` (default true, Filter popover "Hide completed", saved per
  campaign board in campaigns.js `pstate`) drops Completed tasks from `visibleTasks()`. Marking a task Completed in `setStatus`
  puts it in `LINGER` for `FW_HOLD`+`FW_LEAVE` ms (warm tint, `FW` canvas sparks anchored on the status pill / card, then
  fade and fold, `settleLinger` re-renders). `CELEBRATED` = first completion this session only; subtasks fold quietly.
  Group counters (`cntHTML`) count OPEN tasks from `scopeTasks()` (RAW, ignores filters); zero shows a check. Reduced motion skips sparks.
- AI search report (`#reporting/ai`; the mockup's `aiBodyHTML` / `aiDraw` / `aiModel`): outcome overlay chart
  (AI referral sessions, trial starts, paid signups, trial-start rate, every line indexed to the first week = 100),
  proxy signals (crawler activity, GSC AI impressions, Bing AI citations), blended GSC + Bing pages table, crawler by bot,
  and a predictiveness matrix of small scatter plots. Bing only exports citations (not impressions/clicks) and the GSC AI
  report starts 2026-05-18, so both are short histories; verdicts say "Not enough data" under 8 weeks of change.
  `db.ai_predictiveness()` (API `/api/ai/predictiveness`, MCP `get_ai_predictiveness`) is the single source of the
  statistics: Pearson r of week-over-week % changes on complete Mon-Sun weeks, best lead of 0-3 weeks, direction
  agreement, verdict (tracks needs r >= 0.5 and t >= 2.5; < 8 weeks = not_enough; < 20 = early read). The mockup has
  a JS port (`aiCompute`) used only for its labeled sample data; keep the two in step. New KPI keys:
  `ai_referral_sessions`, `ai_key_events` (the chart and matrix use these two; `ai_trial_starts`, `ai_paid_signups`,
  `ai_trial_rate` are defined but no longer shown). `db.ai_revenue_link()` (`/api/ai/revenue-link`, MCP `get_ai_revenue_link`)
  relates AI sessions to overall revenue (`sales_usd`), revenue 0-3 weeks later, with `usd_per_10pct`; JS port `aiRevLink`. Breakdown col type `intn`
  = blank allowed, shown as a dash (a page one source never reported is not zero). live.js `setAi()` sets
  `window.AI_LIVE` / `AI_PAGES` / `AI_BOTS` once there are 2+ weeks of AI sessions; until then the page shows sample.

- People and owners (schema v10): `people` (name, initials, role, `active`) is the list owners are picked from and
  `task_owners` (entity_type task/subtask/test, entity_id, person_id, `position`) assigns one or more people to a
  row; position 0 is the primary owner. The old `owner` text column stays and mirrors the primary owner's name
  (so `no_owner`, older callers and exports keep working): never write it directly. Tasks, subtasks and tests
  return `owners: [{id, name, initials, active}]` (via an `owners_json` subselect in TASK_SELECT / SUBTASK_SELECT /
  TEST_SELECT; a raw `SELECT *` that goes through `_task_out` / `_test_out` must use `TASK_STAR` / `TEST_STAR`).
  Writes take `owners=[ids or names]` (a new name creates a person, an archived name restores one) or the old
  single `owner` string (replaces the owner set). Removing someone is archive by default (`archive_person`, they
  stay on old work, greyed, and leave the pickers); `delete_person` is refused while they own anything unless
  `unassign=True`. Filters (`list_tasks` / `list_tests` `owner=`) match ANY owner by name or person id. Changes are
  logged as `owner_added` / `owner_removed` / `person_added|renamed|archived|restored|deleted`. API `/api/people`
  (+ `/archive`, `/restore`, `DELETE ?unassign=1`) and `PUT /api/<task|subtask|test>s/<id>/owners`; MCP
  `list_people`, `add_person`, `update_person`, `archive_person`, `restore_person`, `delete_person`, `set_owners`.
  `get_bootstrap` and export include `people` / `task_owners`. UI: the mockup keeps `PEOPLE = [initials, "Name (Role)", id]`
  (+ `PEOPLE_OFF` for archived) and per row `x.owns` (initials, first = primary) with `x.own` mirroring the primary;
  always change owners with `setOwns(x, list)` and read them with `ownsOf(x)`. The Owner cell shows stacked avatars
  (`avatars(x)`), the picker is multi-select with "Add a person" and "Manage people" (`openPeople`), filters match any
  owner and Group by Owner lists a task under each of its owners. live.js tracks `owns` (sends person ids), loads
  `PEOPLE` from the bootstrap (`setPeople`) and exposes `window.livePeople` for the people dialog.

- Notebook front end: `web/notebook.js` + `notebook.css` (classes `nb-`), injected last by build_web.py as
  `<script type="module">`. It imports TipTap 2 from `web/vendor/tiptap/index.js`: a local copy (64 flat ES module files,
  one version per package, MANIFEST.txt lists source URL + sha256) made by `tools/vendor_tiptap.py` from jsDelivr's +esm
  builds. Re-run that script to update it (it keeps the pinned version unless you pass one); never edit the vendored files.
  api.py maps .js to text/javascript (Windows can say text/plain, which browsers refuse for modules) and lets `/vendor/`
  be cached with revalidation (everything else stays no-store). notebook.js adds the nav link and `#v-notebook`
  (`#notebook/<id>`), a page tree (folders, sub-pages, Favorites, New page / New folder), and the page: icon, title,
  editor, selection toolbar (Turn into, B I U S code sup sub, link, text colour + highlight, font, alignment; Alt+F10
  focuses it), page menu (font Default/Serif/Mono, Small text, Full width, Copy as Markdown, Duplicate, Trash with Undo).
  It defines the custom nodes notedoc.py writes (callout, preformatted, embed, noteLink, image caption) plus an `indent`
  attribute (Tab / Shift-Tab). Notes are NOT in live.js's globals or diff loop: each is fetched on open, saved 0.8 s
  after typing stops (max 5 s) with PATCH + base_version, and a 409 shows "Show the other version / Keep mine". It
  re-pulls the tree every 20 s and on focus, and reloads the open note only when nothing is unsaved and you aren't in it.
  `window.__notebook` exposes state for debugging.
  Block editing (Phase 3): `BLOCKS` / `blockKind` / `turnChain` / `turnInto` are the one definition of block types, shared
  by the toolbar, the `/` menu and the block handle. The `/` menu is TipTap's Suggestion plugin (`SlashCommands`, list in
  `SLASH`, `slashFilter` / `slashRun`, popup `slash`; Esc closes it and leaves the "/" as text). Paragraphs and headings
  carry `indent` (0-8, Tab / Shift-Tab, commands `indent` / `outdent`) and `spacing` (tight | loose, `setSpacing`);
  notedoc.py keeps both and markdown ignores them. The block handle (`bh`, + and ⋮⋮ in the left margin, hidden under
  820px) targets the innermost list item, else the top-level block (`blockFromPos`); drag moves a block among its own
  siblings (pointer events, `.nb-drop` line), click opens Turn into / Duplicate / Move up / Move down / Delete, and
  + adds a block below and types "/". `blockOps` does the work; shortcuts: Ctrl+D duplicate, Ctrl+Shift+Up/Down move,
  Ctrl+/ block menu.
  Tree (Phase 4): each row has "…" (also right-click, Shift+F10): pages get Rename, Favorites, Add a page inside,
  Duplicate, Move to…, Move to Trash; folders get Rename, New page here, New folder inside, Move to…, Delete folder
  (inline confirm; its pages go to the Trash). Rename is in place (F2 or double-click; `NB.renaming`), and renaming the
  open page goes through the normal title autosave. `mv` is the searchable Move to… picker (also in the page menu).
  `td` drags rows in the Pages tree with pointer events: a page onto a folder goes in, onto a page's middle becomes its
  sub-page, near a row's top/bottom edge lands above/below; folders go into or beside folders; the "Pages" heading
  means top level. Moves call `moveNoteTo` / `moveFolderTo` (positions counted among the new siblings, without the
  moved item) and then reload the tree. `trash` is the Trash panel (restore, delete forever, Empty Trash, each with an
  inline confirm). `trashNote()` is the one trash path (row menu and page menu, Undo toast). The tree refresh skips
  while renaming, dragging or a row menu is open.
  Ctrl K: `hookSearch()` wraps the mockup's `searchIndex` (adds "Notebook" and every page title, type `Note`, found
  instantly) and `searchRender` (then asks `/api/notes/search` for words inside notes and appends an "In notes" group
  with highlighted snippets). The tree loads on start so search works from any page. test_web.py checks those mockup
  functions still exist.
  Page links (Phase 5): `PageLinks` runs two Suggestion plugins (own PluginKeys): `[[` anywhere (spaces allowed;
  typing `]]` after an exact title links it at once) and `@` after a space or line start. Both open the `links` popup
  (`suggestPopup`, the same helper as the `/` menu): pages matching the query (recently edited first when empty) and
  "New sub-page" (`newSubpage`, which creates the page under the open one and links it in place). `/page` makes a
  sub-page, links it and opens it; `/link` types `[[`. noteLink has a node view (`paintLink`, `LINK_VIEWS`): it shows
  the page's current title and icon, repaints on every tree draw, and a trashed or deleted page shows struck through
  with its last known title (`KNOWN_TITLES`); clicking it says so. Saves write current titles into link attrs
  (`freshLinkTitles`). Under each page `.nb-refs` lists Sub-pages not already linked in the text and "Linked from"
  (collapsible, remembered), from `backlinks[].context`. db: `_note_backlinks` adds `context` (notedoc.link_context:
  the linking block's text with the link in « », trimmed to ~160 chars, quoted with this page's current title);
  `get_note(markdown=True)` renders links with current titles (notedoc.retitle).
  Images and embeds (Phase 6, schema v12): `files` table + bytes in `data/uploads/<sha256>.<ext>` (same content stored
  once). `db.save_upload` takes the type from the bytes (PNG/JPG/GIF/WebP only; SVG refused, it can carry scripts),
  max 10 MB (`UPLOAD_MAX`; Flask MAX_CONTENT_LENGTH answers 413). `file_path` only serves names matching
  `FILE_NAME`; `GET /api/files/<name>` sends nosniff and is cached for good (names never change meaning).
  `prune_files(min_age_days=7)` deletes files no note uses (Trash counts as using) and older than the grace period;
  it is never run automatically. API `POST /api/files` (multipart field `file`), `GET /api/files`,
  `POST /api/files/prune`; MCP `upload_file(path)`, `list_files`, `prune_files`. Editor: paste or drop image files
  (anywhere on the page; other files are skipped with a toast), or `/image` (upload button or a link) and `/embed`
  (`toEmbed` turns YouTube, Vimeo, Loom, Figma and Google Docs/Sheets/Slides links into their player URLs; other links
  become a link card). Image and embed blocks have node views with a caption box (`captionField`: Enter/Down
  continues below, Up selects the block). `insertBlockAt` replaces an empty line instead of splitting around it.
  `tt` is the table toolbar (rows, columns, header row, delete), shown while the cursor is in a table.
  Image size (0.76): image attr `width` = whole percent of the text column (10-100, notedoc `IMAGE_WIDTH_MIN/MAX` = notebook.js
  `IMG_MIN_PCT`; anything else is cleaned to null = natural size; markdown leaves it out). The `Figure` node view wraps the img in
  `.nb-fig-box` with eight `.nb-rs` handles, `IMG_HANDLES` (edges + corners, 0.77; each has an inner `<i>` that is drawn and pulses; editable
  editors only; proportions always kept: an edge moves width or height, a corner whichever moved more): pointer drag changes only the DOM, release = one
  `imgSetWidth` transaction; snaps to `IMG_SNAPS` + natural size within `IMG_PULL` px (Shift = none), each catch pulses the bar
  (`pulse`, WAAPI, skipped for reduced motion) and calls `navigator.vibrate`; double-click a bar = natural; `[` / `]` on a selected
  image = `imgStep`. renderHTML writes `data-width` + `style="width:X%"` so copy/paste keeps it.
- Campaign notes (schema v21, 0.62): `notes.campaign_id` / `note_folders.campaign_id` (NULL = the Notebook, a number = that campaign's own
  notes). Every Notebook query filters `campaign_id IS NULL` (`get_notebook`, `list_notes`, `list_note_folders`, `search_notes`,
  `empty_note_trash`, backlinks); `_scope_for` / `_sibling_notes` keep positions, moves, reorders and duplicates inside one scope
  (a page never moves between the Notebook and a campaign or to another campaign); `_save_note_body` refuses a link from the
  Notebook into a campaign (campaign pages may link their own campaign's pages and Notebook pages); `delete_campaign` deletes
  its notes and folders. `get_campaign_notebook(id)` (API `GET /api/campaigns/<id>/notebook`, MCP `get_campaign_notebook`) is
  its tree; `add_note` / `add_note_folder` / `list_notes` / `search_notes` / `reorder_*` / `empty_note_trash` take `campaign_id`.
  Front end: the Notes tab IS notebook.js's page. campaigns.js `nbEnter` moves `.nb` into `#cmp-nbhost` and calls
  `__notebook.attach(id, host)` (`NB.scope`: `base()` gives `#campaigns/<id>/notes`, every call carries the scope, `T.shared` =
  the Notebook's pages for the link picker, `hrefOf`); `nbPark` / `nbLeave` park it in `#cmp-hold` before a redraw and hand it
  back to `#v-notebook` (`detach`); `inNotes` stops campaigns.js's own click/key handlers acting on the page's `data-act`
  buttons. Opening a campaign page under `#notebook/<id>` redirects to its campaign. The old `campaigns.notes` column stays, unused.
- Notebook (schema v11): `note_folders` (nest via `parent_id`,
  `position`) and `notes` (folder_id, `parent_id` = sub-page of another note and always shares its folder, title, icon,
  cover, font default|serif|mono, small_text, full_width, favorite, `doc`, `body_text`, `version`, position,
  `trashed_at`). `doc` is the editor's TipTap/ProseMirror JSON and is the source of truth; `app/notedoc.py` (pure, no
  SQL) checks it (`clean_doc`: shape, 2 MB, depth, http(s)/mailto/`#notebook/<id>` links only, images/embeds http(s) or
  `/api/files/...`), and converts it: `doc_to_text`, `doc_to_markdown`, `markdown_to_doc` (`[[Title]]` = note link,
  `> [!NOTE]` = callout), `note_ids`. Node names are listed at the top of notedoc.py; the editor must use them.
  Every save rebuilds `note_links` (backlinks) and the `notes_fts` row (FTS5, rowid = note id). Each update bumps
  `version`; a save with an older `base_version` raises `ConflictError` (API 409 with `current`), so Claude and the
  page never overwrite each other. Trash is soft: `trash_note` takes sub-pages along, `restore_note` returns to the top
  level if the folder or parent is gone, `delete_note` only works on trashed notes, `delete_note_folder` deletes the
  folder subtree and trashes its notes. `note_edited` is logged at most once per note per actor per 30 min.
  Bootstrap has `notebook` (tree only, no bodies); export includes the three tables. API `/api/notebook`,
  `/api/note-folders` (+ `/move`, `PUT /order`), `/api/notes` (+ `/search`, `/<id>/append|move|duplicate|trash|restore|
  backlinks`, `PUT /order`, `POST /empty-trash`); MCP tools of the same names (`get_note` returns markdown).
- Boards (schema v15): `notes.kind` is `page` | `board`. A board's `doc` is a whiteboard scene
  `{type:'board', elements, files, background}` (Excalidraw's element list) checked and read by `app/boarddoc.py` (pure,
  same function names as notedoc: `clean_doc` drops deleted elements and images whose fileId isn't an upload name, clears
  links that aren't http(s)/mailto/#notebook (embeds: http(s) only), rebuilds `files` from the images; 8 MB / 20k elements;
  `doc_to_text` for search, `note_ids` + `link_context` for backlinks, `doc_to_markdown` = the outline Claude reads: frames,
  their items, "A" → "B" arrows). db.py picks the module with `_docmod(kind)`; boards refuse markdown and append. Everything
  else (tree, versions/409, trash, duplicate, search, `files.used` / `prune_files`, which find an image by its name in
  `doc`) works unchanged. `add_note(kind='board')` (API body `kind`, MCP `add_note kind`).
  Front end: `web/boards.js` + `boards.css` (classes `bd-`), imported by notebook.js `loadBoards()` the first time a board
  opens (sets `window.EXCALIDRAW_ASSET_PATH` and adds `vendor/excalidraw/index.css`). It mounts Excalidraw 0.18 (React 19)
  from `web/vendor/excalidraw/` (made by `tools/vendor_excalidraw.py` like the TipTap copy: +esm builds, one version per
  package, react and react-dom pinned to the same version, English only, Mermaid stubbed, no Xiaolai CJK font; never edit
  it). `mountBoard(host, note, hooks)` returns `{getDoc, busy, replace, focus, api, destroy}`; notebook.js keeps it in
  `NB.board` (in place of `NB.editor`): `drawBoard()` draws the bar + one-line `.bd-title`, `bodyFor` saves
  `NB.board.getDoc()`, a newer server version is swapped in with `replace` (keeps the view) when `busy()` is false.
  Images upload on arrival (`generateIdForFile` -> `/api/files`, the upload name IS the fileId, loaded from
  `/api/files/<name>`). The mouse wheel zooms toward the pointer (capture listener; a trackpad's fractional scroll still
  pans), the wheel button pans (Excalidraw's own), Ctrl K goes to the app search. The view (scroll + zoom) is kept per
  board in localStorage `bd.view.<id>`, never saved to the server. Excalidraw runs in its LIGHT theme (its dark theme colour-inverts the canvas and
  dulls images); boards.css gives that theme Excalidraw's dark toolbar/menu values tinted with the app tokens. The paper is
  `doc.background`: new boards get `boarddoc.DARK_PAPER` (#1f1e1c), the main menu's White paper / Dark paper switches it, and
  the default pen colour follows the paper (`inkFor`).
  Live code cards (`web/cards.js`, imported by boards.js): an `embeddable` element whose link starts with `CARD_LINK`
  (`https://card.invalid/`, same constant in boarddoc.py) and whose `customData.card` = `{name, html, css, js, width}`
  (boarddoc `_clean_card`: strings up to 1 MB each, width 200-4000, default 1440; outline line `Code card "name" (W px wide,
  id X)`; the name is searchable). Excalidraw draws it through `renderEmbeddable` -> `CardFrame`: an iframe with `srcdoc` =
  `buildDoc(card)` (a fragment or a whole pasted page; CSS in the head, JS at the end of the body; `report` adds the error
  reporter that posts `{bdCard, error}` with the JS line), `sandbox` = `SANDBOX` (scripts, forms, modals, pop-ups; NEVER
  allow-same-origin), laid out at `width` and CSS-scaled to the element, rebuilt 350 ms after the code stops changing.
  Excalidraw's own activation applies (select, then click = interact; Esc leaves). `cardEditor` is the panel (CodeMirror 6
  from `web/vendor/codemirror/`, made by `tools/vendor_codemirror.py`; the crawl shared with vendor_excalidraw lives in
  `tools/esm_crawl.py`): name, HTML/CSS/JS tabs (one EditorState each), width presets, error line. It sits beside
  Excalidraw's container (with the `.bd-chip` "Edit code" button), never inside it, so its keys and pastes don't reach the
  board; while it is open `bd-editing` hides the shape style panel and `revealCard` pans/zooms the card into the free space.
  Writes go through `newElementWith(customData.card)` -> the normal onChange/save. "Code" button = `renderTopRightUI`;
  pasting text that `looksLikeHtml` over the canvas makes a card (`onPaste`). api.py `_same_origin_only` refuses any
  `/api/` request whose Origin isn't the page's own or whose Sec-Fetch-Site is cross-site/same-site (GET /api/files/ stays
  open), because a card's frame (origin "null") and any web page can otherwise reach localhost.
  Getting cards out (0.28): the editor's `data-cardact` buttons (never `data-act`: notebook.js's page menu listens for
  that on the same container) copy or download `buildDoc(card, id, false)` (device-width viewport unless the page has its
  own, no reporter, no forced background). Claude: db `get_card` / `set_card_code` (only the fields given) / `add_card`
  (`beside` = an element id, e.g. the frame id the outline prints as `## Name (frame id X)`; else right of everything;
  steps down past overlaps; sized at half the page, `boarddoc.page_height`); all go through `update_note`, so
  `base_version` gives ConflictError. boarddoc `new_card` / `set_card` stamp version/versionNonce/updated; boards.js
  `replace` runs `restoreElements` so elements Claude wrote get Excalidraw's missing fields. API `/api/notes/<id>/cards`
  (+ `/<card>` GET/PATCH), MCP `get_card`, `set_card_code`, `add_card`. `onLinkOpen` turns a card's link icon into "open
  its code". Attachments: `add_attachment` also takes `#notebook/<id>` and `#notebook/<id>/card/<card>` (`NOTE_LINK`;
  kind `note`, title = the page / "card name · board", note = Page / Board / Code card; any other `#...` is refused);
  notebook.js `ap` is the "Attach to a task…" picker (open
  tasks + campaigns not Closed, POSTs the link, then `L.pull(true)`); `hookLinks` wraps the mockup's `safeHref` so these
  links survive and opens them in place (closing the comment drawer); `hashCard()` + `NB.board.openCard` open a card from
  `#notebook/<id>/card/<card>` (boards.js waits for Excalidraw with `wantCard`).
- Board menus (0.71): `web/boardui.js` (imported by boards.js, `boardChrome(host, box, id)`, kept as `NB.board.chrome`) hides, shows and
  moves Excalidraw's panels (`PANELS`: menu, tools, props = the Style panel, top = Code + Library, zoom, help; and `bar` = the page's
  own board bar). It only sets classes (`bd-off-<k>`, `bd-all`, `bd-arranging` on the `.bd-canvas` host, `bd-all` / `bd-off-bar` on
  `.nb-main`) and two CSS variables per panel (`--bd-<k>-x/y`); boards.css does the rest: hidden = `visibility` (Excalidraw's top row is
  a grid), moved = `position: relative; left/top` (a transform would re-anchor its colour-picker pop-ups). The panel selectors are
  Excalidraw 0.18.1's internal class names: re-check `PANELS` after re-running `tools/vendor_excalidraw.py` (test_web.py greps for them).
  The always-visible `.bd-dock` button (draggable) opens the list; Ctrl+. = hide all; Move panels draws `.bd-arr` grab areas
  (drag or arrow keys; offsets are clamped so 28 px stays on the board). Saved in localStorage only: `bd.ui.<id>` per board and
  `bd.ui` as the start for new boards, never in the board's doc. Under ~600 px Excalidraw switches to its phone layout, which these
  selectors don't match: only the board bar switch applies there.
- Notebook page PDF (0.46): page menu "Export as PDF" -> `GET /api/notes/<id>/pdf` (pages only: a board is 400, the Trash 404) ->
  `pdfexport.render` prints `web/print-note.html?note=<id>` (generated by build_web.py `build_print_note`, gitignored: the
  mockup's styles + icon sprite, notebook.css, notebook.js, nothing else). notebook.js checks `PRINT` (body.nb-print) at its
  start: no tab, tree or menus, `printNote()` draws the icon, title and a read-only TipTap editor with the same
  `extensions()`, so formatting is the screen's. Embeds print as link cards (never an iframe: a network wait stalls headless
  Edge), image captions are plain text, note links lose their href. It waits for fonts and images, then sets
  `@page{size:<w>px <h>px}` (880 wide, 1280 for full-width pages) so the PDF is one dark page (`body.nb-print::before` paints the
  paper to every edge); past `PRINT_MAX_H` (18000 px, Chromium's limit) it uses ordinary pages 1.4142 times as tall as wide.
  Use timers, not requestAnimationFrame, there: headless Edge stops producing frames once an image is on the page.
  `dialog=1` opens the print dialog instead (the fallback on a 503). `pdfexport.note_filename(title)` names the file; MCP
  `export_note_pdf(note_id, folder, brand)` saves it to Downloads.
  Branding (0.47): `brandHeader(n)` puts the app icon (`favicon.svg`, so it never drifts), "Command Center" in the serif and the
  note's `updated_at` day (en-US, no date if missing) above the page (`.nb-brand`, article class `nb-branded` trims the top
  padding). `?brand=0` on print-note.html leaves it out and the page is then exactly the 0.46 layout. Whether it's on is the
  server setting `pdf_branding` (`on`/`off`, no row = on; `db.pdf_branding()`), switched by "Command Center branding" in the page
  menu (`setBrand`, kept in `SET.brand`, read in `loadTree`). `GET /api/notes/<id>/pdf` follows the setting unless `?brand=` is
  given; the UI sends `?brand=0` only when off. MCP `brand=None` follows the setting.
- Focus mode (Next action): `web/focus.js` + `focus.css` (classes `fo-`, injected after collapse.js). It clones the mockup's
  `#nextBtn` (dropping its old handler) and removes `#focusbar`. Click = dim the page (`html.fo-on`, `.fo-veil`) and show the
  choice screen (phase `choose`): the open Top 3 (`TASKS` with `top3`, not Completed) as buttons (Enter = the first, 1-3 = that
  one) and Surprise me (S), which spins a wheel: one SVG slice per task, a marker eased over `SPIN_MS`, the title rolling past;
  the pick is `pick(n)` (crypto random, rejection sampling). The winning slice grows into the timer ring and the clock starts
  on landing. One open task skips the choice. Skip returns to the choice screen without the skipped tasks. `putTime` sets
  `data-tl` on the dialog (7 = `H:MM:SS`, 8 = `+H:MM:SS`) and CSS shrinks the digits so they stay inside the ring. Session state `F` lives in localStorage `focus.session`
  and works from timestamps (`endAt`, `pausedLeft`, `focusedMs`), phases spin | choose | run | up (time's up) | over.
  Esc / veil click = minimize to `.fo-bar`; the window owns the keyboard while open (capture listener on window). Every
  animation end has a timeout fallback (`after`) because a hidden tab stalls rAF/WAAPI. Done calls the mockup's
  `setStatus(id, 4)` then `FW.burst` on the row. live.js's session ping counts `window.__focus.running()` as activity.
  It wraps `renderTop3` to keep `.is-focus` on the row and listens to `live:render` for a task finished or deleted elsewhere.
  Focus on any task (0.48): `addGo()` puts a `.fo-go` play button (hover only, beside `.del`) on every open
  `#ptable` row (`.c-task`) and `#pboard` card after each `renderTable` / `renderBoard`; `startOn(id, source)`
  (`__focus.start`) opens the timer on that task with `direct: true` (picked `direct`, no choice or spin, Top 3
  untouched; skip just ends it). Starting while another session runs ends that one as `switched`. Today is not touched.
  Focus sessions (schema v18): `focus_sessions` (one row per session, written when the clock starts: task, title,
  day, started/ended/last_seen_at, planned_minutes / final_minutes, focused_seconds, outcome done|skipped|stopped|
  switched|respun|abandoned, picked spin|chosen|direct, source next|row|card|log, actor, `person_id` NULL for now, and
  the task's tags copied at the start: loop, channels, project, campaign_id, priority, status, top3_rank,
  revenue_linked) and `focus_events` (start, pause, resume, add_time ±minutes, set_time, time_up, more, keep_going,
  minimize, restore, then the outcome; each with left_seconds / focused_seconds). db `start_focus` (closes any other
  open session as abandoned), `focus_event` (kind `ping` only updates last_seen / focused, no row), `end_focus`,
  `list_focus_sessions(start, end, task_id, events)`; `log_focus` stays for an after-the-fact session (source `log`).
  A session with no check-in for `FOCUS_STALE` (2 h) is closed as abandoned at its last_seen_at (on start / list).
  Ending or touching an ended session raises `FocusEndedError` (API 409); the UPDATEs carry `ended_at IS NULL` so two
  requests can't both end one. The end writes activity_log `focus_session` (detail has `session_id`), the start
  `focus_started`. The v18 upgrade copies old `focus_session` log rows in (source `next`, no events). API
  `POST /api/focus/sessions`, `GET` same (`events=0`), `POST .../<id>/events`, `POST .../<id>/end`; MCP
  `get_focus_sessions` (the clock tools are the page's own). focus.js: `srvStart` when the clock starts (waits for the
  last `ending`, so a switch reaches the server in order), `send(kind)` per clock action, a ping every 60 s and on
  pagehide, `record(outcome)` = end; all `fetch` with keepalive. A 409 on an event starts a fresh session (`F.sid`).
- Wrap up flow (0.56): `web/wrapup.js` is two steps then liftoff: Pre-Flight Checks (the picker as a three-slot departures board with
  paged suggestions, Campaigns first), Taxi For Liftoff (the day's departures with `focus_seconds` from `focus_sessions`, Monday's board, the note; no list of open tasks to tick, `complete_task_ids` stays an API option only)
  and, the first time a day is finished, `web/liftoff.js` + `liftoff.css` (classes `lo-`): a fixed 1440 x 828 stage scaled to fit. `wrapup_facts`
  gives each completed task `focus_seconds` and each `next_plan` row the task's own status / project / due date / priority.
  Rare endings (0.57): `FATES` in liftoff.js (missile, kaiju, ufo; the normal one is the default) holds each scene's markup, its styles are the end of
  liftoff.css; both were made by the design board's scenes through a one-off script, so change them by editing the scene, not by renaming classes.
  `__liftoff.pick(chances)` makes one roll per finished day from `GET /api/liftoff/chances` (`db.liftoff_chances()`, MCP `get_liftoff_chances`):
  the `liftoff_chances` setting is JSON `{"missile": 3, "kaiju": 3, "ufo": 3}` (percent each, whole numbers, total at most 100, no row = those
  defaults; `_check_liftoff_chances` validates it); the normal takeoff gets the rest; never a rare ending twice in a row (localStorage `lo.last`);
  localStorage `lo.ending` forces one; reduced motion is always normal. The day is saved before any scene plays. The scene closes on Back, Esc, any sidebar click or hash change, and the "Back to Today" button under the board (`cta: false` leaves it out, as Settings' Preview does). The ending that played is logged as
  the page event `action wrapup / liftoff-<ending>`.
- Admin › Settings (0.57, `#admin/settings`): `web/settings.js` + `settings.css` (classes `st-`, never a bare `st`: the mockup owns that) add an
  `.adm-page` like usage.js. It holds the liftoff chances (inputs save 0.6 s after typing, refused totals over 100 show inline, Reset, and a Preview
  button per ending that plays liftoff.js). More settings go on this page.
- Admin menu and Changelog: `CHANGELOG.md` (repo root, newest first, format at its top: `## 0.17.0 — YYYY-MM-DD —
  Title[ — milestone]`, optional summary line, `### Added|Changed|Fixed|Removed` bullets; `~` before a date = approximate)
  is the app's release history. It lives with the code, not the database, so rollbacks and restored backups keep them in step.
  `app/changelog.py` (pure) parses it and refuses anything off-format (versions must go down, dates back, none in the future).
  `db.get_changelog(limit)` returns `running` (the version this process started with), `latest` (on disk now),
  `restart_needed`, `started_at`, `schema_version`, `releases`; a broken file comes back as `error`. Each release has
  `added` = lines added (line-ending-only changes ignored) by the commit whose subject ends "(version)" (`changelog.git_lines_added`, runs `git log`, cached
  until the next commit; None before Git). The page: a GitHub-style grid of releases per day for the last 53 weeks (click
  a day = just that day), search with highlights, All/Milestones/Features/Fixes (fix = patch number not 0), days and
  releases fold, one collapse-all button. `render()` draws the shell once (keeps the search box's focus), `paint()` the rest. API `GET /api/changelog`,
  MCP `get_changelog`. `web/admin.js` + `admin.css` (classes `adm-`, injected after campaigns.js) add the Admin button at
  the bottom of `.rail` (menu opens upward; under 860px it drops down) and `#v-admin` (`#admin/changelog`), plus "Changelog"
  in Ctrl K. No version chip in the sidebar: version info lives on the Changelog page. The menu is where later admin pages
  (backups, settings) go, and `#me/...` is reserved for a future user section.

- Data feeds (schema v13): an automated fetcher sends whole days for one feed. Feeds: `trials` (fields `trials` ->
  free_trial_starts, `paid_30d` -> paid_from_trials, by trial-start day), `sales` (`sales` -> sales_usd, cents allowed via
  the spec's `decimals`), `search` (Search Console `clicks` / `impressions` -> organic_*), `ai_traffic` (GA4 `sessions` /
  `key_events` -> ai_referral_sessions / ai_key_events). The last three are pulled by the same morning task (parts B-D of
  tools/morning-pull.md, queries in tools/feeds-repo/queries/) and sent straight to MCP `ingest_feed`; live.js `FEED_OF`
  maps a Today card to its feed.
  `db.ingest_feed` checks everything first (finished days only, no gaps, whole numbers, paid <= trials, a
  settled day may not halve unless `restate=True`, a deliberate re-pull under a changed definition, logged `restated`)
  and writes nothing on a bad pull; every attempt lands in `data_feeds`
  (data_through, last success / attempt, last_error) and `feed_status()` says ok / error / stale / never
  (stale = more than `stale_after_days` behind). `FEEDS` in db.py defines feeds. The fetcher is a Claude routine
  in the cloud that pushes `trials.json` / `trials.error.json` to the `feeds` branch on GitHub (template:
  `tools/feeds-repo/`, saved query `queries/trials.dax`, checker `build_payload.py`, prompt `ROUTINE.md`);
  `app/feeds.py` (no SQL) git-pulls the clone at `data/feeds` (or `DASHBOARD_FEEDS_DIR`) on start and every 15 min
  from api.py, checks the totals and calls `db.ingest_feed`. Until Claude's GitHub access is approved the fetcher is
  instead the desktop app's scheduled task (prompt `tools/morning-pull.md`, runs at sign-in): `build_payload.py --out
  data/local-pull` then `feeds.py ingest-dir data/local-pull`. The newer of the two files wins. Setup and the
  Redshift path: docs/trial-feed.md. API `/api/feeds` (+ `/<feed>/ingest`, `/<feed>/error`, `/sync`); MCP
  `ingest_feed`, `record_feed_error`, `get_feed_status`. Today shows a warning under the trial cards when the
  feed is stale or failed (live.js `cardNotes`, wraps `renderGlance`).
- Klaviyo feed (0.54): `app/klaviyo.py` (no SQL) pulls attributed revenue itself from Klaviyo's REST API with the read-only key
  in the environment variable `KLAVIYO_API_KEY` (never stored). Feed `klaviyo` = `flow_revenue` / `campaign_revenue` / `revenue`
  (-> `klaviyo_*` metrics) from the metric aggregates API (the reports API has no daily campaign view): revenue by day split by
  `$attributed_message` / `$attributed_flow` (flow = has a flow, campaign = message but no flow, neither = not Klaviyo's, left out)
  (first pull two years (760 days) back, later ones re-send the last 30 days because
  Klaviyo keeps crediting orders); the Reporting tables `klaviyo/flows` and `klaviyo/campaigns` from the values reports for the last
  30 days. The reports API allows ~2 calls a minute, so those 3 calls are spaced `REPORT_GAP` apart and a pull takes minutes: `run_if_due()` (api.py's
  `klaviyo.start_poller()`, every 5 min, never raises) pulls once a day after setting `klaviyo_pull_time` (default 06:00), retries
  hourly after a failure and stays silent while no key is set. Feed first, then tables, so a failing table call keeps the numbers.
  The revenue metric is "Placed Order" (id saved as setting `klaviyo_metric_id`; two of them = an error telling Jack to pick).
  Days are counted in the account's time zone (read from /accounts) and today is never sent. API
  `POST /api/feeds/klaviyo/pull` (background), CLI `python app/klaviyo.py check|pull`, docs/klaviyo-feed.md, tests test_klaviyo.py
  (a fake Klaviyo; report shapes come from Klaviyo's docs, so the first real `check`/`pull` is the proof).
- KPI windows (v13): the default period is rolling 30 days (`DEFAULT_PERIOD = "30d"`; `28d` still works for
  callers). Without `end`, each metric's window ends on its own newest day (a ratio: its denominator's), returned
  as per-metric `as_of` / `window` / `prior_window`. `kpi_defs.mature_days` (ratios only; trial_to_paid = 30)
  shifts that ratio's window back so every trial counted has had 30 days to pay; daily trends end that much
  earlier, weekly trends keep the shared weeks and leave maturing weeks None. Periods also include `90d` and `ytd`
  (Jan 1 to the end day). `db.kpi_bars(metric, period)` (API `/api/kpis/<key>/bars`, MCP `get_kpi_bars`) is the
  chart under a Today card: exactly the metric's summary window, a bar per day up to 31 days, 7-day bars counted
  back from the end up to 120, calendar months beyond; sums are per-day averages when a bar spans days.
  At A Glance (live.js): the date menu is `PERIODS` (7d, 28d, 30d, 90d, ytd) with `PERIOD_NAMES`, the button shows
  the period's name (`GLANCE[p].l`), every card's change is a percent change (trial to paid too), and live.js
  replaces `drawToday` to draw `S.bars[curP]` instead of the mockup's 12 fixed weeks. Trend switch (`#glLine`, mockup
  `glLine`, saved in `UI.glLine`): `drawTrend` draws the same points as a line with the comparison dotted behind it,
  from each bar's `prior[curC]` (kpi_bars returns `prior` {yoy, sem, prev} per bar and `prior_windows`). Missing = gap.

## Data model (schema version 2)
- Tasks carry several `channels` (JSON list), `priority`, `owner`, `project`, `start_date`/`due_date`,
  free-text `est`, a one-line `comment`, and `top3_rank` (1-3, unique). Blank `revenue_note` = no
  revenue link (shown as a gap). Completing a task clears its rank.
- Tests: Planned, Running, Won, Lost, Inconclusive (Won/Lost/Inconclusive = closed).
- KPIs: `kpi_defs.agg` is sum | avg | last | ratio. Ratios (trial_to_paid, organic_ctr) are
  computed from two stored series and never written. A sum whose comparison window has fewer days of data than the
  current one gets no delta (`_comparable`: history starting inside last year's window). Comparisons: yoy (364 days), sem (uses the
  `semester_start` / `prior_semester_start` settings), prev. Periods: yesterday, 7d, 28d, 30d (default), mtd, sem.
- Reporting tables live in `breakdown_tables` / `breakdown_rows` (define, then replace per date).
- Calendar: tests and projects appear automatically from their own dates; `calendar_items` holds
  manual one-offs. `schedule_events` is the timed meeting list for a single day.
  Calendar page (mockup only, no server change): the range menu is `CAL_V` (Today, This week, This month, 6 months,
  This year) plus a custom range; it opens on This month (`calV`), picking a view shows the period with today in it
  (`calA` = null), and the arrows step by the view's unit (`calStep`; `calRange` gives the dates). `calLayout` picks the
  shape: a day is an agenda list (`renderDay`, with tasks due from `calTasks`), everything longer the one timeline
  (`renderTimeline`: daily ticks up to 14 days, faint day lines up to 62, `tight` rows, month lines only and event markers
  past 100 days, quarters in the year view); under 720px the month is the list `renderList`. `calSnap` moves every line
  (`[data-p]`) to a whole pixel after each draw and on resize. Weeks start Sunday.
- Schema changes: bump `SCHEMA_VERSION`, add a `_migrate_vN_to_vM` in db.py, and a test like
  `test_migration.py`. Back up first (`db.backup()`).

## Conventions
- KPIs are long format (`kpi_snapshots`: metric_key, date, value). New metric = row in
  `kpi_defs`, never a new column. `upsert_kpis` rejects unknown keys on purpose.
- MCP tools returning a list send one content block per item; tests use `items()` for those.
- Never invent KPI numbers; targets stay NULL until Jack sets them. Mockup data is synthetic
  and must be labeled.
- Never print to stdout in `mcp_server.py` (it is the protocol channel).
- Credentials are never stored in this repo. Source data arrives via Claude's MCPs
  (see docs/daily-sync.md), CSV import, or manual entry.
- Git: branch `main`, remote `origin` = github.com/JackLightner/command-center (private; push after committing,
  it doubles as the code backup). Branch `feeds` there is separate (orphan): the routine's feed files only, cloned
  at `data/feeds`; never merge it into `main`. `data/`, `logs/` and the generated `web/index.html` are
  ignored: the database is never committed. `core.autocrlf=false`; `.gitattributes` makes every text
  file LF (only `.bat` / `.cmd` / `.ps1` are CRLF, `web/vendor/` is untouched because MANIFEST.txt checksums it), so a tool
  that saves a file in the other style (this machine's Write tool saves CRLF) is normalized when committed and can't make a
  diff look like a rewrite. Edit files as usual; never convert endings by hand. Commit after each finished change (run `test.bat` first) so any edit can be
  rolled back.
- Every finished change adds a `CHANGELOG.md` entry in the same commit: a new feature bumps the middle number, a fix
  the last. Mark a release `— milestone` when it is the first release of a new part of the app: a new place to go
  (its own page or section) or a new kind of thing to work with (e.g. Campaigns, Notebook, Boards). Later
  improvements to it are not milestones, however big. Write it for Jack in plain words (what he can now do or see), not file or function names.

## Commands (Windows, Python 3.13 per-user)
- Run app: the "Command Center" shortcut (Start menu, desktop) = `pythonw launch.pyw`: if nothing answers on the port
  it starts `pythonw app/api.py` detached with no window, waits for it, then opens the window (`--no-browser` or
  `NOBROWSER` skips that; `PORT` picks the port). The Startup-folder shortcut runs it with `--no-browser` at sign-in.
  Dependencies are installed only if the server fails to start and `import flask, mcp` fails; a failure shows a message box.
  The window (`open_window`): Chrome's installed app (`web/manifest.webmanifest`, id `/`, installed from
  http://127.0.0.1:5000; Chrome's shortcut `Start Menu\Programs\Chrome Apps\Command Center.lnk`, only used on port 5000),
  else `chrome --app=URL`, else the default browser. The manifest's `launch_handler` focus-existing reuses an open window.
  `tools/install_shortcuts.ps1` (re)creates the three shortcuts and, once the app is installed, copies the Chrome app
  shortcut's AppUserModelID onto the Start menu + desktop ones (C# `Aumid` helper), so a pinned launcher and the app window
  share one taskbar button; re-run it after (re)installing the app. Never change the manifest `id` / `start_url` or the
  host/port: Chrome would see a different app. `tools/make_icon.py` draws `web/favicon.ico` and the app icons
  `web/icon-192.png` / `icon-512.png` from the favicon's shapes; build_web.py links the manifest and sets the page title to
  "Command Center". `python app/api.py` itself runs `seed.main()` and `build_web.main()` before serving (one Python start;
  a broken mockup keeps the last good index.html). `start-hidden.bat` just calls launch.pyw; `start.bat` runs the
  server in a console. `stop.bat` stops it. Log: `logs/server.log` (previous run: `server.old.log`), startup + errors
  only (`DASHBOARD_QUIET=1`). Most startup time is the antivirus scanning each file Python opens: keep the launcher
  free of extra Python/PowerShell starts and heavy imports.
  Run all tests: `test.bat` (db, migration, feeds, wrapup, api, mcp, web; all use throwaway DBs).
- To try the UI without touching real data: set `DASHBOARD_DB` to a scratch file and `PORT` to
  another port before `python app/api.py`. Never test edits against `data/dashboard.db`.
- Python: `C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe`
- Deps: `pip install --user flask "mcp<2"` (mcp 2.x renamed the server API; stay on 1.x).
