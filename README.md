# Command Center data feeds (`feeds` branch)

This branch of `JackLightner/command-center` is the hand-off point between the morning Claude routine (runs in
the cloud, can read Power BI) and the dashboard on Jack's PC (can't be reached from the cloud). It holds only
daily totals: no emails, ids or other customer data. The app's code lives on `main`.

- `queries/trials.dax`: the saved Power BI query (free trials and those that paid within 30 days, by
  trial-start day, the last 65 finished days).
- `build_payload.py`: checks the copied query result and writes `trials.json`, or `trials.error.json` with
  the reason.
- `ROUTINE.md`: the routine's prompt.
- `trials.json` / `trials.error.json`: written by the routine every morning. The dashboard pulls this branch
  (cloned at `data/feeds`) every 15 minutes and stores whichever is newer (data, or a visible "last pull failed").

The template lives on `main` at `tools/feeds-repo/`; copy changes from there. Later, a Redshift query can write
the same `trials.json` and the dashboard doesn't change.
