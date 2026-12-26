"""Plan + renders -> CutAgent native v15 bundle (project.json, sources.json, media/) as a zip.

Timeline model: the creator's voice is one music item spanning the whole edit; the main track
alternates muted face segments (source time == timeline time) with full-frame graphics, so
every cut keeps lip-sync. Overlay scenes become images[]/titles[] above the main track.
"""

import json
import re
import subprocess
import zipfile
from pathlib import Path
from typing import Any
from collections.abc import Callable

from . import config, creator, decor, direction, features, halfscreen, layout, native, presenter, qa, sfx, speech
from .media import probe, sha256
from .models import CANVAS, ORIENT, Job, MediaInfo, Ratio, Scene, now
from .render import cutout_file, photo_file
from .store import job_dir

MIN_CLIP_US = 50_000
OUTPUT_FPS = 30
FRAME_US = 33_334
SOUND_GAP_US = 1_800_000  # at most one sound effect in this span: they support the voice, not compete with it
VIDEO_ID = "video-src"
SILENT_ID = "video-src-silent"
# Joins are the edit's punctuation: a zoom punch into a graphic, a flash into a reveal, whips out of it. They run half a
# duration each side of the cut, so nothing overlaps and timing never moves.
PUNCH_IN = "zoom_punch"
PUNCH_US = 420_000
# Whips all travel one way (the edit's "current"): alternating directions reads as ping-pong, not progress. The
# film uses three join types and repeats them; repetition is the style, variety for its own sake reads as noise.
WHIPS = ("whip_left",)
WHIP_US = 360_000
GLITCH = "glitch_cut"
GLITCH_US = 300_000
GLITCH_EVERY = 0  # 0 = off. N > 0 makes every Nth graphic-to-graphic join a glitch cut instead of a whip
FLASH = "flash_zoom"
FLASH_US = 400_000
FLASH_IN = {"photo-full", "news-cards", "photo-frames"}  # reveals that open on a white flash
# Jump zooms on the talking head: wide and tight framings alternate at caption boundaries.
TIGHT_SCALE = 1.1  # a gentle punch-in; bigger jumps read as rough cuts
JUMP_EVERY_US = 2_800_000
MIN_FACE_PIECE_US = 900_000
MAX_LAYERS = 8  # app validator: simultaneous image + text layers
MAX_IMAGES = 64  # total overlay items, including video
MAX_VIDEO_OVERLAYS = 32
MAX_TITLES = 200
QUIET_OPENING_US = 3_500_000  # no sound effects in the first 3.5 s
STILL_US = 600_000_000  # placeholder while building; _fit_still_durations sets the real length
STILL_MIN_US = 5_000_000  # what CutAgent itself gives an imported photo
MAX_MUSIC = 8  # app validator: independent audio items per project
MAX_CAPTION_TITLES = 180  # app validator allows 200 titles in total


class ExportError(RuntimeError):
    pass


def us(seconds: float) -> int:
    return round(seconds * 1_000_000)


def source_record(source_id: str, info: MediaInfo, bundle_path: str, digest: str) -> dict[str, Any]:
    return {
        "id": source_id,
        "path": bundle_path,
        "name": info.file,
        "mime": info.mime,
        "durationUs": info.duration_us,
        "width": info.width,
        "height": info.height,
        "hasAudio": info.has_audio,
        "digest": digest,
        "rotationDegrees": info.rotation,
        "metadataVersion": 2,
    }


def _display_aspect(info: MediaInfo) -> float:
    w, h = (info.height, info.width) if info.rotation % 180 else (info.width, info.height)
    return w / h if h else 1.0


def _face_clip(cid: str, start: int, pieces: list[tuple[int, int, bool]], still: bool = False) -> dict[str, Any]:
    """A face stretch as ONE clip whose framing jumps by keyframe. Separate clips look the same but make the phone
    restart the video decoder at every jump, and the preview freezes on each one."""
    end = pieces[-1][1]
    clip: dict[str, Any] = {"id": cid, "sourceId": VIDEO_ID, "inUs": start, "outUs": end, "muted": True}
    keys: list[dict[str, Any]] = []
    for s, e, tight in pieces:
        # Punch-in: closer framing on a sentence boundary. Otherwise a slow push keeps long stretches alive.
        first, last = (TIGHT_SCALE, TIGHT_SCALE + 0.03) if tight else (1.0, 1.06 if e - s >= 2_000_000 else 1.0)
        at, until = s - start, (e - start) - (0 if e == end else FRAME_US)
        keys += [{"timeUs": at, "scale": first, "easing": "ease_in_out"}, {"timeUs": until, "scale": last, "easing": "hold"}]
    if any(k["scale"] != 1.0 for k in keys) and not still:  # still: graphics sit on him, the shot must not move
        clip["keys"] = keys
    return clip


def _face_pieces(a: int, b: int, punches: list[tuple[int, int]], beats: list[int],
                 cuts: list[int] = ()) -> list[tuple[int, int, bool | None]]:
    """Split a face stretch into (start, end, tight); tight=None means 'alternate with the previous shot'.
    Punch spans (headline overlays) are always tight; long stretches cut at caption starts about every 3 s.
    Every point where pauses or retakes were cut out changes framing, so the splice reads as a deliberate jump cut."""
    hard = {c for c in cuts if a < c < b}
    marks = sorted({p for s, e in punches for p in (s, e) if a < p < b} | hard)
    bounds = [a, *marks, b]
    pieces: list[tuple[int, int, bool | None]] = []
    for s, e in zip(bounds, bounds[1:]):
        if any(ps <= s and e <= pe for ps, pe in punches):
            pieces.append((s, e, True))
            continue
        cur = s
        for t in beats:
            if t - cur >= JUMP_EVERY_US and e - t >= 2_000_000:
                pieces.append((cur, t, None))
                cur = t
        pieces.append((cur, e, None))
    merged: list[tuple[int, int, bool | None]] = []
    for piece in pieces:  # no flicker: fold slivers into a neighbour (never into a punch, never across a cut)
        if merged and piece[0] not in hard and piece[1] - piece[0] < MIN_FACE_PIECE_US and merged[-1][2] is not True:
            merged[-1] = (merged[-1][0], piece[1], merged[-1][2])
        elif merged and piece[0] not in hard and merged[-1][1] - merged[-1][0] < MIN_FACE_PIECE_US and piece[2] is not True:
            merged[-1] = (merged[-1][0], piece[1], merged[-1][2])
        else:
            merged.append(piece)
    while len(merged) > 1 and merged[-1][0] not in hard and merged[-1][1] - merged[-1][0] < MIN_FACE_PIECE_US:  # tail sliver
        tail = merged.pop()
        merged[-1] = (merged[-1][0], tail[1], merged[-1][2])
    return merged


