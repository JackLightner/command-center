"""Board documents: pure helpers, no database. The twin of notedoc.py for notes of kind 'board'.

A board's body is the whiteboard's scene (Excalidraw's element list) as JSON:
    {"type": "board", "elements": [...], "files": {"<sha256>.png": {"mimeType": "image/png"}}, "background": "#ffffff"}

Elements keep Excalidraw's own fields (id, type, x, y, width, height, text, link, fileId, boundElements,
startBinding / endBinding, containerId, frameId, customData...). Deleted elements are dropped on save. Images
point at files this app stores (fileId = the upload's name, served at /api/files/<name>); `files` lists the ones
in use. Element links may be http(s), mailto or another page (#notebook/<id>); anything else is cleared.
A live code card is an 'embeddable' whose link starts with CARD_LINK and whose customData.card holds
{name, html, css, js, width} (web/cards.js runs it in a sandboxed frame).

Same function names as notedoc (clean_doc, doc_to_text, doc_to_markdown, note_ids, retitle, link_context), so
db.py picks the module by the note's kind and calls it the same way.
"""
import json
import math
import random
import re
import time

from notedoc import NOTE_HREF, DocError, safe_href

MAX_DOC_BYTES = 8_000_000
MAX_ELEMENTS = 20_000
DARK_PAPER = "#1f1e1c"                  # the app's own background; "#ffffff" is white paper (boards.js has both)
EMPTY_DOC = {"type": "board", "elements": [], "files": {}, "background": DARK_PAPER}

TYPES = {"rectangle", "diamond", "ellipse", "arrow", "line", "freedraw", "text", "image", "frame", "magicframe",
         "embeddable", "iframe"}
SHAPES = {"rectangle": "Box", "diamond": "Diamond", "ellipse": "Circle", "frame": "Frame", "magicframe": "Frame",
          "image": "Image", "embeddable": "Embed", "iframe": "Embed", "freedraw": "Drawing", "line": "Line",
          "arrow": "Arrow", "text": "Text"}
FILE_ID = re.compile(r"^[0-9a-f]{64}\.(png|jpg|gif|webp)$")
MIMES = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp"}
COLOR = re.compile(r"^(#[0-9a-fA-F]{3,8}|[a-zA-Z]{3,20})$")
CARD_LINK = "https://card.invalid/"
CARD_CODE = ("html", "css", "js")
CARD_CODE_MAX = 1_000_000
CARD_WIDTH = (200, 4000)


def _too_big():
    return DocError("the board is too large (8 MB limit)")


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _clean_element(e):
    if not isinstance(e, dict):
        raise DocError("every board element must be an object")
    if e.get("isDeleted"):
        return None
    if e.get("type") not in TYPES:
        raise DocError("unknown board element type: %r" % (e.get("type"),))
    if not isinstance(e.get("id"), str) or not 0 < len(e["id"]) <= 100:
        raise DocError("every board element needs an id")
    for k in ("x", "y", "width", "height"):
        if k in e and not _num(e[k]):
            raise DocError("element %s has a bad %s" % (e["id"], k))
    out = dict(e)
    if out.get("link") is not None:
        link = safe_href(out["link"])
        if out["type"] in ("embeddable", "iframe") and link and not re.match(r"^https?://", link, re.I):
            link = None                                    # an embed shows a web page, nothing else
        out["link"] = link
    if is_card(out):
        out["customData"] = dict(out.get("customData") or {}, card=_clean_card((out.get("customData") or {}).get("card"), out["id"]))
    if out["type"] == "image":
        if out.get("fileId") is not None and not FILE_ID.match(str(out["fileId"])):
            return None                                    # a picture that isn't one of this app's uploads
        out["status"] = "saved"
    return out


def is_card(e):
    return e.get("type") == "embeddable" and str(e.get("link") or "").startswith(CARD_LINK)


def _clean_card(card, eid):
    if card is None:
        card = {}
    if not isinstance(card, dict):
        raise DocError("code card %s: its code must be an object" % eid)
    out = {}
    for k in CARD_CODE:
        v = card.get(k) if card.get(k) is not None else ""
        if not isinstance(v, str):
            raise DocError("code card %s: %s must be text" % (eid, k))
        if len(v) > CARD_CODE_MAX:
            raise DocError("code card %s: %s is too long (1 MB limit)" % (eid, k))
        out[k] = v
    name = card.get("name")
    out["name"] = name.strip()[:200] if isinstance(name, str) else ""
    w = card.get("width", 1440)
    if isinstance(w, bool) or not isinstance(w, (int, float)) or not CARD_WIDTH[0] <= w <= CARD_WIDTH[1]:
        raise DocError("code card %s: width must be %d to %d pixels" % ((eid,) + CARD_WIDTH))
    out["width"] = int(w)
    return out


