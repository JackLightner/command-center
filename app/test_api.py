"""Run: python app/test_api.py  (throwaway DB, Flask test client)"""
import os
import sys
import tempfile

os.environ["DASHBOARD_DB"] = os.path.join(tempfile.mkdtemp(), "api.db")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import api  # noqa: E402
import seed  # noqa: E402

seed.main()
c = api.app.test_client()
H = {"Host": "127.0.0.1:5000"}


def call(method, url, **kw):
    return getattr(c, method)(url, headers=H, **kw)


# tasks: several channels, ranked Top 3, errors as 400 with a message
r = call("post", "/api/tasks", json={"title": "API task", "loop": "GL2", "channels": ["SEO", "AI search"],
                                     "priority": "High", "est": "Design", "top3_rank": 1})
assert r.status_code == 201 and r.json["channels"] == ["SEO", "AI search"] and r.json["top3_rank"] == 1
tid = r.json["id"]
r = call("post", "/api/tasks", json={"title": "bad", "loop": "ZZ"})
assert r.status_code == 400 and "loop" in r.json["error"]
assert call("post", "/api/tasks", json={"title": "dup", "top3_rank": 1}).status_code == 400
assert call("patch", f"/api/tasks/{tid}", json={"status": "Review"}).json["status"] == "Review"
assert call("get", "/api/tasks?channel=AI%20search").json[0]["id"] == tid
assert call("get", "/api/tasks?top3=true").json[0]["id"] == tid
b = call("post", "/api/tasks", json={"title": "second"}).json
assert [t["id"] for t in call("put", "/api/top3", json={"task_ids": [b["id"], tid]}).json] == [b["id"], tid]
assert call("put", "/api/top3", json={"task_ids": [1, 2, 3, 4]}).status_code == 400
assert call("post", f"/api/tasks/{tid}/complete").json["completed_at"]
assert call("get", "/api/tasks/9999").status_code == 404

# tests
t = call("post", "/api/tests", json={"title": "T", "status": "Running", "channels": ["CRO"],
                                     "writeup": {"background": "x"}}).json
assert t["writeup"] == {"background": "x"}
assert call("post", f"/api/tests/{t['id']}/close", json={"status": "Concluded"}).status_code == 400
closed = call("post", f"/api/tests/{t['id']}/close", json={"status": "Won", "result": "+1 pt"}).json
assert closed["closed_at"] and closed["status"] == "Won"
assert call("get", f"/api/tests/{t['id']}").json["result"] == "+1 pt"

# groups, bootstrap, bulk comments
assert call("put", "/api/groups/task", json={"names": ["Trial journey", "Pricing page"]}).json[0]["name"] == "Trial journey"
assert call("post", "/api/groups/task/rename", json={"from": "Pricing page", "to": "Pricing refresh"}).status_code == 200
assert call("post", "/api/groups/task/rename", json={"from": "Nope", "to": "x"}).status_code == 400
assert call("post", "/api/groups/task/delete", json={"name": "Pricing refresh"}).status_code == 200
assert call("get", "/api/groups/widget").status_code == 400
call("post", "/api/tasks", json={"title": "Grouped", "project": "Trial journey", "end_date": "2026-10-20",
                                 "revenue_linked": True})
boot = call("get", "/api/bootstrap").json
assert {"tasks", "tests", "comments", "groups", "settings", "today"} <= set(boot)
assert any(t["end_date"] == "2026-10-20" and t["revenue_linked"] for t in boot["tasks"])
assert call("get", "/api/comments/task").json == {} or isinstance(call("get", "/api/comments/task").json, dict)
assert call("get", "/api/comments/widget").status_code == 400

# subtasks
sp = call("post", "/api/tasks", json={"title": "Has subtasks", "status": "In progress"}).json
st = call("post", f"/api/tasks/{sp['id']}/subtasks", json={"title": "Step one", "owner": "Priya", "priority": "High"})
assert st.status_code == 201 and st.json["task_id"] == sp["id"] and st.json["priority"] == "High"
sid = st.json["id"]
assert call("post", f"/api/tasks/{sp['id']}/subtasks", json={"title": ""}).status_code == 400
assert call("post", "/api/tasks/9999/subtasks", json={"title": "x"}).status_code == 400
assert call("patch", f"/api/subtasks/{sid}", json={"status": "Review", "due_date": "2026-10-20"}).json["status"] == "Review"
assert call("patch", f"/api/subtasks/{sid}", json={"status": "Nope"}).status_code == 400
assert call("get", f"/api/tasks/{sp['id']}/subtasks").json[0]["owner"] == "Priya"
assert call("get", f"/api/subtasks/{sid}").json["due_date"] == "2026-10-20" and call("get", "/api/subtasks/9999").status_code == 404
assert call("get", f"/api/tasks/{sp['id']}").json["subtask_count"] == 1