# Small decorations drawn as cached still textures instead of video streams. CutAgent gives every animated
# image layer its own full-length decoder stream; a dozen of them exhausts phone GPU memory (black preview,
# export crash). Static layers at the top of the stack become cheap textures, but share the overlay shader's
# 15-slot budget with text, so they are capped. Order = priority when the budget runs short.
STATIC_DECOR = ("dc-lt-", "dc-burst-", "dc-ar-", "dc-mk-")
OVERLAY_SLOTS = 15
_ANIMATION_KEYS = ("keys", "entrance", "exit", "effects", "mask", "frame", "pointEffects")


def _title_groups(titles: list[dict[str, Any]]) -> int:
    groups, batch = 0, []
    for t in titles:  # same rule as the app: a new batch whenever a title overlaps the current one
        if any(b["startUs"] < t["endUs"] and t["startUs"] < b["endUs"] for b in batch):
            groups, batch = groups + 1, []
        batch.append(t)
    return groups + (1 if batch else 0)


def _lighten(images: list[dict[str, Any]], title_groups: int, warnings: list[str]) -> list[dict[str, Any]]:
    decor = sorted((i for i in images if i["id"].startswith(STATIC_DECOR)),
                   key=lambda i: next(n for n, p in enumerate(STATIC_DECOR) if i["id"].startswith(p)))
    room = max(0, OVERLAY_SLOTS - 1 - title_groups)
    keep, dropped = decor[:room], decor[room:]
    if dropped:
        warnings.append(f"{len(dropped)} decorations left out to stay within the phone's overlay limit")
    still = [{k: v for k, v in i.items() if k not in _ANIMATION_KEYS} for i in keep]
    return [i for i in images if not i["id"].startswith(STATIC_DECOR)] + still


def _fit_still_durations(clips: list[dict[str, Any]], sources: list[dict[str, Any]]) -> None:
    """Give each still image the length it is actually used for (at least the app's own 5 s for photos).
    The app hands this duration to Media3, which generates that much silent audio for a still on the main
    track. A huge value (minutes) puts the audio far ahead of the video and the export stalls."""
    longest: dict[str, int] = {}
    for c in clips:
        if c.get("sourceId"):
            longest[c["sourceId"]] = max(longest.get(c["sourceId"], 0), c["outUs"])
    for s in sources:
        if s["mime"].startswith("image/"):
            s["durationUs"] = max(STILL_MIN_US, longest.get(s["id"], 0))


def _main_subject(im: Any) -> Any:
    """Only the biggest shape of a cut-out. A collage or a second person in the photo otherwise floats beside the
    player as a torn fragment."""
    import cv2
    import numpy as np

    rgba = np.array(im)
    solid = (rgba[:, :, 3] > 24).astype(np.uint8)
    joined = cv2.morphologyEx(solid, cv2.MORPH_CLOSE, np.ones((9, 9), np.uint8))  # a bat held clear of the body stays on
    count, labels, stats, _ = cv2.connectedComponentsWithStats(joined, connectivity=8)
    if count <= 2:
        return im
    biggest = 1 + int(np.argmax(stats[1:, cv2.CC_STAT_AREA]))
    rgba[labels != biggest, 3] = 0
    from PIL import Image

    return Image.fromarray(rgba)


