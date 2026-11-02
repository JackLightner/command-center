"""Dashboard MCP server (stdio). Thin wrapper over db.py so Claude can do everything the UI can.

Run by Claude Desktop / Claude Code, not by hand. NEVER print to stdout here:
stdout is the MCP protocol channel.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from mcp.server.fastmcp import FastMCP  # noqa: E402

import db  # noqa: E402
import pdfexport  # noqa: E402
import snapshot  # noqa: E402

db.init_db()  # safe/idempotent; creates or upgrades the database
db.set_default_actor("claude")  # the activity record notes that these changes came from Claude

mcp = FastMCP(
    "jack-dashboard",
    instructions=(
        "Jack's personal growth dashboard (Simple Nursing). Loops: GL1 Traffic to Free Trial, "
        "GL2 Trial to Paid (Full Journey Pass preferred), GL3 Upsells/Cross-sells, GL4 Referrals, "
        "DL1 Churn Protection, OL1 Other (catch-all for work outside the growth loops). Tag every task/test with a loop and, when you can, a revenue_note "
        "(blank = no revenue link, which the dashboard flags). Tasks can carry several channels. "
        "Top 3 is ranked 1-3; use set_top3 with ids in rank order. Growth is judged against the "
        "same period last year (weekday-aligned), not trailing averages. Rates (trial_to_paid, "
        "organic_ctr) are computed from their two series: write the inputs, never the ratio. "
        "Daily sync: pull yesterday's data from source MCPs, then upsert_kpis (source='claude_sync'), "
        "replace_breakdown for Reporting tables, and replace_schedule. Never invent numbers. "
        "Free trials arrive as a feed (ingest_feed 'trials': trials and paid_30d per trial-start day, finished "
        "days only; docs/trial-feed.md); trial_to_paid reads the trials from 30 days back. "
        "Periods default to rolling 30 days ('30d'). "
        "Campaigns (e.g. BFCM) group tasks and milestones: tag a task with campaign_id (+ workstream), "
        "add milestones as calendar items with campaign_id; campaigns go Planning -> Open -> Closed. "
        "Notebook: Jack's notes in nested folders. Read with get_note (markdown), write with add_note / "
        "append_to_note in markdown ([[Note title]] links notes); pass base_version so you never overwrite "
        "an edit Jack made after you read the note."
    ),
)


# ------------------------------------------------------------------- read

@mcp.tool()
def get_today(day: str | None = None, period: str = "30d", compare: str = "yoy") -> dict:
    """Everything for the Today screen: ranked Top 3, due tasks, tasks without a revenue link,
    schedule, KPI summary with comparison, open tests, loop counts, last sync, feed freshness. Start
    here for any 'what's going on' question. period: yesterday|7d|28d|30d|mtd|sem. compare: yoy|sem|prev."""
    return db.get_today(day, period, compare)


@mcp.tool()
def list_tasks(status: str | None = None, loop: str | None = None, channel: str | None = None,
               top3: bool | None = None, include_completed: bool = False,
               due_on_or_before: str | None = None, project: str | None = None,
               owner: str | None = None, priority: str | None = None,
               campaign_id: int | None = None) -> list[dict]:
    """List tasks (Top 3 first, in rank order). status: Planned|In progress|Review|Engineering
    review|Completed. loop: GL1|GL2|GL3|GL4|DL1|OL1. channel (matches tasks that carry it):
    SEO|AI search|Lifecycle|CRO|Campaigns|Other. priority: High|Medium|Low. campaign_id: only
    tasks tagged to that campaign."""
    return db.list_tasks(status, loop, channel, top3, include_completed, due_on_or_before,
                         project, owner, priority, campaign_id=campaign_id)


@mcp.tool()
def list_tests(status: str | None = None, loop: str | None = None, open_only: bool = False,
               project: str | None = None, owner: str | None = None,
               channel: str | None = None) -> list[dict]:
    """List tests. status: Planned|Running|Won|Lost|Inconclusive. open_only = Planned or Running."""
    return db.list_tests(status, loop, open_only, project, owner, channel)


@mcp.tool()
def get_test(test_id: int) -> dict | None:
    """One test with all fields, including the structured write-up."""
    return db.get_test(test_id)


@mcp.tool()
def list_kpi_defs() -> list[dict]:
    """The metric catalog: valid keys for upsert_kpis, group, loop, how each is aggregated
    (sum|avg|last|ratio), format, Reporting panel, and whether it is a Today headline."""
    return db.list_kpi_defs()


@mcp.tool()
def get_kpi_summary(period: str = "30d", compare: str = "yoy", end: str | None = None,
                    panel: str | None = None, headline: bool | None = None,
                    loop: str | None = None) -> dict:
    """Metrics for a period with the comparison. period: yesterday|7d|28d|30d|90d|mtd|ytd|sem.
    compare: yoy (same weekdays last year) | sem (last year by semester week) | prev (previous
    period). mtd compares the same dates: prev = those days of last month, yoy = the calendar
    dates a year back. Without `end` each metric ends on its own newest day (its as_of); a ratio with
    mature_days (trial_to_paid: 30) reads that many days back (its window). delta is percent for
    counts/money and percentage points for rates/scores (see delta_kind). panel: organic|ai|klaviyo."""
    return db.kpi_summary(period, compare, end, panel, headline, loop)


@mcp.tool()
def get_ai_predictiveness(end: str | None = None, weeks: int = 26, max_lag: int = 3) -> dict:
    """Do the AI proxies (crawler activity, GSC AI impressions, Bing AI citations) move with
    AI referral sessions, trial starts and paid signups? Correlation of week-over-week changes at the
    best lag (0..max_lag weeks), with direction agreement and a verdict (tracks / weak / none /
    opposite / not_enough). Association, not proof of cause."""
    return db.ai_predictiveness(end, weeks, max_lag)


@mcp.tool()
def get_ai_revenue_link(end: str | None = None, weeks: int = 26, max_lag: int = 3) -> dict:
    """How week-over-week changes in total AI referral sessions go with changes in overall revenue
    (sales_usd), revenue 0..max_lag weeks later: r, weeks used, and usd_per_10pct (weekly revenue that
    goes with a 10% rise in AI sessions). Overall revenue is mostly other channels, so expect weak links.
    Association, not proof of cause."""
    return db.ai_revenue_link(end, weeks, max_lag)


@mcp.tool()
def get_kpi_trend(metric_key: str, grain: str = "weekly", buckets: int | None = None,
                  end: str | None = None, compare: str = "yoy") -> dict:
    """Chart series for one metric: weekly (Monday-start) or daily buckets, each with the
    comparison value for the same days."""
    return db.kpi_trend(metric_key, grain, buckets, end, compare)


@mcp.tool()
def get_kpi_bars(metric_key: str, period: str = "30d", end: str | None = None) -> dict:
    """The bars under a Today card: the same days as get_kpi_summary's window for this metric, one bar
    a day up to 31 days, 7-day bars up to 120, months beyond. Sums are per-day averages (per_day).
    Each bar's `prior` holds the same days last year (yoy), by semester week (sem) and the previous period (prev)."""
    return db.kpi_bars(metric_key, period, end)


