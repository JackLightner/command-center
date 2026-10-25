# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Stack

Local Python (Flask + SQLite) web app served on localhost, with a plain HTML/CSS/JS front end and no build step. A thin MCP server over the same data layer is planned so Claude can read and write it. Python 3.13 is installed per-user on the work machine (no admin rights). Mockup phase: a single static HTML board. Confirmed by the user on 2026-10-09.

## Users

One primary user: Jack, a growth marketer who owns SEO, AI search, lifecycle (Klaviyo), CRO, and campaigns at a subscription business. Works on a Windows work machine, has ADHD, and uses the tool every day as a command center. Secondary audience: Chad (manager), who sees the weekly Growth Update in their 1-on-1 (on screen or as a PDF) and never opens the app.

## Product Purpose

A personal daily dashboard that shows what matters today, keeps growth work tied to revenue, and makes finishing tasks feel rewarding. Success: Jack opens it daily by choice, every task and test is tagged to a growth loop with a revenue linkage, and the weekly Growth Update for Chad takes under two minutes.

## Positioning

Built around the business's five growth and defense loops rather than generic projects: every task, test, KPI, and campaign carries a loop tag, and the game layer rewards revenue-proximate work, not just activity.

## Operating Context

- The business is Simple Nursing (nursing-student study subscription). Demand is cyclical: busy at the start of each semester, lulls between. Trailing averages mislead, so growth is judged against the same period last year (weekday-aligned, optionally semester-week-aligned). The question the Today screen must answer at a glance: are we growing? The Top 3 and schedule are the means to that end.`r`n- Growth loops: GL1 Traffic to Free Trial Starts; GL2 Free Trial Starts to Signups (paid; Full Journey Pass preferred over monthly); GL3 Signups to Upsells/Cross-sells; GL4 Referrals; DL1 Churn Protection. Lifecycle work mostly runs in Klaviyo (spelled "Klayvio" in the brief).
- Channels per task: SEO, AI search, Lifecycle, CRO, Campaigns. KPIs split Owned vs Earned.
- Data sources: Google Search Console, GA4, Power BI (free trials, cohorts), Klaviyo, Outlook calendar; AI-search source undecided. Manual entry and CSV import are first-class.
- Runs standalone on the work machine and is also drivable from Claude.
- Weekly cadence: the Growth Update (key numbers, headlines, projects, next week's plan, tests, everything finished) Jack shows Chad in their 1-on-1, exported as a PDF; nothing is sent automatically.

## Capabilities and Constraints

Reporting section (organic search, AI search, Klaviyo) holds the deep metrics; the KPIs block on Today is a rollup of it, and Reporting will eventually replace the Growth Loops block in the left nav. Organic: impressions, clicks. AI search: AI crawler activity, SEMrush AI score, GSC AI impressions, Bing AI impressions and clicks. Klaviyo: flow and campaign performance. Views: Dashboard (KPIs at a glance, day laid out with schedule and tasks, Top 3), Project/Task board (with channel breakdown, quick add, optional timeline/Gantt later), Test board (hypothesis, informing data, status, result; open tests expanded, closed collapsed), Analytics boards per loop (tie every input to revenue or a leading metric), Weekly Growth Update (exports as a PDF). Gamification (XP, streaks, levels, quests) is paused and removed from the UI for now. Task statuses: Planned, In progress, Review, Engineering review, Completed. Constraints: localhost only, aggregates not customer-level data, no admin install rights, credentials never hard-coded.

## Brand Commitments

Dark mode native, similar to the Claude desktop UX (calm, warm, quiet). Gamification is paused for now; if it returns it stays a calm accent, not an arcade skin. (Binding visual constraints from the user.)

## Evidence on Hand

None yet: no real KPI values, targets, baselines, or example weekly email. All mockup data is synthetic and must be labeled as such. Open, deliberately undecided: KPI targets, Chad's email format, AI-search and Klaviyo data sources. The user is settling the UI feel first and will supply these later.

## Product Principles

1. Reduce decisions: one clear next action and a capped Top 3 beat a long list.
2. Everything ties to revenue: loop tag and revenue linkage are first-class, and gaps are made visible.
3. Rewards are earned and forgivable: the game reinforces real goals, never punishes a missed day.
4. Calm by default, celebratory on demand: quiet enough to leave open all day.
5. Local, honest, exportable: manual entry always works; no source blocks the tool.
6. No explainers: the UI never adds reassurance or how-it-works copy ("Nothing is sent until you send it",
   "Edits save automatically", "the schedule keeps it as it is"). Labels, values and controls only; behavior
   that needs explaining gets fixed, or goes in the changelog or docs, not on screen. Errors and empty states
   still say what happened and what to do.
7. Show, don't label: where a visual can carry the meaning (a dotted comparison line, a colour, a selected state
   in a menu), don't add words for it too. A control doesn't spell out a setting it already shows, e.g. the date
   button reads "Last 28 days", not "Last 28 days · vs last year".

## Accessibility & Inclusion

ADHD-friendly: low visual noise, strong hierarchy, no guilt mechanics, reduced-motion setting, keyboard-first, sufficient contrast in dark mode.



