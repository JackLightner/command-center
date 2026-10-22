# Free-trial feed (automatic, every morning)

How the Today page gets free trial starts and trial-to-paid without anyone running anything.

**Running now (since 2026-10-21): on the PC.** The Claude desktop app's scheduled task "Morning trials pull"
(daily 5:00 am, prompt in `tools/morning-pull.md`) runs as soon as the app opens after Jack signs in (the app is
set to open at sign-in). It runs the same saved query and `build_payload.py --out data/local-pull`, then
`python app/feeds.py ingest-dir data/local-pull`, so nothing goes through GitHub. It skips if today's pull already
succeeded. The cloud routine below needs Claude's GitHub access, which is waiting for company approval; when it
lands, create the routine and pause the desktop task.

## The cloud routine (ready, not yet running)

```
7:00 am  Claude routine (cloud) ── Power BI connector ──> "Free Trial Waterfall Chart" model
            │ runs queries/trials.dax, checks the copy (build_payload.py)
            ▼
         GitHub  JackLightner/command-center (private), branch feeds:  trials.json / trials.error.json
            ▲
            │ git pull every 15 min while the dashboard runs (app/feeds.py)
         Jack's PC: data/feeds  ──> db.ingest_feed  ──> kpi_snapshots + data_feeds  ──> Today
```

The cloud can't reach the PC, and the PC needn't be on at 7 am: whatever the routine published is picked
up the next time the dashboard runs. The `feeds` branch only holds daily totals; the app's code is on `main`.

## What is pulled
- **free_trial_starts**: distinct trial ids by trial-start day (`Overall[startdate]`).
- **paid_from_trials**: of those, the ones with a `SALE` order within 30 days of the trial start. Recent days
  are still filling up, so every pull re-sends the last 65 days.
- **data_through** = the day before the newest order in the model. The model refreshes once a day around
  8:05 pm Eastern and holds orders up to that morning, so at 7 am the newest finished day is two days back.
- **Trial to paid** on Today = paid_from_trials / free_trial_starts for the trials that started 30 days before
  the chosen window (`kpi_defs.mature_days = 30`), so every trial counted has had its full 30 days. The card
  says which trials ("Trials started Aug 22 – Sep 20"). This is not the Power BI report's "CVR", which only
  counts a payment in the same calendar month as the trial.

## Checks (a bad pull writes nothing)
1. Routine: refresh history must show a completed refresh in the last 30 hours.
2. `build_payload.py`: the copied rows must add up to the query's own totals, with no gaps, a finished
   data_through, and paid ≤ trials.
3. `feeds.check_totals` + `db.ingest_feed` check it all again, and refuse a pull that halves a settled day
   (older than 7 days), which would mean the model changed.
Every attempt is recorded in `data_feeds`. Today shows "Last pull failed; showing Oct 20" or "Stale: data is 4
days old" (more than 3 days behind) under the trial cards; hover for the reason.

## Set up the routine (once)
1. The `feeds` branch of `JackLightner/command-center` (private) holds a copy of `tools/feeds-repo/` with no
   history of its own (an orphan branch). After changing the template, copy it onto that branch and push.
2. It is cloned on the PC into the dashboard's data folder (done 2026-10-21):
   `git clone -b feeds --single-branch https://github.com/JackLightner/command-center.git data/feeds`
   (Git Credential Manager keeps the sign-in; nothing goes in the repo).
3. At claude.ai/code/routines → New routine: repository `JackLightner/command-center`, connector **Power BI** only
   (remove the rest), prompt = the text in `ROUTINE.md` below the line, schedule daily at 7:00 am. The prompt
   switches to `feeds` and pushes only there (never `main`).
4. Click **Run now** once and check: the repository gets a `trials.json` commit, and within 15 minutes Today's
   trial cards say "Through <date>" with no warning (`python app/feeds.py sync` pulls it right away).

## By hand
- `python app/feeds.py sync`: pull data/feeds and ingest what's new.
- `python app/feeds.py ingest FILE`: load one payload (used for the 842-day backfill from 2024-07-01).
- MCP `ingest_feed` / `record_feed_error` / `get_feed_status`; API `/api/feeds`, `/api/feeds/<feed>/ingest|error`,
  `/api/feeds/sync`.

## Moving to Redshift later
Replace only the fetcher: a script on the PC (or anywhere) queries Redshift for the same three numbers per day
and either writes `trials.json` in the same shape or calls `db.ingest_feed(..., source_system="redshift")`.
Checks, storage, Today and the tests stay as they are.
