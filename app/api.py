"""Flask API: localhost only. One route per db.py function, no logic of its own.
Also serves the front end from ../web if it exists (no build step)."""
import io
import mimetypes
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Windows can map .js to text/plain in the registry; browsers refuse to run ES modules served that way.
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("application/manifest+json", ".webmanifest")

from flask import Flask, jsonify, request, send_file, send_from_directory  # noqa: E402

import db  # noqa: E402
import feeds  # noqa: E402
import klaviyo  # noqa: E402
import pdfexport  # noqa: E402
import snapshot  # noqa: E402

WEB_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "web"))
app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = db.UPLOAD_MAX + 1024 ** 2    # an image upload plus its form wrapping
db.init_db()


@app.errorhandler(db.DashboardError)
def _bad_request(e):
    return jsonify(error=str(e)), 400


@app.errorhandler(db.FocusEndedError)
def _focus_ended(e):
    return jsonify(error=str(e)), 409     # the page starts a new session for the same task


@app.errorhandler(db.ConflictError)
def _conflict(e):
    return jsonify(error=str(e), current=e.current), 409     # the page reloads `current` instead of overwriting


@app.errorhandler(404)
def _not_found(e):
    return jsonify(error="not found"), 404


@app.errorhandler(413)
def _too_large(e):
    return jsonify(error="files can be up to 10 MB"), 413


@app.after_request
def _no_cache(resp):
    # the saved editor library (60+ small files) may be kept and re-checked (304), so the page doesn't refetch it all;
    # an uploaded file's name is its content hash, so it never changes and can be kept for good
    if request.path.startswith("/api/files/") and resp.status_code == 200:
        resp.headers["Cache-Control"] = "private, max-age=31536000, immutable"
    else:
        resp.headers["Cache-Control"] = "no-cache" if request.path.startswith("/vendor/") else "no-store"
    return resp


@app.before_request
def _tag_actor():
    db.set_actor("ui")          # everything that comes through the page is recorded as yours


@app.before_request
def _local_only():
    # Belt and braces on top of binding 127.0.0.1: reject foreign Host headers (DNS rebinding).
    host = (request.host or "").split(":")[0]
    if host not in ("127.0.0.1", "localhost"):
        return jsonify(error="localhost only"), 403


@app.before_request
def _same_origin_only():
    # A board's code cards run any HTML/JS in a sandboxed frame (origin "null"), and any open web page can send
    # requests to localhost: neither may use the API. The page's own calls are same-origin; MCP doesn't use HTTP.
    # Uploaded images stay readable (a card may show one).
    if not request.path.startswith("/api/") or (request.method in ("GET", "HEAD") and request.path.startswith("/api/files/")):
        return None
    origin = request.headers.get("Origin")
    if (origin is not None and origin != request.host_url.rstrip("/")) or \
            request.headers.get("Sec-Fetch-Site") in ("cross-site", "same-site"):
        return jsonify(error="requests from other pages are refused"), 403
    return None


def body():
    return request.get_json(silent=True) or {}


def qbool(name):
    v = request.args.get(name)
    return None if v is None else v.lower() in ("1", "true", "yes")


def qint(name, default=None):
    v = request.args.get(name)
    try:
        return int(v) if v not in (None, "") else default
    except ValueError:
        raise db.DashboardError(f"{name} must be a whole number")


# --------------------------------------------------------------------- today
@app.get("/api/today")
def today():
    a = request.args
    return jsonify(db.get_today(a.get("date"), a.get("period", db.DEFAULT_PERIOD), a.get("compare", "yoy")))


# --------------------------------------------------------------------- tasks
@app.get("/api/tasks")
def tasks_list():
    a = request.args
    return jsonify(db.list_tasks(a.get("status"), a.get("loop"), a.get("channel"), qbool("top3"),
                                 bool(qbool("include_completed")), a.get("due_on_or_before"),
                                 a.get("project"), a.get("owner"), a.get("priority"),
                                 campaign_id=qint("campaign_id")))


@app.post("/api/tasks")
def tasks_add():
    b = body()
    title = b.pop("title", None)
    return jsonify(db.add_task(title, **b)), 201


@app.get("/api/tasks/<int:tid>")
def tasks_get(tid):
    t = db.get_task(tid)
    return (jsonify(t), 200) if t else (jsonify(error="not found"), 404)