@mcp.tool()
def get_kpi_series(metric_key: str, start: str, end: str) -> list[dict]:
    """Daily values for one metric between two YYYY-MM-DD dates."""
    return db.get_kpi_series(metric_key, start, end)


@mcp.tool()
def get_yoy(metric_key: str, end: str | None = None, days: int = 7) -> dict:
    """The last `days` ending `end` vs the same window 364 days earlier for one metric."""
    return db.get_yoy(metric_key, end, days)


@mcp.tool()
def get_breakdown(panel: str, as_of: str | None = None) -> dict:
    """Reporting tables for a panel (organic|ai|klaviyo): columns plus the newest rows."""
    return db.get_breakdown(panel, as_of)


@mcp.tool()
def get_calendar(start: str, end: str, include_closed: bool = False,
                 campaign_id: int | None = None) -> list[dict]:
    """Date-range items overlapping the window: manual items plus tests, projects and campaigns
    (kind 'camp') derived automatically from their own dates. With campaign_id: only that campaign's
    band, milestones and task dates."""
    return db.get_calendar(start, end, include_closed, campaign_id)


@mcp.tool()
def get_schedule(day: str | None = None) -> list[dict]:
    """Timed meetings for a day (default today)."""
    return db.get_schedule(day)


@mcp.tool()
def get_loop(loop: str, period: str = "30d", compare: str = "yoy") -> dict:
    """One growth loop: its metrics with comparison, open work, work with no revenue link,
    open tests, and what recently moved it."""
    return db.get_loop(loop, period, compare)


@mcp.tool()
def get_week_facts(week_start: str | None = None) -> dict:
    """Raw material behind the Growth Update (the weekly page Jack shows Chad): completed tasks, closed/running
    tests, open tasks, KPI summary. To write the page's Headlines or Plan, use save_growth_update."""
    return db.week_facts(week_start)


@mcp.tool()
def get_growth_update(week_start: str | None = None) -> dict:
    """The Growth Update page (the Weekly update page Jack shows Chad) for the week containing the date
    (default: the week the page is on): key numbers (last 7 days vs the 7 before), headlines_md and plan_md
    (what Jack wrote, else the page's own pick), projects with tasks done that week, tests, and the log of
    everything finished. weeks lists the weeks the page can show."""
    g = db.growth_update(week_start)
    for k in ("headlines", "plan", "auto_headlines", "auto_plan"):
        g.pop(k, None)
    return g


@mcp.tool()
def save_growth_update(week_start: str | None = None, headlines_md: str | None = None, plan_md: str | None = None,
                       projects_shown: list[str] | None = None, reset: list[str] | None = None) -> dict:
    """Write the Growth Update's Growth Headlines and/or Next Week Plan as markdown (- lists, **bold**,
    ### headings), and/or choose which projects show (their names). Only what you pass changes; reset (any of
    headlines, plan, projects) puts that part back to the page's own pick. This replaces what Jack wrote:
    read it first with get_growth_update and ask before overwriting his text."""
    out = db.save_growth(week_start, projects_shown=projects_shown, headlines_md=headlines_md, plan_md=plan_md,
                         reset=reset or ())
    return {"week": out["week"], "projects_shown": out["projects_shown"], "edited_at": out["edited_at"]}


@mcp.tool()
def get_weekly_status() -> dict:
    """Where the weekly Growth Update stands: schedule (day, time), the week the page shows, its period
    (period_start to period_end, the cutoff), due, built (its window is fixed), ready (due and not yet exported
    as a PDF; drafted_at = when it was exported), next_cutoff."""
    return db.weekly_status()


@mcp.tool()
def get_weekly_schedule() -> dict:
    """The weekly cutoff (when a week's Growth Update window closes): {"day": "Fri", "time": "08:00"}."""
    return db.get_weekly_schedule()


@mcp.tool()
def set_weekly_schedule(day: str, time: str) -> dict:
    """Choose the weekly cutoff: day Mon..Sun, time HH:MM (24 hour). A week whose window is already fixed keeps
    it; the new day applies from next week. Nothing is ever sent."""
    return db.set_weekly_schedule(day, time)


@mcp.tool()
def export_growth_pdf(week_start: str | None = None, folder: str | None = None) -> dict:
    """Save the week's Growth Update as a PDF, exactly as the page looks (one tall page), into `folder`
    (default: Jack's Downloads). Needs the dashboard app running (Edge prints its page). Counts as exported:
    the reminders stop. Returns the file's path."""
    g = db.growth_update(week_start)
    data = pdfexport.render(f"http://127.0.0.1:{os.environ.get('PORT', 5000)}/print.html?week={g['week']}")
    out_dir = folder or os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, pdfexport.filename((g.get("person") or {}).get("name"), g.get("label")))
    with open(path, "wb") as f:
        f.write(data)
    db.mark_weekly_exported(g["week"], "pdf")
    return {"path": path, "bytes": len(data), "week": g["week"]}


@mcp.tool()
def export_campaign_html(campaign_id: int, folder: str | None = None, include_notes: bool = True) -> dict:
    """Save one campaign as a single .html file into `folder` (default: Jack's Downloads): the campaign page as it is now
    (Overview with its calendar, the Tasks board, the comment drawer with its links, pictures and PDFs, and the Notes tab),
    frozen, read-only, shown "As of" the time it was made. It opens by double-click in Edge or Chrome on any computer, needs no
    app and no internet, and carries only this campaign (nothing from other campaigns, the Notebook, tests or wrap-ups).
    include_notes=False leaves out the Notes tab and the Decisions log. Whiteboards are left out. Doesn't need the app running.
    Returns the file's path, its size, what went in (summary) and any warnings (e.g. an attachment too large to fit)."""
    out = snapshot.export(campaign_id, include_notes)
    out_dir = folder or os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(out_dir, exist_ok=True)
    stem, ext = os.path.splitext(out["filename"])
    path, n = os.path.join(out_dir, out["filename"]), 1
    while os.path.exists(path):                          # never over a file that is already there
        n += 1
        path = os.path.join(out_dir, "%s (%d)%s" % (stem, n, ext))
    with open(path, "wb") as f:
        f.write(out["html"])
    return {"path": path, "bytes": len(out["html"]), "summary": out["summary"], "warnings": out["warnings"]}


@mcp.tool()
def export_note_pdf(note_id: int, folder: str | None = None, brand: bool | None = None) -> dict:
    """Save a Notebook page as a PDF, in the app's dark theme as it looks on screen (one tall page), into `folder`
    (default: Jack's Downloads). Pages only, not boards. Needs the dashboard app running (Edge prints its page).
    The Command Center header follows the pdf_branding setting (on unless Jack switched it off in the page menu);
    brand=True / False overrides it for this file. Returns the file's path."""
    n = db.get_note(note_id, include_doc=False)
    if not n or n.get("trashed_at"):
        raise db.DashboardError("that page doesn't exist (or is in the Trash)")
    if n.get("kind") == "board":
        raise db.DashboardError("boards can't be exported as a PDF yet")
    if brand is None:
        brand = db.pdf_branding()
    data = pdfexport.render(f"http://127.0.0.1:{os.environ.get('PORT', 5000)}/print-note.html?note={note_id}"
                            + ("" if brand else "&brand=0"))
    out_dir = folder or os.path.join(os.path.expanduser("~"), "Downloads")
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, pdfexport.note_filename(n.get("title")))
    with open(path, "wb") as f:
        f.write(data)
    return {"path": path, "bytes": len(data), "note_id": note_id}