def _silent_copy(video: Path, dest: Path) -> Path:
    """The creator's video without its audio track (stream copy, no re-encode), cached next to the exports."""
    if not dest.exists() or dest.stat().st_mtime < video.stat().st_mtime:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_suffix(".tmp.mp4")
        subprocess.run([config.tool("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-map", "0:v:0", "-c", "copy",
                        "-an", "-movflags", "+faststart", str(tmp)], check=True)
        tmp.replace(dest)
    return dest


def _pack_titles(titles: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Order text so the app batches it into the fewest GPU overlays (its overlay shader takes at most 15).
    Each title goes to the lowest group above every earlier title it overlaps; groups are then written one
    after another. Overlapping titles keep their paint order, and the app's batching (which starts a new
    batch only when a title overlaps the current one) ends up with one batch per group."""
    groups: list[list[dict[str, Any]]] = []
    placed: list[tuple[dict[str, Any], int]] = []
    for t in titles:
        g = 1 + max((gi for o, gi in placed if o["startUs"] < t["endUs"] and t["startUs"] < o["endUs"]), default=-1)
        while len(groups) <= g:
            groups.append([])
        groups[g].append(t)
        placed.append((t, g))
    return [t for group in groups for t in group]


def _max_active(spans: list[tuple[int, int]]) -> int:
    active = peak = 0
    for _, delta in sorted([(s, 1) for s, _ in spans] + [(e, -1) for _, e in spans]):
        active += delta
        peak = max(peak, active)
    return peak


TOP_SAFE = 0.05
GAP = 0.012  # air between two blocks of text
FACE_MARGIN = 0.025
JUMP_ZOOM = 1.1  # face clips punch in this far, so the face can grow by it


def _title_box(t: dict[str, Any], canvas: tuple[int, int]) -> tuple[float, float, float, float]:
    """Where a title's ink and plate sit, as canvas fractions: the app's own wrapping, measured with the real font."""
    w, h = canvas
    base_w = 720 * w / h
    size = float(t.get("size", 42.0)) * float(t.get("scale", 1.0))
    deco = t.get("decoration") or {}
    pad = 6 * 720 / h + float(deco.get("padding", 0.0)) + float(deco.get("strokeWidth", 0.0))
    wrap = max(1.0, float(t.get("wrapWidth") or 0.85) * base_w - 2 * pad)
    font = str(t.get("font", "system"))
    lines = native._wrap(str(t.get("text", "")), size, font, wrap) or [""]
    width = min(max(native._text_px(line, size, font) for line in lines), wrap) + 2 * pad
    height = len(lines) * size * 1.25 + 2 * pad
    bw, bh = width / base_w, height / 720
    x, y = float(t.get("x", 0.5)), float(t.get("y", 0.5))
    return (x - bw / 2, y - bh / 2, x + bw / 2, y + bh / 2)


def _hits(a: tuple[float, ...], b: tuple[float, ...], gap: float = 0.0) -> bool:
    return a[0] < b[2] + gap and b[0] < a[2] + gap and a[1] < b[3] + gap and b[1] < a[3] + gap


def _meets(a: dict[str, Any], b: dict[str, Any]) -> bool:
    return a["startUs"] < b["endUs"] and b["startUs"] < a["endUs"]


def photo_subject(photo: Path) -> tuple[float, float, float, float] | None:
    """Where the person in a photo is (photo fractions), to keep the speaking circle off them: the face when one is
    found, else the upper third of the background-removed subject (helmets and side-on faces escape the detector)."""
    found = layout.face_on_still(photo)
    if found:
        return found
    try:
        from PIL import Image

        with Image.open(cutout_file(photo)) as im:
            if im.mode != "RGBA":
                return None
            box = im.getchannel("A").point(lambda a: 255 if a > 64 else 0).getbbox()
            if not box:
                return None
            w, h = im.size
            x0, y0, x1, y1 = box
            return (x0 / w, y0 / h, x1 / w, (y0 + (y1 - y0) / 3) / h)
    except Exception:  # noqa: BLE001 - placement is a nicety; the circle then goes top-right
        return None


def _windows(images: list[dict[str, Any]], canvas: tuple[int, int]) -> list[tuple[int, int, tuple[float, ...]]]:
    """(start, end, canvas box) of each speaking circle: the creator's face is in there, so text keeps out."""
    w, h = canvas
    out = []
    for i in images:
        m = i.get("mask") or {}
        if i["id"].startswith("ph-") and m.get("shape") == "circle":
            r = m["size"] * min(w, h) / 2
            out.append((i["startUs"], i["endUs"], (m["x"] - r / w, m["y"] - r / h, m["x"] + r / w, m["y"] + r / h)))
    return out


def _keep_off(group: list[dict[str, Any]], f: tuple[float, ...], box: Callable, fit: Callable, key: str,
              warnings: list[str], images: list[dict[str, Any]] = ()) -> None:
    """Moves (and if need be shrinks) one scene's text off the box `f`: the creator's face or speaking circle."""
    last = 1.0
    top = box(group)[1]
    home = {id(t): float(t["y"]) for t in group}
    for shrink in (1.0, 0.85, 0.72, 0.6):  # no room as it is: smaller type, never type on the face
        if shrink < 1.0:
            top = box(group)[1]
            for t in group:  # smaller lines, closer together: the block shrinks towards its top
                t["scale"] = round(float(t.get("scale", 1.0)) * shrink / last, 4)
                was = float(t["y"])
                t["y"] = round(top + (was - top) * shrink / last, 4)
                if t["id"].startswith("hl-"):  # the highlight's marker stroke stays under its word
                    for i in images:
                        if i["id"] == f"dc-mk-{key}":
                            i["y"] = round(i["y"] + t["y"] - was, 4)
        last = shrink
        b = box(group)
        if not _hits(b, f) or fit(key, b, [f[1] - b[3], f[3] - b[1]], [f[0] - b[2], f[2] - b[0]]):
            return
    for t in group:
        t["scale"] = round(float(t.get("scale", 1.0)) / last, 4)
        t["y"] = home[id(t)]
    warnings.append(f"{key}: text could not be moved off the creator's face")


def _declutter(titles: list[dict[str, Any]], images: list[dict[str, Any]], face_spans: list[tuple[int, int]],
               face: Callable[[int, int], Any], canvas: tuple[int, int], caption_band: tuple[float, float] | None,
               warnings: list[str], quiet: list[tuple[int, int]] = ()) -> None:
    """Moves a scene's text so it never sits on the creator's face or on another scene's text, keeping each scene's
    lines together. Text inside a scene that collides is stacked first. The app draws exactly these positions."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for t in titles:
        if t["id"].startswith(("bt-", "bl-", "sg-")):  # boards and the half-screen stage are laid out by their modules
            continue
        parts = t["id"].split("-")
        groups.setdefault(parts[1] if len(parts) > 1 else t["id"], []).append(t)
    floor = (caption_band[0] if caption_band else 0.97) - GAP

    def box(group: list[dict[str, Any]]) -> tuple[float, float, float, float]:
        boxes = [_title_box(t, canvas) for t in group]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))

    def move(key: str, dx: float, dy: float) -> None:
        for t in groups[key]:
            t["x"], t["y"] = round(t["x"] + dx, 4), round(t["y"] + dy, 4)
        for i in images:  # a strap's plate and a highlight's marker stroke travel with their words
            if i["id"].startswith(("dc-lt-", "dc-mk-")) and i["id"].split("-", 2)[2] == key:
                i["x"], i["y"] = round(i["x"] + dx, 4), round(i["y"] + dy, 4)

    def lowest(key: str) -> float:
        """Captions step aside while big text is on (quiet spans): that text may use their band too."""
        a, z = min(t["startUs"] for t in groups[key]), max(t["endUs"] for t in groups[key])
        return 0.95 if any(q0 <= a and z <= q1 for q0, q1 in quiet) else floor

    def fit(key: str, b: tuple[float, ...], dy_options: list[float], dx_options: list[float] = ()) -> bool:
        for dy in sorted(dy_options, key=abs):
            if b[1] + dy >= TOP_SAFE and b[3] + dy <= lowest(key):
                move(key, 0.0, dy)
                return True
        for dx in sorted(dx_options, key=abs):
            if b[0] + dx >= 0.02 and b[2] + dx <= 0.98:
                move(key, dx, 0.0)
                return True
        return False

    for key, group in groups.items():  # lines of one scene that land on each other: stack them
        ordered = sorted(group, key=lambda t: t["y"])
        for upper, lower in zip(ordered, ordered[1:]):
            a, b = _title_box(upper, canvas), _title_box(lower, canvas)
            if _meets(upper, lower) and _hits(a, b):
                lower["y"] = round(lower["y"] + (a[3] - b[1]) + GAP, 4)

    windows = _windows(images, canvas)
    for key, group in groups.items():  # off the face, and off the speaking circle
        start, end = min(t["startUs"] for t in group), max(t["endUs"] for t in group)
        keep_out = [(b[0] - GAP, b[1] - GAP, b[2] + GAP, b[3] + GAP) for a, z, b in windows if a < end and start < z]
        f = face(start, end) if any(a < end and start < b for a, b in face_spans) else None
        if f:
            cx, cy = (f[0] + f[2]) / 2, (f[1] + f[3]) / 2
            f = tuple(c + (v - c) * JUMP_ZOOM for v, c in zip(f, (cx, cy, cx, cy)))
            keep_out.insert(0, (f[0] - FACE_MARGIN, f[1] - FACE_MARGIN, f[2] + FACE_MARGIN, f[3] + FACE_MARGIN))
        for f in keep_out:
            _keep_off(group, f, box, fit, key, warnings, images)

    keys = sorted(groups, key=lambda k: min(t["startUs"] for t in groups[k]))
    for i, later in enumerate(keys):  # off each other
        for earlier in keys[:i]:
            if not any(_meets(a, b) for a in groups[earlier] for b in groups[later]):
                continue
            a, b = box(groups[earlier]), box(groups[later])
            if _hits(a, b, GAP) and not fit(later, b, [a[3] + GAP - b[1], a[1] - GAP - b[3]]):
                warnings.append(f"{later}: text overlaps {earlier} and there is no room to move it")


def _fit_overlays(images: list[dict[str, Any]], sources: list[dict[str, Any]], windows: int,
                  warnings: list[str]) -> list[dict[str, Any]]:
    """Reserve the half-screen stages. The additional 32 slots are for still images."""
    if windows > MAX_IMAGES:
        raise ExportError("Too many half-screen windows for one project. Use fewer scene changes.")
    if len(images) > MAX_VIDEO_OVERLAYS:
        videos = {s["id"] for s in sources if s["mime"].startswith("video/")}
        moving = [i for i, layer in enumerate(images) if layer["sourceId"] in videos]
        excess = set(moving[MAX_VIDEO_OVERLAYS:])
        if excess:
            images = [layer for i, layer in enumerate(images) if i not in excess]
            warnings.append(f"too many video overlays: dropped {len(excess)} (limit {MAX_VIDEO_OVERLAYS})")
    room = MAX_IMAGES - windows
    if len(images) <= room:
        return images
    extra = len(images) - room
    order = ("dc-", "sg-slots-", "sg-dim-", "sg-stamp-", "sg-tile-", "sg-runs")
    spare = sorted((i["id"] for i in images if i["id"].startswith(order)),
                   key=lambda d: (next(n for n, p in enumerate(order) if d.startswith(p)), d))
    drop = set(spare[:extra])
    warnings.append(f"too many layers: dropped {extra} (decorations first)")
    return [i for i in images if i["id"] not in drop][:room]


def _fit_captions(captions: list[dict[str, Any]], spans: list[tuple[int, int]]) -> list[dict[str, Any]]:
    """Captions that keep every moment within the app's layer limit. Each kept caption counts against the next, since
    two captions can overlap for a moment."""
    kept, taken = [], list(spans)
    for c in captions:
        if _max_active(taken + [(c["startUs"], c["endUs"])]) <= MAX_LAYERS:
            kept.append(c)
            taken.append((c["startUs"], c["endUs"]))
    return kept


def _overlay_layers(scene: Scene, source_id: str) -> tuple[dict, None]:
    """A rendered graphic used as an overlay (full canvas, muted)."""
    return {"id": f"ov-{scene.id}", "sourceId": source_id, "startUs": us(scene.start), "endUs": us(scene.end),
            "x": 0.5, "y": 0.5, "width": 1.0, "muted": True}, None


CAPTION_WORDS = 4  # words per caption: short bursts read at a glance, as on the best Shorts
CAPTION_FONT = "montserrat_black"
CAPTION_LIT = "#E10600"  # the spoken word sits on a red pill, white text stays white
CAPTION_Y = {True: 0.76, False: 0.86}  # above the Shorts/Reels buttons in 9:16; a lower third in 16:9
CAPTION_SIZE = {True: 40.0, False: 34.0}


def _caption_chunks(text: str, start: int, end: int, per: int,
                    fits: Any = None) -> list[tuple[str, int, int]]:
    """A cue split into runs of at most `per` words, each timed by its share of the letters. `fits(words)` (when
    given) says whether a run still sits on two lines: a third line of caption looked like a paragraph."""
    words = text.split()
    if len(words) <= per and (fits is None or fits(words)):
        return [(text, start, end)]
    runs: list[list[str]] = []
    for word in words:
        if runs and len(runs[-1]) < per and (fits is None or fits(runs[-1] + [word])):
            runs[-1].append(word)
        else:
            runs.append([word])
    if len(runs) > 1 and len(runs[-1]) == 1 and (fits is None or fits(runs[-2] + runs[-1])):  # never leave one word alone
        runs[-2].append(runs.pop()[0])
    for i in range(len(runs)-1, 0, -1):
        if len(runs[i]) == 1 and len(runs[i-1]) >= 3 and (not fits or fits(runs[i-1][-1:] + runs[i])):
            runs[i].insert(0, runs[i-1].pop())
    total = sum(len(w) + 1 for w in words)
    out, at = [], start
    for run in runs:
        share = sum(len(w) + 1 for w in run) / total
        stop = end if run is runs[-1] else at + round((end - start) * share)
        out.append((" ".join(run), at, stop))
        at = stop
    return out


def caption_style(portrait: bool | None) -> dict[str, Any]:
    style: dict[str, Any] = {
        "x": 0.5, "y": 0.9 if portrait is None else CAPTION_Y[portrait], "size": 36.0 if portrait is None else CAPTION_SIZE[portrait],
        "wrapWidth": 0.8, "font": CAPTION_FONT, "bold": True, "color": "#FFFFFF", "capitalize": True,
        "wordStyle": {"pattern": "spotlight", "highlightColor": CAPTION_LIT, "padding": 4.0, "cornerRadius": 6.0},
        "decoration": {"strokeColor": "#000000", "strokeWidth": 4.0},
    }
    return style


_TEAM = re.compile(r"\b(?:CSK|MI|RR|RCB|KKR|SRH|PBKS|GT|LSG|DC)\b")
_FIGURE = re.compile(r"\d+(?:[./:]\d+)*")
_NEGATION = re.compile(r"\b(?:not|never|no|without|cannot)\b|n['’]t\b",re.I)


def _edited_captions(job: Job):
    """Apply the planner's English copy only to the export. Preserve the SRT for revisions."""
    edits = {}
    for edit in job.plan.caption_edits if job.plan else []:
        if not 1 <= edit.cue <= len(job.captions):
            continue
        original = job.captions[edit.cue-1].text
        text = " ".join(edit.text.split())
        if (text and len(text) <= max(48, 2*len(original))
                and _FIGURE.findall(original) == _FIGURE.findall(text)
                and bool(_NEGATION.search(original)) == bool(_NEGATION.search(text))
                and set(_TEAM.findall(original)) <= set(_TEAM.findall(text.upper()))):
            edits[edit.cue] = text
    return [cue.model_copy(update={"text": edits[i]}) if i in edits else cue
            for i, cue in enumerate(job.captions, 1)]


def _caption_titles(job: Job, project_len: int, quiet: list[tuple[int, int]] = (),
                    limit: int = MAX_CAPTION_TITLES, portrait: bool | None = None,
                    style: dict[str, Any] | None = None, max_lines: int = 2) -> list[dict[str, Any]]:
    """The creator's captions as app caption titles: a few words at a time, black weight, outlined, the spoken word lit.

    Face clips sit at source time and the voice runs unbroken, so caption times carry over as-is.
    Captions step aside while big text is on screen (quiet spans) so the viewer never reads two things.
    """
    budget = min(limit, MAX_CAPTION_TITLES)
    captions = _edited_captions(job)
    words = sum(len(c.text.split()) for c in captions)
    per = max(CAPTION_WORDS, -(-words // max(1, budget)))
    style = style or caption_style(portrait)
    shape = True if portrait is None else portrait

    def fits(words: list[str]) -> bool:
        return native._lines(" ".join(words), style["size"], shape, font=style["font"],
                             span=style["wrapWidth"] - 0.04) <= max_lines

    titles = []
    for i, cue in enumerate(captions):
        if len(titles) >= budget:
            break
        start, end = us(cue.start), min(us(cue.end), project_len)
        mid = (start + end) // 2
        if any(a <= mid < b for a, b in quiet):
            continue
        for a, b in quiet:  # trim the part that runs into big text
            if start < a < end:
                end = a
            if start < b < end:
                start = b
        if end - start < MIN_CLIP_US or not cue.text.strip():
            continue
        pattern = style.get("wordStyle", {}).get("pattern")
        animated = pattern in speech.MOTION
        if animated and per <= CAPTION_WORDS:
            runs = speech.groups(cue.text.strip()[:1000], start, end, pattern, fits, [us(t) for t in job.cut_points])
        else:
            runs = _caption_chunks(cue.text.strip()[:1000], start, end, per, fits)
        # Translations can move a number across the sentence. Nudge the caption containing it
        # toward the original speech, keeping every surrounding line readable.
        raw = job.captions[i].text.split()
        if cue.text != job.captions[i].text and len(raw) >= 6 and len(runs) > 1:
            for j in range(1, len(runs)):
                body, at, stop = runs[j]
                figures = _FIGURE.findall(body)
                if not figures:
                    continue
                hits = [n for n, word in enumerate(raw) if figures[0] in _FIGURE.findall(word)]
                if len(hits) != 1:
                    continue
                prev, left, _ = runs[j-1]
                target = start + round((end-start)*hits[0]/len(raw))
                if target < at:
                    at = max(left+round(.65*(at-left)), target)
                    runs[j-1], runs[j] = (prev, left, at), (body, at, stop)
        for k, (text, a, b) in enumerate(runs):
            if len(titles) >= budget or b - a < MIN_CLIP_US:
                continue
            timing = {}
            if pattern in ("karaoke", "gold_focus"):
                # Translated subtitles only have phrase times. Avoid racing through short words.
                weights = [max(3, min(9, len(word)+1)) for word in text.split()]
                timing["wordStartsUs"] = [round((b-a)*sum(weights[:j])/sum(weights)) for j in range(len(weights))]
            titles.append({
                "id": f"cap-{i}-{k}", "text": text, "startUs": a, "endUs": b, **style, **timing,
                "entrance": {"preset": "none"} if animated or pattern in ("none","gold_focus") else
                            {"preset": "pop", "durationUs": max(50_000, min(120_000, (b - a) // 4))},
                "captionGroupId": "ai-captions",
            })
    return titles


def build(job: Job, ratio: Ratio) -> tuple[dict[str, Any], list[dict[str, Any]], dict[str, Path], list[str]]:
    """Returns (project, sources, {bundle_path: local_file}, warnings)."""
    if job.plan is None:
        raise ExportError("job has no plan")
    jdir = job_dir(job.id)
    warnings: list[str] = []
    rendered = {r.scene_id: jdir / r.file for r in job.renders if r.ratio == ratio and r.status == "ok" and r.file}
    total = job.video.duration_us

    files: dict[str, Path] = {}
    sources: list[dict[str, Any]] = []
    video_path = jdir / job.video.file
    files[f"media/{job.video.file}"] = video_path
    sources.append(source_record(VIDEO_ID, job.video, f"media/{job.video.file}", sha256(video_path)))

    local_files: dict[str, Path] = {}

    def add_source(source_id: str, local: Path) -> str:
        local_files[source_id] = local
        bundle_path = f"media/{source_id}{local.suffix}"
        if bundle_path not in files:
            info = probe(local)
            files[bundle_path] = local
            sources.append(source_record(source_id, info, bundle_path, sha256(local)))
        return source_id

    def add_decor(name: str) -> str | None:
        try:
            path = decor.file(name)
        except (KeyError, OSError):
            return None
        source_id = add_source(f"decor-{name}", path)
        next(s for s in sources if s["id"] == source_id)["durationUs"] = STILL_US
        return source_id

    def add_photo(slot: str) -> str | None:
        photo = photo_file(job, slot) if slot else None
        if photo is None:
            return None
        source_id = add_source(f"photo-{slot}", photo)
        # Stills have no natural length; allow them to hold the main track for as long as needed.
        next(s for s in sources if s["id"] == source_id)["durationUs"] = STILL_US
        return source_id

    sfx_cues: list[tuple[int, str, float]] = []
    clips: list[dict[str, Any]] = []
    images: list[dict[str, Any]] = []
    titles: list[dict[str, Any]] = []
    quiet: list[tuple[int, int]] = []  # spans with big text: captions step aside
    cursor = 0
    approved = [s for s in job.plan.scenes if s.approved]
    live = job.style == direction.CREATOR
    directed = live or any(s.template in direction.FULL | direction.OVERLAYS for s in approved)
    # Auto may consist entirely of clean camera or standalone picture overlays.
    # Keep older template projects on their own transition rules.
    steady = live or (not job.style and (directed or all(s.template in ("player-cutout","photo-overlay") for s in approved)))
    if directed:
        approved = creator.prepare(approved,total/1e6,live,warnings)
    art_spans = []
    portrait = ratio == "9:16"
    aspect = _display_aspect(job.video)
    w, h = CANVAS[ratio]
    # The rendered inserts already match the canvas. Never force a mismatched
    # source to fill it just because a later scene uses an inset.
    cover = abs(aspect - w / h) / (w / h) < (.005 if steady else .1)
    faces: list | None = None

    def face(a: int, b: int):
        nonlocal faces
        if faces is None:
            try:
                faces = layout.track(video_path, total / 1e6, jdir / "faces.json")
            except Exception as e:  # layout is a nicety; never fail an export over it
                warnings.append(f"face tracking unavailable: {e}")
                faces = []
        box = layout.face_in(faces, a / 1e6, b / 1e6)
        return layout.to_canvas(box, aspect, w / h, cover) if box else None

    def face_src(a: int, b: int):
        """The face box in source-frame fractions (for cutting the speaking circle from the footage)."""
        face(a, b)  # loads the tracking
        return layout.face_in(faces or [], a / 1e6, b / 1e6)

    turned = job.video.rotation % 180 == 90
    display_size = (job.video.height, job.video.width) if turned else (job.video.width, job.video.height)

    def add_still(source_id: str, path: Path) -> str:
        add_source(source_id, path)
        next(s for s in sources if s["id"] == source_id)["durationUs"] = STILL_US
        return source_id

    def cutout_png(slot: str) -> Path | None:
        """Background-removed copy of a photo slot, trimmed to the subject (cached per photo), on disk."""
        photo = photo_file(job, slot) if slot else None
        if photo is None:
            return None
        trimmed = jdir / "exports" / "cutouts" / f"{slot}.png"
        if not trimmed.exists() or trimmed.stat().st_mtime < photo.stat().st_mtime:
            try:
                cut = cutout_file(photo)
            except Exception as e:  # noqa: BLE001 - background removal is optional polish
                warnings.append(f"cut-out of {slot} failed: {e}")
                return None
            from PIL import Image

            with Image.open(cut) as im:
                im = _main_subject(im.convert("RGBA"))
                box = im.getchannel("A").point(lambda a: 255 if a > 24 else 0).getbbox()
                trimmed.parent.mkdir(parents=True, exist_ok=True)
                (im.crop(box) if box else im).save(trimmed)
        return trimmed

    def add_cutout(slot: str) -> str | None:
        trimmed = cutout_png(slot)
        return add_still(f"cut-{slot}", trimmed) if trimmed else None

    def size(source_id: str) -> tuple[int, int]:
        rec = next((s for s in sources if s["id"] == source_id), None)
        if not rec:
            return (1, 1)
        return (rec["height"], rec["width"]) if rec.get("rotationDegrees", 0) % 180 else (rec["width"], rec["height"])

    def subject(source_id: str):
        path = local_files.get(source_id)
        return photo_subject(path) if path else None

    media = native.Media(photo=add_photo, decor=add_decor, still=add_still, face=face, canvas=(w, h),
                         workdir=jdir / "exports" / ORIENT[ratio], cutout=add_cutout, size=size, subject=subject,
                         cutout_file=cutout_png, photo_file=lambda slot: photo_file(job, slot) if slot else None)
    beats = sorted(us(c.start) for c in job.captions)
    cut_points = [us(t) for t in job.cut_points]
    # Portrait defaults to the lower half. A creator instruction can reverse the split.
    quiz_mode = job.style == direction.QUIZ
    daily = job.style == direction.DAILY
    half = daily or quiz_mode or job.style == halfscreen.STYLE or job.style in halfscreen.EDITIONS
    lay = halfscreen.layout((w, h), aspect, job.plan.camera_position)
    theme_name = halfscreen.EDITIONS.get(job.style, job.plan.theme or halfscreen.DEFAULT_THEME) if half else ""
    if daily:
        theme_name = direction.DAILY
    if quiz_mode:
        theme_name = "quiz-hints" if any(s.data.get("kind")=="hint" for s in approved) else "quiz-questions"
    kit = halfscreen.Kit(lay, halfscreen.theme(theme_name), jdir / "exports" / ORIENT[ratio] / "stage", add_still,
                         lambda slot: photo_file(job, slot) if slot else None, cutout_png)
    if half:
        if daily:
            from . import bulletin
            approved = bulletin.sequence(approved,total)
        elif quiz_mode:
            from . import quiz
            approved = quiz.rounds(approved,total,job.captions)
        else:
            approved = halfscreen.hold_until_next([halfscreen.adapt(s) for s in approved])
            warnings.extend(halfscreen.stage_warnings(approved))
        face(0, total)  # loads the tracking
        seen = [b for _, b in (faces or [])]
        home = tuple(sorted(b[k] for b in seen)[len(seen) // 2] for k in range(4)) if seen else None
        window_geometry = halfscreen.face_geometry(home, aspect, lay)
    fullframes = sorted((s for s in approved if s.mode == "fullframe"), key=lambda s: s.start)
    fullframe_spans: list[tuple[int, int]] = []
    flash_ids: set[str] = set()

    # Overlay moments go first: they decide where the face gets punched in (headline over a tight shot).
    overlay_moments: list[native.Moment] = []
    punches: list[tuple[int, int]] = []
    for scene in (s for s in approved if s.mode == "overlay" and s.template in native.NATIVE_OVERLAY):
        start, end = us(scene.start), min(us(scene.end), total)
        if any(start < us(f.end) and us(f.start) < end for f in fullframes):
            warnings.append(f"{scene.id}: overlay overlaps a full-screen moment, skipped")
            continue
        if (scene.template in halfscreen.TEMPLATES) != half:
            warnings.append(f"{scene.id}: {scene.template} does not fit the {'half-screen' if half else 'full-frame'} layout, skipped")
            continue
        if half:
            if end - start < MIN_CLIP_US:
                continue
            moment = native.Moment()
            moment.images, moment.titles, moment.cues = halfscreen.build(scene.template, scene.id, scene.data, start, end, kit)
            if not moment.images and not moment.titles:
                warnings.append(f"{scene.id}: nothing to show (missing text or photos), skipped")
                continue
            overlay_moments.append(moment)
            continue
        if scene.template == "creator-camera":
            continue
        if scene.template == "creator-stack":
            moment = (creator.stack(scene,start,end,portrait) if live and not scene.data.get("photo")
                      else features.overlay(scene,start,end,media))
            if not moment.images and not moment.titles:
                warnings.append(f"{scene.id}: missing image or no clear space, kept camera")
                continue
            overlay_moments.append(moment)
            if (not live or scene.data.get("photo")) and moment.titles:
                quiet.append((start,end))
            continue
        moment, problem = native.build(scene, start, end - start, portrait, aspect, 0, media)
        if moment is None or end - start < MIN_CLIP_US:
            warnings.append(f"{scene.id}: {problem or 'too short'}, overlay skipped")
            continue
        if steady and scene.template in ("player-cutout","photo-overlay"):
            for layer in moment.images:
                layer.pop("keys",None)
                layer["entrance"]=dict(preset="fade",durationUs=150000)
                layer["exit"]=dict(preset="fade",durationUs=120000)
        overlay_moments.append(moment)
        if moment.punch:
            punches.append((start, end))
        if scene.template in native.TEXT_MOMENTS:
            quiet.append((start, end))

    if half:
        halfscreen.fill_stage(overlay_moments, total, [(us(f.start), min(us(f.end), total)) for f in fullframes])
        for moment in overlay_moments:
            halfscreen.sequence_titles(moment.titles, lay)

    tight_prev = True  # the hook starts on the wide shot

    still_board = job.style == "qa-verdict"  # the Q&A board sits on his chest: the shot must not jump

    def add_face(a: int, b: int) -> None:
        nonlocal tight_prev
        pieces = []
        for s, e, tight in _face_pieces(a, b, punches, beats, cut_points):
            tight = (not tight_prev) if tight is None else tight
            if still_board:
                tight = False
            pieces.append((s, e, tight))
            tight_prev = tight
        clip = _face_clip(f"face-{len(clips)}", a, pieces, still_board or half or directed or steady)
        if half:
            clip["geometry"] = dict(window_geometry)
        clips.append(clip)

    for index, scene in enumerate(fullframes):
        start, end = us(scene.start), min(us(scene.end), total)
        if start < cursor:
            warnings.append(f"{scene.id}: overlaps the previous scene, skipped")
            continue
        if 0 < start - cursor < MIN_CLIP_US:
            warnings.append(f"{scene.id}: {start - cursor}us face sliver absorbed")
            start = cursor
        if half and scene.template in native.NATIVE_FULLFRAME:
            warnings.append(f"{scene.id}: {scene.template} would hide the creator in the half-screen layout, kept face video")
            continue
        if scene.template in direction.FULL:
            shape = creator.presenter(scene,live)
            if scene.template=="creator-proof":
                moment=creator.proof(scene,start,end,media,steady=steady)
            elif scene.template=="creator-photo":
                moment=features.photograph(scene,start,end,media)
            else:
                def adjacent(i,at,edge):
                    if 0<=i<len(fullframes) and us(getattr(fullframes[i],edge))==at:
                        return creator.presenter(fullframes[i],live)
                    return ""
                moment=creator.scene(scene,start,end,media,video_path,display_size,
                                     face_src(start,end) if shape!="none" else None,
                                     shape,adjacent(index-1,start,"end"),adjacent(index+1,end,"start"),add_source,
                                     steady=steady)
            if not moment:
                warnings.append(f"{scene.id}: missing proof or text, kept camera")
                continue
            if shape=="none":
                quiet.append((start,end))
            else:
                art_spans.append((start,end))
            main,length=moment.main,end-start
        elif scene.template in native.NATIVE_FULLFRAME:
            moment, problem = native.build(scene, start, end - start, portrait, aspect, index, media)
            if moment is None or moment.main is None:
                warnings.append(f"{scene.id}: {problem}, kept face video")
                continue
            main, length = moment.main, end - start
        else:
            gfx = rendered.get(scene.id)
            if gfx is None:
                warnings.append(f"{scene.id}: no render for {ratio}, kept face video")
                continue
            if half:
                try:
                    seconds = min(end - start, probe(gfx).duration_us) / 1e6
                    gfx = halfscreen.composite(gfx, video_path, start / 1e6, seconds, home, display_size,
                                               lay, theme_name, jdir / "exports" / "half")
                except Exception as e:  # noqa: BLE001 - without the frame the cut would jump; keep the face
                    warnings.append(f"{scene.id}: half-screen frame failed ({e}), kept face video")
                    continue
            elif config.PRESENTER and scene.data.get("presenter", True) is not False:
                try:
                    seconds = min(end - start, probe(gfx).duration_us) / 1e6
                    gfx = presenter.composite(gfx, video_path, start / 1e6, seconds, face_src(start, end),
                                              display_size, (w, h), jdir / "exports" / "presenter")
                except Exception as e:  # noqa: BLE001 - the plain graphic still works
                    warnings.append(f"{scene.id}: speaking circle skipped ({e})")
            source_id = add_source(f"gfx-{scene.id}", gfx)
            src = next(s for s in sources if s["id"] == source_id)
            length = min(end - start, src["durationUs"])
            # Graphic clips carry their own entrance flash and sound effects.
            main, moment = {"id": f"gfx-{scene.id}", "sourceId": source_id, "inUs": 0, "outUs": length,
                            "muted": not src["hasAudio"], "volume": 0.9}, None
        if start > cursor:
            add_face(cursor, start)
        clips.append(main)
        if scene.template in FLASH_IN:
            flash_ids.add(main["id"])
        if moment:
            images += moment.images
            titles += moment.titles
            sfx_cues += moment.cues
        if scene.template in native.TEXT_MOMENTS:
            quiet.append((start, start + length))
        fullframe_spans.append((start, start + length))
        tight_prev = True  # come back from a visual on the wide shot
        cursor = start + length

    if total - cursor >= MIN_CLIP_US:
        add_face(cursor, total)
    elif total > cursor:
        warnings.append(f"tail of {total - cursor}us dropped")
    boundary = 0
    whips = 0
    between_visuals = 0

    def next_whip() -> str:
        nonlocal whips
        whips += 1
        return WHIPS[(whips - 1) % len(WHIPS)]

    for left, right in zip(clips, clips[1:]):
        boundary += left["outUs"] - left["inUs"]
        if half or directed or steady:
            continue  # the frame never moves: the stage changes, the window stays
        if right["id"].startswith("face-") and left["id"].startswith("face-"):
            continue  # jump zooms stay hard cuts
        if right["id"].startswith("bd-") and left["id"].startswith("bd-"):
            continue  # board to board is a hard cut: same page, new title (the stats reference)
        # The creator shrinking into a picture is its own move: the picture simply appears behind them.
        if any(i["id"].startswith("me-") and abs(i["startUs"] - boundary) < MIN_CLIP_US for i in images):
            continue
        if left["id"].startswith("face-"):
            preset, length = (FLASH, FLASH_US) if right["id"] in flash_ids else (PUNCH_IN, PUNCH_US)
        elif right["id"].startswith("face-"):
            preset, length = next_whip(), WHIP_US
        else:
            between_visuals += 1
            glitch = GLITCH_EVERY > 0 and between_visuals % GLITCH_EVERY == 0
            preset, length = (GLITCH, GLITCH_US) if glitch else (next_whip(), WHIP_US)
            sfx_cues.append((max(0, boundary - length // 2), "whip", 0.45))
        left["transition"] = {"rightId": right["id"], "preset": preset, "durationUs": length}
    project_len = sum(c["outUs"] - c["inUs"] for c in clips)

    for moment in overlay_moments:
        for layer in moment.images + moment.titles:
            layer["endUs"] = min(layer["endUs"], project_len)
        images += [i for i in moment.images if i["endUs"] - i["startUs"] >= MIN_CLIP_US]
        titles += [t for t in moment.titles if t["endUs"] - t["startUs"] >= MIN_CLIP_US]
        sfx_cues += moment.cues
    images = qa.merge_folders(images)  # back-to-back questions keep one pair of folders on screen

    for scene in (s for s in approved if s.mode == "overlay" and s.template not in native.NATIVE_OVERLAY):
        if any(us(scene.start) < e and s < us(scene.end) for s, e in fullframe_spans):
            warnings.append(f"{scene.id}: overlay overlaps a full-screen moment, skipped")
            continue
        gfx = rendered.get(scene.id)
        if gfx is None:
            warnings.append(f"{scene.id}: no render for {ratio}, overlay skipped")
            continue
        layer, title = _overlay_layers(scene, add_source(f"gfx-{scene.id}", gfx))
        layer["endUs"] = min(layer["endUs"], project_len)
        if not layer["sourceId"].startswith("photo-"):
            src_len = next(s["durationUs"] for s in sources if s["id"] == layer["sourceId"])
            layer["endUs"] = min(layer["endUs"], layer["startUs"] + src_len)
            layer["sourceOutUs"] = layer["endUs"] - layer["startUs"]
        if layer["endUs"] - layer["startUs"] < MIN_CLIP_US:
            continue
        images.append(layer)
        if title:
            title["endUs"] = layer["endUs"]
            titles.append(title)

    # Rendered explainers already contain their stage. An opaque overlay here would hide the explainer.
    windows = [(clip["inUs"], clip["outUs"]) for clip in clips if half and clip["id"].startswith("face-")]
    images = _fit_overlays(images, sources, len(windows), warnings)
    face_spans, at = [], 0
    for clip in clips:
        length = clip["outUs"] - clip["inUs"]
        if clip["id"].startswith("face-") and not half:  # in half-screen the face is inside its window
            face_spans.append((at, at + length))
        at += length
    band = None
    look = speech.choose(job.captions, job.plan.caption_preset, job.plan.genre)
    if look != "none" and not half:
        style = creator.speech_style(portrait) if live else speech.style(look, portrait) if look else caption_style(portrait)
        reach = 2 * style["size"] * 1.25 / 720 / 2 + 0.01
        band = (style["y"] - reach, style["y"] + reach)
    _declutter(titles, images, face_spans, face, (w, h), band, warnings, quiet)
    if half:  # captions live in the window, so they never step aside for the stage
        captions = _caption_titles(job, project_len, [], MAX_TITLES - len(titles), portrait,
                                   halfscreen.caption_style(lay), max_lines=1 if not lay.circle else 2)
        if quiz_mode:
            captions = quiz.protect_answers(captions, approved)
        stage = add_still(f"stage-{theme_name}-{ORIENT[ratio]}", halfscreen.stage_png(theme_name, lay, kit.workdir))
        images[:0] = [{"id": halfscreen.STAGE_ID + (f"-{i}" if i else ""), "sourceId": stage,
                       "startUs": a, "endUs": b, "x": .5, "y": .5, "width": 1.0}
                      for i, (a,b) in enumerate(windows)]
    elif directed and not live and look!="none":
        budget=MAX_TITLES-len(titles)
        phrases=_caption_titles(job,project_len,[],budget,portrait,style)
        captions=features.place_speech(phrases,quiet,art_spans,budget)
    else:
        captions = [] if look == "none" else _caption_titles(job, project_len, quiet, MAX_TITLES - len(titles), portrait, style)
        if art_spans:
            creator.position_captions(captions, art_spans)
    spans = [(x["startUs"], x["endUs"]) for x in images + titles]
    captions = _fit_captions(captions, spans)
    titles = _pack_titles(titles + captions)  # later titles paint on top
    images = _lighten(images, _title_groups(titles), warnings)
    if any(i["sourceId"] == VIDEO_ID for i in images):
        # Overlay copies of the creator (cut-outs) use a video-only file: the app gives every overlay with
        # audio its own audio stream plus silent gaps, and Media3's audio mixer stalls on that during export.
        silent = add_source(SILENT_ID, _silent_copy(video_path, jdir / "exports" / "creator-video-only.mp4"))
        for i in images:
            if i["sourceId"] == VIDEO_ID:
                i["sourceId"] = silent
                i.pop("volume", None)
    music = [{"id": "voice", "sourceId": VIDEO_ID, "inUs": 0, "startUs": 0, "endUs": project_len, "volume": 1.0}]
    # The opening stays clean: the hook is the creator's voice, no whooshes or booms under it.
    cues = sfx.calm([c for c in sfx_cues if QUIET_OPENING_US <= c[0] < project_len - MIN_CLIP_US], SOUND_GAP_US)
    if len(cues) <= MAX_MUSIC - 1:
        # One audio item per sound: each can be moved, re-timed or muted by hand.
        sfx_dir = sfx.library()
        for i, (at, name, gain) in enumerate(cues):
            source_id = add_source(f"sfx-{name}", sfx_dir / f"{name}.wav")
            length = min(next(s["durationUs"] for s in sources if s["id"] == source_id), project_len - at)
            music.append({"id": f"sfx-{i}", "sourceId": source_id, "inUs": 0, "startUs": at, "endUs": at + length, "volume": gain})
    elif cues:
        # The app allows 8 audio items; beyond that, sounds share one "sound effects" track.
        bed = jdir / "exports" / f"sfx-bed-{ORIENT[ratio]}.wav"
        # A little longer than the edit: the app rejects audio spans that run past their source.
        sfx.bed([(at / 1e6, name, gain) for at, name, gain in cues], project_len / 1e6 + 0.25, bed)
        source_id = add_source(f"sfx-bed-{ORIENT[ratio]}", bed)
        music.append({"id": "sfx-bed", "sourceId": source_id, "inUs": 0, "startUs": 0, "endUs": project_len, "volume": 1.0})
    _fit_still_durations(clips, sources)
    project = {
        "format": "cutagent-native",
        "version": 15,
        "clips": clips,
        "titles": titles,
        "music": music,
        "images": images,
        "output": {"width": w, "height": h, "fps": OUTPUT_FPS,
                   "cover": cover,
                   "ratio": ratio, "background": "#000000"},
        "muted": False,
    }
    return project, sources, files, warnings


def validate(project_file: Path, sources_file: Path) -> dict[str, Any]:
    if not config.VALIDATOR.exists():
        raise ExportError(f"validator not built: {config.VALIDATOR} (run gradlew installDist in validator/)")
    proc = subprocess.run([str(config.VALIDATOR), str(project_file), str(sources_file)],
                          capture_output=True, text=True, timeout=120)
    lines = [line for line in proc.stdout.splitlines() if line.startswith("{")]
    if not lines:
        raise ExportError(f"validator crashed: {(proc.stderr or proc.stdout)[-500:]}")
    return json.loads(lines[-1])


def export_bundle(job: Job, ratio: Ratio) -> tuple[str, list[str]]:
    if job.mode == "voice":
        from . import voice

        project, sources, files, warnings = voice.build(job, ratio)
    else:
        project, sources, files, warnings = build(job, ratio)
    stage = job_dir(job.id) / "exports" / ORIENT[ratio]
    stage.mkdir(parents=True, exist_ok=True)
    (stage / "project.json").write_text(json.dumps(project, indent=2, ensure_ascii=False), encoding="utf-8")
    (stage / "sources.json").write_text(json.dumps(sources, indent=2, ensure_ascii=False), encoding="utf-8")
    verdict = validate(stage / "project.json", stage / "sources.json")
    if not verdict.get("ok"):
        raise ExportError(f"CutAgent validator rejected {ratio} export: {verdict.get('error')}")

    manifest = {
        "format": "cutagent-bundle", "version": 1, "jobId": job.id, "ratio": ratio, "createdAt": now(),
        "project": "project.json", "sources": "sources.json",
        "media": [{"sourceId": s["id"], "path": s["path"], "sha256": s["digest"],
                   "bytes": files[s["path"]].stat().st_size} for s in sources],
        "warnings": warnings,
    }
    rel = f"exports/{job.id}-{ORIENT[ratio]}.zip"
    with zipfile.ZipFile(job_dir(job.id) / rel, "w") as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2, ensure_ascii=False), zipfile.ZIP_DEFLATED)
        z.write(stage / "project.json", "project.json", zipfile.ZIP_DEFLATED)
        z.write(stage / "sources.json", "sources.json", zipfile.ZIP_DEFLATED)
        for bundle_path, local in files.items():
            z.write(local, bundle_path, zipfile.ZIP_STORED)  # media is already compressed
    return rel, warnings
