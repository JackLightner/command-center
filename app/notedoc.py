"""Notebook documents: pure helpers, no database.

A note's body is the editor's document as JSON (TipTap / ProseMirror shape):
    {"type": "doc", "content": [{"type": "paragraph", "content": [{"type": "text", "text": "hi"}]}]}

Node names the editor uses: paragraph, heading (level 1-6), bulletList, orderedList (start), listItem,
taskList, taskItem (checked), blockquote, callout (icon, color), codeBlock (language), preformatted,
horizontalRule, hardBreak, table, tableRow, tableHeader / tableCell (background = a CELL_COLORS name or
null; markdown leaves it out), image (src, alt, caption, width = percent of the text column 10-100 or null
for natural size; markdown leaves it out),
embed (src, caption), noteLink (id, title). Marks: bold, italic, underline, strike, code, superscript,
subscript, highlight (color), textStyle (color, fontFamily), link (href).
Paragraphs and headings may also carry textAlign, indent (0-8) and spacing (tight | loose); they are kept as
they are and don't appear in markdown.

clean_doc() checks the shape and strips unsafe URLs; doc_to_text() / doc_to_markdown() read it;
markdown_to_doc() builds one from markdown (how Claude writes notes). note_ids() lists linked notes.
"""
import json
import re

MAX_DOC_BYTES = 2_000_000
MAX_DEPTH = 60
EMPTY_DOC = {"type": "doc", "content": []}

BLOCKS = {"paragraph", "heading", "bulletList", "orderedList", "listItem", "taskList", "taskItem",
          "blockquote", "callout", "codeBlock", "preformatted", "horizontalRule", "table", "tableRow",
          "tableHeader", "tableCell", "image", "embed"}
NOTE_HREF = re.compile(r"^#notebook/(\d+)$")
# table cell highlights (tableCell / tableHeader attr `background`): the text highlight colours' names (notebook.js BG_COLORS
# labels, lower case, which also draws them); CELL_OLD = the names 0.73 used, saved as their nearest match
CELL_COLORS = ("gray", "brown", "orange", "yellow", "green", "blue", "purple", "pink", "red")
CELL_OLD = {"grey": "gray", "violet": "purple", "rose": "pink", "teal": "green"}
# a resized image's width, percent of the text column (notebook.js IMG_MIN_PCT / 100 is the same range)
IMAGE_WIDTH_MIN, IMAGE_WIDTH_MAX = 10, 100


class DocError(ValueError):
    """The document isn't a usable note body."""


# ------------------------------------------------------------------------------ safety

def safe_href(u):
    """Links: http(s), mailto, or another note (#notebook/<id>). Anything else (javascript:, data:...) -> None."""
    if not isinstance(u, str):
        return None
    u = u.strip()
    if NOTE_HREF.match(u) or re.match(r"^(https?://[^\s/]|mailto:[^\s])", u, re.I):
        return u
    return None


def safe_src(u):
    """Images and embeds: http(s) or a file this app serves (/api/files/...)."""
    if not isinstance(u, str):
        return None
    u = u.strip()
    if re.match(r"^https?://[^\s/]", u, re.I) or re.match(r"^/api/files/[\w.-]+$", u):
        return u
    return None


def _span(v):
    """A table cell's colspan / rowspan: a whole number from 1 to 100, else 1."""
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and 1 <= v <= 100 else 1