@app.patch("/api/tasks/<int:tid>")
def tasks_update(tid):
    return jsonify(db.update_task(tid, **body()))


@app.post("/api/tasks/<int:tid>/complete")
def tasks_complete(tid):
    return jsonify(db.complete_task(tid))


@app.delete("/api/tasks/<int:tid>")
def tasks_delete(tid):
    return jsonify(db.delete_task(tid))


@app.put("/api/top3")
def top3_set():
    """Body: {"task_ids": [first, second, third]}; position = rank."""
    return jsonify(db.set_top3(body().get("task_ids", [])))


# ------------------------------------------------- wrap-up, sessions, usage stats
@app.get("/api/wrapup/facts")
def wrapup_facts():
    return jsonify(db.wrapup_facts(request.args.get("day")))


@app.get("/api/wrapup")
def wrapup_get():
    return jsonify(db.get_wrapup(request.args.get("day")))


@app.put("/api/wrapup")
def wrapup_save():
    b = body()
    return jsonify(db.save_wrapup(b.get("day"), b.get("note"), b.get("next_top3"),
                                  b.get("complete_task_ids"), bool(b.get("finish"))))


@app.get("/api/wrapups")
def wrapups_list():
    return jsonify(db.list_wrapups(qint("limit", 30)))


@app.get("/api/top3/candidates")
def top3_candidates():
    return jsonify(db.wrapup_candidates(request.args.get("for"), qint("limit", 8)))


@app.post("/api/sessions/ping")
def session_ping():
    return jsonify(db.session_ping(body().get("session_id")))


@app.post("/api/focus")
def focus_log():
    b = body()
    return jsonify(db.log_focus(b.get("task_id"), b.get("planned_minutes"), b.get("focused_seconds"),
                                b.get("outcome"), b.get("picked", "spin"))), 201


@app.post("/api/focus/sessions")
def focus_start():
    b = body()
    return jsonify(db.start_focus(b.get("task_id"), b.get("planned_minutes"), b.get("picked", "direct"),
                                  b.get("source", "row"))), 201


@app.get("/api/focus/sessions")
def focus_sessions():
    a = request.args
    return jsonify(db.list_focus_sessions(a.get("start"), a.get("end"), qint("task_id"), qbool("events") is not False))


@app.post("/api/focus/sessions/<int:sid>/events")
def focus_event(sid):
    b = body()
    return jsonify(db.focus_event(sid, b.get("kind"), b.get("minutes"), b.get("left_seconds"),
                                  b.get("focused_seconds"), b.get("final_minutes")))


@app.post("/api/focus/sessions/<int:sid>/end")
def focus_end(sid):
    b = body()
    return jsonify(db.end_focus(sid, b.get("outcome"), b.get("focused_seconds"), b.get("final_minutes")))


@app.post("/api/ui-events")
def ui_events_log():
    return jsonify(db.log_ui_events(body().get("events"))), 201


@app.get("/api/ui-events")
def ui_events_list():
    a = request.args
    return jsonify(db.list_ui_events(a.get("start"), a.get("end"), a.get("kind"), qint("limit", 1000)))


@app.post("/api/focus/log")
def focus_log_time():
    b = body()
    return jsonify(db.log_time(b.get("task_id"), b.get("minutes"), b.get("ended_at"))), 201


@app.get("/api/usage/release")
def usage_release():
    return jsonify(db.release_impact(request.args.get("version"), qint("days", db.IMPACT_DAYS)))


@app.get("/api/usage")
def usage():
    return jsonify(db.usage_report(request.args.get("week")))


@app.get("/api/stats")
def stats():
    a = request.args
    return jsonify(db.usage_stats(a.get("start"), a.get("end")))


@app.get("/api/activity")
def activity():
    a = request.args
    return jsonify(db.get_activity(a.get("start"), a.get("end"), a.get("kind"), qint("limit", 200)))


# ------------------------------------------------------------------- subtasks
@app.get("/api/tasks/<int:tid>/subtasks")
def subtasks_list(tid):
    return jsonify(db.list_subtasks(tid))


