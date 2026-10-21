"""Copy the TipTap editor (and ProseMirror under it) into web/vendor/tiptap/, so the Notebook runs offline
with no build step and no CDN at runtime.

    python tools/vendor_tiptap.py            # newest 2.x (first run), or re-fetch the pinned version
    python tools/vendor_tiptap.py 2.11.7     # a specific version

Source: cdn.jsdelivr.net's "+esm" builds of the npm packages (each is the package compiled to a browser
ES module whose imports point at other +esm files). This script downloads the packages listed in
PACKAGES and everything they import, saves each as one flat file, rewrites the imports to those local
files, and makes sure only ONE version of each package is used (two copies of prosemirror-model break
the editor). It writes index.js (the one module notebook.js imports) and MANIFEST.txt (every file with
its source URL, size and sha256). Everything fetched is MIT licensed.
"""
import hashlib
import json
import os
import re
import sys
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "vendor", "tiptap")
CDN = "https://cdn.jsdelivr.net"
MANIFEST = os.path.join(OUT, "MANIFEST.txt")

# (export name, package). Each is exported from index.js as its default export.
PACKAGES = [
    ("StarterKit", "starter-kit"), ("Underline", "extension-underline"), ("Subscript", "extension-subscript"),
    ("Superscript", "extension-superscript"), ("Highlight", "extension-highlight"),
    ("TextStyle", "extension-text-style"), ("Color", "extension-color"), ("FontFamily", "extension-font-family"),
    ("TextAlign", "extension-text-align"), ("Link", "extension-link"), ("TaskList", "extension-task-list"),
    ("TaskItem", "extension-task-item"), ("Placeholder", "extension-placeholder"), ("Table", "extension-table"),
    ("TableRow", "extension-table-row"), ("TableCell", "extension-table-cell"),
    ("TableHeader", "extension-table-header"), ("Image", "extension-image"), ("Suggestion", "suggestion"),
]
CORE_NAMES = ["Editor", "Extension", "Node", "Mark", "mergeAttributes", "InputRule", "textblockTypeInputRule",
              "wrappingInputRule", "nodeInputRule", "markInputRule", "getMarkRange"]
IMPORT_RE = re.compile(r'''((?:from|import)\s*\(?\s*)(["'])(/npm/[^"']+)\2''')


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "jack-dashboard vendor script"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def newest_2x():
    j = json.loads(get("https://data.jsdelivr.com/v1/packages/npm/@tiptap/core/resolved?specifier=2"))
    return j["version"]


def pinned():
    if os.path.exists(MANIFEST):
        m = re.search(r"^tiptap (\S+)$", open(MANIFEST, encoding="utf-8").read(), re.M)
        if m:
            return m.group(1)
    return None


def split(path):
    """'/npm/@tiptap/pm@2.1.0/state/+esm' -> ('@tiptap/pm', '2.1.0', 'state')"""
    m = re.match(r"^/npm/((?:@[^/]+/)?[^@/]+)@([^/]+)(?:/(.*?))?/\+esm$", path)
    if not m:
        raise SystemExit("unexpected import path: " + path)
    return m.group(1), m.group(2), m.group(3) or ""


def local_name(pkg, sub):
    base = pkg.replace("@", "").replace("/", "-")
    return base + ("__" + sub.replace("/", "__") if sub else "") + ".js"


def vkey(v):
    return [int(x) if x.isdigit() else x for x in re.split(r"[.-]", v)]


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else (pinned() or newest_2x())
    print("TipTap", version)
    entries = ["/npm/@tiptap/core@%s/+esm" % version] + ["/npm/@tiptap/%s@%s/+esm" % (p, version) for _, p in PACKAGES]

    # pass 1: crawl, noting every version of every package that gets asked for
    seen, queue, found = {}, list(entries), {}
    while queue:
        path = queue.pop()
        if path in seen:
            continue
        pkg, ver, sub = split(path)
        src = get(CDN + path).decode("utf-8")
        seen[path] = src
        found.setdefault(pkg, set()).add(ver)
        for m in IMPORT_RE.finditer(src):
            queue.append(m.group(3))
    # one version per package: the newest one asked for
    pick = {pkg: max(vs, key=vkey) for pkg, vs in found.items()}
    dupes = {p: sorted(v, key=vkey) for p, v in found.items() if len(v) > 1}
    if dupes:
        print("several versions asked for; using the newest of each:", dupes)

    # pass 2: fetch the picked version of anything that was only seen at another version
    files = {}
    queue = [p for p in seen]
    while queue:
        path = queue.pop()
        pkg, ver, sub = split(path)
        canon = "/npm/%s@%s/%s+esm" % (pkg, pick[pkg], sub + "/" if sub else "")
        name = local_name(pkg, sub)
        if name in files:
            continue
        src = seen.get(canon)
        if src is None:
            src = get(CDN + canon).decode("utf-8")
            seen[canon] = src
            for m in IMPORT_RE.finditer(src):
                queue.append(m.group(3))
        for m in IMPORT_RE.finditer(src):
            p2, _, s2 = split(m.group(3))
            if p2 not in pick:
                pick[p2] = split(m.group(3))[1]
            queue.append(m.group(3))

        def rewrite(m):
            p2, _, s2 = split(m.group(3))
            return m.group(1) + m.group(2) + "./" + local_name(p2, s2) + m.group(2)
        body = IMPORT_RE.sub(rewrite, src)
        body = re.sub(r"\n?//# sourceMappingURL=\S+\s*$", "\n", body)
        files[name] = (CDN + canon, body)

    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):                       # start clean so no stale file lingers
        if f.endswith(".js") or f == "MANIFEST.txt":
            os.remove(os.path.join(OUT, f))
    lines = ["tiptap " + version, "source " + CDN + " (+esm builds of the npm packages); all MIT licensed", ""]
    for name in sorted(files):
        url, body = files[name]
        data = body.encode("utf-8")
        with open(os.path.join(OUT, name), "wb") as fh:
            fh.write(data)
        lines.append("%s  %d  %s  %s" % (name, len(data), hashlib.sha256(data).hexdigest(), url))

    idx = ["// Generated by tools/vendor_tiptap.py (TipTap %s). notebook.js imports everything from here." % version,
           "export { %s } from './%s';" % (", ".join(CORE_NAMES), local_name("@tiptap/core", ""))]
    for export, pkg in PACKAGES:
        idx.append("export { default as %s } from './%s';" % (export, local_name("@tiptap/" + pkg, "")))
    with open(os.path.join(OUT, "index.js"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(idx) + "\n")
    lines.append("")
    lines.append("packages: " + ", ".join("%s@%s" % kv for kv in sorted(pick.items())))
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    total = sum(len(b.encode("utf-8")) for _, b in files.values())
    print("%d files, %d KB in %s" % (len(files), total // 1024, os.path.relpath(OUT, ROOT)))


if __name__ == "__main__":
    main()