@mcp.tool()
def get_settings() -> dict:
    """Settings (semester_start, prior_semester_start)."""
    return db.get_settings()


@mcp.tool()
def get_liftoff_chances() -> dict:
    """The percent chance of each rare ending of the Wrap up liftoff (missile, kaiju, ufo), the chance of the normal
    one and the defaults. Change them with set_setting("liftoff_chances", a JSON string like {"missile": 3, "kaiju": 3, "ufo": 3})."""
    return db.liftoff_chances()


# ------------------------------------------------------------------ write

@mcp.tool()
def add_task(title: str, status: str = "Planned", loop: str | None = None,
             channels: list[str] | None = None, project: str | None = None,
             priority: str = "Medium", owner: str | None = None,
             owners: list[str | int] | None = None,
             start_date: str | None = None, end_date: str | None = None,
             due_date: str | None = None, est: str | None = None, top3_rank: int | None = None,
             revenue_linked: bool | None = None, revenue_note: str | None = None,
             comment: str | None = None, notes: str | None = None,
             campaign_id: int | None = None, workstream: str | None = None) -> dict:
    """Create a task. Always pass loop, and revenue_note (the revenue "why") when known; giving a
    revenue_note marks the task revenue-linked. start_date/end_date are the timeline, due_date the
    deadline. est is free text ("90m", "Design"). top3_rank 1-3 puts it in that Top 3 slot
    (error if taken). campaign_id tags it to a campaign; workstream is one of that campaign's
    workstreams (a new name is added to the campaign). With campaign_id and no project, the task is
    filed under the campaign's project; a task put in a campaign's own project joins that campaign. owners: one or more people (names or person
    ids; the first is the primary owner; an unknown name is added to the people list). owner (a single
    name) still works."""
    extra = {} if revenue_linked is None else {"revenue_linked": revenue_linked}
    if owners is not None:
        extra["owners"] = owners
    return db.add_task(title, status=status, loop=loop, channels=channels, project=project,
                       priority=priority, owner=owner, start_date=start_date, end_date=end_date,
                       due_date=due_date, est=est, top3_rank=top3_rank, revenue_note=revenue_note,
                       comment=comment, notes=notes, campaign_id=campaign_id, workstream=workstream,
                       **extra)


@mcp.tool()
def update_task(task_id: int, title: str | None = None, status: str | None = None,
                loop: str | None = None, channels: list[str] | None = None,
                project: str | None = None, priority: str | None = None,
                owner: str | None = None, owners: list[str | int] | None = None,
                start_date: str | None = None,
                end_date: str | None = None, due_date: str | None = None,
                est: str | None = None, top3_rank: int | None = None,
                revenue_linked: bool | None = None, revenue_note: str | None = None,
                comment: str | None = None, notes: str | None = None,
                campaign_id: int | None = None, workstream: str | None = None) -> dict:
    """Update only the fields you pass (pass "" to clear a text field; campaign_id=0 takes the task
    out of its campaign; owners=[] clears the owners, a list replaces them). Status=Completed stamps
    completion and removes the task from Top 3. To drop a task from Top 3 or reorder, use
    set_top3 with the ids you want to keep, in rank order."""
    given = {k: v for k, v in dict(
        title=title, status=status, loop=loop, channels=channels, project=project,
        priority=priority, owner=owner, owners=owners, start_date=start_date, end_date=end_date,
        due_date=due_date, est=est, top3_rank=top3_rank, revenue_linked=revenue_linked,
        revenue_note=revenue_note, comment=comment, notes=notes, campaign_id=campaign_id,
        workstream=workstream).items() if v is not None}
    return db.update_task(task_id, **given)


@mcp.tool()
def complete_task(task_id: int) -> dict:
    """Mark a task Completed."""
    return db.complete_task(task_id)


@mcp.tool()
def delete_task(task_id: int) -> dict:
    """Permanently delete a task. Prefer complete_task; confirm with Jack before deleting."""
    return db.delete_task(task_id)


@mcp.tool()
def get_wrapup_facts(day: str | None = None) -> dict:
    """Everything for a day's wrap-up: what got done (tasks, subtasks, tests closed or started),
    how the Top 3 went, what is still in progress, suggested Top 3 tasks for the next working day
    (each with reasons), today's note and when you first opened the app. Use this to run the
    end-of-day review conversation, then call save_wrapup."""
    return db.wrapup_facts(day)


@mcp.tool()
def save_wrapup(day: str | None = None, note: str | None = None, next_top3: list[int] | None = None,
                complete_task_ids: list[int] | None = None, finish: bool = False) -> dict:
    """Save the wrap-up. note = Jack's note to himself (shown next morning and used in the Friday
    update). next_top3 = task ids for the next working day, in rank order, max 3. complete_task_ids =
    tasks he finished but hadn't ticked off. finish=True stamps the time he ended the day (first
    time only). Only finish when Jack says he is done for the day."""
    return db.save_wrapup(day, note, next_top3, complete_task_ids, finish)


@mcp.tool()
def list_wrapups(limit: int = 30) -> list[dict]:
    """Past wrap-ups, newest first: when each day ended and the note left."""
    return db.list_wrapups(limit)


@mcp.tool()
def get_top3_candidates(for_day: str | None = None, limit: int = 8) -> list[dict]:
    """Suggested Top 3 tasks for a day (default: next working day), best first, with reasons."""
    return db.wrapup_candidates(for_day, limit)


@mcp.tool()
def get_usage_stats(start: str | None = None, end: str | None = None) -> dict:
    """How Jack works in the command center, day by day plus totals: first open and day-end times,
    active minutes, tasks and subtasks completed, tests started and closed (won/lost), comments,
    Top 3 planned vs done, perfect Top 3 days, wrap-ups. Default is the last 14 days."""
    return db.usage_stats(start, end)


@mcp.tool()
def log_focus(task_id: int, planned_minutes: int, focused_seconds: int, outcome: str,
              picked: str = "spin") -> dict:
    """Record a finished focus session on a task after the fact (the page records its own sessions as they
    run). outcome: done | skipped | stopped | switched | respun; picked: spin | chosen | direct. Read sessions
    back with get_focus_sessions."""
    return db.log_focus(task_id, planned_minutes, focused_seconds, outcome, picked)


