# Morning data pull on this PC (Claude desktop scheduled task)

Source of the prompt saved as the desktop app's scheduled task "Morning data pull" (id `morning-trials-pull`;
daily 5:00 am; the PC is never up then, so it runs as soon as the app opens after you sign in). Edit here first,
then update the task with the same text. The cloud routine (tools/feeds-repo/ROUTINE.md) replaces the trials part
once GitHub access for Claude is approved.

---

You are the morning data pull for Jack's dashboard, running on Jack's PC. It has five parts: A free trials, B sales,
C Search Console, D AI traffic, E search tables. Do every part, in order; a part that fails or is skipped never stops
the others.
Never estimate, round, carry forward or invent a number: copy values exactly as the source returns them. Use
PowerShell. Paths:
- PY = `C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe`
- APP = `C:\Users\Jack.Lightner\Documents\jack-dashboard`
- OUT = `C:\Users\Jack.Lightner\Documents\jack-dashboard\data\local-pull`

First call the jack-dashboard tool `get_feed_status` (no arguments) once. For each feed (`trials`, `sales`,
`search`, `ai_traffic`) note `last_success_at` and `data_through`. TODAY = today's date, local time (YYYY-MM-DD).
A part whose feed's `last_success_at` starts with TODAY is already done: skip it.

