"""Voice videos: the creator records only their voice and the whole picture is generated.

Plan: Claude splits the captions into beats, picks a colour theme and asks for images. Author: once the images are
in, one Claude call per beat writes either an animated scene (HTML + GSAP on templates/_voice) or a camera move over
a screenshot. Those are rendered, self-reviewed from their frames, fixed once, and assembled into an editable
CutAgent project: scenes on the main track, voice, captions, sound effects and a quiet pulse as audio and text.
"""

import base64
import hashlib
import html
import json
import math
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from . import config, media, sfx, store, tighten, usage, voice_sound
from .export import MAX_LAYERS, MAX_TITLES, MIN_CLIP_US, _caption_titles, _fit_captions, _fit_still_durations, _max_active, _pack_titles, source_record, us
from .models import CANVAS, ORIENT, AssetSlot, Cue, Job, Plan, Ratio, RenderResult, Scene
from .plan import fallback_slot, frame, limit_reuse, photo_requests, slug
from .planner import PlannerError
from .render import TemplateError, run_hyperframes
from .review import _font, _sheet

VOICE_DIR = config.PLANNER_DIR / "voice"
KIT_DIR = config.TEMPLATES / "_voice"
AUDIO_EXT = {".m4a", ".mp3", ".wav", ".aac", ".ogg", ".opus", ".flac", ".mp4", ".webm", ".amr", ".3gp"}
VOICE_FILE = "voice.m4a"
MIN_BEAT = 2.0  # seconds
TAIL = 0.8  # the picture holds a moment after the last word
RENDER_FPS = 30
PULSE_VOLUME = 0.16
SFX_VOLUME = 0.9
MISSED_SPEECH = 3.0  # seconds of sound with no captions before the creator is warned

# Same look in every video, recoloured to fit the script.
THEMES: dict[str, dict[str, str]] = {
    "hazard": {"for": "accidents, safety, investigations, evidence, law", "bg": "#17191d", "panel": "#22252b", "panel-hi": "#2b2f37",
               "accent": "#ffd000", "accent-ink": "#111111", "accent2": "#ef4444", "ink": "#ffffff", "muted": "#a3a9b5", "stripe": "#111111",
               "display": "Barlow"},
    "ember": {"for": "startups, launches, energy, sport, speed", "bg": "#1a1411", "panel": "#2a201a", "panel-hi": "#352a22",
              "accent": "#ff7a1a", "accent-ink": "#160c05", "accent2": "#ffd08a", "ink": "#fff8f1", "muted": "#b9a99c", "stripe": "#160c05",
              "display": "Barlow"},
    "crimson": {"for": "crime, scandal, risk, failure, warnings", "bg": "#190f13", "panel": "#2a1a20", "panel-hi": "#35222a",
                "accent": "#ff4d5e", "accent-ink": "#1b0508", "accent2": "#ffb4a2", "ink": "#fff5f5", "muted": "#bda5ab", "stripe": "#1b0508",
                "display": "Anton"},
    "signal": {"for": "money, markets, business, growth", "bg": "#0f1714", "panel": "#1a2620", "panel-hi": "#22312a",
               "accent": "#2ee59d", "accent-ink": "#04140d", "accent2": "#d6f06a", "ink": "#f4fff9", "muted": "#9db3a8", "stripe": "#04140d",
               "display": "Barlow"},
    "ocean": {"for": "technology, software, data, infrastructure, science", "bg": "#0c1620", "panel": "#15242f", "panel-hi": "#1d2f3c",
              "accent": "#38d6ff", "accent-ink": "#04131b", "accent2": "#8fb4ff", "ink": "#f3fbff", "muted": "#9db1bf", "stripe": "#04131b",
              "display": "Barlow"},
    "violet": {"for": "AI, the future, creativity, imagination", "bg": "#14101f", "panel": "#211a33", "panel-hi": "#2b2342",
               "accent": "#b388ff", "accent-ink": "#120a22", "accent2": "#ff7ad9", "ink": "#faf7ff", "muted": "#ada5c0", "stripe": "#120a22",
               "display": "Montserrat"},
    "gold": {"for": "history, legacy, luxury, great achievements", "bg": "#16130c", "panel": "#241f14", "panel-hi": "#2f291b",
             "accent": "#ffc857", "accent-ink": "#171104", "accent2": "#e8dcc0", "ink": "#fffaf0", "muted": "#b8ad97", "stripe": "#171104",
             "display": "Archivo Black"},
    "paper": {"for": "learning, how-to guides, calm personal stories", "bg": "#f4efe6", "panel": "#fffaf1", "panel-hi": "#ece5d8",
              "accent": "#d9480f", "accent-ink": "#ffffff", "accent2": "#1d6f5f", "ink": "#1c1a17", "muted": "#6b6459", "stripe": "#1c1a17",
              "display": "Barlow"},
    # Cricket story looks, from the creator's faceless references.
    "floodlit": {"for": "cricket player stories, careers, comebacks, match recaps (dark navy, green numbers)", "bg": "#0a1117",
                 "panel": "#111c24", "panel-hi": "#18262f", "accent": "#3ddc84", "accent-ink": "#04140b", "accent2": "#ff5a5a",
                 "ink": "#ffffff", "muted": "#8fa3ad", "stripe": "#04140b", "display": "Montserrat"},
    "headline": {"for": "cricket hot takes, records, form, controversy (black, orange, big condensed type)", "bg": "#0c0c0e",
                 "panel": "#17171b", "panel-hi": "#212127", "accent": "#ff7a1a", "accent-ink": "#160c05", "accent2": "#ffc94d",
                 "ink": "#ffffff", "muted": "#a7a7ad", "stripe": "#160c05", "display": "Barlow"},
    # Trade card look (the Hardik trade reference): navy night, gold italic headlines, team colours on the photos.
    "trade": {"for": "trades, auctions, signings, captaincy, team news (navy, gold italic headlines, team-tinted photos)",
              "bg": "#070b18", "panel": "#0f1730", "panel-hi": "#16214a", "accent": "#FFC531", "accent-ink": "#140f02",
              "accent2": "#3D7BFF", "ink": "#ffffff", "muted": "#9AA6C4", "stripe": "#140f02", "display": "Archivo Black"},
}
# Looks: how a voice video is built. "" is the investigation-file explainer; "photo-story" is the faceless cricket
# story told over photos (player photos, cut-outs, scorecards) with big numbers and stat cards.
LOOKS = {"photo-story", "trade-story", "stat-story"}
DEFAULT_THEME = "hazard"
SOUNDS = voice_sound.LEVELS


