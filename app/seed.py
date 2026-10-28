"""Create/upgrade the DB and define the metric catalog and Reporting tables.
No fake values: targets stay NULL until Jack decides them, and numbers arrive via
Claude sync / CSV / manual entry. Safe to re-run."""
import db

# key, label, group, loop, unit, sort, agg, fmt, panel, headline, (numerator, denominator)
METRICS = [
    # Today "at a glance"
    ("free_trial_starts", "Free trial starts",  "Owned",  "GL1", "trials",  10, "sum",   "int",   None, 1, None),
    ("paid_from_trials",  "Trials that paid within 30 days", "Owned", "GL2", "trials", 11, "sum", "int", None, 0, None),
    ("trial_to_paid",     "Trial to paid",       "Owned",  "GL2", "%",       20, "ratio", "pct",   None, 1, ("paid_from_trials", "free_trial_starts")),
    ("sales_usd",         "Sales",               "Owned",  None,  "usd",     30, "sum",   "usd",   None, 1, None),
    # Reporting: organic search
    ("organic_impressions", "Impressions",       "Earned", "GL1", "impr",    10, "sum",   "k",     "organic", 0, None),
    ("organic_clicks",    "Clicks",              "Earned", "GL1", "clicks",  20, "sum",   "k",     "organic", 0, None),
    ("organic_ctr",       "Click-through rate",  "Earned", "GL1", "%",       30, "ratio", "pct",   "organic", 0, ("organic_clicks", "organic_impressions")),
    # Reporting: AI search
    ("ai_crawler_hits",   "AI crawler activity", "Earned", "GL1", "hits",    10, "sum",   "k",     "ai", 0, None),
    ("semrush_ai_score",  "SEMrush AI score",    "Earned", "GL1", "score",   20, "last",  "score", "ai", 0, None),
    ("ai_gsc_impressions", "GSC AI impressions", "Earned", "GL1", "impr",    30, "sum",   "k",     "ai", 0, None),
    ("bing_ai_citations", "Bing AI citations",  "Earned", "GL1", "citations", 40, "sum", "k",     "ai", 0, None),
    ("ai_referral_sessions", "AI referral sessions", "Earned", "GL1", "sessions", 5, "sum",  "int",   "ai", 0, None),
    ("ai_key_events",    "Key events from AI",  "Earned", "GL1", "events",  55, "sum",   "int",   "ai", 0, None),
    ("ai_trial_starts",   "Trial starts from AI", "Earned", "GL1", "trials",  60, "sum",   "int",   "ai", 0, None),
    ("ai_paid_signups",   "Paid signups from AI", "Earned", "GL2", "signups", 70, "sum",   "int",   "ai", 0, None),
    ("ai_trial_rate",     "AI trial-start rate", "Earned", "GL1", "%",       80, "ratio", "pct",   "ai", 0, ("ai_trial_starts", "ai_referral_sessions")),
    # Reporting: Klaviyo
    ("klaviyo_revenue",          "Klaviyo revenue",  "Owned", "GL2", "usd", 5,  "sum", "usd", "klaviyo", 0, None),
    ("klaviyo_flow_revenue",     "Flow revenue",     "Owned", "GL2", "usd", 10, "sum", "usd", "klaviyo", 0, None),
    ("klaviyo_campaign_revenue", "Campaign revenue", "Owned", "GL2", "usd", 20, "sum", "usd", "klaviyo", 0, None),
    ("klaviyo_flow_conv",        "Flow conversion rate", "Owned", "GL2", "%", 30, "avg", "pct", "klaviyo", 0, None),
    ("klaviyo_campaign_ctr",     "Campaign click rate",  "Owned", "GL2", "%", 40, "avg", "pct", "klaviyo", 0, None),
    # Loop outcomes without a Reporting panel yet
    ("fjp_signups",       "Full Journey Pass signups", "Owned", "GL2", "signups", 40, "sum", "int", None, 0, None),
    ("upsells",           "Upsells / cross-sells", "Owned", "GL3", "orders", 50, "sum", "int", None, 0, None),
    ("referral_signups",  "Referral signups",    "Owned",  "GL4", "signups", 60, "sum",  "int",   None, 0, None),
    ("churn_saves",       "Churn saves",         "Owned",  "DL1", "saves",   70, "sum",  "int",   None, 0, None),
]