def card_of(e):
    """A code card's {name, html, css, js, width}."""
    return (e.get("customData") or {}).get("card") or {}


def clean_card(card, eid="new"):
    """A card's code checked on its own (for Claude's card tools)."""
    return _clean_card(card, eid)


def page_height(width):
    """A sensible page height for a card laid out this wide (desktop, tablet, phone)."""
    return 900 if width >= 1024 else 1024 if width >= 600 else 844


def _stamp(e):
    """Mark an element changed, the way Excalidraw does, so an open board takes the new version."""
    e["version"] = int(e.get("version") or 0) + 1
    e["versionNonce"] = random.randint(1, 2 ** 31 - 1)
    e["updated"] = int(time.time() * 1000)
    return e


def new_card(doc, card, beside=None):
    """A code card element placed to the right of `beside` (an element id), else to the right of everything on the
    board. It is drawn at half the page's size; Excalidraw fills in anything else it needs when the board opens."""
    card = _clean_card(card, "new")
    els = doc.get("elements") or []
    w, h = card["width"] / 2, page_height(card["width"]) / 2
    ref = _by_id(doc).get(beside) if beside else None
    if beside and not ref:
        raise DocError("there is no element %r on this board" % beside)
    if ref:
        x, y = ref["x"] + (ref.get("width") or 0) + 80, ref["y"]
    elif els:
        x, y = max(e.get("x", 0) + (e.get("width") or 0) for e in els) + 80, min(e.get("y", 0) for e in els)
    else:
        x, y = 0, 0
    for _ in range(200):                                       # step down past anything already there
        hit = [e for e in els if e.get("type") != "text" and x < e.get("x", 0) + (e.get("width") or 0) and
               e.get("x", 0) < x + w and y < e.get("y", 0) + (e.get("height") or 0) and e.get("y", 0) < y + h]
        if not hit:
            break
        y = max(e.get("y", 0) + (e.get("height") or 0) for e in hit) + 40
    return _stamp({"id": "card-%010x" % random.getrandbits(40), "type": "embeddable", "x": x, "y": y, "width": w, "height": h,
                   "angle": 0, "strokeColor": "transparent", "backgroundColor": "transparent", "fillStyle": "solid",
                   "strokeWidth": 2, "strokeStyle": "solid", "roughness": 0, "opacity": 100, "groupIds": [],
                   "frameId": None, "roundness": None, "seed": random.randint(1, 2 ** 31 - 1), "version": 0,
                   "isDeleted": False, "boundElements": None, "link": CARD_LINK + "card", "locked": False,
                   "customData": {"card": card}})


def set_card(doc, card_id, **changes):
    """Change a card's code, name or width in place (only the fields given). Returns the updated element."""
    e = _by_id(doc).get(card_id)
    if not e or not is_card(e):
        raise DocError("there is no code card %r on this board" % card_id)
    card = _clean_card(dict(card_of(e), **{k: v for k, v in changes.items() if v is not None}), card_id)
    e["customData"] = dict(e.get("customData") or {}, card=card)
    return _stamp(e)


def card_out(e):
    """A card as Claude reads it: its id and code."""
    return dict(card_of(e), id=e["id"])


def clean_doc(doc):
    """Accept a dict or a JSON string; return a safe board dict. Raises DocError."""
    if doc is None or doc == "":
        return json.loads(json.dumps(EMPTY_DOC))
    if isinstance(doc, str):
        if len(doc.encode("utf-8")) > MAX_DOC_BYTES:
            raise _too_big()
        try:
            doc = json.loads(doc)
        except ValueError:
            raise DocError("the board isn't valid JSON")
    if not isinstance(doc, dict) or doc.get("type") != "board":
        raise DocError('the board must be a board document ({"type": "board", ...})')
    els = doc.get("elements") or []
    if not isinstance(els, list):
        raise DocError("elements must be a list")
    if len(els) > MAX_ELEMENTS:
        raise DocError("the board has too many items (%d max)" % MAX_ELEMENTS)
    elements, seen = [], set()
    for e in els:
        c = _clean_element(e)
        if c is None or c["id"] in seen:
            continue
        seen.add(c["id"])
        elements.append(c)
    used = {e["fileId"] for e in elements if e["type"] == "image" and e.get("fileId")}
    files = {f: {"mimeType": MIMES[f.rsplit(".", 1)[1]]} for f in sorted(used)}
    bg = doc.get("background")
    out = {"type": "board", "elements": elements, "files": files,
           "background": bg if isinstance(bg, str) and COLOR.match(bg) else EMPTY_DOC["background"]}
    if len(json.dumps(out).encode("utf-8")) > MAX_DOC_BYTES:
        raise _too_big()
    return out


# ------------------------------------------------------------------------------ reading

def _by_id(doc):
    return {e["id"]: e for e in doc.get("elements") or ()}


