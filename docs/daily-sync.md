# Daily sync playbook (Claude as orchestrator)

Draft. Items marked **CONFIRM** need Jack's decision before this runs unattended.

## Prompt (to save as a scheduled task or run manually each morning)

> Run my daily dashboard sync.
> 1. Call `list_kpi_defs` on the jack-dashboard MCP for valid metric keys. Ratio metrics are
>    computed; write only their inputs.
> 2. Pull the latest complete day from each source below. Skip any source that errors; never
>    estimate or carry numbers forward.
> 3. Call `upsert_kpis` once with all rows (source `claude_sync`).
> 4. Refresh the Reporting tables with `replace_breakdown` (top queries, pages, bots, flows...).
> 5. Pull today's Outlook calendar and call `replace_schedule` for today.
> 6. Call `get_today` and give me a 5-line brief: are we growing vs last year, today's Top 3,
>    meetings, and anything that failed to sync.

## One-time setup
- `set_setting semester_start` (this semester's first Monday, e.g. 2026-08-24) and
  `prior_semester_start` (last year's). Without them the "sem" period errors and the "sem"
  comparison falls back to 364 days.
- First run should backfill 365 days where the source allows, so year-over-year works day one.

## Source to metric mapping

| metric_key | Source | Pull | Status |
|---|---|---|---|
| organic_clicks, organic_impressions | Search Console | site totals for the day | CONFIRM property |
| ai_gsc_impressions | Search Console | **CONFIRM** how AI impressions are isolated | open |
| free_trial_starts | Power BI, Eco - Healthcare workspace, "Free Trial Waterfall Chart" model | Overall table, CohortSize: Nursing School trials, non-renewal (per the mockup's data notes) | source known, **CONFIRM** measure name |
| paid_from_trials | Same model | trials that have paid so far, counted at the same age (paid within N days of the cohort) for this year and last | source known, **CONFIRM** N |
| sales_usd | Power BI, "Simple Nursing Performance" model | the Sales measure: net sales in dollars (new, upgrades, cross-sell, renewals, physical) | source known, **CONFIRM** measure name |
| fjp_signups, upsells, referral_signups, churn_saves | **CONFIRM** source | | open |
| klaviyo_flow_revenue, klaviyo_campaign_revenue, klaviyo_flow_conv, klaviyo_campaign_ctr | Klaviyo | attributed revenue and rates | no connector yet |
| ai_referral_sessions | GA4 | sessions where the source is an AI assistant (chatgpt.com, perplexity, claude.ai, gemini, copilot...) | **CONFIRM** source list |
| ai_key_events | GA4 | one total: all GA4 key events from those same AI sessions (decided; not split by event) | source list as above |
| bing_ai_citations | Bing Webmaster Tools, AI Performance export (Overview: Date, Citations) | daily citations; Bing does not export impressions or clicks for AI, so the report uses citations | manual export, first load 2026-09-18 to 2026-10-13 |
| ai_gsc_impressions | Search Console, Performance on Search > Generative AI features export (Chart.csv: Date, Impressions) | daily impressions; the API has no AI filter | manual export, history starts 2026-05-18 |
| ai_crawler_hits | server logs | no log access, so left empty; its row shows "Not enough data" | skipped |
| semrush_ai_score | undecided | no longer shown on the AI report | open |

AI predictiveness needs complete Monday-Sunday weeks (7 days of data per metric per week) and at least 8 weeks of
history before it will say anything; backfill the AI series as far as the sources allow.

## Rules
- GSC data lags about 2 days; sync the latest complete day and say which date was used.
- Re-running is safe: upserts overwrite the same metric and day.
- **Trial-to-paid is cohort-aged.** Recent trials have had less time to pay, so store
  `paid_from_trials` as "paid within N days of the trial" for the same N in every year, otherwise
  last year's rate (fully matured) will make this year look worse than it is. **CONFIRM N.**
