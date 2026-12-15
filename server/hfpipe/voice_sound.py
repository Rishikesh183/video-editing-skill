"""Sync voice-video effects to speech or visible events. Never add a cue just because a shot changed."""

import math
import re
import subprocess
from pathlib import Path

from . import config, sfx
from .models import Cue, Scene

# More specific events win over interface accents, even across adjacent scenes.
LEVELS = {"bails": .33, "bat_crack": .32, "stadium": .105, "shutter": .24, "page_turn": .19,
          "score_flip": .24, "marker": .17, "type_burst": .16, "impact": .17, "tap": .17}
SPORT = {
    "bails": r"\b(bowled|stumped|stumps?|bails?|clean[ -]bowls?)\b",
    "bat_crack": r"\b(six(?:es)?|four|drives?|pulls?|sweeps?|smashed|hits?|boundary|slogs?)\b",
    "stadium": r"\b(won|victory|winners?|champions?|celebrat\w*|cheer\w*|roars?|jubilation|lifts? the trophy)\b",
}
SCREEN = {"ring": "marker", "callout": "tap"}
GAP = 2.25
OPENING = 3.5


def _time(value):
    try:
        number = float(value)
        return number if math.isfinite(number) else None
    except (ValueError, TypeError, OverflowError):
        return None


def _sport_match(name, anchor, at, captions):
    if not anchor or not re.search(SPORT[name], anchor, re.I):
        return False
    for cue in captions:
        if cue.start-.25 <= at <= cue.end+.25 and re.search(r"(?<!\w)" + re.escape(anchor) + r"(?!\w)", cue.text, re.I):
            line = cue.text.casefold().replace("’", "'")
            if re.search(r"\b(not|never|no|without|lost|couldn't|didn't|if|needs?|required|won't|would|might|could)\b|\?", line):
                continue
            if name == "bat_crack" and not re.search(
                    r"\b(?:a (?:huge |massive |big )?(?:six|four|boundary)|for (?:four|six)|"
                    r"(?:cover|straight|square) drive|(?:pull|sweep) shot|(?:hits?|smashed|drives?|pulls?) (?:it|the ball)|"
                    r"(?:hits?|smashes|smashed) (?:four|six)|over (?:long[- ](?:on|off)|the ropes))\b", line):
                continue
            if name == "bails" and not re.search(
                    r"\b(?:clean[ -]bowl(?:ed|s)?|(?:was|is|gets?|got) (?:bowled|stumped)|"
                    r"bowled (?:him|her|out)|(?:hits?|hit|breaks?|shatters?) (?:the )?stumps?|bails? (?:fly|off))\b", line):
                continue
            if name == "stadium" and re.search(r"\b(?:won the toss|defending champions?|champions trophy|past winners?)\b", line):
                continue
            return True
    return False


def _screen_time(doc, name, anchor, at):
    if SCREEN.get(anchor) != name:
        return None
    ring = doc.get("ring") or {}
    events = ([ring] if ring.get("show") else []) if anchor == "ring" else doc.get("callouts", [])
    times = []
    for event in events:
        if not isinstance(event, dict) or (anchor == "callout" and not str(event.get("text", "")).strip()):
            continue
        start, end = _time(event.get("at")), _time(event.get("end"))
        if start is not None and end is not None and end-start >= .3 and abs(start-at) <= .35:
            times.append(start)
    return min(times, key=lambda t: abs(t-at), default=None)


def _graphic_time(doc, name, anchor, at):
    if not re.fullmatch(r"#[A-Za-z][\w-]*", anchor):
        return None
    markup, js = str(doc.get("html", "")), str(doc.get("js", ""))
    if not re.search(r"""\bid\s*=\s*['"]""" + re.escape(anchor[1:]) + r"""['"]""", markup):
        return None
    target = r"""['"]""" + re.escape(anchor) + r"""['"]"""
    if not re.search(target, js):
        return None
    # For literal KIT times, sync to the rendered event rather than accepting an unrelated offset.
    number = r"(\d*\.?\d+)"
    if name == "type_burst":
        match = re.search(r"KIT\.type\(\s*tl\s*,\s*" + target + r"\s*,[^;\n]*?,\s*" + number + r"\s*,\s*" + number + r"\s*\)", js)
        if not match or float(match[2]) < .4:
            return None
        return float(match[1])
    if name == "score_flip":
        match = re.search(r"KIT\.count\(\s*tl\s*,\s*" + target + r"\s*,[^,]+,[^,]+,\s*" + number + r"\s*,\s*" + number + r"\s*[,)]", js)
        return float(match[1])+float(match[2]) if match else None
    if name == "shutter":
        if "<img" not in markup and "url(" not in str(doc.get("css", "")):
            return None
    return at


def scene_cues(scene: Scene, doc: dict, captions: list[Cue], screen: bool) -> list[sfx.Cue]:
    if doc.get("fallback"):
        return []
    cues = []
    for event in doc.get("sounds") or []:
        if not isinstance(event, dict):
            continue
        local = _time(event.get("at"))
        name, anchor = str(event.get("sound", "")), str(event.get("anchor", "")).strip()
        if local is None or name not in LEVELS or not 0 <= local < scene.duration:
            continue
        if screen:
            local = _screen_time(doc, name, anchor, local)
            if local is None:
                continue
        elif name in SPORT:
            if not _sport_match(name, anchor, scene.start+local, captions):
                continue
        else:
            local = _graphic_time(doc, name, anchor, local)
            if local is None:
                continue
        at = scene.start+local
        if at < OPENING or local < .1 or local+sfx.SOUNDS[name] > scene.duration:
            continue
        cues.append((at, name, LEVELS[name]))
    return select(cues)[:max(1, int(scene.duration//4))]


def select(cues: list[sfx.Cue]) -> list[sfx.Cue]:
    rank = {name: i for i, name in enumerate(LEVELS)}
    kept = []
    for event in sorted(cues, key=lambda c: (rank[c[1]], c[0])):
        if all(abs(event[0]-t) >= (6.0 if name == event[1] else GAP) for t, name, _ in kept):
            kept.append(event)
    return sorted(kept)


def narration_gain(path: Path) -> float:
    """Reduce effects on quiet recordings using active 100 ms speech windows. Never boost the voice."""
    import numpy as np

    try:
        pcm = subprocess.run([config.tool("ffmpeg"), "-v", "error", "-i", str(path), "-t", "90",
                              "-vn", "-ac", "1", "-ar", "8000", "-f", "s16le", "pipe:1"],
                             capture_output=True, check=True, timeout=30).stdout
    except (OSError, subprocess.SubprocessError):
        return .65
    samples = np.frombuffer(pcm, dtype="<i2").astype(float)/32768
    frames = samples[:len(samples)//800*800].reshape(-1, 800)
    rms = np.sqrt(np.mean(frames**2, axis=1))
    active = rms[rms > .002]
    return round(min(1., max(.12, float(np.percentile(active, 75))/.085)), 3) if len(active) else .12
