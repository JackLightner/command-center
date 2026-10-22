# jack-dashboard-feeds

The hand-off point between the morning Claude routine (runs in the cloud, can read Power BI) and Jack's
dashboard (runs on his PC, can't be reached from the cloud). Only daily totals live here: no emails, ids or
other customer data.

- `queries/trials.dax`: the saved Power BI query (free trials and those that paid within 30 days, by
  trial-start day, the last 65 finished days).
- `build_payload.py`: checks the copied query result and writes `trials.json`, or `trials.error.json` with
  the reason.
- `ROUTINE.md`: the routine's prompt.
- `trials.json` / `trials.error.json`: written by the routine every morning. The dashboard pulls this
  repository every 15 minutes and stores whichever is newer (data, or a visible "last pull failed").

The template lives in the dashboard repository at `tools/feeds-repo/`; copy changes from there. Later, a
Redshift query can write the same `trials.json` and the dashboard doesn't change.
