"""Plan cleanup: clamp, de-overlap and snap scenes so the exported timeline is contiguous."""

import re
from collections.abc import Callable
from difflib import SequenceMatcher

from .models import AssetSlot, Cue, Plan, Scene

MIN_SCENE = 1.0  # seconds; shorter graphics are unreadable
MIN_FACE_GAP = 0.6  # seconds; shorter face cuts between graphics look like glitches
FPS = 30  # render frame rate; scene edges sit on frames so graphic lengths match the plan


def frame(t: float) -> float:
    return round(round(t * FPS) / FPS, 4)


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_") or "asset"


def normalize(plan: Plan, duration: float) -> Plan:
    scenes: list[Scene] = []
    for raw in sorted(plan.scenes, key=lambda s: s.start):
        s = raw.model_copy(deep=True)
        s.start = frame(max(0.0, min(s.start, duration)))
        s.end = frame(max(0.0, min(s.end, duration)))
        if s.end - s.start < MIN_SCENE:
            continue
        scenes.append(s)

    # Full-frame scenes replace the main track, so they must not overlap each other.
    kept: list[Scene] = []
    for s in (s for s in scenes if s.mode == "fullframe"):
        if kept and s.start < kept[-1].end:
            s.start = kept[-1].end
            if s.end - s.start < MIN_SCENE:
                continue
        kept.append(s)

    # Absorb slivers of face video between, before or after graphics.
    for prev, nxt in zip(kept, kept[1:]):
        if 0 < nxt.start - prev.end < MIN_FACE_GAP:
            prev.end = nxt.start
    if kept and 0 < kept[0].start < MIN_FACE_GAP:
        kept[0].start = 0.0
    if kept and 0 < duration - kept[-1].end < MIN_FACE_GAP:
        kept[-1].end = round(duration, 3)

    used = sorted(kept + [s for s in scenes if s.mode == "overlay"], key=lambda s: s.start)
    seen: set[str] = set()
    for s in used:
        if s.id in seen:
            s.id = f"{s.id}-{len(seen)}"
        seen.add(s.id)
        if isinstance(s.data.get("photo"), str):
            s.data["photo"] = slug(s.data["photo"])
    assets = [a.model_copy(update={"slot": slug(a.slot)}) for a in plan.assets_needed]
    split_cutouts(used)
    limit_reuse(used)
    return plan.model_copy(update={"scenes": used, "assets_needed": photo_requests(used, assets)})


_SINGLE = ("photo", "bg_photo", "logo")
_LISTS = ("photos", "players", "cutouts", "images")


def scene_photo_slots(scene: Scene) -> list[str]:
    """Photo slot names a scene refers to, across every template's fields."""
    found: list[str] = []

    def note(key: str, slot: str) -> str:
        found.append(slot)
        return slot

    _map_slots(scene.model_copy(deep=True), note)
    return found


def _map_slots(scene: Scene, fn: Callable[[str, str], str]) -> None:
    """Calls fn(field, slot) for every photo slot a scene names and stores what it returns (slot names get slugged)."""
    d = scene.data
    for key in _SINGLE:
        if isinstance(d.get(key), str) and d[key].strip():
            d[key] = fn(key, slug(d[key]))
    for key in _LISTS:
        if isinstance(d.get(key), list):
            d[key] = [fn(key, slug(v)) if isinstance(v, str) and v.strip() else v for v in d[key]]
    for card in d.get("cards") or []:
        if isinstance(card, dict) and isinstance(card.get("photo"), str) and card["photo"].strip():
            card["photo"] = fn("cards", slug(card["photo"]))


# ---- photo requests: cut-outs get their own slot, and no picture shows more than twice -------------------------

MAX_PHOTO_USES = 2  # the creator (2026-11-10): an image needed 3 times must not be the same one every time
CUTOUT = "_cutout"
_ALT = re.compile(r"_alt\d+$")
# Templates that show their "photo" with the background removed (a cut-out), not as a picture.
CUTOUT_PHOTO = {"player-cutout", "qa-choice", "qa-reveal", "stat-board", "stage-title", "stage-quote"}


def is_cutout_use(scene: Scene, key: str) -> bool:
    return key in ("players", "cutouts") or (key == "photo" and scene.template in CUTOUT_PHOTO)


def split_cutouts(scenes: list[Scene]) -> None:
    """A cut-out is its own request ("<slot>_cutout"), so the creator can hand over a ready transparent PNG; a
    full-frame photo of the same player stays a normal photo slot. Without the upload, the server cuts the plain
    photo out itself (render.photo_file falls back)."""
    for scene in scenes:
        _map_slots(scene, lambda key, slot, scene=scene: slot + CUTOUT if is_cutout_use(scene, key)
                   and CUTOUT not in slot else slot)