@app.post("/api/tasks/<int:tid>/subtasks")
def subtasks_add(tid):
    b = body()
    title = b.pop("title", None)
    return jsonify(db.add_subtask(tid, title, **b)), 201


@app.get("/api/subtasks/<int:sid>")
def subtasks_get(sid):
    s = db.get_subtask(sid)
    return (jsonify(s), 200) if s else (jsonify(error="not found"), 404)


@app.patch("/api/subtasks/<int:sid>")
def subtasks_update(sid):
    return jsonify(db.update_subtask(sid, **body()))


@app.post("/api/subtasks/<int:sid>/complete")
def subtasks_complete(sid):
    return jsonify(db.complete_subtask(sid))


@app.delete("/api/subtasks/<int:sid>")
def subtasks_delete(sid):
    return jsonify(db.delete_subtask(sid))


# --------------------------------------------------------------------- tests
@app.get("/api/tests")
def tests_list():
    a = request.args
    return jsonify(db.list_tests(a.get("status"), a.get("loop"), bool(qbool("open_only")),
                                 a.get("project"), a.get("owner"), a.get("channel")))


@app.post("/api/tests")
def tests_add():
    b = body()
    title = b.pop("title", None)
    return jsonify(db.add_test(title, **b)), 201


@app.get("/api/tests/<int:tid>")
def tests_get(tid):
    t = db.get_test(tid)
    return (jsonify(t), 200) if t else (jsonify(error="not found"), 404)


@app.patch("/api/tests/<int:tid>")
def tests_update(tid):
    return jsonify(db.update_test(tid, **body()))


@app.post("/api/tests/<int:tid>/close")
def tests_close(tid):
    b = body()
    return jsonify(db.close_test(tid, b.get("status"), b.get("result"), b.get("result_note"),
                                 b.get("next_step")))


@app.delete("/api/tests/<int:tid>")
def tests_delete(tid):
    return jsonify(db.delete_test(tid))


# ------------------------------------------------------------------ campaigns
@app.get("/api/campaigns")
def campaigns_list():
    return jsonify(db.list_campaigns(request.args.get("status")))


@app.post("/api/campaigns")
def campaigns_add():
    b = body()
    name = b.pop("name", None)
    return jsonify(db.add_campaign(name, **b)), 201


@app.get("/api/campaigns/<int:cid>")
def campaigns_get(cid):
    return jsonify(db.get_campaign(cid))


@app.patch("/api/campaigns/<int:cid>")
def campaigns_update(cid):
    return jsonify(db.update_campaign(cid, **body()))


@app.post("/api/campaigns/<int:cid>/open")
def campaigns_open(cid):
    return jsonify(db.open_campaign(cid))


@app.post("/api/campaigns/<int:cid>/close")
def campaigns_close(cid):
    return jsonify(db.close_campaign(cid, body().get("close_note")))


@app.post("/api/campaigns/<int:cid>/reopen")
def campaigns_reopen(cid):
    return jsonify(db.reopen_campaign(cid))


@app.post("/api/campaigns/<int:cid>/workstreams/rename")
def campaigns_rename_ws(cid):
    b = body()
    return jsonify(db.rename_workstream(cid, b.get("from"), b.get("to")))


@app.post("/api/campaigns/<int:cid>/workstreams/lead")
def campaigns_ws_lead(cid):
    b = body()
    return jsonify(db.set_workstream_lead(cid, b.get("workstream"), b.get("person")))


@app.get("/api/campaigns/<int:cid>/snapshot")
def campaigns_snapshot(cid):
    """One campaign as its page shows it, frozen (the data the exported file carries); ?notes=0 leaves out the Notes tab."""
    notes = request.args.get("notes", "1").lower() not in ("0", "false", "off", "no")
    return jsonify(db.campaign_snapshot(cid, notes))


def _notes_arg():
    return request.args.get("notes", "1").lower() not in ("0", "false", "off", "no")


@app.get("/api/campaigns/<int:cid>/snapshot/summary")
def campaigns_export_summary(cid):
    """What an export of this campaign would hold and how big the file would be (the page's confirm); ?notes=0 leaves out the Notes tab."""
    try:
        return jsonify(snapshot.summary(cid, _notes_arg()))
    except snapshot.SnapshotError as e:
        return jsonify(error=str(e)), 500