@mcp.tool()
def get_focus_sessions(start: str | None = None, end: str | None = None, task_id: int | None = None,
                       events: bool = True) -> list[dict]:
    """Focus sessions that started between start and end (default the last 7 days), oldest first: the task, its
    loop / channels / project / campaign / priority / status / Top 3 rank / revenue link as they were when the
    clock started, planned vs final minutes, focused_seconds (pauses left out), outcome (done, skipped, stopped,
    switched, respun, abandoned), how it was picked (spin, chosen, direct) and where (next, row, card, log), and
    with events=True everything done with the clock (pause, resume, add_time, set_time, time_up, more,
    keep_going, minimize, restore, then the outcome), each with what the clock showed."""
    return db.list_focus_sessions(start, end, task_id, events)


@mcp.tool()
def log_time(task_id: int, minutes: int, ended_at: str | None = None) -> dict:
    """Log time Jack spent on a task without the timer: minutes (1-720) ending at ended_at ('YYYY-MM-DD HH:MM',
    default now; up to 60 days back). It counts as focused time in Usage (source 'manual', outcome 'logged')."""
    return db.log_time(task_id, minutes, ended_at)


@mcp.tool()
def get_release_impact(version: str | None = None, days: int = 14) -> dict:
    """Did a release change how Jack works? Usage per day in the `days` before a release against the days after
    (default the newest release): focused minutes, sessions, time in the app, tasks finished / created, edits, due
    dates moved, searches and misses, board changes, drawers, Undo, plus the top pages (minutes) and buttons. A
    figure recorded only after the before window opened has before None. `overlaps` lists other releases in the
    windows (they muddy the comparison)."""
    return db.release_impact(version, days)


@mcp.tool()
def get_usage_report(week_start: str | None = None) -> dict:
    """The Usage page's numbers for one week (Monday to Sunday; any day picks its week; default this week): focused
    time (total, vs last week, by loop / channel / project with tags as they were when each session started, top
    tasks, 12-week trend, a weekday x hour heatmap, timer habits and outcomes), work (tasks created / finished,
    edits and the fields edited most, due dates moved and the tasks slipping most, Jack vs Claude), and the app
    (active time, time per page, Ctrl K searches and the ones that found nothing, board changes, Undo, buttons)."""
    return db.usage_report(week_start)


@mcp.tool()
def get_ui_events(start: str | None = None, end: str | None = None, kind: str | None = None,
                  limit: int = 1000) -> list[dict]:
    """What Jack did in the page itself, newest first (default the last 7 days). kind: view (a page on screen,
    detail seconds), search (Ctrl K: query, picked = task/test/note/page/... or none, results, seconds), board
    (board, change = mode/sort/group/filter/hide_done/search, value), open (what = thread/field, on, field),
    undo (what), action (area = notebook-menu/format/slash/growth/card/admin, action). `view` is the page it
    happened on. Use it to see which features are used, how long each page is open and where search misses."""
    return db.list_ui_events(start, end, kind, limit)


@mcp.tool()
def get_activity(start: str | None = None, end: str | None = None, kind: str | None = None,
                 limit: int = 200) -> list[dict]:
    """The raw activity record, newest first (task_completed, test_started, wrapup_finished, ...),
    each with who did it (ui or claude)."""
    return db.get_activity(start, end, kind, limit)


@mcp.tool()
def list_subtasks(task_id: int | None = None, include_completed: bool = True) -> list[dict]:
    """Subtasks of one task (or of every task if task_id is omitted), in the order added."""
    return db.list_subtasks(task_id, include_completed)


@mcp.tool()
def add_subtask(task_id: int, title: str, status: str = "Planned", priority: str = "Medium",
                owner: str | None = None, due_date: str | None = None,
                owners: list[str | int] | None = None) -> dict:
    """Add a subtask under a task: a small step with its own status, priority, owner(s) and due date.
    Subtasks don't appear in the Top 3, weekly update or calendar; only their parent does."""
    extra = {} if owners is None else {"owners": owners}
    return db.add_subtask(task_id, title, status=status, priority=priority, owner=owner,
                          due_date=due_date, **extra)


@mcp.tool()
def update_subtask(subtask_id: int, title: str | None = None, status: str | None = None,
                   priority: str | None = None, owner: str | None = None,
                   due_date: str | None = None, owners: list[str | int] | None = None) -> dict:
    """Update only the fields you pass (pass "" to clear owner or due_date; owners replaces the owner list)."""
    given = {k: v for k, v in dict(title=title, status=status, priority=priority, owner=owner,
                                   owners=owners, due_date=due_date).items() if v is not None}
    return db.update_subtask(subtask_id, **given)


@mcp.tool()
def complete_subtask(subtask_id: int) -> dict:
    """Mark a subtask Completed."""
    return db.complete_subtask(subtask_id)


@mcp.tool()
def delete_subtask(subtask_id: int) -> dict:
    """Permanently delete a subtask and its comments. Prefer complete_subtask; confirm first."""
    return db.delete_subtask(subtask_id)


@mcp.tool()
def set_top3(task_ids: list[int]) -> list[dict]:
    """Replace Today's Top 3 with exactly these task ids; list position = rank (first is #1).
    Pass fewer than 3 to leave slots empty, or [] to clear it."""
    return db.set_top3(task_ids)


@mcp.tool()
def add_test(title: str, hypothesis: str | None = None, informing_data: str | None = None,
             status: str = "Planned", loop: str | None = None, channels: list[str] | None = None,
             project: str | None = None, owner: str | None = None,
             primary_metric: str | None = None, design: str | None = None,
             start_date: str | None = None, end_date: str | None = None,
             next_step: str | None = None, writeup: dict | None = None,
             owners: list[str | int] | None = None) -> dict:
    """Create an experiment record. owners: one or more people (names or ids), first is primary. informing_data: one item per line. design: guardrail,
    split, sample size. writeup: structured write-up object; its `rev` key is the revenue link
    {"how": one sentence on how the test could move revenue, "size": "Small|Medium|Large",
    "est": optional text such as "~$4k a month"}. Leave it out rather than guess."""
    return db.add_test(title, hypothesis=hypothesis, informing_data=informing_data, status=status,
                       loop=loop, channels=channels, project=project, owner=owner,
                       primary_metric=primary_metric, design=design, start_date=start_date,
                       end_date=end_date, next_step=next_step, writeup=writeup,
                       **({} if owners is None else {"owners": owners}))


@mcp.tool()
def update_test(test_id: int, title: str | None = None, hypothesis: str | None = None,
                informing_data: str | None = None, status: str | None = None,
                loop: str | None = None, channels: list[str] | None = None,
                project: str | None = None, owner: str | None = None,
                primary_metric: str | None = None, design: str | None = None,
                start_date: str | None = None, end_date: str | None = None,
                result: str | None = None, result_note: str | None = None,
                next_step: str | None = None, writeup: dict | None = None,
                owners: list[str | int] | None = None) -> dict:
    """Update only the fields you pass (owners replaces the owner list). status: Planned|Running|Won|Lost|Inconclusive.
    writeup REPLACES the whole write-up object (get_test first and send it back with your change);
    its `rev` key holds the revenue link: {"how", "size": Small|Medium|Large, "est"}."""
    given = {k: v for k, v in dict(
        title=title, hypothesis=hypothesis, informing_data=informing_data, status=status,
        loop=loop, channels=channels, project=project, owner=owner, primary_metric=primary_metric,
        design=design, start_date=start_date, end_date=end_date, result=result,
        result_note=result_note, next_step=next_step, writeup=writeup, owners=owners).items() if v is not None}
    return db.update_test(test_id, **given)


