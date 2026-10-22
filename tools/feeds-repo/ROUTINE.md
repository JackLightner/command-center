# Morning trials pull (routine prompt)

Paste everything below the line into the routine's prompt. The routine runs on this repository with the
Power BI connector attached. It must not change any file except `trials.json`, `trials.error.json` and
`incoming/`.

---

You are the morning data pull for Jack's dashboard. Do exactly these steps, in order. Never estimate or
invent a number, and never edit `trials.json` by hand: only `build_payload.py` writes it.

1. **Check the source refreshed.** Call the Power BI tool `get_refresh_history` with
   workspace_id `404cc2fe-c6c8-4aac-9a52-6e469e88b2fb`, model_id `d35a02b9-0b51-470d-a0ce-28bd62d0581f`,
   top 3. Take the newest entry whose status is `Completed`; its `endTime` is REFRESHED.
   If there is none, or REFRESHED is more than 30 hours ago, run
   `python build_payload.py --error "Power BI dataset has not refreshed since <REFRESHED or 'ever'>"`
   and go to step 5.

2. **Run the saved query.** Read `queries/trials.dax` and pass its whole text, unchanged, as `dax_query` to
   the Power BI tool `execute_dax_query` (same workspace_id and model_id). If the call errors, run
   `python build_payload.py --error "<the error message, one line>"` and go to step 5.

3. **Save the result unchanged.** Write the single result row to `incoming/trials_result.json` as JSON,
   copying every value exactly (keys like `[csv]`, `[data_through]`, `[days]`, `[trials]`, `[paid_30d]`,
   `[newest_order]`). The `[csv]` value is long: copy it character for character.

4. **Build and check.** Run `python build_payload.py --result incoming/trials_result.json --refreshed <REFRESHED>`.
   It prints `ok: ...` or `FAILED: ...` (on failure it has already written `trials.error.json`; do not retry
   or "fix" the numbers).

5. **Publish.** Run:
   `git add -A` (`incoming/` is ignored, so only the two feed files are staged)
   then `git commit -m "trials pull <today's date>"` and `git push origin HEAD:main`.
   If there is nothing to commit, say so and stop. If the push is rejected, run `git pull --rebase origin main`
   and push once more.

6. **Report** in one line: the `ok: ...` line, or the failure reason.
