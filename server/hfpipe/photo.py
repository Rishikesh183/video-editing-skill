"""AI photo editor. Claude writes only the post's words and numbers (a few hundred tokens, Sonnet, low effort, no
tools, no photos). The phone builds the editorial layout from them and every later edit stays on the phone, so
moving or retyping a layer never calls the server or Claude. The same story is answered from a cache."""

from __future__ import annotations

import hashlib
import json
import math
import re
import threading

from . import config, store

SCHEMA_VERSION = "2"  # 2: rows layout (ranked rows of tiles) + message/dek/unit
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
                 "stats", "balls", "rows", "unit", "footerLeft", "footerRight", "players", "accent", "base"],
    "properties": {
        **{k: _STR for k in ("working", "message", "tagLeft", "tagRight", "headline", "dek", "name", "hero",
                              "heroLabel")},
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
          "footerLeft": 40, "footerRight": 52, "working": 600, "message": 140, "dek": 160, "unit": 12}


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


def clean(data: dict) -> dict:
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
    if checks:
        out["working"] = " ".join([out["working"], *checks]).strip()
    return out


def _cache_path(story: str):
    key = hashlib.sha256((SCHEMA_VERSION + "\n" + story.strip()).encode("utf-8")).hexdigest()[:32]
    return config.DATA / "photo-cache" / f"{key}.json"


def plan(story: str, fresh: bool = False) -> dict:
    """Post content for a story. A repeated story is free (cache); `fresh` asks Claude again."""
    path = _cache_path(story)
    if not fresh and path.is_file():
        try:
            return {**clean(json.loads(path.read_text(encoding="utf-8"))), "cached": True}
        except (OSError, ValueError):
            pass
    from .voice import ask_claude
    system = (config.PLANNER_DIR / "photo-post.md").read_text(encoding="utf-8")
    answer = clean(ask_claude("photo-" + store.new_id(), "photo-post", system, story.strip(), SCHEMA,
                              model=config.SEO_MODEL, effort=config.PHOTO_EFFORT))
    with _lock:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(answer, ensure_ascii=False), encoding="utf-8")
            tmp.replace(path)
        except OSError:
            pass  # a read-only cache must not lose a finished answer
    return {**answer, "cached": False}