@app.get("/api/campaigns/<int:cid>/snapshot.html")
def campaigns_export(cid):
    """The campaign as one file that opens on any computer (a download); ?notes=0 leaves out the Notes tab."""
    try:
        out = snapshot.export(cid, _notes_arg())
    except snapshot.SnapshotError as e:
        return jsonify(error=str(e)), 500
    return send_file(io.BytesIO(out["html"]), mimetype="text/html", as_attachment=True, download_name=out["filename"])


@app.delete("/api/campaigns/<int:cid>")
def campaigns_delete(cid):
    return jsonify(db.delete_campaign(cid))


# --------------------------------------------------------------------- bootstrap
@app.get("/api/bootstrap")
def bootstrap():
    """Tasks, tests, comments, groups and settings in one call (the board's first load)."""
    return jsonify(db.get_bootstrap())


# ----------------------------------------------------------------------- groups
@app.get("/api/groups/<kind>")
def groups_list(kind):
    return jsonify(db.list_groups(kind))


@app.put("/api/groups/<kind>")
def groups_set(kind):
    """Body: {"names": [...]} creates missing groups and sets the order."""
    return jsonify(db.set_groups(kind, body().get("names", [])))


@app.put("/api/groups/<kind>/items")
def groups_items(kind):
    """Body: {"project": name or null, "ids": [...]}: order the items of one group (moves any listed
    item in from another group). Returns the ids in their new order."""
    b = body()
    return jsonify(db.reorder_items(kind, b.get("project"), b.get("ids", [])))


@app.put("/api/tasks/<int:tid>/subtasks/order")
def subtasks_order(tid):
    """Body: {"ids": [...]}: reorder this task's subtasks."""
    return jsonify(db.reorder_subtasks(tid, body().get("ids", [])))


@app.post("/api/groups/<kind>/rename")
def groups_rename(kind):
    b = body()
    return jsonify(db.rename_group(kind, b.get("from"), b.get("to")))


@app.post("/api/groups/<kind>/delete")
def groups_delete(kind):
    b = body()
    return jsonify(db.delete_group(kind, b.get("name"), b.get("move_to")))


# ------------------------------------------------------------------- comments
@app.get("/api/comments/<entity>")
def comments_all(entity):
    return jsonify(db.list_all_comments(entity))


@app.get("/api/<entity>s/<int:eid>/comments")
def comments_list(entity, eid):
    return jsonify(db.list_comments(entity, eid))


@app.post("/api/<entity>s/<int:eid>/comments")
def comments_add(entity, eid):
    b = body()
    return jsonify(db.add_comment(entity, eid, b.get("author"), b.get("body"))), 201


@app.patch("/api/comments/<int:cid>")
def comments_update(cid):
    return jsonify(db.update_comment(cid, body().get("body")))


@app.delete("/api/comments/<int:cid>")
def comments_delete(cid):
    return jsonify(db.delete_comment(cid))


# -------------------------------------------------------------------- people / owners
@app.get("/api/people")
def people_list():
    return jsonify(db.list_people(bool(qbool("include_archived"))))


@app.post("/api/people")
def people_add():
    b = body()
    return jsonify(db.add_person(b.get("name"), b.get("initials"), b.get("role"))), 201


@app.patch("/api/people/<int:pid>")
def people_update(pid):
    b = body()
    return jsonify(db.update_person(pid, b.get("name"), b.get("initials"), b.get("role")))


@app.post("/api/people/<int:pid>/archive")
def people_archive(pid):
    return jsonify(db.archive_person(pid))


@app.post("/api/people/<int:pid>/restore")
def people_restore(pid):
    return jsonify(db.restore_person(pid))


@app.delete("/api/people/<int:pid>")
def people_delete(pid):
    return jsonify(db.delete_person(pid, bool(qbool("unassign"))))


@app.put("/api/<entity>s/<int:eid>/owners")
def owners_set(entity, eid):
    """Body: {"owners": [person ids or names]}: replace the owners of a task, subtask or test."""
    return jsonify(db.set_owners(entity, eid, body().get("owners", [])))


# ----------------------------------------------------------------- attachments
@app.get("/api/<entity>s/<int:eid>/attachments")
def attachments_list(entity, eid):
    return jsonify(db.list_attachments(entity, eid))