def limit_reuse(scenes: list[Scene], uses: int = MAX_PHOTO_USES) -> None:
    """The third scene that wants the same picture gets "<slot>_alt2" instead (a different photo of the same subject),
    the fifth "<slot>_alt3", and so on. Logos are exempt. One scene naming a slot twice counts once."""
    count: dict[str, int] = {}
    for scene in sorted(scenes, key=lambda s: s.start):
        here: dict[str, str] = {}

        def pick(key: str, slot: str) -> str:
            if key == "logo":
                return slot
            if slot not in here:
                base, new, n = _ALT.sub("", slot), slot, 1
                while count.get(new, 0) >= uses:
                    n += 1
                    new = f"{base}_alt{n}"
                count[new] = count.get(new, 0) + 1
                here[slot] = new
            return here[slot]

        _map_slots(scene, pick)


def fallback_slot(slot: str) -> str | None:
    """The slot whose photo stands in when this one was never uploaded: x_cutout_alt2 -> x_cutout -> x."""
    if _ALT.search(slot):
        return _ALT.sub("", slot)
    if slot.endswith(CUTOUT) and len(slot) > len(CUTOUT):
        return slot[: -len(CUTOUT)]
    return None


def _subject(slot: str) -> str:
    base = slot
    while (up := fallback_slot(base)) is not None:
        base = up
    return base.replace("_", " ")


def photo_requests(scenes: list[Scene], assets: list[AssetSlot]) -> list[AssetSlot]:
    """The photo list the app shows: every slot a scene uses (planner wording kept), cut-outs and second photos
    explained, and slots no scene uses any more dropped once something replaced them."""
    by_slot = {a.slot: a for a in assets}
    used: dict[str, str] = {}  # slot -> first template using it
    for scene in scenes:
        for slot in scene_photo_slots(scene):
            used.setdefault(slot, scene.template)
    out: list[AssetSlot] = []
    for slot, template in used.items():
        cut = CUTOUT in slot
        entry = by_slot.get(slot)
        if entry is not None:
            out.append(entry.model_copy(update={"cutout": cut}))
            continue
        root, have = slot, None
        while have is None and (root := fallback_slot(root)) is not None:
            have = by_slot.get(root)
        spec = have.description if have else f"Photo for {_subject(slot)} (used in {template})"
        if _ALT.search(slot):
            spec = f"A DIFFERENT picture of {_subject(slot)} (this video already shows the first one twice). {spec}"
        if cut:
            spec = (f"CUT-OUT: {_subject(slot)} with the background removed (transparent PNG, the person only). {spec} "
                    "Skip it and the server cuts the plain photo out itself.")
        out.append(AssetSlot(slot=slot, description=spec, cutout=cut))
    replaced = {up for u in used if (up := fallback_slot(u)) is not None}
    out += [a for a in assets if a.slot not in used and a.slot not in replaced]
    return out


# Words in photo slots and names that are not the subject itself.
_GENERIC = {"team", "test", "photo", "player", "players", "celebration", "celebrating", "night", "stadium", "ground",
            "win", "wins", "match", "series", "clash", "the", "and", "with", "bg", "now", "then", "ipl", "odi", "t20",
            "cutout"}


def _subjects(scene: Scene) -> set[str]:
    """Name-like words a scene is about: from its photo slots and name fields."""
    if scene.template in ("stage-quiz","stage-news"):
        return set()  # A photo may name an answer or a player mentioned later in the story.
    words: set[str] = set()
    texts = [s.replace("_", " ") for s in scene_photo_slots(scene)]
    texts += [str(scene.data.get(k) or "") for k in ("caption", "left", "right", "player", "team")]
    for text in texts:
        for w in re.findall(r"[a-z]+", text.lower()):
            if len(w) >= 4 and w not in _GENERIC:
                words.add(w)
    return words


def _mentions(word: str, caption: str) -> bool:
    """Fuzzy: translated captions misspell names (Bavuma -> BAHOMA), so near matches count."""
    for token in re.findall(r"[a-z]+", caption.lower()):
        if token == word or (len(token) >= 4 and (token.startswith(word) or word.startswith(token))):
            return True
        if token[:1] == word[:1] and abs(len(token) - len(word)) <= 2 and SequenceMatcher(None, word, token).ratio() >= 0.66:
            return True
    return False