def _obj(properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "object", "additionalProperties": False, "required": list(properties), "properties": properties}


_NUM, _STR = {"type": "number"}, {"type": "string"}


def _sound_list(names):
    return {"type": "array", "items": _obj({"at": _NUM, "sound": {"type": "string", "enum": list(names)}, "anchor": _STR})}


PLAN_SCHEMA = _obj({
    "story": _STR,
    "theme": {"type": "string", "enum": list(THEMES)},
    "beats": {"type": "array", "items": _obj({
        "id": _STR, "start": _NUM, "end": _NUM, "kind": {"type": "string", "enum": ["story", "screen"]},
        "title": _STR, "brief": _STR, "images": {"type": "array", "items": _STR}, "reason": _STR})},
    "assets": {"type": "array", "items": _obj({"slot": _STR, "description": _STR})},
    "corrections": {"type": "array", "items": _obj({"wrong": _STR, "right": _STR})},
})
STORY_SCHEMA = _obj({"css": _STR, "html": _STR, "js": _STR, "sounds": _sound_list(SOUNDS)})
SCREEN_SCHEMA = _obj({
    "crop": {"type": "array", "items": _NUM},
    "ring": _obj({"show": {"type": "boolean"}, "at": _NUM, "end": _NUM, "x": _NUM, "y": _NUM}),
    "callouts": {"type": "array", "items": _obj({"at": _NUM, "end": _NUM, "text": _STR, "y": _NUM})},
    "sounds": _sound_list(voice_sound.SCREEN.values()), "note": _STR,
})
REVIEW_SCHEMA = _obj({
    "summary": _STR,
    "edit_issues": {"type": "array", "items": _obj({"scene_id": _STR, "problem": _STR, "fix": _STR})},
    "photo_issues": {"type": "array", "items": _obj({"slot": _STR, "problem": _STR})},
})
REVIEW_BRIEF = """You are reviewing an explainer video before the creator sees it. Read every image file listed below.
Each tile is a frame from the video, labelled with its scene id and time. Captions are drawn later over the bottom 16%,
so an empty strip there is correct. Compare the early, middle and settled compositions. The framing should hold.
Flag zooms, bouncing type, drifting pictures or an empty hold between a departing title and the next idea.
Keep the subject or first label visible until its replacement is readable. Flag repeated dummy labels,
invented group sizes, or a comparison that switches sides. Prefer a fixed crop and one cue-led change
such as underlining the spoken figure or filling a comparison bar. Never request motion to fill a pause.

Report only real defects a viewer would notice: elements overlapping or colliding; text cut off, running off screen,
wrapping badly or breaking mid-word; code or HTML showing as text; unreadably small text; poor contrast; a nearly
empty or lopsided frame; a picture that does not fit what is being said; anything in the bottom 16% that captions would
cover; a photo or screenshot that shows the wrong thing; elements closer than about 50 px to the left, right or top edge;
a statement, name or number that was not said (placeholders that look like real facts count). Say what is wrong and give one concrete fix for that scene.
If a scene is fine, leave it out. If everything is clean, return empty lists."""
_BANNED = {
    r"Date\.now|new Date\b": "Date", r"Math\.random": "Math.random", r"setTimeout|setInterval|requestAnimationFrame": "timers",
    r"\bfetch\s*\(|XMLHttpRequest": "network calls", r"\btl\.call\s*\(|\.call\(\s*\(\)": "tl.call", r"className\s*:": "tweening className",
}
_CLIP_CLASS = re.compile(r"""class\s*=\s*["'][^"']*\bclip\b|\.clip\b""")
_ARROWS = re.compile(r"[←-⇿■-◿➔-➿]")


def _text(name: str) -> str:
    return (VOICE_DIR / name).read_text(encoding="utf-8")


def _theme_lines() -> str:
    return "\n".join(f"- {name}: {t['for']}" for name, t in THEMES.items())


def _look(look: str, part: str) -> str:
    path = VOICE_DIR / "looks" / f"{look}-{part}.md"
    return f"\n\n{path.read_text(encoding='utf-8')}" if look in LOOKS and path.is_file() else ""


def plan_system(look: str = "") -> str:
    return f"{_text('system.md')}\n\nThemes:\n{_theme_lines()}{_look(look, 'plan')}\n\n{_text('lessons.md')}"


def author_system(look: str = "") -> str:
    return f"{_text('author.md')}{_look(look, 'author')}\n\n{_text('lessons.md')}\n\n{_text('example.md')}"


def remember(lesson: str) -> bool:
    lesson = " ".join(lesson.split())
    path = VOICE_DIR / "lessons.md"
    current = path.read_text(encoding="utf-8")
    if not lesson or lesson.lower() in current.lower():
        return False
    if "## Added from re-plan notes" not in current:
        current = current.rstrip() + "\n\n## Added from re-plan notes\n"
    path.write_text(current.rstrip() + f"\n- {lesson}\n", encoding="utf-8")
    return True


