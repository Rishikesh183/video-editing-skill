"""
Plan editable cricket graphics. Optional JPEG previews are processed in memory only.
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import re
import threading

from PIL import Image

from . import config, store

SCHEMA_VERSION = "3"
LAYOUTS = ("hero", "ranking", "xi", "squad", "news", "statement", "quote")
BALLS = {"0", "1", "2", "3", "4", "6", "W", "wd", "nb"}
_HEX = re.compile(r"#[0-9a-fA-F]{6}")
_lock = threading.Lock()

_STR = {"type": "string"}
_TILE = {"type": "object", "additionalProperties": False, "required": ["top", "main"],
         "properties": {"top": _STR, "main": _STR}}
_ROW = {"type": "object", "additionalProperties": False, "required": ["name", "sub", "value", "tiles", "color"],
        "properties": {"name": _STR, "sub": _STR, "value": _STR, "color": _STR,
                       "tiles": {"type": "array", "maxItems": 24, "items": _TILE}}}
# `working` and `message` come first so the model checks the data and states the point before designing.
SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["working", "message", "tagLeft", "tagRight", "headline", "dek", "name", "hero", "heroLabel",
                 "stats", "balls", "rows", "unit", "footerLeft", "footerRight", "players", "accent", "base",
                 "layout", "lineup", "credit", "photoBrief", "leadPhoto", "focusX", "focusY", "showFull"],
    "properties": {
        **{k: _STR for k in ("working", "message", "tagLeft", "tagRight", "headline", "dek", "name", "hero",
                              "heroLabel")},
        "layout": {"type": "string", "enum": list(LAYOUTS)},
        "lineup": {"type": "array", "items": _STR, "maxItems": 24},
        "credit": _STR, "photoBrief": _STR,
        "leadPhoto": {"type": "integer", "minimum": 0, "maximum": 3},
        "focusX": {"type": "integer", "minimum": 0, "maximum": 100},
        "focusY": {"type": "integer", "minimum": 0, "maximum": 100},
        "showFull": {"type": "boolean"},
        "rows": {"type": "array", "maxItems": 6, "items": _ROW},
        **{k: _STR for k in ("unit", "footerLeft", "footerRight", "accent", "base")},
        "stats": {"type": "array", "maxItems": 4, "items": {
            "type": "object", "additionalProperties": False, "required": ["value", "label"],
            "properties": {"value": _STR, "label": _STR}}},
        "balls": {"type": "array", "maxItems": 12, "items": _STR},
        "players": {"type": "array", "maxItems": 3, "items": _STR},
    },
}
LIMITS = {"tagLeft": 34, "tagRight": 34, "headline": 42, "name": 34, "hero": 7, "heroLabel": 30,
          "footerLeft": 40, "footerRight": 52, "working": 600, "message": 140, "dek": 360, "unit": 12,
          "credit": 80, "photoBrief": 300}


def _number(value: str):
    try:
        n = float(value.replace(",", ""))
    except ValueError:
        return None
    return n if math.isfinite(n) else None


def clean_rows(rows, accent: str) -> tuple[list[dict], list[str]]:
    """Ranked rows, top first, plus data checks for the creator: a row whose tiles do not add up to its number is
    kept (the creator edits it) but named in the note. Numeric rows are sorted high to low (reading order)."""
    out, checks = [], []
    for r in (rows or [])[:6]:
        if not isinstance(r, dict) or not _text(r.get("name"), 30):
            continue
        tiles = [{"top": _text(t.get("top"), 6), "main": _text(t.get("main"), 5)}
                 for t in (r.get("tiles") or [])[:24] if isinstance(t, dict) and (t.get("top") or t.get("main"))]
        row = {"name": _text(r.get("name"), 30), "sub": _text(r.get("sub"), 48), "value": _text(r.get("value"), 6),
               "tiles": tiles, "color": r.get("color") if _HEX.fullmatch(str(r.get("color") or "")) else accent}
        n = _number(row["value"])
        if tiles and n is not None and n != len(tiles):
            checks.append(f"Check {row['name']}: number {row['value']} but {len(tiles)} tiles.")
        out.append(row)
    if out and all(_number(r["value"]) is not None for r in out):
        out.sort(key=lambda r: -_number(r["value"]))
    return out, checks


def _text(value, limit):
    return re.sub(r"\s+", " ", str(value or "")).strip()[:limit]


def preview(file) -> bytes:
    """Validate before decoding. Re-encode to strip any embedded metadata."""
    try:
        data = file.read(400_001)
        if len(data) <= 400_000:
            with Image.open(io.BytesIO(data), formats=["JPEG"]) as image:
                if max(image.size) <= 640:
                    buf = io.BytesIO()
                    image.convert("RGB").save(buf, "JPEG", quality=88)
                    return buf.getvalue()
    except (OSError, Image.DecompressionBombError):
        pass
    raise ValueError("Use JPEG previews up to 640 pixels and 400 KB each.")


def _check_editorial(out, story):
    source = " ".join(story.split())
    kind = out["layout"]
    if out["credit"] and not re.search(r"(?<!\w)" + re.escape(out["credit"]) + r"(?!\w)", source, re.I):
        raise ValueError("The attribution was missing from the story. Include the source or speaker.")
    if kind in ("news", "statement"):
        figures = r"\d+(?:[./]\d+)*"
        copy = " ".join(out[key] for key in ("headline", "dek", "tagLeft", "tagRight"))
        if not set(re.findall(figures, copy)) <= set(re.findall(figures, source)):
            raise ValueError("Check the figures. The design included a number missing from the story.")
        if re.search(r"\bbreaking\b", out["tagLeft"], re.I) and not re.search(r"\bbreaking\b", source, re.I):
            out["tagLeft"] = "News" if kind == "news" else "Statement"
    if kind == "quote":
        quotes = re.findall(r'["“]([^"”]+)["”]', source)
        if not out["credit"] or not out["dek"] or not any(out["dek"] in q for q in quotes):
            raise ValueError("Include the speaker and the exact quote in double quotation marks.")
    if kind in ("xi", "squad"):
        names = out["lineup"]
        if not names or len(names) > (11 if kind == "xi" else 24):
            raise ValueError("Include the starters in order and list substitutes separately.")
        # Consume literal entries in order, never alphabetise a batting order or sort it by score.
        rest = source.casefold()
        for name in names:
            match = re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", rest)
            if not match:
                raise ValueError("Check the player names, roles and order against the pasted team sheet.")
            rest = rest[match.end():]
        if kind == "xi" and len(names) < 11:
            out["working"] = f"Partial XI. Only {len(names)} starters listed. Check before sharing."
            out["tagLeft"] = "Partial XI"
    if kind == "news" and re.search(r"\b(unconfirmed|rumou?red|reportedly|in talks|could join|may join)\b", source, re.I):
        out["tagLeft"] = "Unconfirmed report"
        if re.search(r"\b(confirmed|official|signs|signed|appointed|joins|leaves)\b", out["headline"], re.I) and not re.search(
                r"\b(not|might|may|could|reportedly|would)\b", out["headline"], re.I):
            raise ValueError("The headline needs to preserve the uncertainty in the report.")


def clean(data: dict, story: str = "", preview_count: int = 0) -> dict:
    """Trim and check the AI answer, so a long or odd field can never break the phone layout."""
    out = {k: _text(data.get(k), n) for k, n in LIMITS.items()}
    if out["headline"].count("{") != 1 or "}" not in out["headline"].split("{", 1)[1]:
        out["headline"] = out["headline"].replace("{", "").replace("}", "")
    out["stats"] = [{"value": _text(s.get("value"), 7), "label": _text(s.get("label"), 16)}
                    for s in (data.get("stats") or [])[:4] if isinstance(s, dict) and _text(s.get("value"), 7)]
    out["balls"] = [b for b in (str(x).strip() for x in (data.get("balls") or [])[:12]) if b in BALLS]
    out["players"] = [p for p in (_text(x, 34) for x in (data.get("players") or [])[:3]) if p]
    out["accent"] = data.get("accent") if _HEX.fullmatch(str(data.get("accent") or "")) else "#E8B04B"
    out["base"] = data.get("base") if _HEX.fullmatch(str(data.get("base") or "")) else "#0b0c0e"
    out["rows"], checks = clean_rows(data.get("rows"), out["accent"])
    if len(out["rows"]) == 1:
        out["rows"] = []  # one item is a hero post, not a ranking
    kind = data.get("layout")
    out["layout"] = kind if kind in LAYOUTS else ("ranking" if out["rows"] else "hero")
    if out["layout"] == "ranking" and not out["rows"]:
        out["layout"] = "hero"
    if out["layout"] != "ranking":
        out["rows"] = []
        checks = []
    out["lineup"] = [_text(name, 65) for name in data.get("lineup") or [] if _text(name, 65)] if kind in ("xi", "squad") else []
    if kind in ("news", "statement", "quote", "squad", "xi"):
        out.update(hero="", heroLabel="", stats=[], balls=[], players=[])
        if kind == "news":
            out["headline"] = _text(data.get("headline"), 80).replace("{", "").replace("}", "")
        if story:
            _check_editorial(out, story)
    out["reviewed"] = preview_count > 0
    lead = data.get("leadPhoto")
    out["leadPhoto"] = lead if type(lead) is int and 1 <= lead <= preview_count else 0
    for key, default in (("focusX", 50), ("focusY", 35)):
        value = data.get(key)
        out[key] = value if out["leadPhoto"] and type(value) is int and 0 <= value <= 100 else default
    out["showFull"] = bool(out["leadPhoto"] and data.get("showFull") is True)
    if checks:
        out["working"] = " ".join([out["working"], *(c for c in checks if c not in out["working"])]).strip()
    return out


def _cache_path(story: str):
    key = hashlib.sha256((SCHEMA_VERSION + "\n" + story.strip()).encode("utf-8")).hexdigest()[:32]
    return config.DATA / "photo-cache" / f"{key}.json"


def plan(story: str, fresh: bool = False, previews: list[bytes] | None = None) -> dict:
    """Cache text-only plans. Never persist a visual review or reuse one for another selection."""
    path = _cache_path(story)
    if not fresh and not previews and path.is_file():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(cached, dict):
                return {**clean(cached, story), "cached": True}
        except (OSError, ValueError, TypeError):
            pass
    from .voice import ask_claude
    system = (config.PLANNER_DIR / "photo-post.md").read_text(encoding="utf-8")
    brief = json.dumps({"story": story.strip(), "previewCount": len(previews or [])}, ensure_ascii=False)
    raw = ask_claude("photo-" + store.new_id(), "photo-post", system, brief, SCHEMA,
                     model=config.SEO_MODEL, effort=config.PHOTO_EFFORT, **({"images": previews} if previews else {}))
    answer = clean(raw, story, len(previews or []))
    if previews:
        return {**answer, "cached": False}
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass  # a read-only cache must not lose a finished answer
    return {**answer, "cached": False}