def align_to_mentions(plan: Plan, captions: list[Cue], before: float = 4.0, after: float = 1.0,
                      min_len: float = 1.5) -> Plan:
    """Start each visual on the caption where its subject is first named (within a few seconds of where the
    planner put it) and keep it on while the creator is still talking about it. Planners estimate timings from
    caption text and tend to land a beat early; this moves them onto the actual mention."""
    scenes = sorted(plan.scenes, key=lambda s: s.start)
    for i, scene in enumerate(scenes):
        subjects = _subjects(scene)
        if not subjects:
            continue
        hits = [c for c in captions if scene.start - before <= c.start <= scene.end + after
                and any(_mentions(w, c.text) for w in subjects)]
        if not hits:
            continue
        first = min(hits, key=lambda c: c.start)
        if abs(first.start - scene.start) < 0.4:
            continue
        length = scene.end - scene.start
        start = first.start
        end = max(start + length, min(max(c.end for c in hits), start + length + 3.0))
        same_mode = [s for s in scenes if s is not scene and s.mode == scene.mode == "fullframe"]
        prev_end = max((s.end for s in same_mode if s.start < scene.start), default=0.0)
        # Never slide back into a moment the planner put before this one (a hook headline on the face would be
        # swallowed and dropped): earlier scenes that ended by this one's planned start stay whole.
        prev_end = max([prev_end] + [s.end for s in scenes if s is not scene and s.start < scene.start
                                     and s.end <= scene.start + 0.05])
        next_start = min((s.start for s in same_mode if s.start > scene.start), default=end)
        start, end = max(start, prev_end), min(end, next_start)
        if end - start >= min_len:
            scenes[i] = scene.model_copy(update={"start": round(start, 3), "end": round(end, 3)})
    # A moved full-screen visual must not swallow the next overlay (the exporter would drop the overlay):
    # it ends where the next subject's overlay begins, or the overlay waits for it to finish.
    for i, full in enumerate(scenes):
        if full.mode != "fullframe":
            continue
        for over in scenes:
            if over.mode == "overlay" and full.start < over.start < full.end:
                if over.start - full.start >= min_len:
                    full = full.model_copy(update={"end": over.start})
                else:
                    over_i = scenes.index(over)
                    scenes[over_i] = over.model_copy(update={"start": full.end})
            elif over.mode == "overlay" and over.start < full.start < over.end:
                # the overlay began first: it ends where the full-screen moment starts (or waits until after it)
                over_i = scenes.index(over)
                if full.start - over.start >= min_len:
                    scenes[over_i] = over.model_copy(update={"end": full.start})
                else:
                    scenes[over_i] = over.model_copy(update={"start": full.end})
        scenes[i] = full
    scenes = [s for s in scenes if s.end - s.start >= 0.5]
    for i, scene in enumerate(scenes):
        if scene.template in ("stage-duel", "stage-story", "stage-title", "qa-choice", "creator-scene", "stage-design", "creator-stack", "creator-photo"):
            scenes[i] = scene = scene.model_copy(deep=True)
            _align_reveals(scene, captions)
    return close_board_gaps(plan.model_copy(update={"scenes": scenes}))


def _align_reveals(scene: Scene, captions: list[Cue]) -> None:
    """Anchor only unambiguous caption hits during planning. Manual changes survive later renders."""
    def tokens(text):
        return re.findall(r"\d+(?:[./:]\d+)*|[^\W\d_]+|%", str(text).casefold())

    # A caption can precede its snapped scene boundary by half a frame.
    nearby = [(c, tokens(c.text)) for c in captions if scene.start - .5/FPS <= c.start < scene.end]

    def anchor(item, field, key, *, verdict=False):
        value = item.get(field)
        if value is None:
            return
        words = tokens(value)
        if not words or (not verdict and len(words) == 1 and not any(ch.isdigit() for ch in words[0])):
            return
        matches = [(c, i, len(line)) for c, line in nearby for i in range(len(line))
                   if line[i:i+len(words)] == words]
        if len(matches) != 1:
            return
        hit, index, count = matches[0]
        if verdict and ("?" in hit.text or "or" in tokens(hit.text)):
            return  # the presenter may still be asking the question
        target = max(scene.start, hit.start)
        score = scene.template in ("stage-duel", "creator-stack", "stage-design", "creator-scene") and len(words) == 1 and words[0][0].isdigit()
        if score and count >= 6:
            target = max(target, hit.start + (hit.end-hit.start)*index/count)
        try:
            proposed = float(item.get(key))
            if hit.start <= proposed < hit.end and (not score or count < 6 or abs(proposed-target) < .85):
                return  # preserve a finer word time inside the correct caption
        except (TypeError, ValueError, OverflowError):
            pass
        item[key] = round(target, 3)

    if scene.template in ("creator-stack","creator-photo"):
        anchor(scene.data, "value", "at")
    elif scene.template == "stage-story":
        anchor(scene.data, "highlight", "reveal_at")
    elif scene.template == "stage-title":
        anchor(scene.data, "stamp", "stamp_at", verdict=True)
    elif scene.template == "qa-choice":
        anchor(scene.data, "verdict", "verdict_at", verdict=True)
    elif isinstance(scene.data.get("cards"), list):
        for card in scene.data["cards"]:
            if isinstance(card, dict):
                anchor(card, "value", "at")


def close_board_gaps(plan: Plan, gap: float = 3.0) -> Plan:
    """Stat boards run back to back like pages: a short stretch of face between two boards is a flicker, so the
    earlier board stays up until the next one."""
    scenes = sorted(plan.scenes, key=lambda s: s.start)
    for i, scene in enumerate(scenes):
        if scene.template != "stat-board":
            continue
        nxt = scenes[i + 1] if i + 1 < len(scenes) else None
        if nxt is not None and nxt.template == "stat-board" and 0 < nxt.start - scene.end <= gap:
            scenes[i] = scene.model_copy(update={"end": nxt.start})
    return plan.model_copy(update={"scenes": scenes})
