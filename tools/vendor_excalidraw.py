"""Copy the Excalidraw whiteboard (and React under it) into web/vendor/excalidraw/, so Boards run offline with
no build step and no CDN at runtime.

    python tools/vendor_excalidraw.py            # newest release (first run), or re-fetch the pinned version
    python tools/vendor_excalidraw.py 0.18.1     # a specific version

Same method as vendor_tiptap.py: jsDelivr's "+esm" build of @excalidraw/excalidraw and everything it imports,
saved as flat files with the imports rewritten to them, one version per package. Left out on purpose:
every language but English (the others point at the English file), the Mermaid importer (a stub that says
it isn't available; it would pull in megabytes) and the Xiaolai CJK font (12 MB). Fonts and the stylesheet
come from the package's dist/prod. Writes index.js (what boards.js imports) and MANIFEST.txt (every file
with its source URL, size and sha256). Everything fetched is MIT licensed (fonts: OFL).
"""
import hashlib
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from vendor_tiptap import CDN, IMPORT_RE, get, split, vkey  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "vendor", "excalidraw")
MANIFEST = os.path.join(OUT, "MANIFEST.txt")
PKG = "@excalidraw/excalidraw"
SKIP_FONTS = ("Xiaolai",)
STUB = "mermaid-stub.js"
STUB_SRC = ('// Written by tools/vendor_excalidraw.py: the Mermaid importer is not bundled.\n'
            'export const parseMermaidToExcalidraw = async () => { throw new Error("Mermaid import is not available here"); };\n')
LOCALE_RE = re.compile(r"^dist/prod/locales/([A-Za-z-]+?)-[A-Z0-9]{8}\.js$")


def newest():
    return json.loads(get("https://data.jsdelivr.com/v1/packages/npm/%s/resolved" % PKG))["version"]


def pinned():
    if os.path.exists(MANIFEST):
        m = re.search(r"^excalidraw (\S+)$", open(MANIFEST, encoding="utf-8").read(), re.M)
        if m:
            return m.group(1)
    return None


def local_name(pkg, sub):
    base = pkg.replace("@", "").replace("/", "-")
    sub = re.sub(r"^dist/prod/", "", sub)
    sub = re.sub(r"\.js$", "", sub)
    return base + ("__" + sub.replace("/", "__") if sub else "") + ".js"


def main():
    version = sys.argv[1] if len(sys.argv) > 1 else (pinned() or newest())
    print("Excalidraw", version)
    entry = "/npm/%s@%s/+esm" % (PKG, version)

    def redirect(path):
        """None = fetch as is; else the local file name to point this import at instead."""
        pkg, _, sub = split(path)
        if pkg == "@excalidraw/mermaid-to-excalidraw":
            return STUB
        m = LOCALE_RE.match(sub) if pkg == PKG else None
        if m and m.group(1) not in ("en", "percentages"):
            return "en"
        return None

    # pass 1: crawl (skipping redirected imports), noting every version asked for
    # react-dom/client is what boards.js mounts with, at the version Excalidraw itself was built against
    react = re.search(r'/npm/react-dom@([^/]+)/', get(CDN + entry).decode("utf-8")).group(1)
    client = "/npm/react-dom@%s/client/+esm" % react
    seen, found, queue = {}, {}, [entry, client]
    while queue:
        path = queue.pop()
        if path in seen or redirect(path):
            continue
        pkg, ver, sub = split(path)
        src = get(CDN + path).decode("utf-8")
        seen[path] = src
        found.setdefault(pkg, set()).add(ver)
        for m in IMPORT_RE.finditer(src):
            queue.append(m.group(3))
    pick = {pkg: max(vs, key=vkey) for pkg, vs in found.items()}
    dupes = {p: sorted(v, key=vkey) for p, v in found.items() if len(v) > 1}
    if dupes:
        print("several versions asked for; using the newest of each:", dupes)
    pick["react"] = pick["react-dom"] = react      # the two refuse to run at different versions
    en_name = next(local_name(PKG, sub) for pkg, _, sub in map(split, seen)
                   if pkg == PKG and re.match(r"dist/prod/locales/en-", sub))

    # pass 2: one canonical file per package + subpath, imports rewritten to local files
    files, queue = {}, [entry, client]
    while queue:
        path = queue.pop()
        if redirect(path):
            continue
        pkg, ver, sub = split(path)
        canon = "/npm/%s@%s/%s+esm" % (pkg, pick.get(pkg, ver), sub + "/" if sub else "")
        name = local_name(pkg, sub)
        if name in files:
            continue
        src = seen.get(canon)
        if src is None:
            src = get(CDN + canon).decode("utf-8")
            seen[canon] = src
        for m in IMPORT_RE.finditer(src):
            p2, v2, _ = split(m.group(3))
            pick.setdefault(p2, v2)
            queue.append(m.group(3))

        def rewrite(m):
            r = redirect(m.group(3))
            target = en_name if r == "en" else r or local_name(*[split(m.group(3))[i] for i in (0, 2)])
            return m.group(1) + m.group(2) + "./" + target + m.group(2)
        body = IMPORT_RE.sub(rewrite, src)
        body = re.sub(r"\n?//# sourceMappingURL=\S+\s*$", "\n", body)
        files[name] = (CDN + canon, body.encode("utf-8"))
    files[STUB] = ("(written by this script)", STUB_SRC.encode("utf-8"))

    # the stylesheet and fonts, straight from the package
    base = "%s/npm/%s@%s" % (CDN, PKG, version)
    files["index.css"] = (base + "/dist/prod/index.css", get(base + "/dist/prod/index.css"))
    listing = json.loads(get("https://data.jsdelivr.com/v1/packages/npm/%s@%s?structure=flat" % (PKG, version)))
    for f in listing["files"]:
        n = f["name"]
        if n.startswith("/dist/prod/fonts/") and not any("/%s/" % s in n for s in SKIP_FONTS):
            rel = n[len("/dist/prod/"):]
            files[rel] = (base + n, get(base + n))

    # start clean so no stale file lingers
    if os.path.isdir(OUT):
        for dirpath, _, names in os.walk(OUT, topdown=False):
            for f in names:
                os.remove(os.path.join(dirpath, f))
            if dirpath != OUT:
                os.rmdir(dirpath)
    lines = ["excalidraw " + version, "source " + CDN + " (+esm builds of the npm packages, fonts and css from "
             "dist/prod); MIT licensed, fonts OFL", ""]
    for name in sorted(files):
        url, data = files[name]
        dest = os.path.join(OUT, *name.split("/"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        with open(dest, "wb") as fh:
            fh.write(data)
        lines.append("%s  %d  %s  %s" % (name, len(data), hashlib.sha256(data).hexdigest(), url))

    idx = ["// Generated by tools/vendor_excalidraw.py (Excalidraw %s). boards.js imports everything from here." % version,
           "export * from './%s';" % local_name(PKG, ""),
           "export { default as React } from './react.js';",
           "export { createRoot } from './react-dom__client.js';"]
    with open(os.path.join(OUT, "index.js"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(idx) + "\n")
    lines.append("")
    lines.append("packages: " + ", ".join("%s@%s" % kv for kv in sorted(pick.items())))
    with open(MANIFEST, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    total = sum(len(d) for _, d in files.values())
    print("%d files, %d KB in %s" % (len(files), total // 1024, os.path.relpath(OUT, ROOT)))


if __name__ == "__main__":
    main()