def _clean_node(n, depth):
    if depth > MAX_DEPTH:
        raise DocError("the document is nested too deeply")
    if not isinstance(n, dict) or not isinstance(n.get("type"), str):
        raise DocError("every node needs a type")
    out = {"type": n["type"]}
    if n["type"] == "text":
        t = n.get("text")
        if not isinstance(t, str) or t == "":
            return None                                   # empty text nodes are invalid in the editor
        out["text"] = t
    attrs = n.get("attrs")
    if isinstance(attrs, dict) and attrs:
        a = dict(attrs)
        if a.get("src") is not None and not safe_src(a["src"]):
            if n["type"] in ("image", "embed"):
                return None                               # an image or embed from an unsafe address is dropped
            a["src"] = None
        if a.get("href") is not None and not safe_href(a["href"]):
            a["href"] = None
        if "background" in a:
            bg = CELL_OLD.get(a["background"], a["background"]) if isinstance(a["background"], str) else None
            # a cell highlight is a colour name, nothing else
            a["background"] = bg if n["type"] in ("tableCell", "tableHeader") and bg in CELL_COLORS else None
        if n["type"] in ("tableCell", "tableHeader"):
            for k in ("colspan", "rowspan"):
                if k in a:
                    a[k] = _span(a[k])                        # merged cells: a sane whole number
        if "width" in a and n["type"] == "image":
            w = a["width"]
            # a resized image: its width as a whole percent of the text column; anything else = natural size
            a["width"] = int(w) if isinstance(w, (int, float)) and not isinstance(w, bool) and w == w \
                and IMAGE_WIDTH_MIN <= w <= IMAGE_WIDTH_MAX else None
        if n["type"] == "callout" and "icon" in a and (not isinstance(a["icon"], str) or len(a["icon"]) > CALLOUT_ICON_MAX):
            a["icon"] = CALLOUT_ICONS.get(str(a.get("color") or "note").lower(), CALLOUT_ICONS["note"])   # an icon is one emoji, not a paragraph
        out["attrs"] = a
    marks = n.get("marks")
    if isinstance(marks, list) and marks:
        ms = []
        for m in marks:
            if not isinstance(m, dict) or not isinstance(m.get("type"), str):
                continue
            if m["type"] == "link":
                href = safe_href((m.get("attrs") or {}).get("href"))
                if not href:
                    continue                              # drop the link, keep the text
                m = {"type": "link", "attrs": {**(m.get("attrs") or {}), "href": href}}
            ms.append(m)
        if ms:
            out["marks"] = ms
    content = n.get("content")
    if content is not None:
        if not isinstance(content, list):
            raise DocError("content must be a list")
        kids = [k for k in (_clean_node(c, depth + 1) for c in content) if k is not None]
        out["content"] = kids
    return out


def clean_doc(doc):
    """Accept a dict or a JSON string; return a safe dict. Raises DocError."""
    if doc is None or doc == "":
        return json.loads(json.dumps(EMPTY_DOC))
    if isinstance(doc, str):
        if len(doc.encode("utf-8")) > MAX_DOC_BYTES:
            raise DocError("the note is too large (2 MB limit; put big images in files)")
        try:
            doc = json.loads(doc)
        except ValueError:
            raise DocError("the note body isn't valid JSON")
    if not isinstance(doc, dict) or doc.get("type") != "doc":
        raise DocError('the note body must be a document ({"type": "doc", ...})')
    out = _clean_node(doc, 0)
    out.setdefault("content", [])
    if len(json.dumps(out).encode("utf-8")) > MAX_DOC_BYTES:
        raise DocError("the note is too large (2 MB limit; put big images in files)")
    return out


# ------------------------------------------------------------------------------ reading

def note_ids(doc):
    """Ids of notes this document links to (noteLink nodes and #notebook/<id> links), in order, no repeats."""
    out = []

    def walk(n):
        if n.get("type") == "noteLink":
            i = (n.get("attrs") or {}).get("id")
            if isinstance(i, int) or (isinstance(i, str) and i.isdigit()):
                out.append(int(i))
        for m in n.get("marks") or ():
            if m.get("type") == "link":
                g = NOTE_HREF.match((m.get("attrs") or {}).get("href") or "")
                if g:
                    out.append(int(g.group(1)))
        for c in n.get("content") or ():
            walk(c)
    walk(doc)
    return list(dict.fromkeys(out))


def _links_to(n, target):
    if n.get("type") == "noteLink" and str((n.get("attrs") or {}).get("id")) == str(target):
        return True
    return any(m.get("type") == "link" and (m.get("attrs") or {}).get("href") == "#notebook/%s" % target
               for m in n.get("marks") or ())


def retitle(doc, titles):
    """A copy of doc whose page links show the pages' current titles (titles: {id: title}). A stored link keeps
    the title it had when it was written; this is for reading it now."""
    def walk(n):
        out = dict(n)
        if n.get("type") == "noteLink":
            a = dict(n.get("attrs") or {})
            i = a.get("id")
            if i is not None and int(i) in titles:
                a["title"] = titles[int(i)] or "Untitled"
            out["attrs"] = a
        if n.get("content"):
            out["content"] = [walk(c) for c in n["content"]]
        return out
    return walk(doc)