@app.post("/api/<entity>s/<int:eid>/attachments")
def attachments_add(entity, eid):
    f = request.files.get("file")          # a picture or PDF sent as a form (field 'file'), else a link as JSON
    if f:
        return jsonify(db.add_file_attachment(entity, eid, f.read(db.UPLOAD_MAX + 1), f.filename,
                                              request.form.get("title"), request.form.get("note"))), 201
    b = body()
    return jsonify(db.add_attachment(entity, eid, b.get("url"), b.get("title"), b.get("note"))), 201


@app.delete("/api/attachments/<int:aid>")
def attachments_delete(aid):
    return jsonify(db.delete_attachment(aid))


# ---------------------------------------------------------------------- notebook
@app.get("/api/notebook")
def notebook_tree():
    return jsonify(db.get_notebook())


@app.get("/api/campaigns/<int:cid>/notebook")
def campaign_notebook(cid):
    return jsonify(db.get_campaign_notebook(cid))


@app.get("/api/note-folders")
def note_folders_list():
    return jsonify(db.list_note_folders(qint("campaign_id")))


@app.post("/api/note-folders")
def note_folders_add():
    b = body()
    return jsonify(db.add_note_folder(b.get("name"), b.get("parent_id"), b.get("icon"), b.get("campaign_id"))), 201


@app.patch("/api/note-folders/<int:fid>")
def note_folders_update(fid):
    b = body()
    return jsonify(db.update_note_folder(fid, b.get("name"), b.get("icon")))


@app.post("/api/note-folders/<int:fid>/move")
def note_folders_move(fid):
    b = body()
    return jsonify(db.move_note_folder(fid, b.get("parent_id"), b.get("position")))


@app.put("/api/note-folders/order")
def note_folders_order():
    b = body()
    return jsonify(db.reorder_note_folders(b.get("parent_id"), b.get("ids"), b.get("campaign_id")))


@app.delete("/api/note-folders/<int:fid>")
def note_folders_delete(fid):
    return jsonify(db.delete_note_folder(fid))


@app.get("/api/notes")
def notes_list():
    return jsonify(db.list_notes(qint("folder_id"), bool(qbool("trashed")), bool(qbool("favorites")), qint("campaign_id")))


@app.post("/api/notes")
def notes_add():
    b = body()
    title = b.pop("title", None)
    return jsonify(db.add_note(title, **b)), 201


@app.get("/api/notes/search")
def notes_search():
    return jsonify(db.search_notes(request.args.get("q"), qint("limit", 20), qint("folder_id"), qint("campaign_id")))


@app.get("/api/notes/<int:nid>")
def notes_get(nid):
    n = db.get_note(nid, bool(qbool("markdown")))
    return (jsonify(n), 200) if n else (jsonify(error="not found"), 404)


@app.get("/api/notes/<int:nid>/pdf")
def notes_pdf(nid):
    """A Notebook page as a PDF: Edge prints this server's own print page (web/print-note.html) for the note."""
    n = db.get_note(nid, include_doc=False)
    if not n or n.get("trashed_at"):
        return jsonify(error="not found"), 404
    if n.get("kind") == "board":
        return jsonify(error="boards can't be exported as a PDF yet"), 400
    b = request.args.get("brand")           # none = follow the saved setting; 0 / false / off = leave the header out
    brand = db.pdf_branding() if b is None else b.lower() not in ("0", "false", "off")
    try:
        data = pdfexport.render(request.host_url + "print-note.html?note=%d" % nid + ("" if brand else "&brand=0"))
    except pdfexport.PdfError as e:
        return jsonify(error=str(e), fallback="print"), 503
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True,
                     download_name=pdfexport.note_filename(n.get("title")))


@app.patch("/api/notes/<int:nid>")
def notes_update(nid):
    return jsonify(db.update_note(nid, **body()))


@app.post("/api/notes/<int:nid>/append")
def notes_append(nid):
    b = body()
    return jsonify(db.append_to_note(nid, b.get("markdown"), b.get("base_version")))


@app.post("/api/notes/<int:nid>/move")
def notes_move(nid):
    b = body()
    return jsonify(db.move_note(nid, b.get("folder_id"), b.get("parent_id"), b.get("position")))


