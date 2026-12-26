"""Upload copy for the finished video: a YouTube title + description and an Instagram caption, written for search.

The creator asked (2026-11-14) for SEO titles and descriptions with KEYWORDS instead of tags/hashtag dumps, ready to
copy or download next to the video. One small Claude call per job, written while the graphics render; kept in
`data/jobs/<id>/seo.json` (its own file, so it never races the render's saves of job.json).
"""

import json
import threading
from pathlib import Path
from typing import Any

from . import config, press, store
from .models import Job

SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["youtube", "instagram", "thumbnail"],
    "properties": {
        "thumbnail": press.cover_schema(),
        "youtube": {
            "type": "object",
            "additionalProperties": False,
            "required": ["title", "alt_titles", "description", "keywords"],
            "properties": {
                "title": {"type": "string"},
                "alt_titles": {"type": "array", "items": {"type": "string"}},
                "description": {"type": "string"},
                "keywords": {"type": "array", "items": {"type": "string"}},
            },
        },
        "instagram": {
            "type": "object",
            "additionalProperties": False,
            "required": ["caption", "keywords", "alt_text"],
            "properties": {
                "caption": {"type": "string"},
                "keywords": {"type": "array", "items": {"type": "string"}},
                "alt_text": {"type": "string"},
            },
        },
    },
}

_lock = threading.Lock()
_writing: set[str] = set()


def path(job_id: str) -> Path:
    return store.job_dir(job_id) / "seo.json"


