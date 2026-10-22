"""The weekly update email: week facts (db.week_facts) + options -> the draft's HTML. Pure: no SQL, no clock.

This is a line-for-line port of what web/live.js `buildMail` used to do in the browser, so the email built on a
schedule is the same one the Weekly update page shows. test_weekly.py holds it to the browser version's output
(app/fixtures/weekly_golden.json), byte for byte; change the email here and regenerate that file on purpose.

options: {"length": "Short" | "Standard" | "Detailed", "included": {"Finished tasks": False, ...}}
(a section is in unless it is explicitly False).
"""
import math
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

LENGTHS = {"Short": 3, "Standard": 5, "Detailed": 10}
SECTIONS = ("Finished tasks", "Tests", "Campaigns", "Wrap-up notes", "KPI snapshot", "Next week's priorities")
LOOP_ORDER = ("GL1", "GL2", "GL3", "GL4", "DL1", "OL1")
LOOP_NAMES = {"GL1": "Traffic → Trial", "GL2": "Trial → Paid", "GL3": "Upsell / Cross-sell",   # = the mockup's LOOPS[k].n
              "GL4": "Referrals", "DL1": "Churn protection", "OL1": "Other"}
MON = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
DAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
E = ' contenteditable="true" spellcheck="false"'


# ------------------------------------------------- the browser's formatting, exactly
def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def _round(v):
    """JS Math.round: halves go up (-2.5 -> -2)."""
    return math.floor(v + 0.5)


def _fixed(v, places=1):
    """JS toFixed: rounds the exact binary value half up (28.65 -> 28.6, 1.25 -> 1.3)."""
    q = Decimal(1).scaleb(-places)
    return str(Decimal(v).quantize(q, rounding=ROUND_HALF_UP))


def _int(v):
    """Math.round(v).toLocaleString('en-US')."""
    return f"{_round(v):,}"


def iso2md(v):
    y, m, d = v.split("-")
    return MON[int(m) - 1] + " " + str(int(d))


def fmt_val(m, v):
    if v is None:
        return "—"
    f = m.get("fmt")
    if f == "pct":
        return _fixed(v) + "%"
    if f == "usd":
        return "$" + _fixed(v / 1000) + "k" if v >= 1000 else "$" + _int(v)
    if f == "k":
        return _fixed(v / 1000) + "k" if v >= 1000 else _int(v)
    if f == "score":
        return str(_round(v))
    return _int(v)


def fmt_delta(m):
    d = m.get("delta")
    if d is None:
        return "—"
    s, a = ("+" if d >= 0 else "−"), abs(d)
    return s + (_fixed(a) + " pt" if m.get("delta_kind") == "pt" else _fixed(a) + "%")


def mail_links(x):
    """' Links: <a>Final deck</a>, <a>Readout</a>' for a finished task or closed test (http(s) only)."""
    ls = [a for a in (x.get("attachments") or []) if str(a.get("url", ""))[:8].lower().startswith(("http://", "https://"))]
    if not ls:
        return ""
    return " Links: " + ", ".join('<a href="' + esc(a["url"]) + '">' + esc(a["title"]) + "</a>" for a in ls)


def _sent(parts):
    """Sentences joined with single full stops, even when a note already ends in one."""
    return ". ".join(str(p).rstrip(". \t\r\n\f\v") for p in parts if p) + "."


def _plural(n, one, many):
    return f"{n} {one if n == 1 else many}"


