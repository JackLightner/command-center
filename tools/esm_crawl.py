"""Shared by vendor_excalidraw.py and vendor_codemirror.py: download jsDelivr "+esm" modules and everything they
import, one version per package, as flat files whose imports point at each other (same method as vendor_tiptap.py).
"""
import re

from vendor_tiptap import CDN, IMPORT_RE, get, split, vkey


def crawl(entries, local_name, redirect=None, pins=None):
    """entries: '/npm/<pkg>@<ver>[/<sub>]/+esm' paths. local_name(pkg, sub) -> file name.
    redirect(path) -> None to fetch the import, or the local file name to point it at instead (not fetched).
    pins: {pkg: version} to use instead of the newest version asked for (packages that must match each other).
    Returns ({file name: (source url, bytes)}, {pkg: version used})."""
    redirect = redirect or (lambda p: None)
    # pass 1: crawl, noting every version of every package that gets asked for
    seen, found, queue = {}, {}, list(entries)
    while queue:
        path = queue.pop()
        if path in seen or redirect(path):
            continue
        pkg, ver, sub = split(path)
        src = get(CDN + path).decode("utf-8")
        seen[path] = src
        found.setdefault(pkg, set()).add(ver)
        queue += [m.group(3) for m in IMPORT_RE.finditer(src)]
    pick = {pkg: max(vs, key=vkey) for pkg, vs in found.items()}
    dupes = {p: sorted(v, key=vkey) for p, v in found.items() if len(v) > 1}
    if dupes:
        print("several versions asked for; using the newest of each:", dupes)
    pick.update(pins or {})

    # pass 2: one file per package + subpath at the picked version, starting again from the entries
    files, queue = {}, list(entries)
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
            target = redirect(m.group(3)) or local_name(*[split(m.group(3))[i] for i in (0, 2)])
            return m.group(1) + m.group(2) + "./" + target + m.group(2)
        body = IMPORT_RE.sub(rewrite, src)
        body = re.sub(r"\n?//# sourceMappingURL=\S+\s*$", "\n", body)
        files[name] = (CDN + canon, body.encode("utf-8"))
    return files, pick
