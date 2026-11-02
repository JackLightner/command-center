"""Run: python app/test_mcp.py  -- launches the server over stdio like Claude does (throwaway DB)."""
import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = os.path.dirname(os.path.abspath(__file__))


def data(res):
    return json.loads(res.content[0].text) if res.content else None


def items(res):
    """Tools that return a list come back as one content block per item."""
    return [json.loads(c.text) for c in res.content]


async def main():
    db_path = os.path.join(tempfile.mkdtemp(), "t.db")
    env = {**os.environ, "DASHBOARD_DB": db_path}
    subprocess.run([sys.executable, os.path.join(HERE, "seed.py")], env=env, check=True,
                   stdout=subprocess.DEVNULL)
    params = StdioServerParameters(command=sys.executable,
                                   args=[os.path.join(HERE, "mcp_server.py")], env=env)
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = {t.name for t in (await s.list_tools()).tools}
            need = {"get_today", "add_task", "set_top3", "upsert_kpis", "get_kpi_summary",
                    "get_kpi_trend", "close_test", "replace_breakdown", "get_calendar",
                    "add_calendar_item", "set_setting", "get_loop", "get_ai_predictiveness", "get_ai_revenue_link",
                    "ingest_feed", "record_feed_error", "get_feed_status", "get_weekly_status", "get_weekly_schedule",
                    "set_weekly_schedule", "get_growth_update", "save_growth_update", "export_growth_pdf", "export_note_pdf"}
            assert need <= tools, need - tools
            assert not {"generate_weekly", "get_weekly_update", "save_weekly_draft"} & tools, "the email tools are gone"

            # the weekly Growth Update: schedule, status, the page's parts (Claude never sends anything)
            assert data(await s.call_tool("get_weekly_schedule", {})) == {"day": "Fri", "time": "08:00"}
            assert (await s.call_tool("set_weekly_schedule", {"day": "Friday", "time": "08:00"})).isError
            ws_ = data(await s.call_tool("set_weekly_schedule", {"day": "Mon", "time": "07:30"}))
            assert ws_["schedule"] == {"day": "Mon", "time": "07:30"} and "ready" in ws_
            gu = data(await s.call_tool("get_growth_update", {}))
            assert gu["week"] == data(await s.call_tool("get_weekly_status", {}))["week"] and "auto_headlines" not in gu
            sv = data(await s.call_tool("save_growth_update", {"plan_md": "- **Ship it**"}))
            assert sv["week"] == gu["week"] and data(await s.call_tool("get_growth_update", {}))["plan_md"].strip() == "- **Ship it**"

            a = data(await s.call_tool("add_task", {"title": "A", "loop": "GL1",
                                                    "channels": ["SEO", "AI search"], "est": "Design"}))
            b = data(await s.call_tool("add_task", {"title": "B", "loop": "GL2", "top3_rank": 3}))
            assert a["channels"] == ["SEO", "AI search"] and b["top3_rank"] == 3
            top = items(await s.call_tool("set_top3", {"task_ids": [b["id"], a["id"]]}))
            assert [t["id"] for t in top] == [b["id"], a["id"]]            # position = rank
            assert (await s.call_tool("add_task", {"title": "x", "loop": "GL9"})).isError
            assert (await s.call_tool("add_task", {"title": "x", "channels": ["Nope"]})).isError

            sub = data(await s.call_tool("add_subtask", {"task_id": a["id"], "title": "Step", "owner": "Sam"}))
            assert sub["task_id"] == a["id"] and sub["owner"] == "Sam"
            who = data(await s.call_tool("add_person", {"name": "Morgan Lee", "role": "CRO"}))
            two = data(await s.call_tool("update_task", {"task_id": a["id"], "owners": ["Morgan Lee", "Sam"]}))
            assert [o["name"] for o in two["owners"]] == ["Morgan Lee", "Sam"]
            assert [o["name"] for o in data(await s.call_tool("set_owners", {"kind": "subtask", "entity_id": sub["id"], "owners": [who["id"]]}))["owners"]] == ["Morgan Lee"]
            assert any(p["name"] == "Morgan Lee" for p in items(await s.call_tool("list_people", {})))
            assert (await s.call_tool("set_owners", {"kind": "widget", "entity_id": 1, "owners": []})).isError
            assert data(await s.call_tool("delete_person", {"person_id": who["id"], "unassign": True}))["unassigned"] == 2
            upd = data(await s.call_tool("update_subtask", {"subtask_id": sub["id"], "status": "In progress"}))
            assert upd["status"] == "In progress"
            assert data(await s.call_tool("complete_subtask", {"subtask_id": sub["id"]}))["completed_at"]
            assert len(items(await s.call_tool("list_subtasks", {"task_id": a["id"]}))) == 1
            assert (await s.call_tool("add_subtask", {"task_id": 999, "title": "x"})).isError
            cmt = data(await s.call_tool("add_comment", {"entity_type": "subtask", "entity_id": sub["id"], "body": "ok"}))
            assert cmt["author"] == "Claude"
            assert data(await s.call_tool("delete_subtask", {"subtask_id": sub["id"]}))["deleted"] == sub["id"]

            wf = data(await s.call_tool("get_wrapup_facts", {}))
            assert wf["next_day"] and wf["candidates"] is not None and "top3_done" in wf
            sw = data(await s.call_tool("save_wrapup", {"note": "Claude helped me wrap up",
                                                        "next_top3": [a["id"]], "finish": True}))
            assert sw["finished_at"] and sw["note"].startswith("Claude helped")
            assert (await s.call_tool("save_wrapup", {"next_top3": [999]})).isError
            stats = data(await s.call_tool("get_usage_stats", {}))
            assert stats["totals"]["wrapups"] == 1 and stats["days"][-1]["wrapup_done"]
            fo = data(await s.call_tool("log_focus", {"task_id": a["id"], "planned_minutes": 45,
                                                      "focused_seconds": 600, "outcome": "stopped"}))
            assert fo["actor"] == "claude" and fo["detail"]["outcome"] == "stopped"
            assert (await s.call_tool("log_focus", {"task_id": a["id"], "planned_minutes": 0,
                                                    "focused_seconds": 1, "outcome": "done"})).isError
            fss = items(await s.call_tool("get_focus_sessions", {}))
            assert (await s.call_tool("get_ui_events", {"kind": "view"})).isError is False
            assert (await s.call_tool("get_ui_events", {"kind": "nap"})).isError
            lt = data(await s.call_tool("log_time", {"task_id": a["id"], "minutes": 30}))
            assert lt["source"] == "manual" and lt["actor"] == "claude"
            assert "figures" in data(await s.call_tool("get_release_impact", {}))
            ur = data(await s.call_tool("get_usage_report", {}))
            assert ur["week"]["current"] and "habits" in ur["focus"] and "slipping" in ur["work"]
            assert fss and fss[-1]["source"] == "log" and fss[-1]["actor"] == "claude" and fss[-1]["outcome"] == "stopped"
            acts = items(await s.call_tool("get_activity", {"kind": "task_created"}))
            assert acts and all(x["actor"] == "claude" for x in acts), "Claude's changes are recorded as Claude's"
            assert len(items(await s.call_tool("get_top3_candidates", {}))) >= 1
            assert len(items(await s.call_tool("list_wrapups", {}))) == 1
            assert (await s.call_tool("set_setting", {"key": "wrapup_time", "value": "16:00"})).isError is False

            t = data(await s.call_tool("add_test", {"title": "T", "status": "Running"}))
            assert (await s.call_tool("close_test", {"test_id": t["id"], "status": "Concluded"})).isError
            closed = data(await s.call_tool("close_test", {"test_id": t["id"], "status": "Won",
                                                           "result": "+1 pt"}))
            assert closed["status"] == "Won"

            cm = data(await s.call_tool("add_comment", {"entity_type": "test", "entity_id": t["id"],
                                                        "body": "Looks promising"}))
            assert cm["author"] == "Claude"
            assert len(items(await s.call_tool("list_comments", {"entity_type": "test",
                                                                 "entity_id": t["id"]}))) == 1
            upd = data(await s.call_tool("update_comment", {"comment_id": cm["id"], "body": "Looks very promising"}))
            assert upd["body"] == "Looks very promising" and upd["edited_at"] is None, "inside the grace period"
            assert (await s.call_tool("update_comment", {"comment_id": cm["id"], "body": " "})).isError
            assert (await s.call_tool("add_comment", {"entity_type": "test", "entity_id": 999,
                                                      "body": "x"})).isError

            at = data(await s.call_tool("add_attachment", {"entity_type": "test", "entity_id": t["id"],
                                                           "url": "https://example.com/readout", "title": "Readout"}))
            assert at["title"] == "Readout" and at["kind"] == "link"
            assert len(items(await s.call_tool("list_attachments", {"entity_type": "test",
                                                                    "entity_id": t["id"]}))) == 1
            assert (await s.call_tool("add_attachment", {"entity_type": "test", "entity_id": t["id"],
                                                         "url": "javascript:alert(1)"})).isError
            assert data(await s.call_tool("delete_attachment", {"attachment_id": at["id"]}))["deleted"] == at["id"]

            w = await s.call_tool("upsert_kpis", {"rows": [
                {"metric_key": "free_trial_starts", "date": "2026-10-07", "value": 200},
                {"metric_key": "free_trial_starts", "date": "2026-09-07", "value": 200},
                {"metric_key": "paid_from_trials", "date": "2026-09-07", "value": 20}]})
            assert not w.isError
            summ = data(await s.call_tool("get_kpi_summary", {"period": "yesterday"}))
            ttp = next(m for m in summ["metrics"] if m["metric_key"] == "trial_to_paid")
            assert round(ttp["current"], 1) == 10.0
            assert (await s.call_tool("upsert_kpis", {"rows": [
                {"metric_key": "trial_to_paid", "date": "2026-10-07", "value": 1}]})).isError
            assert data(await s.call_tool("get_feed_status", {"feed": "trials"}))["status"] == "never"
            assert (await s.call_tool("ingest_feed", {"feed": "trials", "rows": [], "data_through": "2026-10-07"})).isError
            fe = data(await s.call_tool("record_feed_error", {"feed": "trials", "message": "no refresh"}))
            assert fe["last_error"] == "no refresh"

            camp = data(await s.call_tool("add_campaign", {"name": "BFCM", "ready_by": "2026-11-10",
                                                           "workstreams": ["Web", "Lifecycle"]}))
            assert camp["status"] == "Planning" and camp["target"] is None
            ct = data(await s.call_tool("add_task", {"title": "Pricing page", "campaign_id": camp["id"],
                                                     "workstream": "Web"}))
            assert ct["campaign_id"] == camp["id"]
            wl = data(await s.call_tool("set_workstream_lead", {"campaign_id": camp["id"], "workstream": "Web", "person": "Wes Web"}))
            assert list(wl["leads"]) == ["Web"] and wl["health"]["workstreams"][0]["lead"] == wl["leads"]["Web"]
            assert data(await s.call_tool("set_workstream_lead", {"campaign_id": camp["id"], "workstream": "Web"}))["leads"] == {}
            assert (await s.call_tool("set_workstream_lead", {"campaign_id": camp["id"], "workstream": "Nope", "person": "Wes Web"})).isError
            out_dir = tempfile.mkdtemp()
            ex = data(await s.call_tool("export_campaign_html", {"campaign_id": camp["id"], "folder": out_dir}))
            assert os.path.dirname(ex["path"]) == out_dir and ex["path"].endswith(".html") and os.path.getsize(ex["path"]) == ex["bytes"] > 100000
            assert ex["summary"]["tasks"] == 1 and ex["warnings"] == [], ex
            with open(ex["path"], encoding="utf-8") as fh:
                assert 'id="snap-data"' in fh.read()
            ex2 = data(await s.call_tool("export_campaign_html", {"campaign_id": camp["id"], "folder": out_dir, "include_notes": False}))
            assert ex2["path"] != ex["path"] and "(2)" in ex2["path"] and sorted(os.listdir(out_dir)) == sorted([os.path.basename(ex["path"]), os.path.basename(ex2["path"])]), "never over an existing file"
            assert (await s.call_tool("export_campaign_html", {"campaign_id": 99999, "folder": out_dir})).isError
            assert len(items(await s.call_tool("list_tasks", {"campaign_id": camp["id"]}))) == 1
            ms = data(await s.call_tool("add_calendar_item", {"title": "Preview week", "start_date": "2026-11-16",
                                                              "campaign_id": camp["id"]}))
            assert ms["campaign_id"] == camp["id"] and ms["color"] is None
            assert data(await s.call_tool("update_calendar_item", {"item_id": ms["id"], "color": "teal"}))["color"] == "teal"
            assert data(await s.call_tool("update_calendar_item", {"item_id": ms["id"], "color": ""}))["color"] is None
            cn = data(await s.call_tool("add_note", {"title": "Camp page", "campaign_id": camp["id"]}))
            assert cn["campaign_id"] == camp["id"]
            tree = data(await s.call_tool("get_campaign_notebook", {"campaign_id": camp["id"]}))
            assert [n["title"] for n in tree["notes"]] == ["Camp page"]
            assert "Camp page" not in [n["title"] for n in items(await s.call_tool("list_notes", {}))]
            got = data(await s.call_tool("get_campaign", {"campaign_id": camp["id"]}))
            assert got["health"]["total"] == 1 and got["tasks"][0]["id"] == ct["id"] and \
                got["health"]["milestones"][0]["title"] == "Preview week"
            assert data(await s.call_tool("open_campaign", {"campaign_id": camp["id"]}))["status"] == "Open"
            assert (await s.call_tool("open_campaign", {"campaign_id": camp["id"]})).isError
            closed = data(await s.call_tool("close_campaign", {"campaign_id": camp["id"], "close_note": "done"}))
            assert closed["status"] == "Closed" and closed["health"]["open"] == 1
            assert data(await s.call_tool("reopen_campaign", {"campaign_id": camp["id"]}))["status"] == "Open"
            upd = data(await s.call_tool("update_task", {"task_id": ct["id"], "campaign_id": 0}))
            assert upd["campaign_id"] is None and upd["workstream"] is None
            assert len(items(await s.call_tool("list_campaigns", {"status": "Open"}))) == 1
            assert (await s.call_tool("add_task", {"title": "x", "campaign_id": 999})).isError
            assert data(await s.call_tool("delete_campaign", {"campaign_id": camp["id"]}))["deleted"] == camp["id"]

            # notebook: Claude writes markdown, reads markdown, and can't overwrite a newer save
            fo = data(await s.call_tool("add_note_folder", {"name": "Meetings"}))
            nt = data(await s.call_tool("add_note", {"title": "Chad 1:1", "folder_id": fo["id"],
                                                     "markdown": "## Notes\n- pricing\n- [ ] follow up"}))
            assert nt["folder_id"] == fo["id"] and nt["version"] == 1
            got = data(await s.call_tool("get_note", {"note_id": nt["id"]}))
            assert "- [ ] follow up" in got["markdown"] and "doc" not in got
            assert "doc" in data(await s.call_tool("get_note", {"note_id": nt["id"], "include_doc": True}))
            ap = data(await s.call_tool("append_to_note", {"note_id": nt["id"], "markdown": "Decided: **ship it**",
                                                           "base_version": 1}))
            assert ap["version"] == 2
            assert (await s.call_tool("update_note", {"note_id": nt["id"], "base_version": 1, "title": "x"})).isError
            up = data(await s.call_tool("update_note", {"note_id": nt["id"], "base_version": 2, "favorite": True,
                                                        "icon": "🗓️"}))
            assert up["favorite"] is True and up["icon"] == "🗓️" and up["title"] == "Chad 1:1"
            lk = data(await s.call_tool("add_note", {"title": "Follow-ups", "markdown": "From [[chad 1:1]]"}))
            assert lk["links"][0]["id"] == nt["id"]
            assert items(await s.call_tool("get_backlinks", {"note_id": nt["id"]}))[0]["id"] == lk["id"]
            assert items(await s.call_tool("search_notes", {"q": "ship"}))[0]["id"] == nt["id"]
            assert len(data(await s.call_tool("get_notebook", {}))["notes"]) == 2
            bd = data(await s.call_tool("add_note", {"title": "Flow", "kind": "board"}))
            assert bd["kind"] == "board" and data(await s.call_tool("get_note", {"note_id": bd["id"]}))["markdown"] == "(empty board)\n"
            assert (await s.call_tool("append_to_note", {"note_id": bd["id"], "markdown": "x"})).isError
            cd = data(await s.call_tool("add_card", {"note_id": bd["id"], "html": "<h1>Hi</h1>", "name": "Hero"}))
            assert cd["width"] == 1440 and "Code card \"Hero\"" in data(await s.call_tool("get_note", {"note_id": bd["id"]}))["markdown"]
            got = data(await s.call_tool("get_card", {"note_id": bd["id"], "card_id": cd["id"]}))
            up = data(await s.call_tool("set_card_code", {"note_id": bd["id"], "card_id": cd["id"], "base_version": got["version"], "css": "h1{}"}))
            assert up["css"] == "h1{}" and up["html"] == "<h1>Hi</h1>"
            assert (await s.call_tool("set_card_code", {"note_id": bd["id"], "card_id": cd["id"], "base_version": got["version"], "js": "x"})).isError
            assert data(await s.call_tool("trash_note", {"note_id": bd["id"]}))["trashed"] == [bd["id"]]
            assert data(await s.call_tool("move_note", {"note_id": lk["id"], "parent_id": nt["id"]}))["folder_id"] == fo["id"]
            assert len(items(await s.call_tool("list_notes", {"folder_id": fo["id"]}))) == 2
            assert (await s.call_tool("delete_note", {"note_id": nt["id"]})).isError
            assert len(data(await s.call_tool("trash_note", {"note_id": nt["id"]}))["trashed"]) == 2
            assert data(await s.call_tool("restore_note", {"note_id": nt["id"]}))["subpages"][0]["id"] == lk["id"]
            assert data(await s.call_tool("delete_note_folder", {"folder_id": fo["id"]}))["notes_trashed"] == 2
            img = os.path.join(tempfile.mkdtemp(), "dot.png")
            with open(img, "wb") as fh:
                fh.write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="))
            up = data(await s.call_tool("upload_file", {"path": img}))
            assert up["url"].startswith("/api/files/") and up["original_name"] == "dot.png"
            assert (await s.call_tool("upload_file", {"path": img + ".missing"})).isError
            assert items(await s.call_tool("list_files", {}))[0]["name"] == up["name"]
            ft = data(await s.call_tool("add_task", {"title": "Capture the launch page"}))
            fa = data(await s.call_tool("add_file_attachment", {"entity_type": "task", "entity_id": ft["id"], "path": img,
                                                                "title": "Launch page"}))
            assert fa["kind"] == "file" and fa["title"] == "Launch page" and fa["url"] == up["url"]
            assert (await s.call_tool("add_file_attachment", {"entity_type": "task", "entity_id": ft["id"], "path": img + ".missing"})).isError
            assert items(await s.call_tool("list_attachments", {"entity_type": "task", "entity_id": ft["id"]}))[0]["kind"] == "file"
            assert items(await s.call_tool("list_files", {}))[0]["used"] == 1

            cl = data(await s.call_tool("get_changelog", {"limit": 1}))
            assert len(cl["releases"]) == 1 and cl["running"]["version"] == cl["latest"]

            today = data(await s.call_tool("get_today", {}))
            assert [x["top3_rank"] for x in today["top3"]] == [1, 2]
            print(f"mcp smoke passed ({len(tools)} tools)")


asyncio.run(main())