def ask_claude(job_id: str, step: str, system: str, prompt: str, schema: dict[str, Any], cwd: Path | None = None,
               read_files: bool = False, model: str | None = None, effort: str | None = None,
               images: list[bytes] | None = None) -> dict[str, Any]:
    """One headless Claude call with a schema-checked answer. The system prompt goes through a file: these briefs are
    too long for a Windows command line. Without `cwd` it runs in an empty folder, so no project settings load."""
    with tempfile.TemporaryDirectory(prefix="hf-voice-") as tmp:
        system_file = Path(tmp) / "system.md"
        system_file.write_text(system, encoding="utf-8")
        # A chosen model runs alone at its own effort (a fallback equal to the model is rejected by the CLI).
        how = ["--model", model, "--effort", effort or "medium"] if model else ["--model", config.VOICE_MODEL, *config.thinking()]
        input_args = ["--input-format", "stream-json", "--verbose"] if images else ["Do the task described in the input."]
        cmd = [config.claude_executable(), "-p", *input_args, *how,
               "--tools", "Read" if read_files else "", *(["--allowedTools", "Read"] if read_files else []),
               "--system-prompt-file", str(system_file), "--json-schema", json.dumps(schema), "--output-format", "stream-json" if images else "json",
               "--strict-mcp-config", "--disable-slash-commands", "--no-session-persistence", "--setting-sources", ""]
        if images:
            # Inline images avoid granting filesystem access to a prompt containing untrusted post text.
            content = [{"type": "text", "text": prompt}]
            for i, jpeg in enumerate(images, 1):
                content.append({"type": "text", "text": f"Preview {i}"})
                content.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                             "data": base64.b64encode(jpeg).decode("ascii")}})
            prompt = json.dumps({"type": "user", "message": {"role": "user", "content": content}}) + "\n"
        started = time.monotonic()
        proc = config.run_claude_cli(cmd, input=prompt, capture_output=True, text=True, encoding="utf-8", cwd=str(cwd or tmp), timeout=900)
    if proc.returncode != 0:
        raise PlannerError(f"claude exited {proc.returncode}: {(proc.stderr or proc.stdout)[-600:]}")
    try:
        if images:
            result = next((event for line in reversed(proc.stdout.splitlines()) if line.strip()
                           and (event := json.loads(line)).get("type") == "result"), {})
        else:
            result = json.loads(proc.stdout)
    except json.JSONDecodeError as e:
        raise PlannerError(f"claude returned non-JSON output: {proc.stdout[-300:]}") from e
    result.setdefault("duration_ms", round((time.monotonic() - started) * 1000))
    usage.record(job_id, step, result)
    answer = result.get("structured_output")
    if result.get("is_error") or not isinstance(answer, dict):
        raise PlannerError(f"claude gave no usable answer: {str(result.get('result'))[:300]}")
    return answer


# ---- planning ---------------------------------------------------------------------------------------------------


def _srt(captions: list[Cue]) -> str:
    return "\n".join(f"{c.start:.2f}-{c.end:.2f} {c.text}" for c in captions)


def apply_corrections(captions: list[Cue], fixes: list[dict[str, str]]) -> list[Cue]:
    """Fix names the transcription misheard. Whole words only, so 'NBS' cannot match inside another word."""
    out = []
    for cue in captions:
        text = cue.text
        for fix in fixes:
            wrong, right = fix.get("wrong", "").strip(), fix.get("right", "").strip()
            if wrong and right:
                text = re.sub(rf"(?<!\w){re.escape(wrong)}(?!\w)", lambda _: right, text, flags=re.I)
        out.append(cue.model_copy(update={"text": text}))
    return out


def tidy(scenes: list[Scene], captions: list[Cue], duration: float) -> list[Scene]:
    """Beats fill the timeline exactly: start on a caption where one is near, no gaps, no slivers, tail at the end."""
    starts = sorted(c.start for c in captions)

    def snap(t: float) -> float:
        near = min(starts, key=lambda s: abs(s - t), default=t)
        return near if abs(near - t) <= 0.8 else t

    ordered = sorted((s for s in scenes if s.start < duration), key=lambda s: s.start)
    if not ordered:
        raise ValueError("the plan has no beats")
    kept: list[tuple[float, Scene]] = []
    for scene in ordered:
        at = 0.0 if not kept else frame(snap(scene.start))
        if kept and at - kept[-1][0] < MIN_BEAT:
            kept[-1] = (kept[-1][0], scene)  # the previous beat was a sliver: this one takes over from its start
            continue
        kept.append((at, scene))
    total = frame(duration + TAIL)
    if len(kept) > 1 and total - kept[-1][0] < MIN_BEAT:
        kept.pop()
    seen: set[str] = set()
    out = []
    for i, (at, scene) in enumerate(kept):
        sid = slug(scene.id) or f"b{i + 1}"
        sid = sid if sid not in seen else f"{sid}-{i + 1}"
        seen.add(sid)
        out.append(scene.model_copy(update={"id": sid, "start": at, "end": kept[i + 1][0] if i + 1 < len(kept) else total}))
    return out


def timeline(job: Job) -> list[Scene]:
    """The scenes that are on, stretched to close the gaps left by any the creator switched off."""
    assert job.plan is not None
    scenes = [s for s in job.plan.scenes if s.approved]
    if not scenes:
        raise ValueError("switch at least one scene on")
    out = []
    for i, scene in enumerate(scenes):
        out.append(scene.model_copy(update={"start": 0.0 if i == 0 else scene.start,
                                            "end": scenes[i + 1].start if i + 1 < len(scenes) else job.plan.scenes[-1].end}))
    return out


def speech_gaps(job: Job) -> list[tuple[float, float]]:
    """Stretches with sound but no captions: transcription services can silently skip seconds of speech."""
    duration = job.video.duration_us / 1e6
    quiet = sorted((max(0.0, a), min(duration, b)) for a, b in tighten.silences(store.job_dir(job.id) / job.video.file))
    gaps, cursor = [], 0.0
    for start, end in [*quiet, (duration, duration)]:  # sound runs from cursor to start
        if start > cursor:
            gaps.append((cursor, start))
        cursor = max(cursor, end)
    for cue in job.captions:
        pieces = []
        for a, b in gaps:
            if cue.end <= a or cue.start >= b:
                pieces.append((a, b))
            else:
                pieces += [p for p in ((a, cue.start), (cue.end, b)) if p[1] > p[0]]
        gaps = pieces
    return [g for g in gaps if g[1] - g[0] >= MISSED_SPEECH]


def gap_note(job: Job) -> str:
    try:
        gaps = speech_gaps(job)
    except (OSError, subprocess.SubprocessError):
        return ""
    if not gaps:
        return ""
    spans = ", ".join(f"{a // 60:.0f}:{a % 60:02.0f}-{b // 60:.0f}:{b % 60:02.0f}" for a, b in gaps[:4])
    return f"The captions may have missed speech at {spans}. Add them in the app or give the script, or those seconds stay uncaptioned."