@app.put("/api/notes/order")
def notes_order():
    b = body()
    return jsonify(db.reorder_notes(b.get("folder_id"), b.get("parent_id"), b.get("ids"), b.get("campaign_id")))


@app.post("/api/notes/<int:nid>/duplicate")
def notes_duplicate(nid):
    return jsonify(db.duplicate_note(nid)), 201


@app.post("/api/notes/<int:nid>/trash")
def notes_trash(nid):
    return jsonify(db.trash_note(nid))


@app.post("/api/notes/<int:nid>/restore")
def notes_restore(nid):
    return jsonify(db.restore_note(nid))


@app.delete("/api/notes/<int:nid>")
def notes_delete(nid):
    return jsonify(db.delete_note(nid))


@app.post("/api/notes/empty-trash")
def notes_empty_trash():
    return jsonify(db.empty_note_trash(body().get("campaign_id")))


@app.get("/api/notes/<int:nid>/backlinks")
def notes_backlinks(nid):
    return jsonify(db.get_backlinks(nid))


@app.post("/api/notes/<int:nid>/cards")
def cards_add(nid):
    return jsonify(db.add_card(nid, **body())), 201


@app.get("/api/notes/<int:nid>/cards/<cid>")
def cards_get(nid, cid):
    return jsonify(db.get_card(nid, cid))


@app.patch("/api/notes/<int:nid>/cards/<cid>")
def cards_update(nid, cid):
    return jsonify(db.set_card_code(nid, cid, **body()))


# ------------------------------------------------------------------------ files
@app.post("/api/files")
def files_upload():
    f = request.files.get("file")
    if not f:
        raise db.DashboardError("send the image as a form field named 'file'")
    return jsonify(db.save_upload(f.read(db.UPLOAD_MAX + 1), f.filename)), 201


@app.get("/api/files")
def files_list():
    return jsonify(db.list_files())


@app.get("/api/files/<name>")
def files_get(name):
    found = db.file_path(name)
    if not found:
        return jsonify(error="not found"), 404
    shown = db.file_original_name(name) if found[1] == "application/pdf" else None     # a PDF opens under its own name
    resp = send_file(found[0], mimetype=found[1], conditional=True, download_name=shown) if shown \
        else send_file(found[0], mimetype=found[1], conditional=True)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@app.post("/api/files/prune")
def files_prune():
    return jsonify(db.prune_files(qint("min_age_days", 7)))


# ---------------------------------------------------------------------- KPIs
@app.get("/api/kpis/defs")
def kpi_defs():
    return jsonify(db.list_kpi_defs())


@app.put("/api/kpis/defs/<key>")
def kpi_def_put(key):
    b = body()
    return jsonify(db.upsert_kpi_def(
        key, b.get("label", key), b.get("group", "Owned"), b.get("loop"), b.get("unit"),
        b.get("target"), b.get("sort_order", 100), b.get("agg", "sum"), b.get("numerator_key"),
        b.get("denominator_key"), b.get("fmt", "int"), b.get("panel"), bool(b.get("headline")),
        b.get("mature_days", 0)))


@app.delete("/api/kpis/defs/<key>")
def kpi_def_delete(key):
    return jsonify(db.delete_kpi_def(key))


@app.get("/api/kpis/summary")
def kpi_summary():
    a = request.args
    return jsonify(db.kpi_summary(a.get("period", db.DEFAULT_PERIOD), a.get("compare", "yoy"), a.get("end"),
                                  a.get("panel"), qbool("headline"), a.get("loop")))


@app.get("/api/kpis/<key>/trend")
def kpi_trend(key):
    a = request.args
    return jsonify(db.kpi_trend(key, a.get("grain", "weekly"), qint("buckets"), a.get("end"),
                                a.get("compare", "yoy")))


@app.get("/api/kpis/<key>/bars")
def kpi_bars(key):
    a = request.args
    return jsonify(db.kpi_bars(key, a.get("period", db.DEFAULT_PERIOD), a.get("end")))


@app.get("/api/ai/predictiveness")
def ai_predictiveness():
    a = request.args
    return jsonify(db.ai_predictiveness(a.get("end"), qint("weeks", 26), qint("max_lag", 3)))