# people and multiple owners
pr = call("post", "/api/people", json={"name": "Robin Hale", "role": "Paid"})
assert pr.status_code == 201 and pr.json["initials"] and pr.json["active"]
assert call("post", "/api/people", json={"name": ""}).status_code == 400
mo = call("post", "/api/tasks", json={"title": "Two owners", "owners": ["Robin Hale", "Priya"]}).json
assert [o["name"] for o in mo["owners"]] == ["Robin Hale", "Priya"] and mo["owner"] == "Robin Hale"
mo = call("put", f"/api/tasks/{mo['id']}/owners", json={"owners": [pr.json["id"]]}).json
assert [o["name"] for o in mo["owners"]] == ["Robin Hale"]
assert call("put", "/api/widgets/1/owners", json={"owners": []}).status_code == 400
assert call("get", f"/api/tasks?owner={pr.json['id']}").json[0]["id"] == mo["id"]
assert call("delete", f"/api/people/{pr.json['id']}").status_code == 400, "can't delete someone who owns a task"
assert call("post", f"/api/people/{pr.json['id']}/archive").json["active"] is False
assert pr.json["id"] not in [p["id"] for p in call("get", "/api/people").json]
assert pr.json["id"] in [p["id"] for p in call("get", "/api/people?include_archived=1").json]
assert call("post", f"/api/people/{pr.json['id']}/restore").json["active"] is True
assert call("patch", f"/api/people/{pr.json['id']}", json={"role": "Growth"}).json["role"] == "Growth"
assert call("delete", f"/api/people/{pr.json['id']}?unassign=1").json["unassigned"] == 1
assert call("get", f"/api/tasks/{mo['id']}").json["owners"] == []
assert call("post", f"/api/subtasks/{sid}/comments", json={"author": "Priya", "body": "Done on my side"}).status_code == 201
assert call("get", "/api/comments/subtask").json[str(sid)][0]["body"] == "Done on my side"
bs = call("get", "/api/bootstrap").json
assert bs["subtasks"][str(sp["id"])][0]["id"] == sid and str(sid) in bs["comments"]["subtask"]
assert call("post", f"/api/subtasks/{sid}/complete").json["completed_at"]
assert call("delete", f"/api/subtasks/{sid}").json["deleted"] == sid and call("delete", f"/api/subtasks/{sid}").status_code == 400

# wrap-up, sessions, usage stats; the page's changes are recorded as the page's
p1 = call("post", "/api/sessions/ping", json={}).json
assert p1["new"] and call("post", "/api/sessions/ping", json={"session_id": p1["id"]}).json["id"] == p1["id"]
w1 = call("post", "/api/tasks", json={"title": "Wrap A", "priority": "High", "due_date": "2999-01-01"}).json
call("post", f"/api/tasks/{w1['id']}/complete")
fs = call("post", "/api/focus", json={"task_id": w1["id"], "planned_minutes": 25, "focused_seconds": 1490,
                                     "outcome": "done", "picked": "spin"})
assert fs.status_code == 201 and fs.json["actor"] == "ui" and fs.json["detail"]["focused_seconds"] == 1490
assert call("post", "/api/focus", json={"task_id": w1["id"], "planned_minutes": 25, "focused_seconds": 9,
                                        "outcome": "nope"}).status_code == 400
st = call("post", "/api/focus/sessions", json={"task_id": w1["id"], "planned_minutes": 25, "source": "card"})
assert st.status_code == 201 and st.json["picked"] == "direct" and st.json["source"] == "card" and st.json["actor"] == "ui"
ev = call("post", f"/api/focus/sessions/{st.json['id']}/events", json={"kind": "add_time", "minutes": 5,
                                                                       "left_seconds": 1800, "final_minutes": 30})
assert ev.status_code == 200 and ev.json["final_minutes"] == 30
assert call("post", f"/api/focus/sessions/{st.json['id']}/events", json={"kind": "nap"}).status_code == 400
en = call("post", f"/api/focus/sessions/{st.json['id']}/end", json={"outcome": "stopped", "focused_seconds": 70})
assert en.status_code == 200 and en.json["outcome"] == "stopped"
assert call("post", f"/api/focus/sessions/{st.json['id']}/end", json={"outcome": "done"}).status_code == 409, "ended"
assert call("post", f"/api/focus/sessions/{st.json['id']}/events", json={"kind": "pause"}).status_code == 409
assert call("post", "/api/focus/sessions/99999/end", json={"outcome": "done"}).status_code == 400
fl = call("get", "/api/focus/sessions").json
assert [e["kind"] for e in fl[-1]["events"]] == ["start", "add_time", "stopped"]
assert "events" not in call("get", "/api/focus/sessions?events=0").json[-1]
ue = call("post", "/api/ui-events", json={"events": [{"kind": "view", "view": "projects", "seconds": 12},
                                                     {"kind": "action", "view": "weekly", "area": "growth", "action": "export"}]})