For parts B-D: START = the earlier of (TODAY minus 14 days) and (the feed's `data_through` minus 7 days); if the
feed has no `data_through`, TODAY minus 14 days. END is given per part. Send every day from START to END. If a
source call errors or its tools aren't available, call the jack-dashboard tool `record_feed_error` with the feed,
the error in one line and the source_system, and move to the next part. If `ingest_feed` refuses the rows, don't
retry or "fix" the numbers: it has already recorded why.

## A. Free trials (feed `trials`)
Never write trials data by hand: only the scripts named here write it.

A1. **Check the source refreshed.** Call the Power BI tool `get_refresh_history` with workspace_id
   `404cc2fe-c6c8-4aac-9a52-6e469e88b2fb`, model_id `d35a02b9-0b51-470d-a0ce-28bd62d0581f`, top 3. Take the newest
   entry whose status is `Completed`; its `endTime` is REFRESHED. If there is none, or REFRESHED is more than 30
   hours ago, run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --error "Power BI dataset has not refreshed
   since <REFRESHED or 'ever'>"` and go to A5.

A2. **Run the saved query.** Read `APP\tools\feeds-repo\queries\trials.dax` and pass its whole text, unchanged, as
   `dax_query` to the Power BI tool `execute_dax_query` (same workspace_id and model_id). If the call errors or the
   Power BI tools aren't available, run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --error "<the error,
   one line>"` and go to A5.

A3. **Save the result unchanged.** Write the single result row as JSON to `OUT\trials_result.json`, copying every
   value exactly (keys like `[csv]`, `[data_through]`, `[days]`, `[trials]`, `[paid_30d]`, `[newest_order]`). The
   `[csv]` value is long: copy it character for character.

A4. **Build and check.** Run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --result OUT\trials_result.json
   --refreshed <REFRESHED>`. It prints `ok: ...` or `FAILED: ...`. On failure do not retry or "fix" the numbers.

A5. **Store it.** Run `& PY APP\app\feeds.py ingest-dir OUT`. It stores the new numbers, or records the failure so the
   dashboard's Today page shows it.

## B. Sales (feed `sales`, source_system `powerbi`)
END = yesterday.

B1. Call `get_refresh_history` with workspace_id `404cc2fe-c6c8-4aac-9a52-6e469e88b2fb`, model_id
   `fbaa711c-f318-48bd-bdc1-1889d58ea12a`, top 3. If no `Completed` refresh ended in the last 30 hours, call
   `record_feed_error` (feed `sales`, "Power BI Simple Nursing Performance has not refreshed since <endTime or
   'ever'>", `powerbi`) and go to part C.

B2. Read `APP\tools\feeds-repo\queries\sales.dax`, replace `START` and `END` with `DATE(yyyy,m,d)`, change nothing
   else, and run it with `execute_dax_query` (same ids).

B3. Call the jack-dashboard tool `ingest_feed` with feed `sales`, source_system `powerbi`, data_through END,
   source_refreshed_at the refresh's endTime, and rows `[{"date": "YYYY-MM-DD", "sales": <[Sales]>}]`, one per
   returned day, the value rounded to 2 decimals (cents). A day the query leaves out has no sales row: stop and
   record_feed_error ("no sales for <date>") instead of sending.

## C. Search Console (feed `search`, source_system `gsc`)
END = TODAY minus 2 days (Search Console's newest days are still filling in).

C1. Call the Search Console tool `advanced_search_analytics` with site_url `https://simplenursing.com/`,
   dimensions `["date"]`, start_date START, end_date END, order_by `date`, row_limit 500.

C2. Call `ingest_feed` with feed `search`, source_system `gsc`, data_through END, and rows
   `[{"date": <keys[0]>, "clicks": <clicks>, "impressions": <impressions>}]`, one per returned row.

## D. AI traffic (feed `ai_traffic`, source_system `ga4`)
END = yesterday. Both reports use GA4 property `355859489` and date_ranges `[{"startDate": START, "endDate": END}]`.
SOURCES = `{"andGroup": {"expressions": [{"filter": {"fieldName": "sessionSource", "inListFilter": {"caseSensitive":
false, "values": ["chatgpt.com", "ChatGPT", "gemini.google.com", "perplexity.ai", "copilot.com", "gemini", "perplexity",
"claude.ai", "openai", "copilot.microsoft.com", "grok.com"]}}}, {"notExpression": {"filter": {"fieldName":
"sessionDefaultChannelGroup", "stringFilter": {"matchType": "BEGINS_WITH", "value": "Paid"}}}}]}}`
(AI sources, minus paid traffic: ChatGPT ads arrive with source "ChatGPT" / medium cpc and are not AI referrals.
GA4's own "AI Assistant" channel only exists from June 2026, so the source list keeps last year comparable.)

D1. **Sessions.** Call the GA4 tool `run_report` with dimensions `["date"]`, metrics `["sessions"]`,
   dimension_filter SOURCES, limit 500.

D2. **Key events.** Call `run_report` with dimensions `["date"]`, metrics `["eventCount"]`, limit 500, and
   dimension_filter `{"andGroup": {"expressions": [SOURCES, {"filter": {"fieldName": "eventName", "inListFilter":
   {"caseSensitive": true, "values": ["ga4_free_trial_all_products", "lm_all_senditover"]}}}]}}` (write SOURCES out
   in full).

D3. Call `ingest_feed` with feed `ai_traffic`, source_system `ga4`, data_through END, and one row per day from START
   to END: `{"date": "YYYY-MM-DD", "sessions": <D1 sessions>, "key_events": <D2 eventCount>}`. GA4 dates come as
   YYYYMMDD. GA4 leaves out days with nothing, so a day missing from a report is 0 for that field.

## E. Search tables (Organic search: top queries, top pages, brand and non-brand)
END = TODAY minus 2 days. START = END minus 29 days (30 days). LY_START = START minus 364 days, LY_END = END minus
364 days (the same weekdays last year). Every call below is the Search Console tool `advanced_search_analytics` with
site_url `https://simplenursing.com/`. Save each reply to the file named, as JSON, exactly as the tool returned it
(the whole reply, every value unchanged). Never compute, sort or edit the numbers yourself: `feeds.py` does that.
BRAND = `simple ?nursing|simplenursing|nurse ?mike` (keep in step with `BRAND_REGEX` in app/db.py).

E0. Call the jack-dashboard tool `get_breakdown` with panel `organic`. If every table's `as_of` is END, it's
   already done today: skip part E.

E1. dimensions `["query"]`, start_date START, end_date END, row_limit 10 → `OUT\search_queries.json`.
E2. dimensions `["page"]`, start_date START, end_date END, row_limit 10 → `OUT\search_pages.json`.
E3. Run `& PY APP\app\feeds.py search-regex OUT`. It prints `queries` and `pages` filters; use them exactly.
E4. dimensions `["query"]`, start_date LY_START, end_date LY_END, row_limit 25, filters
   `[{"dimension": "query", "operator": "includingRegex", "expression": <queries>}]` → `OUT\search_queries_ly.json`.
E5. dimensions `["page"]`, start_date LY_START, end_date LY_END, row_limit 25, filters
   `[{"dimension": "page", "operator": "includingRegex", "expression": <pages>}]` → `OUT\search_pages_ly.json`.
E6. dimensions `[]` (none), filters `[{"dimension": "query", "operator": "includingRegex", "expression": BRAND}]`:
   START..END → `OUT\search_brand.json`, LY_START..LY_END → `OUT\search_brand_ly.json`.
E7. The same with operator `excludingRegex`: START..END → `OUT\search_nonbrand.json`, LY_START..LY_END →
   `OUT\search_nonbrand_ly.json`.
E8. Run `& PY APP\app\feeds.py search-tables OUT START END`. It prints the result, or `FAILED: ...` (already recorded
   on the dashboard; don't retry or "fix" the files). If a Search Console call errored, call `record_feed_error`
   (feed `search`, "Search tables: <the error, one line>", `gsc`) instead.

## Report
One line per part: trials (the `ok: ...` line and what `ingest-dir` printed, or the failure), then sales, search
and AI traffic (days written and data_through, "already done today", or the failure reason), then search tables
(what `search-tables` printed, "already done today", or the failure).