def link_context(doc, target, limit=160):
    """The text of the first block that links to page `target` (for a 'Linked from' list), trimmed around the
    link to about `limit` characters. None if the document doesn't link there."""
    found = []

    def walk(n):
        if found:
            return
        kids = n.get("content") or ()
        if kids and all(k.get("type") not in BLOCKS for k in kids):
            if any(_links_to(k, target) for k in kids):
                before, after, hit = "", "", False
                for k in kids:
                    t = _inline_text(k)
                    if not hit and _links_to(k, target):
                        hit = True
                        before += "«" + t + "»"
                    elif hit:
                        after += t
                    else:
                        before += t
                found.append((before, after))
            return
        for c in kids:
            walk(c)
    walk(doc)
    if not found:
        return None
    full = (found[0][0] + found[0][1]).replace("\n", " ").strip()
    if len(full) <= limit:
        return full
    start = max(0, full.find("«") - limit // 3)                 # keep the link in view, a little of what leads up to it
    text = full[start:start + limit].strip()
    return ("…" if start else "") + text + ("…" if start + limit < len(full) else "")


def _inline_text(n):
    t = n.get("type")
    if t == "text":
        return n.get("text", "")
    if t == "hardBreak":
        return "\n"
    if t == "noteLink":
        return (n.get("attrs") or {}).get("title") or ""
    return "".join(_inline_text(c) for c in n.get("content") or ())


def doc_to_text(doc):
    """Plain text: one line per block, table cells separated by ' | '."""
    lines = []

    def walk(n):
        t = n.get("type")
        a = n.get("attrs") or {}
        if t == "tableRow":
            cells = [_inline_text(c).strip() for c in n.get("content") or ()]
            if any(cells):                                # an empty row adds nothing to search
                lines.append(" | ".join(cells))
            return
        if t in ("image", "embed"):
            cap = a.get("caption") or a.get("alt")
            if cap:
                lines.append(cap)
            return
        kids = n.get("content") or ()
        if kids and all(k.get("type") not in BLOCKS for k in kids):
            lines.append(_inline_text(n))
            return
        for c in kids:
            walk(c)
    walk(doc)
    return "\n".join(s for s in (ln.strip() for ln in lines) if s)


_WRAP = (("code", "`", "`"), ("bold", "**", "**"), ("italic", "*", "*"), ("strike", "~~", "~~"),
         ("underline", "<u>", "</u>"), ("superscript", "<sup>", "</sup>"), ("subscript", "<sub>", "</sub>"),
         ("highlight", "==", "=="))


def _md_inline(nodes):
    out = []
    for n in nodes or ():
        t = n.get("type")
        if t == "hardBreak":
            out.append("  \n")
            continue
        if t == "noteLink":
            a = n.get("attrs") or {}
            out.append("[[%s]]" % (a.get("title") or "note %s" % a.get("id")))
            continue
        if t != "text":
            out.append(_md_inline(n.get("content")))
            continue
        s = n.get("text", "")
        kinds = {m.get("type"): m for m in n.get("marks") or ()}
        for k, a, b in _WRAP:
            if k in kinds:
                s = a + s + b
        if "link" in kinds:
            s = "[%s](%s)" % (s, (kinds["link"].get("attrs") or {}).get("href") or "")
        out.append(s)
    return "".join(out)


def _md_blocks(nodes, indent=""):
    out = []
    for n in nodes or ():
        out.extend(_md_block(n, indent))
    return out


def _md_list(n, indent):
    lines = []
    t = n.get("type")
    num = (n.get("attrs") or {}).get("start") or 1
    for i, item in enumerate(n.get("content") or ()):
        if t == "orderedList":
            bullet = "%d. " % (num + i)
        elif t == "taskList":
            bullet = "- [%s] " % ("x" if (item.get("attrs") or {}).get("checked") else " ")
        else:
            bullet = "- "
        kids = item.get("content") or []
        first, rest = (kids[0], kids[1:]) if kids else ({"type": "paragraph"}, [])
        if first.get("type") == "paragraph":
            lines.append(indent + bullet + _md_inline(first.get("content")))
        else:
            rest = kids
            lines.append(indent + bullet.rstrip())
        for k in rest:
            sub = _md_block(k, indent + " " * len(bullet))
            lines.extend(ln for ln in sub if ln != "")
    return lines


def _md_block(n, indent=""):
    t = n.get("type")
    a = n.get("attrs") or {}
    if t == "paragraph":
        return [indent + _md_inline(n.get("content")), ""]
    if t == "heading":
        lvl = min(max(int(a.get("level") or 1), 1), 6)
        return [indent + "#" * lvl + " " + _md_inline(n.get("content")), ""]
    if t in ("bulletList", "orderedList", "taskList"):
        return _md_list(n, indent) + [""]
    if t in ("codeBlock", "preformatted"):
        body = _inline_text(n)
        return [indent + "```" + (a.get("language") or "")] + [indent + ln for ln in body.split("\n")] + [indent + "```", ""]
    if t == "horizontalRule":
        return [indent + "---", ""]
    if t in ("blockquote", "callout"):
        inner = [ln for ln in _md_blocks(n.get("content"))]
        while inner and inner[-1] == "":
            inner.pop()
        head = []
        if t == "callout":
            kind = (a.get("color") or "note").lower()
            kind = kind if kind in CALLOUT_ICONS else "note"
            icon = a.get("icon") if a.get("icon") and a.get("icon") != CALLOUT_ICONS[kind] else ""
            head = [("[!%s] %s" % (kind.upper(), icon)).rstrip()]
        return [indent + ("> " + ln if not ln.startswith(">") else ln) for ln in head + inner] + [""]
    if t == "image":
        cap = (a.get("caption") or "").replace('"', "'")
        return [indent + "![%s](%s%s)" % (a.get("alt") or "", a.get("src") or "", ' "%s"' % cap if cap else ""), ""]
    if t == "embed":
        return [indent + "[%s](%s)" % (a.get("caption") or "Embedded media", a.get("src") or ""), ""]
    if t == "table":
        # a merged cell (colspan / rowspan) keeps its text in its first grid square; the squares it covers are blank,
        # so every row stays as wide as the table
        rows, held = [], {}                                   # held: column -> rows still covered from above
        for r in n.get("content") or ():
            row, col = [], 0
            for c in r.get("content") or ():
                while held.get(col, 0) > 0:
                    held[col] -= 1
                    row.append("")
                    col += 1
                ca = c.get("attrs") or {}
                cs, rs = _span(ca.get("colspan")), _span(ca.get("rowspan"))
                row.append(_md_inline(c.get("content", [{}])[0].get("content") if c.get("content") else []).replace("|", "\\|"))
                for k in range(cs):
                    if k:
                        row.append("")
                    if rs > 1:
                        held[col + k] = rs - 1
                col += cs
            while held.get(col, 0) > 0:
                held[col] -= 1
                row.append("")
                col += 1
            rows.append(row)
        if not rows:
            return []
        w = max(len(r) for r in rows)
        rows = [r + [""] * (w - len(r)) for r in rows]
        lines = ["| " + " | ".join(rows[0]) + " |", "|" + "---|" * w] + ["| " + " | ".join(r) + " |" for r in rows[1:]]
        return [indent + ln for ln in lines] + [""]
    return _md_blocks(n.get("content"), indent)


def doc_to_markdown(doc, title=None):
    lines = (["# " + title, ""] if title else []) + _md_blocks(doc.get("content"))
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + ("\n" if lines else "")


# ------------------------------------------------------------------------------ writing (markdown in)

_INLINE = re.compile(
    r"`([^`]+)`"                                  # 1 code
    r"|\[\[([^\]]+)\]\]"                          # 2 note link by title
    r"|\[([^\]]+)\]\(([^)\s]+)\)"                 # 3,4 link
    r"|\*\*(.+?)\*\*|__(.+?)__"                   # 5,6 bold
    r"|~~(.+?)~~"                                 # 7 strike
    r"|==(.+?)=="                                 # 8 highlight
    r"|<u>(.+?)</u>|<sup>(.+?)</sup>|<sub>(.+?)</sub>"   # 9,10,11
    r"|\*([^*\s](?:[^*]*?[^*\s])?)\*"             # 12 italic
    r"|(?<!\w)_([^_\s](?:[^_]*?[^_\s])?)_(?!\w)"  # 13 italic
)
_GROUP_MARK = {5: "bold", 6: "bold", 7: "strike", 8: "highlight", 9: "underline", 10: "superscript",
               11: "subscript", 12: "italic", 13: "italic"}


def _text(s, marks):
    if not s:
        return []
    n = {"type": "text", "text": s}
    if marks:
        n["marks"] = [dict(m) for m in marks]
    return [n]


def parse_inline(s, marks=()):
    out, pos = [], 0
    for m in _INLINE.finditer(s):
        out += _text(s[pos:m.start()], marks)
        pos = m.end()
        g = m.lastindex
        if g == 1:
            out += _text(m.group(1), list(marks) + [{"type": "code"}])
        elif g == 2:
            out.append({"type": "noteLink", "attrs": {"id": None, "title": m.group(2).strip()}})
        elif g in (3, 4):
            raw = m.group(4)
            href = safe_href(raw)
            if not href and not re.match(r"^[A-Za-z][\w+.-]*:|#", raw):
                href = safe_href("https://" + raw)             # a bare 'example.com/x'
            out += parse_inline(m.group(3), list(marks) + ([{"type": "link", "attrs": {"href": href}}] if href else []))
        else:
            out += parse_inline(m.group(g), list(marks) + [{"type": _GROUP_MARK[g]}])
    out += _text(s[pos:], marks)
    return out


def _para_inline(lines):
    """Lines of one paragraph: joined with a space, or a line break after a trailing two spaces / backslash."""
    out = []
    for i, ln in enumerate(lines):
        brk = ln.endswith("  ") or ln.endswith("\\")
        txt = ln.rstrip("\\").strip() if brk else ln.strip()
        out += parse_inline(txt)
        if i < len(lines) - 1:
            out.append({"type": "hardBreak"} if brk else {"type": "text", "text": " "})
    return out


_LIST = re.compile(r"^(\s*)([-*+]|\d+[.)])\s+(?:\[([ xX])\]\s+)?(.*)$")
_HR = re.compile(r"^\s{0,3}([-*_])(\s*\1){2,}\s*$")
_FENCE = re.compile(r"^\s*(```|~~~)\s*([\w+-]*)\s*$")
_HEAD = re.compile(r"^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$")
_IMG = re.compile(r'^\s*!\[([^\]]*)\]\((\S+?)(?:\s+"([^"]*)")?\)\s*$')
_TROW = re.compile(r"^\s*\|.*\|\s*$")
_TSEP = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_CALLOUT = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", re.I)
CALLOUT_ICONS = {"note": "💡", "tip": "✅", "important": "❗", "warning": "⚠️", "caution": "🛑"}
CALLOUT_ICON_MAX = 16     # code points: a family or flag emoji is several joined together


def _cells(line):
    s = line.strip()
    s = s[1:] if s.startswith("|") else s
    s = s[:-1] if s.endswith("|") else s
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", s)]


def _parse_list(lines, i):
    """Parse a list starting at lines[i]; returns (node, next index). Nesting follows indentation."""
    m = _LIST.match(lines[i])
    base = len(m.group(1).expandtabs(4))
    ordered = m.group(2)[0].isdigit()
    task = m.group(3) is not None
    kind = "taskList" if task else ("orderedList" if ordered else "bulletList")
    node = {"type": kind, "content": []}
    if ordered and int(m.group(2)[:-1]) != 1:
        node["attrs"] = {"start": int(m.group(2)[:-1])}
    while i < len(lines):
        m = _LIST.match(lines[i])
        if not m or len(m.group(1).expandtabs(4)) != base or (m.group(2)[0].isdigit()) != ordered \
                or (m.group(3) is not None) != task:
            break
        item = {"type": "taskItem" if task else "listItem",
                "content": [{"type": "paragraph", "content": parse_inline(m.group(4).strip())}]}
        if task:
            item["attrs"] = {"checked": m.group(3) in "xX"}
        i += 1
        while i < len(lines) and lines[i].strip():
            sub = _LIST.match(lines[i])
            ind = len(lines[i]) - len(lines[i].lstrip())
            if sub and len(sub.group(1).expandtabs(4)) > base:
                child, i = _parse_list(lines, i)
                item["content"].append(child)
            elif not sub and ind > base:                       # continuation of the item's text
                item["content"][0]["content"] += [{"type": "text", "text": " "}] + parse_inline(lines[i].strip())
                i += 1
            else:
                break
        node["content"].append(item)
        if i < len(lines) and not lines[i].strip() and i + 1 < len(lines) and _LIST.match(lines[i + 1]) \
                and len(_LIST.match(lines[i + 1]).group(1).expandtabs(4)) == base:
            i += 1                                             # a blank line between items of the same list
    return node, i


def _parse_blocks(lines):
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if not ln.strip():
            i += 1
            continue
        f = _FENCE.match(ln)
        if f:
            j, body = i + 1, []
            while j < len(lines) and not lines[j].strip().startswith(f.group(1)):
                body.append(lines[j])
                j += 1
            node = {"type": "codeBlock", "attrs": {"language": f.group(2) or None}}
            if body:
                node["content"] = [{"type": "text", "text": "\n".join(body)}]
            out.append(node)
            i = j + 1
            continue
        h = _HEAD.match(ln)
        if h:
            out.append({"type": "heading", "attrs": {"level": len(h.group(1))}, "content": parse_inline(h.group(2))})
            i += 1
            continue
        if _HR.match(ln):
            out.append({"type": "horizontalRule"})
            i += 1
            continue
        im = _IMG.match(ln)
        if im and safe_src(im.group(2)):
            attrs = {"src": im.group(2), "alt": im.group(1) or None, "caption": im.group(3) or None}
            out.append({"type": "image", "attrs": attrs})
            i += 1
            continue
        if ln.lstrip().startswith(">"):
            q = []
            while i < len(lines) and lines[i].lstrip().startswith(">"):
                q.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            c = _CALLOUT.match(q[0]) if q else None
            if c:
                tail = c.group(2).strip()
                icon = CALLOUT_ICONS[c.group(1).lower()]
                if tail and len(tail) <= CALLOUT_ICON_MAX and not re.search(r"\w", tail):   # '> [!NOTE] 🌟' = a custom icon
                    icon, tail = tail, ""
                rest = ([tail] if tail else []) + q[1:]
                out.append({"type": "callout", "attrs": {"icon": icon, "color": c.group(1).lower()},
                            "content": _parse_blocks(rest) or [{"type": "paragraph"}]})
            else:
                out.append({"type": "blockquote", "content": _parse_blocks(q) or [{"type": "paragraph"}]})
            continue
        if _TROW.match(ln) and i + 1 < len(lines) and _TSEP.match(lines[i + 1]):
            rows = [_cells(ln)]
            i += 2
            while i < len(lines) and _TROW.match(lines[i]):
                rows.append(_cells(lines[i]))
                i += 1
            w = max(len(r) for r in rows)
            table = {"type": "table", "content": []}
            for r_i, r in enumerate(rows):
                kind = "tableHeader" if r_i == 0 else "tableCell"
                table["content"].append({"type": "tableRow", "content": [
                    {"type": kind, "content": [{"type": "paragraph", "content": parse_inline(c)}]}
                    for c in r + [""] * (w - len(r))]})
            out.append(table)
            continue
        if _LIST.match(ln):
            node, i = _parse_list(lines, i)
            out.append(node)
            continue
        para = []
        while i < len(lines) and lines[i].strip() and not (
                _FENCE.match(lines[i]) or _HEAD.match(lines[i]) or _HR.match(lines[i]) or _LIST.match(lines[i])
                or lines[i].lstrip().startswith(">") or (_TROW.match(lines[i]) and i + 1 < len(lines)
                                                         and _TSEP.match(lines[i + 1]))):
            para.append(lines[i])
            i += 1
        out.append({"type": "paragraph", "content": _para_inline(para)})
    for n in out:
        if n.get("content") == []:
            del n["content"]
    return out


def markdown_to_doc(md):
    """Markdown (headings, lists incl. nested and - [ ] checklists, quotes, > [!NOTE] callouts, code,
    ---, tables, images, links, **bold** *italic* ~~strike~~ `code` ==highlight== <u> <sup> <sub>,
    [[Note title]] links) -> a document. [[...]] links come back with id None for the caller to resolve."""
    lines = (md or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return _merge_text({"type": "doc", "content": _parse_blocks(lines)})


def _merge_text(n):
    """Join neighbouring text nodes that carry the same marks (the editor does the same)."""
    kids = n.get("content")
    if kids:
        out = []
        for k in kids:
            _merge_text(k)
            prev = out[-1] if out else None
            if prev and prev.get("type") == k.get("type") == "text" and prev.get("marks") == k.get("marks"):
                prev["text"] += k["text"]
            else:
                out.append(k)
        n["content"] = out
    return n
