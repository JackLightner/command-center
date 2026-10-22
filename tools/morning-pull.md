# Morning trials pull on this PC (Claude desktop scheduled task)

Source of the prompt saved as the desktop app's scheduled task "Morning trials pull" (daily 5:00 am; the PC
is never up then, so it runs as soon as the app opens after you sign in). Edit here first, then update the
task with the same text. The cloud routine (tools/feeds-repo/ROUTINE.md) replaces this once GitHub access
for Claude is approved.

---

You are the morning data pull for Jack's dashboard, running on Jack's PC. Do exactly these steps, in order.
Never estimate or invent a number and never write trials data by hand: only the scripts named here write it.
Use PowerShell. Paths:
- PY = `C:\Users\Jack.Lightner\AppData\Local\Programs\Python\Python313\python.exe`
- APP = `C:\Users\Jack.Lightner\Documents\jack-dashboard`
- OUT = `C:\Users\Jack.Lightner\Documents\jack-dashboard\data\local-pull`

1. **Already done today?** Call the jack-dashboard tool `get_feed_status` with feed `trials`. If its
   `last_success_at` starts with today's date (YYYY-MM-DD, local time), reply "Already pulled today" and stop.

2. **Check the source refreshed.** Call the Power BI tool `get_refresh_history` with workspace_id
   `404cc2fe-c6c8-4aac-9a52-6e469e88b2fb`, model_id `d35a02b9-0b51-470d-a0ce-28bd62d0581f`, top 3. Take the newest
   entry whose status is `Completed`; its `endTime` is REFRESHED. If there is none, or REFRESHED is more than 30
   hours ago, run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --error "Power BI dataset has not refreshed
   since <REFRESHED or 'ever'>"` and go to step 6.

3. **Run the saved query.** Read `APP\tools\feeds-repo\queries\trials.dax` and pass its whole text, unchanged, as
   `dax_query` to the Power BI tool `execute_dax_query` (same workspace_id and model_id). If the call errors or the
   Power BI tools aren't available, run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --error "<the error,
   one line>"` and go to step 6.

4. **Save the result unchanged.** Write the single result row as JSON to `OUT\trials_result.json`, copying every
   value exactly (keys like `[csv]`, `[data_through]`, `[days]`, `[trials]`, `[paid_30d]`, `[newest_order]`). The
   `[csv]` value is long: copy it character for character.

5. **Build and check.** Run `& PY APP\tools\feeds-repo\build_payload.py --out OUT --result OUT\trials_result.json
   --refreshed <REFRESHED>`. It prints `ok: ...` or `FAILED: ...`. On failure do not retry or "fix" the numbers.

6. **Store it.** Run `& PY APP\app\feeds.py ingest-dir OUT`. It stores the new numbers, or records the failure so the
   dashboard's Today page shows it.

7. **Report** in one line: the `ok: ...` line and what `ingest-dir` printed for trials, or the failure reason.
