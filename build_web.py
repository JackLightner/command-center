"""Generate web/index.html from the design mockup plus the live connector.

    python build_web.py

The mockup (mockups/board.html) stays the single place you design in. This script copies it,
adds a loading screen, and loads web/live.js after the mockup's own script, so every design
change you make carries over when you re-run it. The server runs this each time it starts.
"""
import os
import re
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "mockups", "board.html")
OUT = os.path.join(ROOT, "web", "index.html")

HEAD_ADD = ('<link rel="icon" type="image/svg+xml" href="favicon.svg">\n'
            '<link rel="stylesheet" href="live.css">\n<link rel="stylesheet" href="wrapup.css">\n'
            '<link rel="stylesheet" href="reorder.css">\n<link rel="stylesheet" href="campaigns.css">\n'
            '<link rel="stylesheet" href="notebook.css">\n<link rel="stylesheet" href="boards.css">\n'
            '<link rel="stylesheet" href="admin.css">\n<link rel="stylesheet" href="collapse.css">\n'
            '<link rel="stylesheet" href="focus.css">\n<link rel="stylesheet" href="growth.css">\n')
BODY_ADD = ('<div id="live-splash" role="status">Loading your dashboard…</div>\n'
            '<div id="live-fatal" role="alert"><b>Can’t reach the dashboard server</b>'
            '<p id="live-fatal-msg">Start it from the Command Center shortcut, then try again.</p>'
            '<button id="live-retry">Try again</button></div>\n'
            '<div id="live-offline" role="status">Can’t reach the server. Your latest changes are '
            'not saved yet. Retrying…</div>\n')
SCRIPT_ADD = ('<script src="live.js"></script>\n<script src="wrapup.js"></script>\n'
              '<script src="reorder.js"></script>\n<script src="campaigns.js"></script>\n'
              '<script src="admin.js"></script>\n<script src="collapse.js"></script>\n'
              '<script src="focus.js"></script>\n'
              '<script type="module" src="notebook.js"></script>\n'    # a module (imports vendor/tiptap); runs after the rest
              '<script type="module" src="growth.js"></script>\n')     # the Growth Update (Weekly update page), also TipTap


def main():
    with open(SRC, encoding="utf-8") as f:
        html = f.read()
    if "</head>" not in html or "</body>" not in html or "<body" not in html:
        sys.exit("mockups/board.html doesn't look like a full page; nothing written.")

    html = html.replace("</head>", HEAD_ADD + "</head>", 1)
    html = re.sub(r"<body([^>]*)>",
                  lambda m: '<body%s>\n%s' % (_with_class(m.group(1), "live-loading"), BODY_ADD),
                  html, count=1)
    html = html.replace("</body>", SCRIPT_ADD + "</body>", 1)

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with open(OUT, "w", encoding="utf-8", newline="\n") as f:
        f.write(html)
    print(f"web/index.html built from the mockup ({len(html) // 1024} KB).")


def _with_class(attrs, cls):
    m = re.search(r'class="([^"]*)"', attrs)
    if m:
        return attrs.replace(m.group(0), 'class="%s %s"' % (m.group(1), cls))
    return attrs + ' class="%s"' % cls


if __name__ == "__main__":
    main()