assert ue.status_code == 201 and ue.json == {"saved": 2}
assert call("post", "/api/ui-events", json={"events": [{"kind": "spy"}]}).status_code == 400
assert call("post", "/api/ui-events", json={}).status_code == 400
assert [e["kind"] for e in call("get", "/api/ui-events").json] == ["action", "view"]
assert len(call("get", "/api/ui-events?kind=view").json) == 1
us = call("get", "/api/usage")
assert us.status_code == 200 and us.json["week"]["current"] and us.json["app"]["pages"][0]["page"] == "projects"
assert call("get", "/api/usage?week=2026-10-07").json["week"]["start"] == "2026-10-05"
assert call("get", "/api/usage?week=soon").status_code == 400
lg = call("post", "/api/focus/log", json={"task_id": w1["id"], "minutes": 25})
assert lg.status_code == 201 and lg.json["source"] == "manual" and lg.json["focused_seconds"] == 1500
assert call("post", "/api/focus/log", json={"task_id": w1["id"], "minutes": 0}).status_code == 400
rl = call("get", "/api/usage/release")
assert rl.status_code == 200 and rl.json["figures"] and rl.json["release"]["version"]
assert call("get", "/api/usage/release?version=0.0.0").status_code == 400
facts = call("get", "/api/wrapup/facts").json
assert any(t["title"] == "Wrap A" for t in facts["completed"]["tasks"]) and facts["session"]["sessions"] == 1
assert facts["next_day_label"] in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
nxt = call("post", "/api/tasks", json={"title": "Plan for next", "priority": "High"}).json
saved = call("put", "/api/wrapup", json={"note": "Note from the API", "next_top3": [nxt["id"]], "finish": True}).json
assert saved["finished_at"] and saved["note"] == "Note from the API"
assert call("put", "/api/wrapup", json={"next_top3": [9999]}).status_code == 400
assert call("get", "/api/wrapup").json["note"] == "Note from the API"
assert call("get", "/api/wrapups").json[0]["note"] == "Note from the API"
assert call("get", "/api/top3/candidates").json and call("get", "/api/wrapup/facts?day=nope").status_code == 400
st = call("get", "/api/stats").json
assert st["totals"]["wrapups"] == 1 and st["days"][-1]["tasks_completed"] >= 1 and st["days"][-1]["wrapup_done"]
act = call("get", "/api/activity?kind=task_completed").json
assert act and all(a["actor"] == "ui" for a in act)
assert call("get", "/api/activity?limit=x").status_code == 400
assert call("put", "/api/settings/wrapup_time", json={"value": "16:45"}).json["wrapup_time"] == "16:45"
assert call("get", "/api/today").json["wrapup"]["time"] == "16:45"
assert call("get", "/api/bootstrap").json["wrapup"]["next_plan"]

# the liftoff's rare endings and their chances (Admin > Settings)
lo = call("get", "/api/liftoff/chances").json
assert lo["chances"] == {"missile": 3, "kaiju": 3, "ufo": 3} and lo["normal"] == 91
assert call("put", "/api/settings/liftoff_chances", json={"value": {"missile": 5, "kaiju": 5, "ufo": 5}}).status_code == 200
assert call("get", "/api/liftoff/chances").json["normal"] == 85
assert call("put", "/api/settings/liftoff_chances", json={"value": {"missile": 90, "kaiju": 10, "ufo": 5}}).status_code == 400
assert call("put", "/api/settings/liftoff_chances", json={"value": {"nope": 1}}).status_code == 400
call("put", "/api/settings/liftoff_chances", json={"value": None})
assert call("get", "/api/liftoff/chances").json["normal"] == 91

# comments on tasks and tests
cm = call("post", f"/api/tests/{t['id']}/comments", json={"author": "Sam", "body": "Export ready"})
assert cm.status_code == 201 and cm.json["author"] == "Sam"
assert call("post", f"/api/tasks/{b['id']}/comments", json={"author": "Jack", "body": "On it"}).status_code == 201
assert call("get", f"/api/tests/{t['id']}/comments").json[0]["body"] == "Export ready"
assert call("get", f"/api/tasks/{b['id']}").json["comment_count"] == 1
assert call("post", f"/api/tests/{t['id']}/comments", json={"author": "Sam", "body": ""}).status_code == 400
assert call("post", "/api/tests/9999/comments", json={"author": "Sam", "body": "x"}).status_code == 400
assert call("get", "/api/widgets/1/comments").status_code == 400
ed = call("patch", f"/api/comments/{cm.json['id']}", json={"body": "Export ready, v2"})
assert ed.status_code == 200 and ed.json["body"] == "Export ready, v2" and "edited_at" in ed.json
assert call("patch", f"/api/comments/{cm.json['id']}", json={"body": ""}).status_code == 400
assert call("patch", "/api/comments/999999", json={"body": "x"}).status_code == 400
assert call("delete", f"/api/comments/{cm.json['id']}").json["deleted"] == cm.json["id"]

# attached links
lk = call("post", f"/api/tasks/{b['id']}/attachments", json={"url": "https://example.com/final", "title": "Final", "note": "sent"})
assert lk.status_code == 201 and lk.json["title"] == "Final"
assert call("get", f"/api/tasks/{b['id']}/attachments").json[0]["url"] == "https://example.com/final"
assert call("get", f"/api/tasks/{b['id']}").json["attachment_count"] == 1
assert str(b["id"]) in call("get", "/api/bootstrap").json["attachments"]["task"]
assert call("post", f"/api/tasks/{b['id']}/attachments", json={"url": "javascript:alert(1)"}).status_code == 400
assert call("post", "/api/tasks/9999/attachments", json={"url": "https://x.com"}).status_code == 400
assert call("get", "/api/widgets/1/attachments").status_code == 400
assert call("delete", f"/api/attachments/{lk.json['id']}").json["deleted"] == lk.json["id"]
assert call("delete", f"/api/attachments/{lk.json['id']}").status_code == 400

# KPIs: csv in, summary / trend out, ratio metrics computed
csv_text = ("metric_key,date,value\nfree_trial_starts,2026-10-07,200\nfree_trial_starts,2025-10-08,100\n"
            "paid_from_trials,2026-10-07,20\npaid_from_trials,2025-10-08,15\n"
            "free_trial_starts,2026-09-07,200\npaid_from_trials,2026-09-07,20\n")   # trial_to_paid reads 30 days back
assert call("post", "/api/import/csv", data=csv_text).json["written"] == 6
assert call("post", "/api/import/csv", data="metric_key,date,value\nnope,2026-10-08,1\n").status_code == 400
assert call("post", "/api/import/csv", data="metric_key,date,value\nupsells,2026-10-08,abc\n").status_code == 400
assert call("post", "/api/kpis", json={"rows": [{"metric_key": "trial_to_paid", "date": "2026-10-07",
                                                 "value": 1}]}).status_code == 400