def load(job_id: str) -> dict[str, Any] | None:
    try:
        return json.loads(path(job_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def writing(job_id: str) -> bool:
    with _lock:
        return job_id in _writing


def _inputs(job: Job, notes: str) -> str:
    from .export import _edited_captions
    from .render import photo_file
    seconds = job.video.duration_us / 1e6
    shape = "YouTube Short / Instagram Reel" if seconds <= 180 and job.ratios[:1] == ["9:16"] else "video"
    parts = [f"Video: {seconds:.0f} s, {shape}, {'voice-over explainer' if job.mode == 'voice' else 'talking head'}."]
    if job.style == "quiz":
        parts.append("Quiz. Invite viewers to play. Keep answers and identifying photos out of the cover and upload copy. Use no photo slots.")
    if job.style == "daily-cricket":
        parts.append("Daily Cricket News. Cover the whole bulletin with roundup scope. Choose up to three photos from distinct lead stories. Preserve report qualifications. Use the actual story timestamps in the video description.")
    if job.plan and job.plan.story.strip():
        parts += ["Editor's notes on the story:", job.plan.story.strip()]
    if job.plan:
        scenes = [s for s in job.plan.scenes if s.approved]
        if scenes:
            # Preserve the hook and topic changes without feeding a second copy of the timeline.
            beats = []
            for s in scenes:
                words = " / ".join(str(s.data[k]) for k in ("kicker","title","text","highlight","label","sub","name")
                                   if s.data.get(k))
                if words:
                    beats.append(f"{s.start:g}s {words[:110]}")
            if beats:
                parts += ["Opening and section headings (exclude teasers for later videos):", "\n".join(beats[:32])]
        parts += ["Motion palette and photo slots:", job.plan.theme,
                  "\n".join(f"{a.slot} ({'available' if photo_file(job,a.slot,False) else 'requested'}): {a.description}"
                            for a in job.plan.assets_needed)]
    if job.script.strip():
        parts += ["Creator's script:", job.script.strip()]
    parts += ["Captions (seconds, what he says):",
              "\n".join(f"{c.start:.0f}s {c.text}" for c in _edited_captions(job)) or "(none)"]
    if notes.strip():
        parts.append("Creator's notes for this rewrite: " + notes.strip())
    return "\n\n".join(parts)


def write(job_id: str, notes: str = "") -> dict[str, Any]:
    """Ask Claude for the upload copy and store it. Raises on failure (callers decide whether that matters)."""
    from .voice import ask_claude  # voice imports half the pipeline; keep this module light to import

    job = store.load(job_id)
    system = (config.PLANNER_DIR / "seo.md").read_text(encoding="utf-8")
    answer = ask_claude(job_id, "seo", system, _inputs(job, notes), SCHEMA, model=config.SEO_MODEL, effort=config.SEO_EFFORT)
    out = clean(answer)
    try:
        source = "\n".join([job.script, *(c.text for c in job.captions)])
        out["thumbnail"] = press.thumbnail(job, answer.get("thumbnail") or {}, out["youtube"]["title"], source, notes)
    except Exception:
        import logging
        logging.getLogger("hfpipe").exception("Thumbnail for %s failed", job_id)
        out["thumbnail_error"] = "Cover failed. Try a shorter headline in Rewrite."
    tmp = path(job_id).with_suffix(".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path(job_id))
    text_path(job_id).write_text(as_text(out), encoding="utf-8")
    return out


def _words(items: Any, limit: int) -> list[str]:
    seen, out = set(), []
    for k in items or []:
        k = " ".join(str(k).replace("#", " ").split())
        if k and k.lower() not in seen:
            seen.add(k.lower())
            out.append(k)
    return out[:limit]


def clean(answer: dict[str, Any]) -> dict[str, Any]:
    """Enforce the platform limits the prompt asks for, in case the answer overshoots."""
    yt, ig = answer.get("youtube") or {}, answer.get("instagram") or {}
    title = " ".join(str(yt.get("title") or "").split())[:100]
    alts = [" ".join(str(t).split())[:100] for t in yt.get("alt_titles") or [] if str(t).strip()][:2]
    yt_keys, ig_keys = _words(yt.get("keywords"), 15), _words(ig.get("keywords"), 10)
    description = str(yt.get("description") or "").strip()[:4800]
    return {
        "youtube": {"title": title, "alt_titles": alts, "description": description, "keywords": yt_keys},
        "instagram": {"caption": str(ig.get("caption") or "").strip()[:2100], "keywords": ig_keys,
                      "alt_text": " ".join(str(ig.get("alt_text") or "").split())[:500]},
    }


def text_path(job_id: str) -> Path:
    return store.job_dir(job_id) / "seo.txt"


def as_text(seo: dict[str, Any]) -> str:
    """The downloadable file: every field under a plain heading, ready to paste."""
    yt, ig = seo["youtube"], seo["instagram"]
    lines = ["YOUTUBE", "", "Title:", yt["title"], ""]
    if yt["alt_titles"]:
        lines += ["Other titles:", *yt["alt_titles"], ""]
    lines += ["Description:", yt["description"], ""]
    if "keywords:" not in yt["description"].lower():  # the description normally ends with its own keyword line
        lines += ["Keywords:", ", ".join(yt["keywords"]), ""]
    lines += ["", "INSTAGRAM", "", "Caption:", ig["caption"], "", "Keywords:", ", ".join(ig["keywords"]), ""]
    if ig["alt_text"]:
        lines += ["Alt text (Advanced settings > Accessibility):", ig["alt_text"], ""]
    return "\n".join(lines)


def start(job_id: str, notes: str = "", force: bool = False) -> bool:
    """Write the copy in the background unless it exists already (or is being written). A failure only logs: the
    video itself never depends on this."""
    with _lock:
        if job_id in _writing or (not force and path(job_id).exists()):
            return False
        _writing.add(job_id)

    def run() -> None:
        try:
            write(job_id, notes)
        except Exception as e:  # noqa: BLE001
            import logging

            logging.getLogger("hfpipe").warning("seo for %s failed: %s", job_id, e)
            try:
                store.job_dir(job_id).joinpath("seo.error").write_text(str(e)[-500:], encoding="utf-8")
            except OSError:
                pass
        else:
            store.job_dir(job_id).joinpath("seo.error").unlink(missing_ok=True)
        finally:
            with _lock:
                _writing.discard(job_id)

    threading.Thread(target=run, name=f"seo-{job_id}", daemon=True).start()
    return True


def error(job_id: str) -> str:
    try:
        return store.job_dir(job_id).joinpath("seo.error").read_text(encoding="utf-8")
    except OSError:
        return ""
