# Klaviyo feed: build plan

Goal: campaign revenue and lifecycle (flow) revenue from Klaviyo's REST API, pulled once a day inside the app,
shown in Reporting (Klaviyo) and the Lifecycle block on Today in place of sample data.

## Decisions to confirm before building
1. Daily totals only, or also the per-campaign and per-flow tables? (Plan assumes both.)
2. "Lifecycle" = Klaviyo flows (welcome, abandoned cart, post-purchase, ...). Confirm.
3. Revenue metric = Klaviyo's "Placed Order". Confirm, or name another.
4. Daily pull time (default 06:00 local).

## Credentials
- `KLAVIYO_API_KEY` is a Windows user environment variable (read-only key: campaigns, flows, metrics).
  Never in the repo, database, logs or error text. Missing key = the feed's error says so, nothing crashes.

## Steps (each is its own commit, test.bat first, CHANGELOG entry per CLAUDE.md)

### 1. db.py: metrics and feed (0.54.0)
- New `kpi_defs` rows (sum, USD): `klaviyo_campaign_revenue`, `klaviyo_flow_revenue`; optional
  `klaviyo_campaign_recipients`, `klaviyo_flow_recipients` for revenue per recipient.
- New feed `klaviyo` in `FEEDS` (fields -> metrics, `decimals` for cents, `stale_after_days` 2).
- `restate` handling: Klaviyo credits orders to a send for days afterwards, so recent days are revised.
  The pull re-sends the last 7 days; upward revisions pass `ingest_feed`, and a deliberate drop uses `restate=True`.
- Breakdown tables via `define_breakdown` / `replace_breakdown`: `klaviyo_campaigns`
  (name, sent date, recipients, orders, revenue, revenue per recipient) and `klaviyo_flows`
  (flow, recipients, orders, revenue, share). Period = last 30 finished days.
- No SQL outside db.py. API route + MCP tool only if the feed needs one beyond `ingest_feed`.

### 2. app/klaviyo.py: the fetcher (no SQL)
- stdlib `urllib` (no new dependency). Headers: `Authorization: Klaviyo-API-Key`, `revision`, `accept`.
- One-time lookup of the Placed Order metric id, kept as a setting (`klaviyo_metric_id`).
- Calls: `campaign-series-reports` and `flow-series-reports` (daily interval) for the feed;
  `campaign-values-reports` and `flow-values-reports` for the tables; names via campaign / flow list endpoints.
- Spacing and retry: the reports endpoints have tight per-minute and per-day limits, so one call at a time,
  honour `Retry-After`, give up after a few tries and record the error.
- Validation before handing to db: finished days only, whole days, no gaps, numbers not strings.
- CLI like feeds.py: `klaviyo.py pull [--days N]` and `klaviyo.py check` (key present, metric found, one tiny call).

### 3. api.py: the daily job
- `run_klaviyo_if_due()` modelled on `run_weekly_if_due()`: never raises, runs from the existing background thread
  every few minutes, pulls once per day after the set time, skips if today already succeeded, so a laptop that was off
  catches up on first open. Success/failure lands in `data_feeds` (data_through, last_error) and `feed_status()`.
- Setting `klaviyo_pull_time` (default 06:00). API `POST /api/feeds/klaviyo/sync` for "pull now".

### 4. Front end
- live.js: `FEED_OF` maps the new cards to `klaviyo`; stale/failed warning reuses `cardNotes`.
- Reporting (Klaviyo) tab: mark metrics `live` and load the two tables the way `setOrganic` / `setAi` do
  (`setLivePanel`), leave anything Klaviyo doesn't supply labelled sample.
- Today Lifecycle channel block: real flow revenue. test_web.py checks any mockup global we hook.
- Mockup changes go in `mockups/board.html`, then run build_web.py. Never edit `web/index.html`.

### 5. Tests (throwaway DBs, never data/dashboard.db)
- `test_klaviyo.py`: fake HTTP replies -> db rows, revision overwrite, rate-limit retry, missing key, bad reply writes nothing.
- Extend test_db / test_api / test_mcp / test_web for the new metrics, feed and hooks.

### 6. Docs
- `docs/klaviyo-feed.md`: key setup, scopes, what is pulled, what attribution revisions look like.
- CLAUDE.md: a Klaviyo paragraph under Data feeds.

## Order and size
1 -> 2 -> 3 can ship with real numbers in the API before any UI work; 4 follows. Roughly four commits.

## Risks
- Report endpoint limits: mitigated by one daily pull and spacing.
- Attribution restating: mitigated by the 7-day re-pull; the UI should say "last 7 days may still change" only if Jack wants it
  (see no-ui-explainers memory: default is no explainer).
- Klaviyo API revisions change field names: pin one revision and keep it in one constant.