# --------------------------------------------------------------------- the email
def build(f, opt=None):
    """The email body HTML (editable paragraphs and lists, as the Weekly update page shows it)."""
    opt = opt or {}
    n = LENGTHS.get(opt.get("length"), 3)
    inc = opt.get("included") or {}
    on = lambda k: inc.get(k) is not False  # noqa: E731
    ms = [m for m in f["kpis"]["metrics"] if m.get("current") is not None]
    by = lambda k: next((m for m in ms if m["metric_key"] == k), None)  # noqa: E731
    t, p, parts = by("free_trial_starts"), by("trial_to_paid"), []
    win = f["kpis"]["window"]
    if t:
        parts.append("Free trial starts were <b>" + fmt_val(t, t["current"]) + " (" + fmt_delta(t) + " vs last year)</b>.")
    if p:
        parts.append("Trial to paid is <b>" + fmt_val(p, p["current"]) + " (" + fmt_delta(p) + ")</b>.")
    if parts:
        parts.append("That is the 7 days from " + iso2md(win[0]) + " to " + iso2md(win[1]) + ", compared with the same weekdays last year.")
    html = "<h2>Headline</h2><p" + E + ">" + (" ".join(parts) or "No KPI data has synced for this week yet.") + "</p>"

    # every task finished this week, grouped by growth loop (an accounting, never trimmed)
    if on("Finished tasks"):
        u, tasks, groups = f.get("usage") or {}, f["completed_tasks"], {}
        for x in tasks:
            groups.setdefault(x.get("loop") or "No loop", []).append(x)
        order = sorted(groups, key=lambda k: LOOP_ORDER.index(k) if k in LOOP_ORDER else 9)
        nums, subs = [], len(f["completed_subtasks"])
        if tasks:
            nums.append("<b>" + _plural(len(tasks), "task", "tasks") + "</b> finished")
        if subs:
            nums.append(_plural(subs, "step", "steps"))
        if u.get("top3_total"):
            nums.append(f"Top 3: <b>{u.get('top3_done')} of {u['top3_total']}</b> done")
        if u.get("wrapups"):
            nums.append("wrapped up " + _plural(u["wrapups"], "day", "days"))
        html += "<h2>What got done</h2><p" + E + ">" + (", ".join(nums) + "." if nums else "Nothing finished yet this week.") + "</p>"
        for k in order:
            label = k if k == "No loop" else k + (" " + LOOP_NAMES[k] if k in LOOP_NAMES else "")
            items = ""
            for x in groups[k]:
                steps = (f" ({x.get('subtasks_done')} of {x['subtask_count']} steps)"
                         if opt.get("length") != "Short" and x.get("subtask_count") else "")
                items += "<li>" + esc(x["title"]) + steps + mail_links(x) + "</li>"
            html += '<p style="margin-top:14px"><b>' + esc(label) + "</b></p><ul" + E + ">" + items + "</ul>"

    # tests running now, started or planned this week, and closed this week
    if on("Tests"):
        lines, seen = [], set()
        started = {x["id"] for x in f["started_tests"]}
        for x in f["running_tests"]:
            seen.add(x["id"])
            lines.append(_sent([("Started this week: " if x["id"] in started else "Still running: ") + "<b>" + esc(x["title"]) + "</b>"
                                + (", " + esc(x["progress"].lower()) if x.get("progress") else ""),
                                "So far: " + esc(x["result"]) if x.get("result") else "",
                                esc(x["result_note"]) if x.get("result_note") else ""]))
        for x in f["new_tests"]:
            if x["id"] not in seen and x.get("status") == "Planned":
                seen.add(x["id"])
                lines.append(_sent(["New, planned: <b>" + esc(x["title"]) + "</b>" + (", starts " + iso2md(x["start_date"]) if x.get("start_date") else "")]))
        for x in f["closed_tests"]:
            lines.append(_sent(["Closed: <b>" + esc(x["title"]) + "</b>: " + str(x["status"]) + (", " + esc(x["result"]) if x.get("result") else ""),
                                "Next: " + esc(x["next_step"]) if x.get("next_step") else ""]) + mail_links(x))
        html += "<h2>Tests</h2><ul" + E + ">" + ("".join("<li>" + ln + "</li>" for ln in lines) or "<li>No tests running or closed this week.</li>") + "</ul>"

    # campaigns: progress on the ones still running, and the close-out note of any closed this week
    camps = f.get("campaigns")
    if on("Campaigns") and camps and (camps["active"] or camps["closed_this_week"]):
        def cl(c):
            nm = c.get("next_milestone")
            nx = ", next: " + esc(nm["title"]) + " (" + iso2md(nm["date"]) + ")" if nm else ""
            return ("<li><b>" + esc(c["name"]) + "</b>: " + f"{c['done']} of {c['total']} tasks done"
                    + (f", {c['overdue']} overdue" if c.get("overdue") else "") + nx + "</li>")
        html += "<h2>Campaigns</h2>"
        if camps["active"]:
            html += "<ul" + E + ">" + "".join(cl(c) for c in camps["active"]) + "</ul>"
        for c in camps["closed_this_week"]:
            html += ("<p" + E + "><b>Closed this week: " + esc(c["name"]) + f".</b> {c['done']} of {c['total']} tasks done."
                     + (" " + esc(c["close_note"]).replace("\n", "<br>") if c.get("close_note") else "") + "</p>")

    # the notes left in each wrap-up, as context
    if on("Wrap-up notes") and f["wrapup_notes"]:
        html += "<h2>Notes from the week</h2>" + "".join(
            "<p" + E + "><b>" + DAYS[date.fromisoformat(w["day"]).weekday()] + ":</b> " + esc(w["note"]).replace("\n", "<br>") + "</p>"
            for w in f["wrapup_notes"])
    if on("KPI snapshot") and ms:
        html += ('<h2>KPI movement</h2><table class="mt"><thead><tr><th>Metric</th><th class="n">Last 7 days</th><th class="n">vs last year</th></tr></thead><tbody>'
                 + "".join('<tr><td>' + esc(m["label"]) + '</td><td class="n">' + fmt_val(m, m["current"]) + '</td><td class="n">' + fmt_delta(m) + "</td></tr>"
                           for m in ms[:n + 3]) + "</tbody></table>")
    if on("Next week's priorities"):
        html += ("<h2>Priorities for next week</h2><ul" + E + ">"
                 + ("".join("<li>" + ("<b>" + x["loop"] + ":</b> " if x.get("loop") else "") + esc(x["title"]) + "</li>" for x in f["open_tasks"][:n])
                    or "<li>No open tasks.</li>") + "</ul>")
    html += "<h2>Risks and asks</h2><p" + E + ">Add anything you need Chad to know.</p>"
    return html