def plan_job(job: Job, notes: str = "", revise: bool = False) -> tuple[Plan, list[Cue]]:
    duration = job.video.duration_us / 1e6
    parts = [f"Video duration: {duration:.1f}s.", "Captions (seconds):", _srt(job.captions)]
    if job.script.strip():
        parts += ["Creator's script:", job.script.strip()]
    if notes.strip():
        parts.append("Creator's notes: " + notes.strip())
    if revise and job.plan is not None:
        parts += ["This is a REVISION. Current plan:", job.plan.model_dump_json()]
    answer = ask_claude(job.id, "voice plan", plan_system(job.style), "\n\n".join(parts), PLAN_SCHEMA)
    assets = [AssetSlot(slot=slug(a["slot"]), description=a["description"]) for a in answer["assets"] if slug(a["slot"])]
    if job.plan is not None:  # images already uploaded stay attached to their slots
        held = {a.slot: a.file for a in job.plan.assets_needed}
        assets = [a.model_copy(update={"file": held.get(a.slot)}) for a in assets]
    known = {a.slot for a in assets}
    scenes = []
    for beat in answer["beats"]:
        images = [slug(i) for i in beat["images"] if slug(i) in known]
        kind = beat["kind"] if beat["kind"] == "story" or images else "story"
        images = images[:1] if kind == "screen" else images  # one camera, one picture
        scenes.append(Scene(id=beat["id"], start=beat["start"], end=beat["end"], mode="fullframe", template=kind, reason=beat["reason"],
                            data={"title": beat["title"], "brief": beat["brief"], "images": images}))
    scenes = tidy(scenes, job.captions, duration)
    # The explainer uses real photos too. Keep repeat visits to screen evidence intact.
    limit_reuse([s for s in scenes if s.template == "story"])
    assets = photo_requests(scenes, assets)
    used = {i for s in scenes for i in s.data["images"]}
    theme = answer["theme"] if answer["theme"] in THEMES else DEFAULT_THEME
    plan = Plan(story=answer["story"], theme=theme, scenes=scenes, assets_needed=[a for a in assets if a.slot in used])
    return plan, apply_corrections(job.captions, answer["corrections"])


# ---- authoring ---------------------------------------------------------------------------------------------------


def slot_file(job: Job, slot: str) -> Path | None:
    assert job.plan is not None
    entry = next((a for a in job.plan.assets_needed if a.slot == slot), None)
    path = store.job_dir(job.id) / entry.file if entry and entry.file else None
    if path and path.exists():
        return path
    up = fallback_slot(slot)  # a second photo nobody sent: the first one stands in
    return slot_file(job, up) if up else None


def kind_of(job: Job, scene: Scene) -> str:
    """A screen beat whose image never arrived becomes an animated scene instead."""
    images = [slot_file(job, s) for s in scene.data.get("images", [])]
    return "screen" if scene.template == "screen" and images and images[0] else "story"


def _scene_words(job: Job, scene: Scene) -> str:
    cues = [c for c in job.captions if c.end > scene.start and c.start < scene.end]
    return "\n".join(f"{max(0.0, c.start - scene.start):.2f} {c.text}" for c in cues)


def _scene_file(job: Job, scene: Scene) -> Path:
    return store.job_dir(job.id) / "voice" / f"{scene.id}.json"


def _scene_key(job: Job, scene: Scene) -> str:
    assert job.plan is not None
    kind = kind_of(job,scene)
    parts = [kind, job.plan.theme, job.ratios[0], scene.data.get("brief", ""), f"{scene.end - scene.start:.3f}",
             _scene_words(job, scene), _text("screen.md") if kind=="screen" else author_system(job.style)]
    for slot in scene.data.get("images", []):
        path = slot_file(job, slot)
        parts.append(hashlib.sha256(path.read_bytes()).hexdigest() if path else "-")
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()[:20]


def _lint(doc: dict[str, Any]) -> str:
    source = f"{doc.get('css', '')}\n{doc.get('html', '')}\n{doc.get('js', '')}"
    for pattern, label in _BANNED.items():
        if re.search(pattern, source):
            return f"{label} is not allowed in a scene"
    if _CLIP_CLASS.search(source):
        return 'the class name "clip" is reserved by the renderer'
    if re.search(r"<script|https?://(?!www\.w3\.org)", source):
        return "scenes cannot contain <script> tags or external URLs"
    if not str(doc.get("js", "")).strip():
        return "the scene has no animation"
    if re.search(r"""\bKIT\s*\.\s*(push|pop|sparks)\s*\(|\b(scale|zoom|repeat|yoyo)['"]?\s*:|\b(back|bounce|elastic)\.(in|out)""",
                 str(doc.get("js","")), re.I) or re.search(r"@keyframes|\banimation(?:-name)?\s*:", source, re.I):
        return "Hold framing fixed. Use KIT.fade, KIT.mark or a single bar fill. No scaling, loops or overshoot."
    return ""


def _photo_note(doc: dict[str, Any], images: list[str]) -> str:
    """Catch omitted uploads and broken local image paths before paying for a render."""
    markup = f"{doc.get('html', '')}\n{doc.get('css', '')}"
    used = set(re.findall(r"""(?:src\s*=|url\()\s*['"]?(?:\./)?assets/([\w.-]+\.png)\b""", markup, re.I))
    if used - set(images):
        return "Remove unavailable images: " + ", ".join(sorted(used - set(images)))
    if images and not used:
        return "You omitted the supplied pictures. Show a relevant one prominently via <img src=\"assets/SLOT.png\"> unless the image is misleading"
    return ""


def _author_prompt(job: Job, scene: Scene, feedback: str, current: dict[str, Any] | None) -> tuple[str, list[str]]:
    assert job.plan is not None
    w, h = CANVAS[job.ratios[0]]
    length = scene.end - scene.start
    images = []
    for slot in scene.data.get("images", []):
        path = slot_file(job, slot)
        if path:
            with Image.open(path) as im:
                images.append(f"{slot}.png ({im.width}x{im.height})")
    others = [f"{s.id} ({s.start:.0f}-{s.end:.0f}s): {s.data.get('title', '')}" for s in job.plan.scenes]
    parts = [f"Canvas: W={w} H={h}. Scene length: {length:.2f}s (dur).", f"Theme: {job.plan.theme}.",
             "The film: " + job.plan.story, "All beats: " + "; ".join(others),
             *([f"Creator's script (the source for any wording on screen): {job.script.strip()}"] if job.script.strip() else []),
             f"This beat ({scene.id}): " + scene.data.get("brief", ""), "Timed words (seconds from the start of this scene):",
             _scene_words(job, scene) or "(no speech in this beat)"]
    parts.append("Images in the current folder, read each one: " + ", ".join(images) if images else "No images for this beat.")
    if current and feedback:
        parts += ["Current scene:", json.dumps(current, ensure_ascii=False)]
    if feedback:
        parts.append("Fix these: " + feedback)
    return "\n\n".join(parts), [i.split(" ")[0] for i in images]