@mcp.tool()
def close_test(test_id: int, status: str, result: str | None = None,
               result_note: str | None = None, next_step: str | None = None) -> dict:
    """Close a test. status: Won|Lost|Inconclusive. result is short ("+0.9 pt"); result_note
    gives context ("92% confident, not yet significant")."""
    return db.close_test(test_id, status, result, result_note, next_step)


@mcp.tool()
def delete_test(test_id: int) -> dict:
    """Permanently delete a test. Confirm with Jack first."""
    return db.delete_test(test_id)


@mcp.tool()
def list_groups(kind: str) -> list[dict]:
    """Ordered project groups for tasks (kind='task') or test groups (kind='test')."""
    return db.list_groups(kind)


@mcp.tool()
def set_groups(kind: str, names: list[str]) -> list[dict]:
    """Create missing groups and set their order to exactly `names`."""
    return db.set_groups(kind, names)


@mcp.tool()
def reorder_items(kind: str, project: str | None, ids: list[int]) -> list[int]:
    """Set the order of tasks (kind='task') or tests (kind='test') inside one project/test group, as shown
    in the app. An id listed here that is in another group moves into this one at that spot. Items in
    the group but not listed keep their order after the listed ones. project=None means no project."""
    return db.reorder_items(kind, project, ids)


@mcp.tool()
def reorder_subtasks(task_id: int, ids: list[int]) -> list[int]:
    """Set the order of one task's subtasks (ids of that task's subtasks, in the order you want)."""
    return db.reorder_subtasks(task_id, ids)


@mcp.tool()
def rename_group(kind: str, old: str, new: str) -> list[dict]:
    """Rename a group; everything in it follows."""
    return db.rename_group(kind, old, new)


@mcp.tool()
def delete_group(kind: str, name: str, move_to: str | None = None) -> list[dict]:
    """Delete a group; its items move to `move_to` (required if it isn't empty)."""
    return db.delete_group(kind, name, move_to)


@mcp.tool()
def add_comment(entity_type: str, entity_id: int, body: str, author: str = "Claude") -> dict:
    """Comment on a task, test, subtask or campaign. entity_type: task|test|subtask|campaign. Author is plain text
    (default Claude)."""
    return db.add_comment(entity_type, entity_id, author, body)


@mcp.tool()
def list_comments(entity_type: str, entity_id: int) -> list[dict]:
    """Comments on one task, test, subtask or campaign, oldest first."""
    return db.list_comments(entity_type, entity_id)


@mcp.tool()
def update_comment(comment_id: int, body: str) -> dict:
    """Change the text of one comment. Edits made more than 5 minutes after posting are marked with an edited time
    (`edited_at`). Edit your own comments, or ask Jack before changing his."""
    return db.update_comment(comment_id, body)


@mcp.tool()
def delete_comment(comment_id: int) -> dict:
    """Delete one comment. Confirm with Jack first."""
    return db.delete_comment(comment_id)


@mcp.tool()
def add_attachment(entity_type: str, entity_id: int, url: str, title: str | None = None,
                   note: str | None = None) -> dict:
    """Attach a link (completed work, a doc, a reference) to a task, subtask, test or campaign.
    entity_type: task|subtask|test|campaign. http(s) links (title defaults to the site name), or a Notebook page or
    board as #notebook/<note id>, or one code card on a board as #notebook/<note id>/card/<card id>."""
    return db.add_attachment(entity_type, entity_id, url, title, note)


@mcp.tool()
def add_file_attachment(entity_type: str, entity_id: int, path: str, title: str | None = None,
                        note: str | None = None) -> dict:
    """Attach a picture or PDF from this computer (PNG, JPG, GIF, WebP or PDF, up to 10 MB) to a task, subtask, test
    or campaign: a screen capture or a finished deck as proof of completed work. entity_type: task|subtask|test|campaign.
    The title defaults to the file's name, the note to its type and size."""
    try:
        with open(path, "rb") as f:
            data = f.read(db.UPLOAD_MAX + 1)
    except OSError as e:
        raise db.DashboardError(f"can't read {path}: {e.strerror}")
    return db.add_file_attachment(entity_type, entity_id, data, os.path.basename(path), title, note)


@mcp.tool()
def list_attachments(entity_type: str, entity_id: int) -> list[dict]:
    """Links and files attached to one task, subtask, test or campaign, oldest first (kind 'file' = an uploaded
    picture or PDF, its url served by the app)."""
    return db.list_attachments(entity_type, entity_id)


@mcp.tool()
def delete_attachment(attachment_id: int) -> dict:
    """Remove one attached link or file. Confirm with Jack first."""
    return db.delete_attachment(attachment_id)


# --------------------------------------------------------------- notebook

@mcp.tool()
def get_notebook() -> dict:
    """The Notebook tree: every folder (parent_id null = top level, note_count) and every note's details
    (folder_id, parent_id for sub-pages, title, icon, favorite, version, preview). No bodies: use get_note."""
    return db.get_notebook()


@mcp.tool()
def get_campaign_notebook(campaign_id: int) -> dict:
    """One campaign's own notes: its folders and pages laid out like the Notebook (no bodies; read a page with
    get_note). These never appear in get_notebook or search_notes unless you pass campaign_id."""
    return db.get_campaign_notebook(campaign_id)


@mcp.tool()
def list_notes(folder_id: int | None = None, trashed: bool = False, favorites: bool = False,
               campaign_id: int | None = None) -> list[dict]:
    """Note details without bodies. folder_id: just that folder. trashed: what's in the Trash.
    favorites: starred notes only. campaign_id: that campaign's own notes instead of the Notebook's."""
    return db.list_notes(folder_id, trashed, favorites, campaign_id)


@mcp.tool()
def get_note(note_id: int, include_doc: bool = False) -> dict | None:
    """One note as markdown, with its details, version, outgoing links, backlinks and sub-pages.
    include_doc=True also returns the editor's JSON document (needed only to edit formatting precisely).
    A note with kind 'board' is a whiteboard: its markdown is an outline (frames, text, images, embeds,
    and arrows as "A" → "B")."""
    return db.get_note(note_id, markdown=True, include_doc=include_doc)


@mcp.tool()
def search_notes(q: str, limit: int = 20, folder_id: int | None = None, campaign_id: int | None = None) -> list[dict]:
    """Search note titles and text; every word must appear, word starts match. Title hits rank first;
    snippet marks matches with « ». Searches the Notebook, or one campaign's own notes with campaign_id."""
    return db.search_notes(q, limit, folder_id, campaign_id)


