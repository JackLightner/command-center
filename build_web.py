"""Generate web/index.html from the design mockup plus the live connector.

    python build_web.py

The mockup (mockups/board.html) stays the single place you design in. This script copies it,
adds a loading screen, and loads web/live.js after the mockup's own script, so every design
change you make carries over when you re-run it. The server runs this each time it starts.

It also writes web/print.html: the Growth Update alone, for its PDF (Edge prints it, app/pdfexport.py). It carries
the mockup's own styles and icons, so the PDF looks like the page, but none of the app's scripts.
web/print-note.html does the same for one Notebook page (notebook.js in print mode).
web/snapshot.html is the template for a campaign's shareable file (app/snapshot.py fills it): the mockup plus only the
scripts and styles a campaign page needs, with snapshot.js first so it can stand in for the server.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "mockups", "board.html")
OUT = os.path.join(ROOT, "web", "index.html")
PRINT_OUT = os.path.join(ROOT, "web", "print.html")
PRINT_NOTE_OUT = os.path.join(ROOT, "web", "print-note.html")
SNAPSHOT_OUT = os.path.join(ROOT, "web", "snapshot.html")

HEAD_ADD = ('<link rel="icon" type="image/svg+xml" href="favicon.svg">\n'
            '<link rel="manifest" href="manifest.webmanifest">\n<meta name="theme-color" content="#1f1e1c">\n'   # installable app
            '<link rel="stylesheet" href="live.css">\n<link rel="stylesheet" href="wrapup.css">\n<link rel="stylesheet" href="liftoff.css">\n'
            '<link rel="stylesheet" href="reorder.css">\n<link rel="stylesheet" href="campaigns.css">\n'
            '<link rel="stylesheet" href="notebook.css">\n<link rel="stylesheet" href="boards.css">\n'
            '<link rel="stylesheet" href="admin.css">\n<link rel="stylesheet" href="usage.css">\n<link rel="stylesheet" href="settings.css">\n<link rel="stylesheet" href="collapse.css">\n'
            '<link rel="stylesheet" href="focus.css">\n<link rel="stylesheet" href="beat.css">\n<link rel="stylesheet" href="growth.css">\n')
BODY_ADD = ('<div id="live-splash" role="status">Loading your dashboard…</div>\n'
            '<div id="live-fatal" role="alert"><b>Can’t reach the dashboard server</b>'
            '<p id="live-fatal-msg">Start it from the Command Center shortcut, then try again.</p>'
            '<button id="live-retry">Try again</button></div>\n'
            '<div id="live-offline" role="status">Can’t reach the server. Your latest changes are '
            'not saved yet. Retrying…</div>\n')
SCRIPT_ADD = ('<script src="live.js"></script>\n<script src="wrapup.js"></script>\n<script src="liftoff.js"></script>\n'
              '<script src="reorder.js"></script>\n<script src="campaigns.js"></script>\n'
              '<script src="admin.js"></script>\n<script src="usage.js"></script>\n<script src="settings.js"></script>\n<script src="collapse.js"></script>\n'
              '<script src="focus.js"></script>\n<script src="beat.js"></script>\n<script src="track.js"></script>\n'   # page events, after every wrapper it reads
              '<script type="module" src="notebook.js"></script>\n'    # a module (imports vendor/tiptap); runs after the rest
              '<script type="module" src="growth.js"></script>\n')     # the Growth Update (Weekly update page), also TipTap
# a campaign's shareable file: the pieces its page needs, and the two spots app/snapshot.py fills (its data, a self-test)
SNAP_HEAD = ('<link rel="stylesheet" href="live.css">\n<link rel="stylesheet" href="campaigns.css">\n'
             '<link rel="stylesheet" href="notebook.css">\n<link rel="stylesheet" href="snapshot.css">\n')
SNAP_SCRIPTS = ('<!--SNAPSHOT-DATA-->\n<script src="snapshot.js"></script>\n<script src="live.js"></script>\n'
                '<script src="campaigns.js"></script>\n<script type="module" src="notebook.js"></script>\n'
                '<!--SNAPSHOT-TEST-->\n')


def main():
    with open(SRC, encoding="utf-8") as f:
        html = src = f.read()
    if "</head>" not in html or "</body>" not in html or "<body" not in html:
        sys.exit("mockups/board.html doesn't look like a full page; nothing written.")

    html = html.replace("</head>", HEAD_ADD + "</head>", 1)
    html = re.sub(r"<title>[^<]*</title>", "<title>Command Center</title>", html, count=1)   # the app window's name
    html = re.sub(r"<body([^>]*)>",
                  lambda m: '<body%s>\n%s' % (_with_class(m.group(1), "live-loading"), BODY_ADD),
                  html, count=1)
    html = html.replace("</body>", SCRIPT_ADD + "</body>", 1)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print(f"web/index.html built from the mockup ({len(html) // 1024} KB).")
    build_print(src)
    build_print_note(src)
    build_snapshot(src)


def build_snapshot(src):
    """web/snapshot.html: the template for a campaign's shareable file (see app/snapshot.py)."""
    html = src.replace("</head>", SNAP_HEAD + "</head>", 1)
    html = re.sub(r"<title>[^<]*</title>", "<title>Campaign</title>", html, count=1)
    html = re.sub(r"<body([^>]*)>", lambda m: '<body%s>\n%s' % (_with_class(m.group(1), "live-loading"), BODY_ADD), html, count=1)
    html = html.replace("</body>", SNAP_SCRIPTS + "</body>", 1)
    with open(SNAPSHOT_OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)


