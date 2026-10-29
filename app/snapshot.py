"""A campaign's shareable file: ONE .html that carries the app's own campaign page, with the campaign's data inside (no SQL here:
the data is db.campaign_snapshot's).

    build(campaign_id, include_notes=True) -> {"filename", "html" (bytes), "summary", "warnings"}

web/snapshot.html (made by build_web.py from the mockup) is the template: its styles and scripts are put inline, the data and
the stored files go in as JSON, and snapshot.js (first script) stands in for the server, so the page runs as it does in the app
with every change switched off. The notebook's editor (TipTap, 65 small modules) loads through an import map of data: URLs, which
works from a file on disk where <script type="module" src> does not. A Content-Security-Policy leaves the file no way to reach a
network. Nothing here changes the database.
"""
import base64
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
WEB = os.path.join(ROOT, "web")
sys.path.insert(0, HERE)
import db  # noqa: E402

FILE_CAP = 25 * 1024 ** 2          # stored files that fit in one file; a larger one becomes a link-less label instead
SHRINK_OVER = 300 * 1024           # a picture at least this big is made smaller (when Pillow is installed) ...
SHRINK_PX = 1600                   # ... to this many pixels on its longest side
CSP = ("default-src 'none'; script-src 'unsafe-inline' data:; style-src 'unsafe-inline'; img-src blob: data:; "
       "connect-src 'none'; font-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'none'")
TIPTAP = os.path.join(WEB, "vendor", "tiptap")
_IMPORT = re.compile(r"""(from\s*|import\s*\(?\s*|import\s+)(['"])\./([^'"]+\.js)\2""")


class SnapshotError(RuntimeError):
    """The file can't be built (no template, or a piece of it is missing)."""


def _read(name):
    path = os.path.join(WEB, name)
    if not os.path.isfile(path):
        raise SnapshotError(f"web/{name} is missing")
    with open(path, encoding="utf-8", newline="") as f:
        return f.read().replace("\r\n", "\n")


def _template():
    """web/snapshot.html, made again from the mockup when it is missing or older than the mockup."""
    out, src = os.path.join(WEB, "snapshot.html"), os.path.join(ROOT, "mockups", "board.html")
    if not os.path.isfile(out) or os.path.getmtime(out) < os.path.getmtime(src):
        sys.path.insert(0, ROOT)
        import build_web
        with open(src, encoding="utf-8") as f:
            build_web.build_snapshot(f.read())
    return _read("snapshot.html")


def _inline(js):
    """Script text that is safe between <script> tags."""
    return js.replace("</script", "<\\/script").replace("<!--", "<\\!--")


def _json(obj):
    """JSON that is safe inside <script type="application/json">: no '<' (so no </script>), no line-separator characters."""
    return (json.dumps(obj, separators=(",", ":"), default=str).replace("<", "\\u003c")
            .replace("\u2028", "\\u2028").replace("\u2029", "\\u2029"))


def _import_map():
    """The editor's modules as data: URLs under bare names (tt/<file>), so no module needs a path to a sibling file."""
    imap = {}
    for name in sorted(os.listdir(TIPTAP)):
        if name.endswith(".js"):
            with open(os.path.join(TIPTAP, name), encoding="utf-8", newline="") as f:
                js = _IMPORT.sub(lambda m: "%s%stt/%s%s" % (m.group(1), m.group(2), m.group(3), m.group(2)), f.read())
            imap["tt/" + name] = "data:text/javascript;base64," + base64.b64encode(js.encode("utf-8")).decode("ascii")
    return {"imports": imap}


def _label(when):
    return "%s %d, %d:%02d %s" % (when.strftime("%b"), when.day, when.hour % 12 or 12, when.minute, "AM" if when.hour < 12 else "PM")


def filename(name, when):
    """'<campaign> – Snapshot – 2026-10-29 1441.html', safe on Windows."""
    safe = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "-", name or "Campaign")
    safe = re.sub(r"\s+", " ", safe).strip(" .-")[:80] or "Campaign"
    return "%s – Snapshot – %s.html" % (safe, when.strftime("%Y-%m-%d %H%M"))


def _shrink(mime, data):
    """(bytes, mime) of a big picture made smaller for the file, when Pillow is installed (`pip install --user pillow`); otherwise,
    or if anything goes wrong, or if it isn't worth it (under 10% saved), the original. Longest side up to SHRINK_PX; a PNG without
    transparency (a screenshot) becomes a JPEG. Only the copy in the file changes, never the stored one."""
    if len(data) < SHRINK_OVER or mime not in ("image/png", "image/jpeg", "image/webp"):
        return data, mime
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(data))
        im.load()
        if max(im.size) > SHRINK_PX:
            k = SHRINK_PX / max(im.size)
            im = im.resize((max(1, round(im.size[0] * k)), max(1, round(im.size[1] * k))), getattr(Image, "Resampling", Image).LANCZOS)
        buf, out_mime = io.BytesIO(), mime
        see_through = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
        if mime == "image/png" and see_through:
            im.save(buf, "PNG", optimize=True)
        elif mime == "image/webp":
            im.save(buf, "WEBP", quality=80)
        else:
            im.convert("RGB").save(buf, "JPEG", quality=82, optimize=True)
            out_mime = "image/jpeg"
        small = buf.getvalue()
        return (small, out_mime) if len(small) < len(data) * 0.9 else (data, mime)
    except Exception:
        return data, mime