def _ask_scene(job: Job, scene: Scene, prompt: str, images: list[str]) -> dict[str, Any]:
    screen = kind_of(job, scene) == "screen"
    with tempfile.TemporaryDirectory(prefix="hf-scene-") as tmp:
        work = Path(tmp)
        for name in images:
            source = slot_file(job, Path(name).stem)
            if source:
                shutil.copyfile(source, work / name)
        system = _text("screen.md") if screen else author_system(job.style)
        schema = SCREEN_SCHEMA if screen else STORY_SCHEMA
        return ask_claude(job.id, f"voice {'screen' if screen else 'scene'}", system, prompt, schema, work, bool(images))


def fallback_doc(scene: Scene) -> dict[str, Any]:
    """A plain title card, so one bad scene can never sink the whole video."""
    title = html.escape(str(scene.data.get("title") or ""))
    return {"css": ".t { left: 8%; right: 8%; top: 38%; text-align: center; font-size: 110px; }", "html": f'<div class="grain"></div><div class="abs t head" id="t">{title}</div>',
            "js": 'KIT.mark(tl, "#t", 0.2);', "sounds": [], "fallback": True}


def author(job: Job, scene: Scene, feedback: str = "", error: str = "") -> dict[str, Any]:
    """The scene's content, reused from disk until its brief, length, words, theme or images change."""
    path = _scene_file(job, scene)
    key = _scene_key(job, scene)
    current = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if current and current.get("key") == key and not feedback and not error:
        return current
    note = feedback or error
    prompt, images = _author_prompt(job, scene, note, current if current and current.get("key") == key else None)
    doc = _ask_scene(job, scene, prompt, images)
    if kind_of(job, scene) == "story":
        problem = _lint(doc) or _photo_note(doc, images)
        if problem:  # one retry with the reason, then a plain card rather than a dead job
            prompt, images = _author_prompt(job, scene, f"The scene was rejected: {problem}.", doc)
            doc = _ask_scene(job, scene, prompt, images)
            if _lint(doc):
                doc = fallback_doc(scene)
    doc["key"] = key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return doc


# ---- rendering ---------------------------------------------------------------------------------------------------


def theme_css(name: str, w: int, h: int) -> str:
    t = THEMES.get(name, THEMES[DEFAULT_THEME])
    r, g, b = (int(t["accent"][i:i + 2], 16) for i in (1, 3, 5))
    return (f':root {{ --w: {w}px; --h: {h}px; --bg: {t["bg"]}; --panel: {t["panel"]}; --panel-hi: {t["panel-hi"]}; '
            f'--line: {"rgba(0,0,0,.12)" if name == "paper" else "rgba(255,255,255,.12)"}; --accent: {t["accent"]}; --accent-ink: {t["accent-ink"]}; '
            f'--accent2: {t["accent2"]}; --ink: {t["ink"]}; --muted: {t["muted"]}; --stripe: {t["stripe"]}; --ok: #22c55e; --bad: #ef4444; '
            f'--warn: #f59e0b; --glow: rgba({r},{g},{b},.28); --display: "{t["display"]}"; }}')


def scene_page(doc: dict[str, Any], theme: str, ratio: Ratio, seconds: float, last: bool = False) -> str:
    w, h = CANVAS[ratio]
    # Keep consecutive beats fully visible through the last frame. Only the outro fades.
    finish = ('tl.to("#scene", {opacity:0, duration:0.32, ease:"power2.in"}, dur-0.32);'
              if last else 'tl.to({}, {duration:dur}, 0);')
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width={w}, height={h}" />
  <script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
  <link rel="stylesheet" href="assets/kit.css" />
  <style>{theme_css(theme, w, h)}</style>
  <style>{doc.get("css", "")}</style>
</head>
<body>
  <div id="root" data-composition-id="main" data-start="0" data-duration="{seconds:g}" data-width="{w}" data-height="{h}">
    <div id="scene" class="scene clip" data-start="0" data-duration="{seconds:g}" data-track-index="0">
{doc.get("html", "")}
    </div>
  </div>
  <script src="assets/kit.js"></script>
  <script>
    const W = {w}, H = {h}, dur = {seconds:g};
    const tl = KIT.timeline();
{doc.get("js", "")}
    {finish}
    tl.seek(0);
  </script>