@mcp.tool()
def add_note(title: str, markdown: str | None = None, folder_id: int | None = None,
             parent_id: int | None = None, icon: str | None = None, favorite: bool = False,
             kind: str = "page", campaign_id: int | None = None) -> dict:
    """Create a note. campaign_id makes it one of that campaign's own notes (never shown in the Notebook; it may
    link to Notebook pages, not the other way round). markdown supports # headings (1-6), - / 1. lists (nested by indent), - [ ] checklists,
    > quotes, > [!NOTE] / [!TIP] / [!WARNING] callouts, ``` code, ---, | tables |, ![alt](url) images, links,
    **bold** *italic* ~~strike~~ `code` ==highlight== <u>underline</u> <sup>/<sub>, and [[Note title]] to
    link another note (matched by title). folder_id null = top level; parent_id makes it a sub-page.
    icon: one emoji. kind='board' makes an empty whiteboard instead (no markdown); Jack draws on it."""
    return db.add_note(title, folder_id=folder_id, parent_id=parent_id, markdown=markdown, icon=icon,
                       favorite=favorite, kind=kind, campaign_id=campaign_id)


@mcp.tool()
def append_to_note(note_id: int, markdown: str, base_version: int | None = None) -> dict:
    """Add markdown to the end of a note, keeping everything already there (including formatting the
    markdown can't express). Prefer this to update_note for adding to a note Jack wrote."""
    return db.append_to_note(note_id, markdown, base_version)


@mcp.tool()
def update_note(note_id: int, base_version: int | None = None, title: str | None = None,
                markdown: str | None = None, doc: dict | None = None, icon: str | None = None,
                font: str | None = None, favorite: bool | None = None, full_width: bool | None = None,
                small_text: bool | None = None) -> dict:
    """Change a note. markdown or doc REPLACES the whole body (colours, alignment and fonts the markdown
    can't express are lost, so for additions use append_to_note). base_version = the version from get_note;
    if Jack saved since, nothing changes and the error says so (re-read and try again). font:
    default|serif|mono. icon '' clears it."""
    fields = {k: v for k, v in (("title", title), ("markdown", markdown), ("doc", doc), ("icon", icon),
                                ("font", font), ("favorite", favorite), ("full_width", full_width),
                                ("small_text", small_text)) if v is not None}
    return db.update_note(note_id, base_version, **fields)


@mcp.tool()
def move_note(note_id: int, folder_id: int | None = None, parent_id: int | None = None,
              position: int | None = None) -> dict:
    """Move a note into a folder (null = top level) or under another page (parent_id), at position
    (0 = first, null = last). Sub-pages come with it."""
    return db.move_note(note_id, folder_id, parent_id, position)


@mcp.tool()
def reorder_notes(ids: list[int], folder_id: int | None = None, parent_id: int | None = None,
                  campaign_id: int | None = None) -> list[dict]:
    """Order the notes in one folder (or under one page); listed notes from elsewhere move in."""
    return db.reorder_notes(folder_id, parent_id, ids, campaign_id)


@mcp.tool()
def duplicate_note(note_id: int) -> dict:
    """Copy a note (without its sub-pages) right below the original."""
    return db.duplicate_note(note_id)


@mcp.tool()
def trash_note(note_id: int) -> dict:
    """Move a note and its sub-pages to the Trash (restore_note undoes it)."""
    return db.trash_note(note_id)


@mcp.tool()
def restore_note(note_id: int) -> dict:
    """Bring a note back from the Trash (to the top level if its folder is gone)."""
    return db.restore_note(note_id)


@mcp.tool()
def delete_note(note_id: int) -> dict:
    """Permanently delete a note that is already in the Trash, with its sub-pages. Confirm with Jack first."""
    return db.delete_note(note_id)


@mcp.tool()
def empty_note_trash(campaign_id: int | None = None) -> dict:
    """Permanently delete everything in the Notebook Trash (or one campaign's own Trash). Confirm with Jack first."""
    return db.empty_note_trash(campaign_id)


@mcp.tool()
def get_backlinks(note_id: int) -> list[dict]:
    """Notes that link to this note."""
    return db.get_backlinks(note_id)


@mcp.tool()
def get_card(note_id: int, card_id: str) -> dict:
    """One live code card on a board: its HTML, CSS, JS, name and page width (the board's get_note outline lists
    cards with their ids), plus the board's version for set_card_code."""
    return db.get_card(note_id, card_id)


@mcp.tool()
def set_card_code(note_id: int, card_id: str, base_version: int | None = None, html: str | None = None,
                  css: str | None = None, js: str | None = None, name: str | None = None,
                  width: int | None = None) -> dict:
    """Change a code card: html (a fragment, or a whole page), css, js, name, width (the page width it is laid out at:
    1440 desktop, 768 tablet, 390 phone). Only what you pass changes. Pass base_version from get_card / get_note so an
    edit Jack made since is never overwritten (you get an error instead: re-read and try again)."""
    return db.set_card_code(note_id, card_id, base_version, html, css, js, name, width)


@mcp.tool()
def add_card(note_id: int, html: str = "", css: str = "", js: str = "", name: str = "", width: int = 1440,
             beside: str | None = None, base_version: int | None = None) -> dict:
    """Add a live code card to a board: a real page (HTML/CSS/JS, runs sandboxed) drawn on the board. To turn a
    sketched frame into a page, read the board with get_note, write the page, and pass beside=<frame id> so the card
    lands next to the sketch. width: 1440 desktop, 768 tablet, 390 phone."""
    return db.add_card(note_id, html, css, js, name, width, beside, base_version)


@mcp.tool()
def list_note_folders(campaign_id: int | None = None) -> list[dict]:
    """Every Notebook folder (parent_id null = top level) with its note count, or one campaign's own."""
    return db.list_note_folders(campaign_id)


@mcp.tool()
def add_note_folder(name: str, parent_id: int | None = None, icon: str | None = None,
                    campaign_id: int | None = None) -> dict:
    """Create a folder (inside parent_id, or at the top level; campaign_id for one of a campaign's own)."""
    return db.add_note_folder(name, parent_id, icon, campaign_id)


@mcp.tool()
def update_note_folder(folder_id: int, name: str | None = None, icon: str | None = None) -> dict:
    """Rename a folder or change its icon ('' clears the icon)."""
    return db.update_note_folder(folder_id, name, icon)


@mcp.tool()
def move_note_folder(folder_id: int, parent_id: int | None = None, position: int | None = None) -> dict:
    """Move a folder inside another (null = top level), at position (null = last)."""
    return db.move_note_folder(folder_id, parent_id, position)


@mcp.tool()
def reorder_note_folders(ids: list[int], parent_id: int | None = None, campaign_id: int | None = None) -> list[dict]:
    """Order the folders inside parent_id (null = top level)."""
    return db.reorder_note_folders(parent_id, ids, campaign_id)


@mcp.tool()
def upload_file(path: str) -> dict:
    """Store an image from this computer (PNG, JPG, GIF or WebP, up to 10 MB) so a note can show it. Put the
    returned url in a note as markdown: ![caption](url "caption")."""
    try:
        with open(path, "rb") as f:
            data = f.read(db.UPLOAD_MAX + 1)
    except OSError as e:
        raise db.DashboardError(f"can't read {path}: {e.strerror}")
    return db.save_upload(data, os.path.basename(path))


@mcp.tool()
def list_files() -> list[dict]:
    """Stored images and PDFs, newest first, with how many notes (Trash included) and attachments use each."""
    return db.list_files()