s = call("get", "/api/kpis/summary?period=yesterday&compare=yoy&headline=true").json
m = {k["metric_key"]: k for k in s["metrics"]}
assert m["free_trial_starts"]["delta"] == 100.0 and round(m["trial_to_paid"]["current"], 1) == 10.0
assert m["trial_to_paid"]["delta_kind"] == "pt" and m["trial_to_paid"]["window"] == ["2026-09-07", "2026-09-07"]
assert call("get", "/api/kpis/summary").json["period"] == "30d"
assert call("get", "/api/kpis/summary?period=sem").status_code == 400          # needs semester_start
assert call("put", "/api/settings/semester_start", json={"value": "2026-08-24"}).json["semester_start"]
assert call("get", "/api/kpis/summary?period=sem&compare=prev").status_code == 200
assert call("get", "/api/kpis/free_trial_starts/trend?grain=weekly&buckets=3").json["points"]
assert call("get", "/api/kpis/free_trial_starts/yoy?end=2026-10-07&days=1").json["pct_change"] == 100.0
assert call("get", "/api/kpis/free_trial_starts/trend?buckets=x").status_code == 400
assert call("get", "/api/kpis/summary?period=zzz").status_code == 400
ap = call("get", "/api/ai/predictiveness?weeks=10").json
assert len(ap["rows"]) == 3 and ap["rows"][0]["outcomes"]["ai_referral_sessions"]["verdict"] == "not_enough"
assert call("get", "/api/ai/predictiveness?weeks=x").status_code == 400
assert len(call("get", "/api/ai/revenue-link?weeks=10").json["lags"]) == 4
assert call("get", "/api/ai/revenue-link?weeks=x").status_code == 400

# reporting tables
assert call("put", "/api/breakdowns/organic/top_queries",
            json={"as_of": "2026-10-07", "rows": [{"label": "simple nursing", "clicks": 6820}]}).json["rows"] == 1
bd = call("get", "/api/breakdowns/organic").json
assert bd["tables"][0]["table_key"] == "top_queries" and bd["tables"][0]["rows"][0]["clicks"] == 6820
assert call("put", "/api/breakdowns/organic/nope", json={"as_of": "2026-10-07", "rows": []}).status_code == 400
assert call("put", "/api/breakdowns/organic/custom/def",
            json={"title": "Custom", "columns": [{"key": "label", "label": "X", "type": "name"}]}).status_code == 200

# calendar
it = call("post", "/api/calendar/items", json={"title": "Kickoff", "start_date": "2026-10-12",
                                               "end_date": "2026-10-13"}).json
assert call("patch", f"/api/calendar/items/{it['id']}", json={"end_date": "2026-10-14"}).json["end_date"] == "2026-10-14"
assert any(i["title"] == "Kickoff" for i in call("get", "/api/calendar?start=2026-10-01&end=2026-10-31").json)
assert call("get", "/api/calendar?start=2026-10-01").status_code == 400
assert call("patch", f"/api/calendar/items/{it['id']}", json={"color": "violet"}).json["color"] == "violet"
assert call("patch", f"/api/calendar/items/{it['id']}", json={"color": "orange"}).status_code == 400
assert [i["color"] for i in call("get", "/api/calendar?start=2026-10-01&end=2026-10-31").json if i["title"] == "Kickoff"] == ["violet"]
assert call("delete", f"/api/calendar/items/{it['id']}").json["deleted"] == it["id"]

# a campaign's own notes: kept out of the Notebook, never movable into it
cn = call("post", "/api/campaigns", json={"name": "Notes camp"}).json
cpg = call("post", "/api/notes", json={"title": "Plan", "campaign_id": cn["id"]}).json
assert cpg["campaign_id"] == cn["id"]
assert all(n["id"] != cpg["id"] for n in call("get", "/api/notebook").json["notes"])
assert [n["id"] for n in call("get", f"/api/campaigns/{cn['id']}/notebook").json["notes"]] == [cpg["id"]]
assert not call("get", "/api/notes/search?q=Plan").json and call("get", f"/api/notes/search?q=Plan&campaign_id={cn['id']}").json
nbp = call("post", "/api/notes", json={"title": "Notebook only"}).json
assert call("post", f"/api/notes/{cpg['id']}/move", json={"parent_id": nbp["id"]}).status_code == 400
assert call("get", "/api/campaigns/9999/notebook").status_code == 400
call("post", f"/api/notes/{nbp['id']}/trash"); call("delete", f"/api/notes/{nbp['id']}")          # leave the Notebook as it was

# today, loops, weekly, meta
today_ = call("get", "/api/today?period=7d&compare=prev").json
assert today_["kpis"]["period"] == "7d" and today_["kpis"]["compare"] == "prev"
assert call("get", "/api/loops/GL2").json["loop"] == "GL2" and call("get", "/api/loops/ZZ").status_code == 400
assert call("get", "/api/weekly/facts?week_start=2026-10-09").json["week_start"] == "2026-10-05"
st = call("get", "/api/weekly/status").json
assert st["schedule"] == {"day": "Fri", "time": "08:00"} and {"week", "period_start", "period_end", "ready", "due"} <= set(st)
assert call("get", "/api/weekly/schedule").json == {"day": "Fri", "time": "08:00"}
assert call("put", "/api/weekly/schedule", json={"day": "Someday", "time": "08:00"}).status_code == 400
assert call("put", "/api/weekly/schedule", json={"day": "Thu", "time": "16:30"}).json["schedule"] == {"day": "Thu", "time": "16:30"}
for gone in (("get", "/api/weekly"), ("put", "/api/weekly"), ("post", "/api/weekly/generate")):
    assert call(*gone).status_code in (404, 405), gone   # the email to Chad is gone: the Growth Update replaces it