</body>
</html>
"""


def _render_seconds(scene: Scene) -> float:
    """A frame longer than the beat: the clip is trimmed to the beat, so the voice can never drift."""
    return (math.ceil((scene.end - scene.start) * RENDER_FPS) + 2) / RENDER_FPS


def render_story(job: Job, scene: Scene, doc: dict[str, Any], last: bool = False) -> Path:
    seconds = _render_seconds(scene)
    ratio = job.ratios[0]
    page = scene_page(doc, job.plan.theme if job.plan else DEFAULT_THEME, ratio, seconds, last)
    # The author sees slot names, even when an alternate slot falls back to the original file.
    images = {f"{s}.png": p for s in scene.data.get("images", []) if (p := slot_file(job, s))}
    digest = hashlib.sha256(page.encode())
    for part in [KIT_DIR / "kit.css", KIT_DIR / "kit.js"]:
        digest.update(part.read_bytes())
    for name, image in images.items():
        digest.update(name.encode())
        digest.update(image.read_bytes())
    cached = config.RENDER_CACHE / f"voice-{digest.hexdigest()[:20]}.mp4"
    dest = store.job_dir(job.id) / "renders" / f"{scene.id}-{ORIENT[ratio]}.mp4"
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not cached.exists():
        build = store.job_dir(job.id) / "build" / scene.id
        if build.exists():
            shutil.rmtree(build)
        (build / "assets").mkdir(parents=True)
        shutil.copytree(config.TEMPLATES / "_shared" / "fonts", build / "assets" / "fonts")
        for part in (KIT_DIR / "kit.css", KIT_DIR / "kit.js"):
            shutil.copyfile(part, build / "assets" / part.name)
        for name, image in images.items():
            shutil.copyfile(image, build / "assets" / name)
        (build / "index.html").write_text(page, encoding="utf-8")
        (build / "meta.json").write_text(json.dumps({"id": scene.id, "name": scene.id}), encoding="utf-8")
        (build / "hyperframes.json").write_text(json.dumps({"paths": {"assets": "assets"}}), encoding="utf-8")
        variables = build / "variables.json"
        variables.write_text("{}", encoding="utf-8")
        cached.parent.mkdir(parents=True, exist_ok=True)
        raw = cached.with_suffix(".raw.mp4")
        run_hyperframes(build, raw, variables)
        partial = cached.with_suffix(".partial.mp4")
        sfx.finish(raw, [], seconds, partial)
        raw.unlink(missing_ok=True)
        partial.replace(cached)
    shutil.copyfile(cached, dest)
    return dest


def _fit(values: Any, default: list[float]) -> list[float]:
    try:
        crop = [min(1.0, max(0.0, float(v))) for v in values][:4]
    except (TypeError, ValueError):
        return default
    good = len(crop) == 4 and crop[2] - crop[0] >= 0.2 and crop[3] - crop[1] >= 0.2
    return crop if good else default


def screen_still(job: Job, scene: Scene, doc: dict[str, Any]) -> tuple[Path, dict[str, float]]:
    """The cropped screenshot placed on a canvas-sized still. Near the canvas shape it fills the frame; otherwise it
    sits whole on the theme's ground. Returns the file and where the crop landed, for mapping image points."""
    assert job.plan is not None
    w, h = CANVAS[job.ratios[0]]
    source = slot_file(job, scene.data["images"][0])
    assert source is not None
    crop = _fit(doc.get("crop"), [0.0, 0.0, 1.0, 1.0])
    with Image.open(source) as opened:
        im = opened.convert("RGB")
    l, t, r, b = crop[0] * im.width, crop[1] * im.height, crop[2] * im.width, crop[3] * im.height
    cw, ch = r - l, b - t
    aspect = (cw / ch) / (w / h)
    scale = max(w / cw, h / ch) if 0.88 <= aspect <= 1.14 else min(w / cw, h / ch)
    dw, dh = cw * scale, ch * scale
    place = {"x": (w - dw) / 2, "y": (h - dh) / 2, "w": dw, "h": dh, "crop": crop}  # type: ignore[dict-item]
    canvas = Image.new("RGB", (w, h), THEMES.get(job.plan.theme, THEMES[DEFAULT_THEME])["bg"])
    canvas.paste(im.crop((round(l), round(t), round(r), round(b))).resize((round(dw), round(dh)), Image.LANCZOS), (round(place["x"]), round(place["y"])))
    dest = store.job_dir(job.id) / "voice" / f"still-{scene.id}.png"
    dest.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(dest)
    return dest, place


def ring_file(job: Job) -> Path:
    assert job.plan is not None
    dest = store.job_dir(job.id) / "voice" / "ring.png"
    color = THEMES.get(job.plan.theme, THEMES[DEFAULT_THEME])["accent"]
    im = Image.new("RGBA", (420, 420), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.ellipse((14, 14, 406, 406), outline=(0, 0, 0, 120), width=26)
    draw.ellipse((18, 18, 402, 402), outline=color, width=16)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest)
    return dest


def clean_callout(text: str) -> str:
    return " ".join(_ARROWS.sub(" ", str(text)).split())


def _point(place: dict[str, Any], w: int, h: int, x: float, y: float) -> tuple[float,float]:
    """Map the original screenshot directly into the single, fixed visible crop."""
    l, t, r, b = place["crop"]
    return ((place["x"] + (x-l)/(r-l)*place["w"])/w,
            (place["y"] + (y-t)/(b-t)*place["h"])/h)


def ring_position(doc, place, w, h):
    ring = doc.get("ring") or {}
    if not ring.get("show"):
        return None
    x, y = float(ring.get("x", .5)), float(ring.get("y", .5))
    l, t, r, b = place["crop"]
    u, v = _point(place, w, h, x, y)
    if l <= x <= r and t <= y <= b and 0 <= u <= 1 and 0 <= v <= 1:
        return u, v
    return None