@mcp.tool()
def prune_files(min_age_days: int = 7) -> dict:
    """Delete stored files no note or attachment uses any more and older than min_age_days. Backup copies are kept.
    Confirm with Jack first."""
    return db.prune_files(min_age_days)


@mcp.tool()
def delete_note_folder(folder_id: int) -> dict:
    """Delete a folder and its sub-folders; their notes go to the Trash (not deleted). Confirm with Jack first."""
    return db.delete_note_folder(folder_id)


@mcp.tool()
def upsert_kpi_def(metric_key: str, label: str, group: str = "Owned", loop: str | None = None,
                   unit: str | None = None, target: float | None = None, agg: str = "sum",
                   numerator_key: str | None = None, denominator_key: str | None = None,
                   fmt: str = "int", panel: str | None = None, headline: bool = False,
                   mature_days: int = 0) -> dict:
    """Define or edit a metric. group: Owned|Earned. agg: sum | avg | last (levels like a score)
    | ratio (needs numerator_key and denominator_key, shown as a percent). fmt:
    int|k|pct|usd|score. panel: organic|ai|klaviyo. headline = shown on Today. mature_days (ratios):
    read the ratio that many days back, for a cohort that needs time (trial_to_paid = 30)."""
    return db.upsert_kpi_def(metric_key, label, grp=group, loop=loop, unit=unit, target=target,
                             agg=agg, numerator_key=numerator_key, denominator_key=denominator_key,
                             fmt=fmt, panel=panel, headline=headline, mature_days=mature_days)


@mcp.tool()
def upsert_kpis(rows: list[dict], source: str = "claude_sync") -> dict:
    """Batch-write daily metric values: [{"metric_key":..., "date":"YYYY-MM-DD", "value":123}].
    Idempotent (re-running overwrites the same day). Ratio metrics are computed, not written.
    Only write numbers you actually pulled."""
    return db.upsert_kpis(rows, source)


@mcp.tool()
def ingest_feed(feed: str, rows: list[dict], data_through: str, source_system: str = "powerbi",
                source_refreshed_at: str | None = None, generated_at: str | None = None, restate: bool = False) -> dict:
    """Write one pull of an automated feed: every day up to data_through (a finished day), at least 7.
    Feeds and row fields:
      trials     {"date", "trials", "paid_30d"} by trial-start day (paid within 30 days so far), powerbi
      sales      {"date", "sales"} net sales in dollars (2 decimals), powerbi
      search     {"date", "clicks", "impressions"} Search Console site totals, gsc
      ai_traffic {"date", "sessions", "key_events"} GA4 sessions from AI assistants and their key events, ga4
    Checked first (no gaps, whole numbers except sales, clicks <= impressions, settled days not halved);
    a bad pull writes nothing and shows as the feed's error on Today. Re-sending days replaces them.
    source_system: powerbi|redshift|gsc|ga4|manual. restate=true only for a deliberate re-pull under a changed
    definition (lets settled days fall); never in the daily pull."""
    return db.ingest_feed(feed, rows, data_through, source_system, source_refreshed_at, generated_at, restate)


@mcp.tool()
def record_feed_error(feed: str, message: str, source_system: str | None = None) -> dict:
    """Record that a feed pull could not happen (the source didn't refresh, a query failed), so
    Today says so. Stored numbers are left alone."""
    return db.record_feed_error(feed, message, source_system)


@mcp.tool()
def get_feed_status(feed: str | None = None) -> dict | list[dict]:
    """Freshness of each automated feed: data_through, last success / attempt, last error, and
    status ok | error | stale | never."""
    return db.feed_status(feed)


@mcp.tool()
def import_kpis_csv(csv_text: str) -> dict:
    """Import metric values from CSV text with header metric_key,date,value. All-or-nothing."""
    return db.import_kpis_csv(csv_text)


@mcp.tool()
def define_breakdown(panel: str, table_key: str, title: str, columns: list[dict],
                     wide: bool = False) -> dict:
    """Define a Reporting table. columns: [{"key":"clicks","label":"Clicks","type":"int"}]
    with type name|int|txt|delta|dpt|share|money|status. The first column is the row label."""
    return db.define_breakdown(panel, table_key, title, columns, wide)


@mcp.tool()
def replace_breakdown(panel: str, table_key: str, as_of: str, rows: list[dict]) -> dict:
    """Replace one Reporting table's rows for a snapshot date: [{"label":"simple nursing",
    "clicks":6820,...}] in display order, keys matching the table's columns."""
    return db.replace_breakdown(panel, table_key, as_of, rows)


@mcp.tool()
def ingest_search_tables(start: str, end: str, queries: list[dict], pages: list[dict], brand: dict) -> dict:
    """Replace the Organic search tables (top queries, top pages, brand and non-brand) for start..end from raw
    Search Console numbers: queries / pages [{"label", "clicks", "impressions", "ly_clicks"}] most clicks first
    (ly_clicks = the same days 364 days earlier, null if none), brand {"brand": {"clicks", "impressions",
    "ly_clicks"}, "nonbrand": {...}} (brand = searches matching db.BRAND_REGEX). CTR, share and change are worked
    out here; a pull that doesn't check out writes nothing and shows as the search feed's error."""
    return db.ingest_search_tables(start, end, queries, pages, brand)


@mcp.tool()
def add_calendar_item(title: str, start_date: str, end_date: str | None = None,
                      kind: str = "event", loop: str | None = None,
                      notes: str | None = None, campaign_id: int | None = None,
                      color: str | None = None) -> dict:
    """Add a date-range calendar item (kind: event|proj|test). Tests and projects already
    appear from their own dates, so use this for one-off events. With campaign_id it is a
    milestone of that campaign (shown on the campaign's Overview and Calendar). color: blue,
    teal, green, violet, rose, yellow or grey (none = the default white)."""
    return db.add_calendar_item(title, start_date, end_date, kind, loop, notes, campaign_id, color)


@mcp.tool()
def update_calendar_item(item_id: int, title: str | None = None, start_date: str | None = None,
                         end_date: str | None = None, kind: str | None = None,
                         loop: str | None = None, notes: str | None = None,
                         campaign_id: int | None = None, color: str | None = None) -> dict:
    """Update only the fields you pass (campaign_id=0 detaches it from its campaign; color=""
    goes back to the default white)."""
    given = {k: v for k, v in dict(title=title, start_date=start_date, end_date=end_date,
                                   kind=kind, loop=loop, notes=notes,
                                   campaign_id=campaign_id, color=color).items() if v is not None}
    return db.update_calendar_item(item_id, **given)


@mcp.tool()
def delete_calendar_item(item_id: int) -> dict:
    """Delete a manual calendar item."""
    return db.delete_calendar_item(item_id)


@mcp.tool()
def replace_schedule(day: str, events: list[dict]) -> list[dict]:
    """Replace a day's synced timed meetings: [{"start_time":"09:00","end_time":"09:30",
    "title":"...","external_id":"<outlook id>"}]. Used by the daily Outlook sync."""
    return db.replace_schedule(day, events)


