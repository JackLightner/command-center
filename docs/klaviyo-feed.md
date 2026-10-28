# Klaviyo feed

The app pulls attributed revenue from Klaviyo's REST API itself (`app/klaviyo.py`). No MCP, no routine.

## Setup (once)
1. In Klaviyo create a **private API key** with read access to campaigns, flows and metrics only.
2. Save it as a Windows user environment variable, then restart Command Center (the app reads it at start):

       [Environment]::SetEnvironmentVariable("KLAVIYO_API_KEY", "<key>", "User")

3. Check it: `python app/klaviyo.py check` (key accepted, revenue metric found). If the account has more than one
   "Placed Order" metric the check lists them; set the right one with the `klaviyo_metric_id` setting.
4. The first pull happens by itself after 06:00 (setting `klaviyo_pull_time`), or run `python app/klaviyo.py pull`.
   The first pull goes back two years (760 days; `pull --backfill` repeats that to extend the history) and takes a couple of minutes (Klaviyo allows only about 2 report calls a minute).

The key is never stored in the repo, the database or the logs.

## What it writes
- Feed `klaviyo` (daily, finished days only, from the metric aggregates API; orders not attributed to any flow or campaign are left out, so the
  daily totals can differ a little from Klaviyo's own reports): `klaviyo_flow_revenue`, `klaviyo_campaign_revenue`, `klaviyo_revenue` (both).
  Every pull re-sends the last 30 days because Klaviyo keeps crediting orders to a send for days afterwards.
- Reporting tables `klaviyo/flows` and `klaviyo/campaigns` for the last 30 days.
- Failures are recorded as the feed's error (`get_feed_status`; the numbers already stored stay). There is no warning on Today yet:
  Klaviyo has no At A Glance card to hang it on.

## Not pulled yet
Flow conversion rate and campaign click rate (the other two Klaviyo cards) are still sample data.

## If a pull fails
`logs/server.log` has `[klaviyo]` lines, and Admin / the feed status say why. The request shapes follow
Klaviyo's documentation (revision pinned in `klaviyo.REVISION`); an "unknown shape" error means Klaviyo's reply differs
and `_report` / `_series` need adjusting.