# the Growth Update: page data, saving, and its PDF (Edge prints web/print.html; stood in for here)
gu = call("get", "/api/growth").json
assert gu["week"] == st["week"] and gu["schedule"] == {"day": "Thu", "time": "16:30"} and gu["exported_at"] is None
assert call("put", "/api/growth", json={"week_start": gu["week"], "plan": {"type": "nope"}}).status_code == 400
assert call("put", "/api/growth", json={"week_start": gu["week"], "projects_shown": ["X"]}).json["projects_shown"] == ["X"]
seen = []
api.pdfexport.render = lambda url, timeout=None: seen.append(url) or b"%PDF-1.7 " + b"x" * 2000
r = call("get", "/api/growth/pdf?week_start=" + gu["week"])
assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
assert seen == ["http://127.0.0.1:5000/print.html?week=" + gu["week"]], seen
assert "attachment" in r.headers["Content-Disposition"] and "Growth Update" in r.headers["Content-Disposition"]
assert call("get", "/api/weekly/status").json["drafted_at"], "exporting stops the reminders"


def no_browser(url, timeout=None):
    raise api.pdfexport.PdfError("no Edge or Chrome found to make the PDF")


api.pdfexport.render = no_browser
r = call("get", "/api/growth/pdf")
assert r.status_code == 503 and r.json["fallback"] == "print", "the page falls back to the print dialog"
assert call("post", f"/api/growth/{gu['week']}/exported", json={"how": "fax"}).status_code == 400
assert call("post", f"/api/growth/{gu['week']}/exported", json={"how": "print"}).json["drafted_at"]
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import build_web  # noqa: E402  (writes web/print.html, which is generated, so a fresh checkout has none yet)
build_web.main()
assert call("get", "/print.html").status_code == 200 and b"gu-print" in call("get", "/print.html").data
# a Notebook page as a PDF (Edge prints web/print-note.html; stood in for here): pages only, not boards or the Trash
assert call("get", "/print-note.html").status_code == 200 and b"nb-print" in call("get", "/print-note.html").data
pn = call("post", "/api/notes", json={"title": 'Q4: plan/notes?', "markdown": "Hello"}).json
seen = []
api.pdfexport.render = lambda url, timeout=None: seen.append(url) or b"%PDF-1.7 " + b"x" * 2000
r = call("get", f"/api/notes/{pn['id']}/pdf")
assert r.status_code == 200 and r.mimetype == "application/pdf" and r.data.startswith(b"%PDF")
assert seen == [f"http://127.0.0.1:5000/print-note.html?note={pn['id']}"], seen
assert 'filename="Q4 plannotes.pdf"' in r.headers["Content-Disposition"], r.headers["Content-Disposition"]
# the Command Center header: on unless switched off (saved setting), brand= overrides it for one export
assert "pdf_branding" not in call("get", "/api/settings").json
assert call("put", "/api/settings/pdf_branding", json={"value": "maybe"}).status_code == 400
assert call("put", "/api/settings/pdf_branding", json={"value": "off"}).json["pdf_branding"] == "off"
seen.clear(); call("get", f"/api/notes/{pn['id']}/pdf")
assert seen == [f"http://127.0.0.1:5000/print-note.html?note={pn['id']}&brand=0"], "the saved setting leaves the header out"
seen.clear(); call("get", f"/api/notes/{pn['id']}/pdf?brand=1")
assert seen == [f"http://127.0.0.1:5000/print-note.html?note={pn['id']}"], "brand=1 puts it back for one export"
assert call("put", "/api/settings/pdf_branding", json={"value": "on"}).json["pdf_branding"] == "on"
seen.clear(); call("get", f"/api/notes/{pn['id']}/pdf?brand=0")
assert seen == [f"http://127.0.0.1:5000/print-note.html?note={pn['id']}&brand=0"], "brand=0 leaves it out for one export"
call("put", "/api/settings/pdf_branding", json={"value": None})
assert call("get", "/api/notes/99999/pdf").status_code == 404
bd =call("post", "/api/notes", json={"title": "A board", "kind": "board"}).json
assert call("get", f"/api/notes/{bd['id']}/pdf").status_code == 400, "boards aren't exported yet"
call("post", f"/api/notes/{pn['id']}/trash")
assert call("get", f"/api/notes/{pn['id']}/pdf").status_code == 404, "a page in the Trash isn't exported"
call("post", f"/api/notes/{pn['id']}/restore")
api.pdfexport.render = no_browser
r = call("get", f"/api/notes/{pn['id']}/pdf")
assert r.status_code == 503 and r.json["fallback"] == "print", "the page falls back to the print dialog"
assert api.pdfexport.note_filename("") == "Untitled.pdf" and api.pdfexport.note_filename(' a<b>:"c" ') == "abc.pdf"
for nid in (pn["id"], bd["id"]):            # leave the notebook as later checks expect it
    call("post", f"/api/notes/{nid}/trash")
    assert call("delete", f"/api/notes/{nid}").status_code == 200