@mcp.tool()
def add_event(day: str, start_time: str, title: str, end_time: str | None = None) -> dict:
    """Add a manual timed block to a day's schedule."""
    return db.add_event(day, start_time, title, end_time)


@mcp.tool()
def set_setting(key: str, value: str | None) -> dict:
    """Set semester_start or prior_semester_start (YYYY-MM-DD; null clears), which drive the 'sem'
    period and comparison, or wrapup_time (HH:MM, 24 hour; default 17:00), when the wrap-up prompt
    appears."""
    return db.set_setting(key, value)


# ------------------------------------------------------------------ people / owners

@mcp.tool()
def list_people(include_archived: bool = False) -> list[dict]:
    """The people tasks, subtasks and tests can be assigned to, each with how many items they own
    (`assigned`). Archived people are left out unless include_archived."""
    return db.list_people(include_archived)


@mcp.tool()
def add_person(name: str, initials: str | None = None, role: str | None = None) -> dict:
    """Add someone to the owner list (initials are picked for you if omitted). An archived person with
    the same name is brought back."""
    return db.add_person(name, initials, role)


@mcp.tool()
def update_person(person_id: int, name: str | None = None, initials: str | None = None,
                  role: str | None = None) -> dict:
    """Rename someone or change their initials or role."""
    return db.update_person(person_id, name, initials, role)


@mcp.tool()
def archive_person(person_id: int) -> dict:
    """Take someone off the owner list for new assignments; items they already own keep them."""
    return db.archive_person(person_id)


@mcp.tool()
def restore_person(person_id: int) -> dict:
    """Bring an archived person back onto the owner list."""
    return db.restore_person(person_id)


@mcp.tool()
def delete_person(person_id: int, unassign: bool = False) -> dict:
    """Delete someone permanently. Refused while they own anything unless unassign=true, which first
    removes them from those items. Prefer archive_person."""
    return db.delete_person(person_id, unassign)


@mcp.tool()
def set_owners(kind: str, entity_id: int, owners: list[str | int]) -> dict:
    """Set the full owner list of a task, subtask or test (kind: task|subtask|test). owners are names
    or person ids; the first is the primary owner. [] clears them."""
    return db.set_owners(kind, entity_id, owners)


# -------------------------------------------------------------------- campaigns

@mcp.tool()
def list_campaigns(status: str | None = None) -> list[dict]:
    """Campaigns (Open first, then Planning, then Closed), each with a health summary: tasks done/total,
    overdue, no owner/date/revenue note, tasks due after ready_by, per-workstream progress, milestones and
    the next milestone. status: Planning|Open|Closed."""
    return db.list_campaigns(status)


@mcp.tool()
def get_campaign(campaign_id: int) -> dict:
    """One campaign: objective, dates, workstreams, notes, close-out note, health summary,
    milestones and every task tagged to it (finished ones included)."""
    return db.get_campaign(campaign_id)


@mcp.tool()
def add_campaign(name: str, objective: str | None = None, success_metric: str | None = None,
                 target: str | None = None, why: str | None = None, start_date: str | None = None,
                 end_date: str | None = None, ready_by: str | None = None,
                 workstreams: list[str] | None = None, notes: str | None = None,
                 project: str | None = None) -> dict:
    """Create a campaign (starts in Planning). objective = one sentence; success_metric = what you
    will judge it by; leave target blank until Jack sets it (never guess a number); why = how it ties
    to revenue; start_date/end_date = the live window; ready_by = everything built and scheduled by.
    project = the project its tasks are filed under on the Projects board (default: one named after
    the campaign). Add milestones with add_calendar_item(campaign_id=...), tasks with add_task(campaign_id=...)."""
    return db.add_campaign(name, objective=objective, success_metric=success_metric, target=target,
                           why=why, start_date=start_date, end_date=end_date, ready_by=ready_by,
                           workstreams=workstreams, notes=notes, project=project)


@mcp.tool()
def update_campaign(campaign_id: int, name: str | None = None, objective: str | None = None,
                    success_metric: str | None = None, target: str | None = None,
                    why: str | None = None, start_date: str | None = None,
                    end_date: str | None = None, ready_by: str | None = None,
                    workstreams: list[str] | None = None, notes: str | None = None,
                    close_note: str | None = None, project: str | None = None) -> dict:
    """Update only the fields you pass (pass "" to clear one). workstreams REPLACES the list (send
    the full list in order); a workstream left out is cleared on its tasks. project re-files the
    campaign's tasks from its old project to this one (it can't be cleared). Status changes use
    open_campaign / close_campaign / reopen_campaign."""
    given = {k: v for k, v in dict(
        name=name, objective=objective, success_metric=success_metric, target=target, why=why,
        start_date=start_date, end_date=end_date, ready_by=ready_by, workstreams=workstreams,
        notes=notes, close_note=close_note, project=project).items() if v is not None}
    return db.update_campaign(campaign_id, **given)


@mcp.tool()
def rename_workstream(campaign_id: int, old: str, new: str) -> dict:
    """Rename one workstream of a campaign; its tasks follow."""
    return db.rename_workstream(campaign_id, old, new)


@mcp.tool()
def set_workstream_lead(campaign_id: int, workstream: str, person: str | None = None) -> dict:
    """Name who leads one workstream of a campaign (one person, shown beside it and in the campaign's `leads` as
    {workstream: person id}). `person` is a person id or name from list_people (a new name adds them); leave it out
    to clear the lead. Archived people can't be picked."""
    return db.set_workstream_lead(campaign_id, workstream, person)


@mcp.tool()
def open_campaign(campaign_id: int) -> dict:
    """Planning -> Open (stamps opened_at the first time)."""
    return db.open_campaign(campaign_id)


@mcp.tool()
def close_campaign(campaign_id: int, close_note: str | None = None) -> dict:
    """Close a campaign. close_note = what happened and what to change next time. Closing with
    unfinished tasks is allowed; health.open in the result says how many. Ask Jack before closing."""
    return db.close_campaign(campaign_id, close_note)


@mcp.tool()
def reopen_campaign(campaign_id: int) -> dict:
    """Closed -> Open again."""
    return db.reopen_campaign(campaign_id)


@mcp.tool()
def delete_campaign(campaign_id: int) -> dict:
    """Permanently delete a campaign with its milestones and comments; its tasks are kept, untagged.
    Confirm with Jack first."""
    return db.delete_campaign(campaign_id)


@mcp.tool()
def export_all() -> dict:
    """Dump every table as JSON (for review or moving data elsewhere)."""
    return db.export_all()


@mcp.tool()
def backup_db() -> dict:
    """Write a timestamped copy of the database to data/backups/."""
    return {"path": db.backup()}


@mcp.tool()
def get_changelog(limit: int | None = None) -> dict:
    """The app's own release history (CHANGELOG.md), newest first, plus the version running now and
    whether a newer one is waiting for a restart. Each release: version, date (approx=True if rough),
    title, milestone, summary, sections [{kind: Added|Changed|Fixed|Removed, items}]."""
    return db.get_changelog(limit)


if __name__ == "__main__":
    mcp.run()