MATURE_DAYS = {"trial_to_paid": 30}   # read the trials from 30 days back, which have all had 30 days to pay

OBSOLETE = ["paid_signups", "bing_ai_impressions", "bing_ai_clicks"]   # paid_from_trials replaced the first; Bing only exports citations

# panel, key, title, wide, columns [(key, label, type)]
BREAKDOWNS = [
    ("organic", "top_queries", "Top queries", True,
     [("label", "Query", "name"), ("clicks", "Clicks", "int"), ("impressions", "Impressions", "int"),
      ("ctr", "CTR", "txt"), ("change", "Change", "delta")]),
    ("organic", "top_pages", "Top pages", False,
     [("label", "Page", "name"), ("clicks", "Clicks", "int"), ("impressions", "Impressions", "int"),
      ("ctr", "CTR", "txt"), ("change", "Change", "delta")]),
    ("organic", "brand_split", "Brand and non-brand", False,
     [("label", "Type", "name"), ("clicks", "Clicks", "int"), ("share", "Share", "share"),
      ("change", "Change", "delta")]),
    ("ai", "crawler_bots", "AI crawler activity by bot", False,
     [("label", "Bot", "name"), ("requests", "Requests", "int"), ("pages", "Pages crawled", "int"),
      ("change", "Change", "delta")]),
    ("ai", "ai_pages", "Pages getting AI impressions", True,
     [("label", "Page", "name"), ("gsc_ai_impressions", "GSC AI impressions", "intn"),
      ("bing_ai_citations", "Bing AI citations", "intn"), ("change", "Change", "delta")]),
    ("klaviyo", "flows", "Flows", True,
     [("label", "Flow", "name"), ("status", "Status", "status"), ("recipients", "Recipients", "int"),
      ("open_rate", "Open rate", "txt"), ("click_rate", "Click rate", "txt"),
      ("revenue", "Revenue", "money"), ("change", "Change", "delta")]),
    ("klaviyo", "campaigns", "Campaigns", True,
     [("label", "Campaign", "name"), ("sent", "Sent", "txt"), ("recipients", "Recipients", "int"),
      ("open_rate", "Open rate", "txt"), ("click_rate", "Click rate", "txt"),
      ("revenue", "Revenue", "money")]),
]


def main():
    db.init_db()
    for key in OBSOLETE:
        try:
            db.delete_kpi_def(key)
        except db.DashboardError:
            pass   # has data or a dependent metric; leave it alone
    # inputs first, so ratios can reference them
    for m in sorted(METRICS, key=lambda m: m[6] == "ratio"):
        key, label, grp, loop, unit, sort, agg, fmt, panel, headline, ratio = m
        db.upsert_kpi_def(key, label, grp=grp, loop=loop, unit=unit, sort_order=sort, agg=agg,
                          fmt=fmt, panel=panel, headline=bool(headline), mature_days=MATURE_DAYS.get(key, 0),
                          numerator_key=ratio[0] if ratio else None,
                          denominator_key=ratio[1] if ratio else None)
    for n, (panel, key, title, wide, cols) in enumerate(BREAKDOWNS):
        db.define_breakdown(panel, key, title,
                            [{"key": k, "label": l, "type": t} for k, l, t in cols],
                            wide=wide, sort_order=n)
    print(f"DB ready at {db.DB_PATH}; {len(METRICS)} metrics, {len(BREAKDOWNS)} reporting tables defined.")


if __name__ == "__main__":
    main()