def build(campaign_id, include_notes=True, selftest=False, now=None, dry=False):
    """The file for one campaign. selftest=True adds web/snapshot-test.js (the tests use it; a real file never has it). dry=True
    doesn't read the stored files: `bytes` is then the size without them plus what they would add (an upper bound, quick to get)."""
    data = db.campaign_snapshot(campaign_id, include_notes)
    when = now or db._nowdt()
    camp = data["bootstrap"]["campaigns"][0]
    # the stored files it points at, as many as fit (pictures made smaller if Pillow is there); one that doesn't fit stays a
    # labelled row with nothing to open
    files, metas, omitted, warnings, used, shrunk = {}, [], [], [], 0, 0
    for meta in sorted(data["files"], key=lambda f: f["size"]):
        found = db.file_path(meta["name"])
        if not found:
            omitted.append(meta["name"])
            continue
        raw, mime = None, meta["mime"]
        if not dry:
            with open(found[0], "rb") as f:
                raw = f.read()
            raw2, mime = _shrink(mime, raw)
            shrunk += raw2 is not raw
            raw = raw2
        size = meta["size"] if dry else len(raw)
        if used + size > FILE_CAP:
            omitted.append(meta["name"])
            warnings.append("%s (%d KB) did not fit in the file" % (meta["original_name"] or meta["name"], meta["size"] // 1024))
            continue
        files[meta["name"]] = "" if dry else base64.b64encode(raw).decode("ascii")
        metas.append(dict(meta, mime=mime))
        used += size
    for kind in data["bootstrap"]["attachments"].values():
        for rows in kind.values():
            for a in rows:
                if any(n in (a.get("url") or "") for n in omitted):
                    a["kind"], a["url"], a["note"] = "link", "", "Too large to include"
    payload = {k: data[k] for k in ("campaign_id", "today", "bootstrap", "calendar", "notebook", "notes", "backlinks", "comments")}
    payload.update(title="%s — snapshot" % camp["name"], exported_at=when.strftime("%Y-%m-%d %H:%M"), label=_label(when),
                   files=metas, omitted=omitted)

    html = _template()
    if not re.search(r"<head>\s*<meta charset", html):
        raise SnapshotError("the mockup's <head> changed; snapshot.py expects a charset line first")
    html = re.sub(r"(<meta charset=[^>]*>)", lambda m: m.group(1) + '\n<meta http-equiv="Content-Security-Policy" content="%s">' % CSP, html, count=1)
    html = html.replace("<title>Campaign</title>", "<title>%s</title>" % payload["title"].replace("&", "&amp;").replace("<", "&lt;"), 1)
    html = re.sub(r'<link rel="stylesheet" href="([^"]+)">\n?', lambda m: "<style>%s</style>\n" % _read(m.group(1)), html)

    def script(m):
        src = m.group(2)
        if src == "notebook.js":
            js = _read(src).replace("./vendor/tiptap/", "tt/")
            return ('<script type="importmap">%s</script>\n<script type="module">%s</script>\n'
                    % (json.dumps(_import_map(), separators=(",", ":")), _inline(js)))
        return "<script>%s</script>\n" % _inline(_read(src))

    html = re.sub(r'<script( type="module")? src="([^"]+)"></script>\n?', script, html)
    html = html.replace("<!--SNAPSHOT-DATA-->", '<script type="application/json" id="snap-data">%s</script>\n'
                        '<script type="application/json" id="snap-files">%s</script>' % (_json(payload), _json(files)), 1)
    html = html.replace("<!--SNAPSHOT-TEST-->", ("<script>%s</script>\n" % _inline(_read("snapshot-test.js"))) if selftest else "", 1)
    if "<!--SNAPSHOT" in html or re.search(r'<script[^>]* src="', html):
        raise SnapshotError("the template has a script or spot snapshot.py didn't fill")
    body = html.encode("utf-8")
    return {"filename": filename(camp["name"], when), "html": body, "summary": data["summary"], "warnings": warnings,
            "bytes": len(body) + (used * 4 // 3 if dry else 0), "shrunk": shrunk}


def summary(campaign_id, include_notes=True):
    """What an export would hold and how big the file would be, for the confirm: {summary, bytes, warnings, filename}. Quick: the stored
    files aren't read, so `bytes` is an upper bound (pictures may come out smaller when Pillow is installed)."""
    out = build(campaign_id, include_notes, dry=True)
    return {"summary": out["summary"], "bytes": out["bytes"], "warnings": out["warnings"], "filename": out["filename"]}


def export(campaign_id, include_notes=True):
    """build(), and the activity record that this campaign was exported. What the page's button and Claude's tool both call."""
    out = build(campaign_id, include_notes)
    db.log_campaign_export(campaign_id, include_notes, len(out["html"]), out["summary"])
    return out