assert call("get", "/api/feeds").json[0]["feed"] == "trials"
assert call("post", "/api/feeds/trials/ingest", json={"rows": [], "data_through": "2026-10-07"}).status_code == 400
assert call("post", "/api/feeds/nope/error", json={"message": "x"}).status_code == 400
assert call("post", "/api/feeds/trials/error", json={"message": "no refresh"}).json["last_error"] == "no refresh"
e = call("get", "/api/enums").json
assert "Won" in e["test_statuses"] and "sem" in e["periods"] and "High" in e["priorities"]
assert "tasks" in call("get", "/api/export").json
assert os.path.exists(call("post", "/api/backup").json["path"])
assert c.get("/api/today", headers={"Host": "evil.example.com"}).status_code == 403
# drag-to-reorder and the Other loop
o1 = call("post", "/api/tasks", json={"title": "ord one", "project": "Ord", "loop": "OL1", "channels": ["Other"]}).json
o2 = call("post", "/api/tasks", json={"title": "ord two", "project": "Ord"}).json
assert o1["loop"] == "OL1" and "OL1" in e["loops"] and "Other" in e["channels"]
assert call("put", "/api/groups/task/items", json={"project": "Ord", "ids": [o2["id"], o1["id"]]}).json == [o2["id"], o1["id"]]
assert [t["title"] for t in call("get", "/api/tasks?project=Ord").json] == ["ord two", "ord one"]
s1 = call("post", f"/api/tasks/{o1['id']}/subtasks", json={"title": "a"}).json
s2 = call("post", f"/api/tasks/{o1['id']}/subtasks", json={"title": "b"}).json
assert call("put", f"/api/tasks/{o1['id']}/subtasks/order", json={"ids": [s2["id"], s1["id"]]}).json == [s2["id"], s1["id"]]
assert call("put", "/api/groups/task/items", json={"project": "Ord", "ids": [999999]}).status_code == 400
# campaigns
cp = call("post", "/api/campaigns", json={"name": "BFCM", "start_date": "2026-11-16", "ready_by": "2026-11-10",
                                          "objective": "Sell it", "workstreams": ["Web"]})
assert cp.status_code == 201 and cp.json["status"] == "Planning" and cp.json["health"]["total"] == 0
cid = cp.json["id"]
assert call("post", "/api/campaigns", json={"name": ""}).status_code == 400
assert call("patch", f"/api/campaigns/{cid}", json={"status": "Open"}).status_code == 400
assert call("patch", f"/api/campaigns/{cid}", json={"target": "1k signups"}).json["target"] == "1k signups"
ct = call("post", "/api/tasks", json={"title": "camp task", "campaign_id": cid, "workstream": "Web"}).json
assert ct["campaign_id"] == cid and ct["workstream"] == "Web"
assert [t["id"] for t in call("get", f"/api/tasks?campaign_id={cid}").json] == [ct["id"]]
ms = call("post", "/api/calendar/items", json={"title": "Preview", "start_date": "2026-11-16", "campaign_id": cid})
assert ms.status_code == 201 and ms.json["campaign_id"] == cid
assert call("post", "/api/calendar/items", json={"title": "x", "start_date": "2026-11-16", "campaign_id": 999}).status_code == 400
assert {i["kind"] for i in call("get", f"/api/calendar?start=2026-10-01&end=2026-12-31&campaign_id={cid}").json} == {"camp", "event"}
assert call("post", f"/api/campaigns/{cid}/open").json["status"] == "Open"
assert call("post", f"/api/campaigns/{cid}/open").status_code == 400
assert call("post", f"/api/campaigns/{cid}/comments", json={"author": "Jack", "body": "hi"}).status_code == 201
assert call("get", f"/api/campaigns/{cid}").json["comment_count"] == 1
assert call("post", f"/api/campaigns/{cid}/workstreams/rename", json={"from": "Web", "to": "Site"}).json["workstreams"] == ["Site"]
lp = call("post", "/api/people", json={"name": "Lena Lead"}).json
assert call("post", f"/api/campaigns/{cid}/workstreams/lead", json={"workstream": "Site", "person": lp["id"]}).json["leads"] == {"Site": lp["id"]}
assert call("post", f"/api/campaigns/{cid}/workstreams/lead", json={"workstream": "Nope", "person": lp["id"]}).status_code == 400
assert [c["leads"] for c in call("get", "/api/bootstrap").json["campaigns"] if c["id"] == cid] == [{"Site": lp["id"]}]
assert call("post", f"/api/campaigns/{cid}/workstreams/lead", json={"workstream": "Site"}).json["leads"] == {}, "no person clears it"
sn = call("get", f"/api/campaigns/{cid}/snapshot")
assert sn.status_code == 200 and sn.json["campaign_id"] == cid and [c["id"] for c in sn.json["bootstrap"]["campaigns"]] == [cid]
assert set(sn.json["bootstrap"]) == set(call("get", "/api/bootstrap").json), "the page gets every key it loads from"
assert call("get", f"/api/campaigns/{cid}/snapshot?notes=0").json["notebook"]["notes"] == []
assert call("get", "/api/campaigns/99999/snapshot").status_code == 400
sm = call("get", f"/api/campaigns/{cid}/snapshot/summary").json          # the export: what goes in and how big it is, then the file itself
assert sm["summary"]["tasks"] == sn.json["summary"]["tasks"] and sm["bytes"] > 100000 and sm["filename"].endswith(".html") and sm["warnings"] == []
ex = call("get", f"/api/campaigns/{cid}/snapshot.html")
assert ex.status_code == 200 and ex.mimetype == "text/html" and ex.headers["Content-Disposition"].startswith("attachment")
assert "Snapshot" in ex.headers["Content-Disposition"] and b"Content-Security-Policy" in ex.data and b'id="snap-data"' in ex.data and 0 <= sm["bytes"] - len(ex.data) < 2000, "the count is the file's size (no stored files read)"
assert call("get", f"/api/campaigns/{cid}/snapshot.html?notes=0").status_code == 200
assert call("get", "/api/campaigns/99999/snapshot.html").status_code == 400 and call("get", "/api/campaigns/99999/snapshot/summary").status_code == 400
assert [a["detail"]["notes"] for a in call("get", "/api/activity?kind=campaign_exported&limit=5").json] == [False, True], "each export is in the record"
cl = call("post", f"/api/campaigns/{cid}/close", json={"close_note": "went well"}).json
assert cl["status"] == "Closed" and cl["close_note"] == "went well" and cl["health"]["open"] == 1
assert call("post", f"/api/campaigns/{cid}/reopen").json["status"] == "Open"
assert [x["id"] for x in call("get", "/api/campaigns?status=Open").json] == [cid]
assert call("get", "/api/bootstrap").json["campaigns"][0]["id"] == cid
assert call("get", "/api/campaigns/999").status_code == 400
assert call("delete", f"/api/campaigns/{cid}").json["tasks_untagged"] == 1
assert call("get", f"/api/tasks/{ct['id']}").json["campaign_id"] is None