@app.get("/api/ai/revenue-link")
def ai_revenue_link():
    a = request.args
    return jsonify(db.ai_revenue_link(a.get("end"), qint("weeks", 26), qint("max_lag", 3)))


@app.get("/api/kpis/<key>/series")
def kpi_series(key):
    return jsonify(db.get_kpi_series(key, request.args.get("start"), request.args.get("end")))


@app.get("/api/kpis/<key>/yoy")
def kpi_yoy(key):
    return jsonify(db.get_yoy(key, request.args.get("end"), qint("days", 7)))


@app.post("/api/kpis")
def kpi_write():
    b = body()
    return jsonify(db.upsert_kpis(b.get("rows", []), b.get("source", "manual")))


# ------------------------------------------------------------------ data feeds
@app.get("/api/feeds")
def feeds_status():
    return jsonify(db.feed_status())


@app.post("/api/feeds/<feed>/ingest")
def feed_ingest(feed):
    b = body()
    return jsonify(db.ingest_feed(feed, b.get("rows"), b.get("data_through"), b.get("source_system", "powerbi"),
                                  b.get("source_refreshed_at"), b.get("generated_at"), bool(b.get("restate"))))


@app.post("/api/feeds/<feed>/error")
def feed_error(feed):
    b = body()
    return jsonify(db.record_feed_error(feed, b.get("message"), b.get("source_system")))


@app.post("/api/feeds/sync")
def feeds_sync():
    return jsonify(feeds.sync())


@app.post("/api/feeds/klaviyo/pull")
def klaviyo_pull():          # a pull takes minutes (Klaviyo's rate limit), so it runs in the background
    return jsonify({"started": klaviyo.pull_in_background()}), 202


@app.post("/api/import/csv")
def import_csv():
    return jsonify(db.import_kpis_csv(request.get_data(as_text=True)))


# ---------------------------------------------------------------- Reporting tables
@app.get("/api/breakdowns/<panel>")
def breakdown_get(panel):
    return jsonify(db.get_breakdown(panel, request.args.get("as_of")))


@app.put("/api/breakdowns/<panel>/<table_key>/def")
def breakdown_define(panel, table_key):
    b = body()
    return jsonify(db.define_breakdown(panel, table_key, b.get("title", table_key),
                                       b.get("columns", []), bool(b.get("wide")),
                                       b.get("sort_order", 100)))


@app.put("/api/breakdowns/<panel>/<table_key>")
def breakdown_replace(panel, table_key):
    b = body()
    return jsonify(db.replace_breakdown(panel, table_key, b.get("as_of"), b.get("rows", [])))


@app.post("/api/search-tables")
def search_tables():
    b = body()
    return jsonify(db.ingest_search_tables(b.get("start"), b.get("end"), b.get("queries"), b.get("pages"), b.get("brand")))


# ---------------------------------------------------------------------- calendar
@app.get("/api/calendar")
def calendar_get():
    a = request.args
    return jsonify(db.get_calendar(a.get("start"), a.get("end"), bool(qbool("include_closed")),
                                   qint("campaign_id")))


@app.post("/api/calendar/items")
def calendar_add():
    b = body()
    return jsonify(db.add_calendar_item(b.get("title"), b.get("start_date"), b.get("end_date"),
                                        b.get("kind", "event"), b.get("loop"), b.get("notes"),
                                        b.get("campaign_id"), b.get("color"))), 201


@app.patch("/api/calendar/items/<int:iid>")
def calendar_update(iid):
    return jsonify(db.update_calendar_item(iid, **body()))


@app.delete("/api/calendar/items/<int:iid>")
def calendar_delete(iid):
    return jsonify(db.delete_calendar_item(iid))


# ------------------------------------------------------------ schedule, weekly, loops
@app.get("/api/schedule")
def schedule_get():
    return jsonify(db.get_schedule(request.args.get("date")))


@app.post("/api/schedule")
def schedule_add():
    b = body()
    return jsonify(db.add_event(b.get("date"), b.get("start_time"), b.get("title"),
                                b.get("end_time"))), 201


@app.get("/api/weekly/facts")
def weekly_facts():
    return jsonify(db.week_facts(request.args.get("week_start")))


@app.get("/api/growth")
def growth_get():
    return jsonify(db.growth_update(request.args.get("week_start")))