def build_print_note(src):
    """web/print-note.html: one Notebook page for its PDF. The mockup's styles and icon sprite, notebook.css and
    notebook.js in print mode (body.nb-print), none of the app's other scripts."""
    style = re.search(r"<style>.*?</style>", src, re.S)
    sprite = re.search(r'<svg width="0" height="0"[^>]*>.*?</svg>', src, re.S)
    if not style or not sprite:
        sys.exit("mockups/board.html lost its <style> block or icon sprite; web/print-note.html not written.")
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>Page</title>\n'
            + style.group(0) + '\n<link rel="stylesheet" href="notebook.css">\n'
            '<style>@page{size:880px 4000px;margin:0}</style>\n'      # a starting size; notebook.js sets the real one
            '</head>\n<body class="nb-print">\n' + sprite.group(0) + '\n<main id="nb-print"></main>\n'
            '<script type="module" src="notebook.js"></script>\n</body>\n</html>\n')
    with open(PRINT_NOTE_OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)


def build_print(src):
    """web/print.html: the mockup's styles and icon sprite, the Growth Update's CSS and growth.js in print mode."""
    style = re.search(r"<style>.*?</style>", src, re.S)
    sprite = re.search(r'<svg width="0" height="0"[^>]*>.*?</svg>', src, re.S)
    if not style or not sprite:
        sys.exit("mockups/board.html lost its <style> block or icon sprite; web/print.html not written.")
    page = ('<!doctype html>\n<html lang="en">\n<head>\n<meta charset="utf-8">\n<title>Growth Update</title>\n'
            + style.group(0) + '\n<link rel="stylesheet" href="growth.css">\n'
            '<style>@page{size:1280px 4000px;margin:0}</style>\n'   # 1280px wide from the start; growth.js sets the height
            '</head>\n<body class="gu-print">\n'
            + sprite.group(0) + '\n<main class="gu-page"><section class="view is-active" id="v-weekly" data-view="weekly">'
            '</section></main>\n<script type="module" src="growth.js"></script>\n</body>\n</html>\n')
    with open(PRINT_OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(page)


def _with_class(attrs, cls):
    m = re.search(r'class="([^"]*)"', attrs)
    if m:
        return attrs.replace(m.group(0), 'class="%s %s"' % (m.group(1), cls))
    return attrs + ' class="%s"' % cls


if __name__ == "__main__":
    main()