# notebook: folders, notes, conflicts as 409 with the current note, search, trash
f = call("post", "/api/note-folders", json={"name": "Work"})
assert f.status_code == 201
fid = f.json["id"]
sub_f = call("post", "/api/note-folders", json={"name": "BFCM", "parent_id": fid}).json
assert call("patch", f"/api/note-folders/{sub_f['id']}", json={"name": "BFCM 2026"}).json["name"] == "BFCM 2026"
assert call("post", f"/api/note-folders/{fid}/move", json={"parent_id": sub_f["id"]}).status_code == 400
assert call("post", "/api/note-folders", json={"name": ""}).status_code == 400
n = call("post", "/api/notes", json={"title": "Ideas", "folder_id": fid, "markdown": "## Bundles\n- [ ] price test"})
assert n.status_code == 201 and n.json["version"] == 1 and n.json["doc"]["content"][1]["type"] == "taskList"
nid = n.json["id"]
doc = {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "Rewritten in the editor"}]}]}
u = call("patch", f"/api/notes/{nid}", json={"base_version": 1, "doc": doc, "font": "serif"})
assert u.status_code == 200 and u.json["version"] == 2 and u.json["font"] == "serif"
stale = call("patch", f"/api/notes/{nid}", json={"base_version": 1, "title": "old tab"})
assert stale.status_code == 409 and stale.json["current"]["version"] == 2 and "changed" in stale.json["error"]
assert call("patch", f"/api/notes/{nid}", json={"font": "comic"}).status_code == 400
assert call("post", f"/api/notes/{nid}/append", json={"markdown": "More"}).json["version"] == 3
assert call("get", f"/api/notes/{nid}?markdown=1").json["markdown"].startswith("Rewritten in the editor")
assert call("get", "/api/notes/search?q=rewrit").json[0]["id"] == nid
p = call("post", "/api/notes", json={"title": "Plan", "markdown": "see [[ideas]]"}).json
assert call("get", f"/api/notes/{nid}/backlinks").json[0]["id"] == p["id"]
bd = call("post", "/api/notes", json={"title": "Flow", "kind": "board"}).json
assert bd["kind"] == "board" and bd["doc"]["type"] == "board"
el = {"id": "a", "type": "text", "x": 0, "y": 0, "text": "Hello board"}
assert call("patch", f"/api/notes/{bd['id']}", json={"base_version": 1, "doc": {"type": "board", "elements": [el]}}).json["version"] == 2
assert call("patch", f"/api/notes/{bd['id']}", json={"markdown": "x"}).status_code == 400
assert call("get", f"/api/notes/{bd['id']}?markdown=1").json["markdown"] == "- Hello board\n"
# a board's code cards (sandboxed, origin "null") and other web pages may not use the API; the page itself may
for hdr in ({"Origin": "null"}, {"Origin": "https://evil.example"}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}):
    assert c.post(f"/api/notes/{bd['id']}/trash", headers=dict(H, **hdr)).status_code == 403, hdr
    assert c.get("/api/notes", headers=dict(H, **hdr)).status_code == 403, hdr