def _bound_text(e, idx):
    """The words written on a shape or an arrow (its bound text element), else ''."""
    for b in e.get("boundElements") or ():
        t = idx.get(b.get("id")) if isinstance(b, dict) and b.get("type") == "text" else None
        if t:
            return _words(t)
    return ""


def _words(t):
    return " ".join(str(t.get("originalText") or t.get("text") or "").split())


def label(e, idx):
    """What a person would call this element: its words, a frame's name, or its kind."""
    if e["type"] == "text":
        return _words(e)
    if e["type"] in ("frame", "magicframe"):
        return e.get("name") or "Frame"
    if is_card(e):
        return card_of(e).get("name") or ""
    return _bound_text(e, idx)


def _reading_order(els):
    return sorted(els, key=lambda e: (round((e.get("y") or 0) / 40), e.get("x") or 0))


def doc_to_text(doc):
    """Plain text for search: frame names, then every piece of text, top to bottom, left to right."""
    els = doc.get("elements") or []
    lines = [e.get("name") for e in els if e["type"] in ("frame", "magicframe") and e.get("name")]
    lines += [card_of(e).get("name") for e in els if is_card(e) and card_of(e).get("name")]
    lines += [_words(e) for e in _reading_order([e for e in els if e["type"] == "text"]) if _words(e)]
    return "\n".join(lines)


def note_ids(doc):
    """Pages this board links to (element links to #notebook/<id>), in order, no repeats."""
    out = []
    for e in doc.get("elements") or ():
        m = NOTE_HREF.match(e.get("link") or "")
        if m:
            out.append(int(m.group(1)))
    return list(dict.fromkeys(out))


def retitle(doc, titles):
    """Board links don't carry a title, so there is nothing to refresh."""
    return doc


def link_context(doc, target, limit=160):
    """The words on the element that links to page `target`, marked « », for a 'Linked from' list."""
    idx = _by_id(doc)
    for e in doc.get("elements") or ():
        if e.get("link") == "#notebook/%s" % target:
            words = label(e, idx) or SHAPES.get(e["type"], "Item").lower()
            return "«" + words[:limit] + "»"
    return None


def doc_to_markdown(doc, title=None):
    """A readable outline of the board (how Claude reads one): what is in each frame, the text on it, the
    pictures and embeds, and the arrows between things."""
    els = doc.get("elements") or []
    idx = _by_id(doc)
    bound = {e["id"] for e in els if e["type"] == "text" and e.get("containerId")}
    frames = [e for e in els if e["type"] in ("frame", "magicframe")]
    arrows = [e for e in els if e["type"] == "arrow"]
    items = [e for e in els if e["id"] not in bound and e["type"] not in ("frame", "magicframe", "arrow")]

    def line(e):
        kind, words = SHAPES.get(e["type"], e["type"]), label(e, idx)
        if e["type"] == "text":
            s = words
        elif e["type"] == "image":
            s = "Image /api/files/%s" % e.get("fileId") if e.get("fileId") else "Image"
        elif is_card(e):
            s = 'Code card%s (%s px wide, id %s)' % (' "%s"' % words if words else "", card_of(e).get("width", 1440), e["id"])
        elif e["type"] in ("embeddable", "iframe"):
            s = "Embed %s" % (e.get("link") or "")
        elif e["type"] in ("line", "freedraw"):
            s = kind
        else:
            s = '%s "%s"' % (kind, words) if words else kind
        if e.get("link") and e["type"] not in ("embeddable", "iframe"):
            s += " (link: %s)" % e["link"]
        return "- " + s.strip()

    lines = (["# " + title, ""] if title else [])
    if not els:
        return "\n".join(lines + ["(empty board)"]) + "\n"
    loose = [e for e in items if not e.get("frameId") or e["frameId"] not in idx]
    for f in _reading_order(frames):
        inside = [e for e in items if e.get("frameId") == f["id"]]
        lines += ["## %s (frame id %s)" % (f.get("name") or "Frame", f["id"]), ""] + ([line(e) for e in _reading_order(inside)] or ["(empty)"]) + [""]
    if loose:
        lines += (["## Outside frames", ""] if frames else []) + [line(e) for e in _reading_order(loose)] + [""]
    if arrows:
        lines += ["## Arrows", ""]
        for a in _reading_order(arrows):
            ends = []
            for k in ("startBinding", "endBinding"):
                b = idx.get((a.get(k) or {}).get("elementId"))
                ends.append('"%s"' % (label(b, idx) or SHAPES.get(b["type"], "item")) if b else "(nothing)")
            words = _bound_text(a, idx)
            lines.append("- %s → %s%s" % (ends[0], ends[1], ' (label "%s")' % words if words else ""))
        lines.append("")
    while lines and lines[-1] == "":
        lines.pop()
    return "\n".join(lines) + "\n"