@app.put("/api/growth")
def growth_put():
    b = body()
    return jsonify(db.save_growth(b.get("week_start"), b.get("headlines"), b.get("plan"), b.get("projects_shown"),
                                  reset=b.get("reset") or ()))


@app.get("/api/growth/pdf")
def growth_pdf():
    """The Growth Update as a PDF: Edge prints this server's own print page (web/print.html) for the week."""
    g = db.growth_update(request.args.get("week_start"))
    try:
        data = pdfexport.render(request.host_url + "print.html?week=" + g["week"])
    except pdfexport.PdfError as e:
        return jsonify(error=str(e), fallback="print"), 503
    db.mark_weekly_exported(g["week"], "pdf")
    name = pdfexport.filename((g.get("person") or {}).get("name"), g.get("label"))
    return send_file(io.BytesIO(data), mimetype="application/pdf", as_attachment=True, download_name=name)


@app.post("/api/growth/<week_start>/exported")
def growth_exported(week_start):
    return jsonify(db.mark_weekly_exported(week_start, body().get("how", "print")))


@app.get("/api/weekly/status")
def weekly_status():
    return jsonify(db.weekly_status())


@app.get("/api/weekly/schedule")
def weekly_schedule_get():
    return jsonify(db.get_weekly_schedule())


@app.put("/api/weekly/schedule")
def weekly_schedule_put():
    b = body()
    return jsonify(db.set_weekly_schedule(b.get("day"), b.get("time")))


@app.get("/api/loops/<loop>")
def loop_get(loop):
    a = request.args
    return jsonify(db.get_loop(loop, a.get("period", db.DEFAULT_PERIOD), a.get("compare", "yoy")))


# ------------------------------------------------------------------- meta
@app.get("/api/settings")
def settings_get():
    return jsonify(db.get_settings())


@app.get("/api/liftoff/chances")
def liftoff_chances_get():
    return jsonify(db.liftoff_chances())


@app.put("/api/settings/<key>")
def settings_put(key):
    return jsonify(db.set_setting(key, body().get("value")))


@app.get("/api/export")
def export():
    return jsonify(db.export_all())


@app.post("/api/backup")
def backup():
    return jsonify(path=db.backup())


@app.get("/api/changelog")
def changelog():
    return jsonify(db.get_changelog(request.args.get("limit", type=int)))


@app.get("/api/enums")
def enums():
    return jsonify(statuses=db.STATUSES, priorities=db.PRIORITIES, loops=db.LOOPS,
                   channels=db.CHANNELS, test_statuses=db.TEST_STATUSES,
                   periods=db.PERIODS, compares=db.COMPARES, panels=db.PANELS,
                   calendar_kinds=db.CAL_KINDS, campaign_statuses=db.CAMPAIGN_STATUSES)


# ---------------------------------------------------------------- front end
@app.get("/")
def index():
    return send_from_directory(WEB_DIR, "index.html")


@app.get("/<path:path>")
def static_files(path):
    return send_from_directory(WEB_DIR, path)


if __name__ == "__main__":
    if os.environ.get("DASHBOARD_QUIET"):  # start-hidden.bat: keep the log to startup + errors
        import logging
        logging.getLogger("werkzeug").setLevel(logging.ERROR)
    # seed and build here rather than as separate steps in the launcher: one Python start instead of three
    sys.path.insert(0, os.path.dirname(WEB_DIR))
    import build_web  # noqa: E402
    import seed       # noqa: E402
    seed.main()
    try:
        build_web.main()
    except SystemExit as e:   # a broken mockup: keep serving the last good web/index.html
        print(e, file=sys.stderr)
    feeds.start_poller()     # picks up the morning routine's files now and every 15 minutes
    klaviyo.start_poller()   # pulls Klaviyo once a day after the pull time (needs KLAVIYO_API_KEY)

    def weekly_timer():       # fixes each week's report window at its scheduled cutoff (db decides; it never raises)
        while True:
            db.run_weekly_if_due()
            time.sleep(60)
    threading.Thread(target=weekly_timer, name="weekly", daemon=True).start()
    # threaded: a PDF export waits on Edge, which loads this server's own print page meanwhile
    app.run(host="127.0.0.1", port=int(os.environ.get("PORT", 5000)), debug=False, threaded=True)