def build(job: Job, ratio: Ratio) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Path], list[str]]:
    """Returns (project, sources, {bundle_path: local_file}, warnings), same as export.build."""
    from .media import probe, sha256

    assert job.plan is not None
    jdir = store.job_dir(job.id)
    w, h = CANVAS[ratio]
    theme = THEMES.get(job.plan.theme, THEMES[DEFAULT_THEME])
    files: dict[str, Path] = {}
    sources: list[dict[str, Any]] = []
    warnings: list[str] = []

    def add(source_id: str, local: Path) -> str:
        path = f"media/{source_id}{local.suffix}"
        if path not in files:
            files[path] = local
            sources.append(source_record(source_id, probe(local), path, sha256(local)))
        return source_id

    scenes = timeline(job)
    clips: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    titles: list[dict[str, Any]] = []
    cues: list[tuple[float, str, float]] = []
    for scene in scenes:
        start, length = us(scene.start), us(scene.end) - us(scene.start)
        doc = json.loads(_scene_file(job, scene).read_text(encoding="utf-8"))
        screen = kind_of(job, scene) == "screen"
        cues.extend(voice_sound.scene_cues(scene, doc, job.captions, screen))
        if doc.get("note"):
            warnings.append(f"{scene.id}: {doc['note']}")
        if not screen:
            sid = add(f"gfx-{scene.id}", jdir / "renders" / f"{scene.id}-{ORIENT[ratio]}.mp4")
            clips.append({"id": f"v-{scene.id}", "sourceId": sid, "inUs": 0, "outUs": length, "muted": True})
            continue
        still, place = screen_still(job, scene, doc)
        clips.append({"id": f"v-{scene.id}", "sourceId": add(f"shot-{scene.id}", still), "inUs": 0, "outUs": length, "muted": True})
        ring = doc.get("ring") or {}
        point = ring_position(doc,place,w,h)
        if point:
            at, end = start + max(0,us(float(ring.get("at", 0)))), min(start + length, start + us(float(ring.get("end", 0))))
            if end - at >= MIN_CLIP_US:
                rx, ry = point
                images.append({"id": f"ring-{scene.id}", "sourceId": add("ring", ring_file(job)), "startUs": at, "endUs": end,
                               "x": round(rx, 4), "y": round(ry, 4), "width": 0.075 if w > h else 0.16, "muted": True,
                               "entrance": {"preset": "fade", "durationUs": 150_000},
                               "exit": {"preset": "fade", "durationUs": 200_000}})
        for n, call in enumerate(doc.get("callouts") or []):
            text = clean_callout(call.get("text", ""))
            at, end = start + max(0,us(float(call.get("at", 0)))), min(start + length, start + us(float(call.get("end", 0))))
            if text and end - at >= 300_000:
                titles.append({"id": f"say-{scene.id}-{n}", "text": text, "startUs": at, "endUs": end, "x": 0.5,
                               "y": round(min(0.8, max(0.08, float(call.get("y", 0.12)))), 4), "size": 40.0, "font": "barlow_condensed", "bold": True,
                               "color": theme["accent-ink"], "wrapWidth": 0.86, "capitalize": True,
                               "decoration": {"background": theme["accent"], "backgroundOpacity": 1.0, "padding": 12.0, "cornerRadius": 6.0,
                                              "strokeColor": "#000000", "strokeWidth": 0.0},
                               "entrance": {"preset": "fade", "durationUs": 150_000}, "exit": {"preset": "fade", "durationUs": 150_000}})
    # Cut on the voice. Story and screenshot joins share the same stable framing.
    project_len = sum(c["outUs"] - c["inUs"] for c in clips)
    # Reserve a gap below the graphic even when a portrait caption wraps to two lines.
    from .export import caption_style
    style = caption_style(None)
    style.update(size=26 if h>w else 32, y=.91, wrapWidth=.86)
    if job.style == "stat-story":
        style["font"] = "anton"
    captions = _caption_titles(job, project_len, [], MAX_TITLES - len(titles), h>w, style)
    for cue in captions:
        cue["entrance"] = {"preset":"none"}
        cue["wordStyle"] = {"pattern": "alternating", "secondaryColor": theme["accent"].upper()}
    spans = [(x["startUs"], x["endUs"]) for x in images + titles]
    captions = _fit_captions(captions, spans)
    if len(captions) < len(job.captions):
        warnings.append(f"{len(job.captions) - len(captions)} captions left out to stay within the app's text limit")
    voice = add("voice", jdir / job.video.file)
    voice_len = next(s["durationUs"] for s in sources if s["id"] == voice)
    cues = voice_sound.select(cues)
    relative_gain = voice_sound.narration_gain(jdir / job.video.file)
    bed = add("sfx-bed", sfx.bed(cues, project_len / 1e6 + 0.25, jdir / "voice" / "sfx-bed.wav"))
    pulse = add("music", sfx.pulse(project_len / 1e6 + 0.25, jdir / "voice" / "pulse.wav"))
    music = [{"id": "voice", "sourceId": voice, "inUs": 0, "startUs": 0, "endUs": min(project_len, voice_len), "volume": 1.0},
             {"id": "sfx", "sourceId": bed, "inUs": 0, "startUs": 0, "endUs": project_len, "volume": SFX_VOLUME*relative_gain},
             {"id": "music", "sourceId": pulse, "inUs": 0, "startUs": 0, "endUs": project_len, "volume": PULSE_VOLUME*relative_gain}]
    _fit_still_durations(clips, sources)
    project = {"format": "cutagent-native", "version": 15, "clips": clips, "titles": _pack_titles(titles + captions), "music": music, "images": images,
               "output": {"width": w, "height": h, "fps": RENDER_FPS, "cover": True, "ratio": ratio, "background": "#000000"}, "muted": False}
    return project, sources, files, warnings


# ---- self-review -------------------------------------------------------------------------------------------------


def _frame_of_screen(job: Job, scene: Scene, doc: dict[str, Any], at: float) -> Image.Image:
    """Match the fixed screen crop and the annotations that are visible at this time."""
    w, h = CANVAS[job.ratios[0]]
    still, place = screen_still(job, scene, doc)
    with Image.open(still) as im:
        shot = im.convert("RGB")
    draw = ImageDraw.Draw(shot)
    font = _font(40)
    ring = doc.get("ring") or {}
    point = ring_position(doc,place,w,h)
    if point and ring.get("at",0)<=at<ring.get("end",0):
        rx, ry = point
        r = (0.0375 if w > h else 0.08) * w
        draw.ellipse((rx * w - r, ry * h - r, rx * w + r, ry * h + r), outline=(255, 255, 0), width=6)
    for call in doc.get("callouts") or []:
        if not call.get("at",0)<=at<call.get("end",0):
            continue
        y, text = float(call.get("y", 0.12)) * h, clean_callout(call.get("text", "")).upper()[:60]
        width = font.getlength(text) + 36
        draw.rectangle(((w - width) / 2, y - 34, (w + width) / 2, y + 34), fill=(255, 208, 0))
        draw.text((w / 2, y), text, fill=(0, 0, 0), font=font, anchor="mm")
    return shot