assert call("get", f"/api/notes/{bd['id']}").json["trashed_at"] is None, "nothing a refused request asked for happened"
assert c.get("/api/notes", headers=dict(H, Origin="http://127.0.0.1:5000", **{"Sec-Fetch-Site": "same-origin"})).status_code == 200
assert c.get("/api/files/" + "0" * 64 + ".png", headers=dict(H, Origin="null")).status_code == 404, "images stay readable (404: none here)"
assert c.get("/", headers=dict(H, **{"Sec-Fetch-Site": "cross-site"})).status_code == 200, "only the API is guarded"
cd = call("post", f"/api/notes/{bd['id']}/cards", json={"html": "<p>x</p>", "width": 768, "beside": "a"})
assert cd.status_code == 201 and cd.json["width"] == 768
cid, v = cd.json["id"], cd.json["version"]
assert call("get", f"/api/notes/{bd['id']}/cards/{cid}").json["html"] == "<p>x</p>"
assert call("patch", f"/api/notes/{bd['id']}/cards/{cid}", json={"base_version": v, "js": "go()"}).json["js"] == "go()"
assert call("patch", f"/api/notes/{bd['id']}/cards/{cid}", json={"base_version": v, "js": "old"}).status_code == 409
assert call("get", f"/api/notes/{bd['id']}/cards/nope").status_code == 400
assert call("post", "/api/tasks/1/attachments", json={"url": f"#notebook/{bd['id']}/card/{cid}"}).json["note"] == "Code card"
call("post", f"/api/notes/{bd['id']}/trash"), call("delete", f"/api/notes/{bd['id']}")
assert call("post", f"/api/notes/{p['id']}/move", json={"folder_id": sub_f["id"]}).json["folder_id"] == sub_f["id"]
assert [x["id"] for x in call("put", "/api/notes/order", json={"folder_id": sub_f["id"], "ids": [nid, p["id"]]}).json] == [nid, p["id"]]
assert call("put", "/api/note-folders/order", json={"parent_id": None, "ids": [sub_f["id"]]}).json[0]["id"] == sub_f["id"]
assert call("post", f"/api/notes/{nid}/duplicate").status_code == 201
tree = call("get", "/api/notebook").json
assert len(tree["folders"]) == 2 and len(tree["notes"]) == 3 and "doc" not in tree["notes"][0]
assert len(call("get", f"/api/notes?folder_id={sub_f['id']}").json) == 3
assert call("delete", f"/api/notes/{nid}").status_code == 400, "only trashed notes can be deleted"
assert call("post", f"/api/notes/{nid}/trash").json["trashed"] == [nid]
assert [x["id"] for x in call("get", "/api/notes?trashed=1").json] == [nid]
assert call("post", f"/api/notes/{nid}/restore").json["trashed_at"] is None
assert call("delete", f"/api/note-folders/{fid}").json["notes_trashed"] == 0
assert call("post", f"/api/notes/{p['id']}/trash").status_code == 200
assert p["id"] in call("post", "/api/notes/empty-trash").json["deleted"]
assert call("get", f"/api/notes/{p['id']}").status_code == 404
assert "notebook" in call("get", "/api/bootstrap").json
# files: multipart upload, served with its type, cached for good, refused when not an image or too big
import base64  # noqa: E402
import io  # noqa: E402
png = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==')
r = call("post", "/api/files", data={"file": (io.BytesIO(png), "dot.png")}, content_type="multipart/form-data")
assert r.status_code == 201 and r.json["mime"] == "image/png"
url = r.json["url"]
g = call("get", url)
assert g.status_code == 200 and g.data == png and g.mimetype == "image/png"
assert "immutable" in g.headers["Cache-Control"] and g.headers["X-Content-Type-Options"] == "nosniff"
assert call("get", "/api/files/" + "0" * 64 + ".png").status_code == 404
assert call("get", "/api/files/..%2Fapi.db").status_code == 404
assert call("get", "/api/notes").headers["Cache-Control"] == "no-store", "everything else is never cached"
bad = call("post", "/api/files", data={"file": (io.BytesIO(b"<svg/>"), "x.svg")}, content_type="multipart/form-data")
assert bad.status_code == 400 and "PNG" in bad.json["error"]
assert call("post", "/api/files", data={}, content_type="multipart/form-data").status_code == 400
big = call("post", "/api/files", data={"file": (io.BytesIO(bytes([0x89]) + b"PNG" + b"0" * (12 * 1024 ** 2)), "big.png")}, content_type="multipart/form-data")
assert big.status_code == 413 and "10 MB" in big.json["error"]
assert [f["url"] for f in call("get", "/api/files").json] == [url]
assert call("post", "/api/files/prune").json == {"deleted": []}

# files on tasks: a picture or PDF sent as a form, a PDF served under its own name, never accepted as a Notebook image
pt = call("post", "/api/tasks", json={"title": "Proof task"}).json
pdf = b"%PDF-1.4\n%%EOF\n"
form = "multipart/form-data"
a = call("post", f"/api/tasks/{pt['id']}/attachments", data={"file": (io.BytesIO(pdf), "brief.pdf"), "title": "Brief"}, content_type=form)
assert a.status_code == 201 and a.json["kind"] == "file" and a.json["title"] == "Brief" and a.json["url"].endswith(".pdf")
g = call("get", a.json["url"])
assert g.status_code == 200 and g.data == pdf and g.mimetype == "application/pdf"
assert "brief.pdf" in g.headers["Content-Disposition"] and g.headers["X-Content-Type-Options"] == "nosniff"
assert call("post", "/api/files", data={"file": (io.BytesIO(pdf), "x.pdf")}, content_type=form).status_code == 400, "Notebook images refuse PDFs"
assert call("post", f"/api/tasks/{pt['id']}/attachments", data={"file": (io.BytesIO(b"<svg/>"), "x.svg")}, content_type=form).status_code == 400
assert call("post", "/api/tasks/999999/attachments", data={"file": (io.BytesIO(png), "d.png")}, content_type=form).status_code in (400, 404)
assert call("post", f"/api/tasks/{pt['id']}/attachments", json={"url": "https://example.com/x"}).status_code == 201, "links still go as JSON"
assert [x["kind"] for x in call("get", f"/api/tasks/{pt['id']}/attachments").json] == ["file", "link"]
assert call("get", "/api/bootstrap").json["attachments"]["task"][str(pt["id"])][0]["kind"] == "file"

# changelog: the app's own release history from CHANGELOG.md
cl = call("get", "/api/changelog?limit=3").json
assert len(cl["releases"]) == 3 and cl["running"]["version"] == cl["releases"][0]["version"] and cl["schema_version"]
print("api tests passed")