def counts(f):
    """How many items each section would list (the numbers beside the page's "Included" checkboxes)."""
    tids = {x["id"] for x in f["running_tests"] + f["closed_tests"] + f["started_tests"] + f["new_tests"]}
    camps = f.get("campaigns")
    return {"Finished tasks": len(f["completed_tasks"]),
            "KPI snapshot": sum(1 for m in f["kpis"]["metrics"] if m.get("current") is not None),
            "Tests": len(tids), "Next week's priorities": min(len(f["open_tasks"]), 3),
            "Wrap-up notes": len(f["wrapup_notes"]),
            "Campaigns": len(camps["active"]) + len(camps["closed_this_week"]) if camps else 0}


def priorities(f, opt=None):
    """The 'Priorities for next week' lines as plain text, one per line (stored beside the HTML)."""
    n = LENGTHS.get((opt or {}).get("length"), 3)
    return "\n".join((x["loop"] + ": " if x.get("loop") else "") + x["title"] for x in f["open_tasks"][:n])


def to_text(html):
    """The email as plain text (what Copy puts on the clipboard), for Claude and the export."""
    s = re.sub(r"<br\s*/?>", "\n", html)
    s = re.sub(r"</(h2|p|li|tr|table|ul)>", "\n", s)
    s = re.sub(r"</t[dh]>", "\t", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = s.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"').replace("&amp;", "&")
    return "\n".join(line.rstrip("\t ") for line in s.splitlines()).strip()


def subject(period_start):
    """'Growth update: week of Oct 12, and priorities for Oct 19' from the Monday the report belongs to."""
    m = date.fromisoformat(period_start[:10])
    nxt = date.fromordinal(m.toordinal() + 7)
    return "Growth update: week of " + iso2md(m.isoformat()) + ", and priorities for " + iso2md(nxt.isoformat())