def story_frames(path: Path, length: float, last: bool):
    """Look twice a second locally. Send three anchors and at most one unusually sparse frame."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        if not fps or fps <= 0:
            raise TemplateError(f"Cannot inspect {path.name}")
        end = max(0, length - (.35 if last else .08))
        anchors = {round(t*fps) for t in (min(.25, length*.1), length*.55, end)}
        samples = anchors | set(range(round(fps*.25), round(fps*end), max(1,round(fps/2))))
        selected, sparse = {}, None
        i = -1
        for index in sorted(samples):
            while i < index:
                if not cap.grab():
                    raise TemplateError(f"Incomplete render for {path.name}")
                i += 1
            ok, raw = cap.retrieve()
            if not ok:
                raise TemplateError(f"Unreadable frame in {path.name}")
            h,w = raw.shape[:2]
            thumb = cv2.resize(raw,(520,round(520*h/w)),interpolation=cv2.INTER_AREA)
            # Contrast is a shortlist signal, never a verdict on a minimalist design.
            grey = cv2.cvtColor(thumb,cv2.COLOR_BGR2GRAY)
            score = float(grey[:round(.84*len(grey))].std())
            if index in anchors:
                selected[index] = (score,thumb)
            elif min(abs(index-a) for a in anchors) > .3*fps and (sparse is None or score<sparse[0]):
                sparse = score,index,thumb
        if sparse and sparse[0] < .62*max(s for s,_ in selected.values()):
            selected[sparse[1]] = sparse[0],sparse[2]
        return [(i/fps,Image.fromarray(cv2.cvtColor(thumb,cv2.COLOR_BGR2RGB))) for i,(_,thumb) in sorted(selected.items())]
    finally:
        cap.release()


def review(job: Job) -> dict[str, Any]:
    """Claude looks at frames of every scene and lists what is broken."""
    assert job.plan is not None
    ratio = job.ratios[0]
    tiles: list[tuple[Image.Image, str]] = []
    with tempfile.TemporaryDirectory(prefix="hf-voice-review-") as tmp:
        work = Path(tmp)
        scenes = timeline(job)
        for scene in scenes:
            doc = json.loads(_scene_file(job, scene).read_text(encoding="utf-8"))
            length = scene.end - scene.start
            if kind_of(job, scene) == "screen":
                marks = [doc.get("ring") or {}, *(doc.get("callouts") or [])]
                samples = {(m["at"]+min(length,m["end"]))/2 for m in marks
                           if 0<=m.get("at",-1)<min(length,m.get("end",0)) and m.get("show",True)}
                for at in sorted(samples)[:3] or [length/2]:
                    frame = _frame_of_screen(job, scene, doc, at)
                    frame.thumbnail((520,1040))
                    tiles.append((frame, f"{scene.id} {at:.1f}s screen"))
                continue
            path = store.job_dir(job.id) / "renders" / f"{scene.id}-{ORIENT[ratio]}.mp4"
            for at, frame in story_frames(path,length,scene is scenes[-1]):
                tiles.append((frame, f"{scene.id} {at:.1f}s"))
        for n in range(0, len(tiles), 9):
            _sheet(tiles[n:n + 9], work / f"frames-{n // 9 + 1}.png", cols=3, tile_w=520)
        beats = [{"id": s.id, "kind": s.template, "start": s.start, "end": s.end, "brief": s.data.get("brief")} for s in job.plan.scenes]
        sheets = ", ".join(sorted(p.name for p in work.glob("frames-*.png")))  # Claude can read files but not list them
        prompt = "\n\n".join([REVIEW_BRIEF, f"Image files to read: {sheets}", "The beats:", json.dumps(beats, ensure_ascii=False),
                               "What is said (seconds):", _srt(job.captions)])
        found = ask_claude(job.id, "voice review", _text("lessons.md"), prompt, REVIEW_SCHEMA, work, True)
        return {**found, "sample_count":len(tiles)}


def scene_results(job: Job) -> list[RenderResult]:
    ratio = job.ratios[0]
    results = []
    for scene in timeline(job):
        story = kind_of(job, scene) == "story"
        rel = f"renders/{scene.id}-{ORIENT[ratio]}.mp4"
        results.append(RenderResult(scene_id=scene.id, ratio=ratio, status="ok", file=rel if story else None))
    return results


def make_scene(job: Job, scene: Scene, last: bool, feedback: str = "") -> None:
    """Write (or fix) one scene and render it; a render failure gets one rewrite, then a plain card."""
    doc = author(job, scene, feedback)
    if kind_of(job, scene) == "screen":
        return
    try:
        render_story(job, scene, doc, last)
    except (TemplateError, OSError, subprocess.SubprocessError) as e:
        doc = author(job, scene, error=f"The scene failed to render: {str(e)[-500:]}")
        try:
            render_story(job, scene, doc, last)
        except (TemplateError, OSError, subprocess.SubprocessError):
            plain = {**fallback_doc(scene), "key": doc.get("key")}
            _scene_file(job, scene).write_text(json.dumps(plain, ensure_ascii=False, indent=1), encoding="utf-8")
            render_story(job, scene, plain, last)


def produce(job_id: str, review_rounds: int = 1) -> None:
    """Author, render, self-review and fix, then export. Progress shows up as job.renders in the app."""
    job = store.load(job_id)
    if job.plan is None:
        raise ValueError("job has no plan")
    scenes = timeline(job)
    done: list[RenderResult] = []
    for i, scene in enumerate(scenes):
        make_scene(job, scene, i == len(scenes) - 1)
        done.append(RenderResult(scene_id=scene.id, ratio=job.ratios[0], status="ok"))
        job = store.load(job_id)
        job.renders = done
        store.save(job)
    found: dict[str, Any] = {}
    for n in range(review_rounds):
        found = review(job)
        found["round"] = n + 1
        issues = found.get("edit_issues") or []
        for scene in scenes:
            mine = [f"{i['problem']} -> {i['fix']}" for i in issues if i.get("scene_id") == scene.id]
            if mine:
                make_scene(job, scene, scene is scenes[-1], "; ".join(mine))
        if issues:
            found["round"] = n + 2
    from .export import export_bundle

    ratio = job.ratios[0]
    rel, warnings = export_bundle(job, ratio)
    job = store.load(job_id)
    job.renders, job.exports, job.status = scene_results(job), {ratio: rel}, "rendered"
    job.error = "; ".join(warnings)[-1000:]
    job.review = found or None
    store.save(job)


def prepare(job: Job) -> Job:
    """The voice at the loudness the phone and YouTube expect (once per job)."""
    if job.video.file == VOICE_FILE:
        return job
    jdir = store.job_dir(job.id)
    dest = jdir / VOICE_FILE
    subprocess.run([config.tool("ffmpeg"), "-v", "error", "-y", "-i", str(jdir / job.video.file), "-vn",
                    "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(dest)], check=True)
    job = store.load(job.id)
    job.video = media.probe(dest)
    return store.save(job)
