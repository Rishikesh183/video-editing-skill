"""Optional tightening of a talking-head take before planning: long silences are shortened (a breath is
kept on each side) and restarted sentences are dropped, then the captions are moved onto the new timeline.

Silences come from the audio itself (ffmpeg silencedetect), not caption gaps: the captions are translated
phrases whose timings are estimates. A retake is a caption whose opening words repeat the previous spoken
caption's opening (the first attempt is cut). Nothing is cut inside speech.
"""

import re
import subprocess
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .config import tool
from .models import Cue

FILLER_ONLY = re.compile(r"^[\s,.-]*((um+|uh+|er+|ah+|so|okay|ok|right|yeah|like|anyway|basically|actually|"
                         r"you know|i mean)[\s,.-]*)+$", re.I)


@dataclass
class Cut:
    start: float
    end: float
    why: str


def silences(video: Path, noise_db: float = -35.0, min_len: float = 0.6) -> list[tuple[float, float]]:
    out = subprocess.run([tool("ffmpeg"), "-hide_banner", "-i", str(video), "-af",
                          f"silencedetect=noise={noise_db}dB:d={min_len}", "-vn", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    found, start = [], None
    for line in out.splitlines():
        if (m := re.search(r"silence_start: (-?[\d.]+(?:e[+-]?\d+)?)", line)):
            start = max(0., float(m.group(1)))
        elif (m := re.search(r"silence_end: ([\d.]+)", line)) and start is not None:
            if found and start - found[-1][1] < .025:  # a click inside one long pause
                start = found.pop()[0]
            found.append((start, float(m.group(1))))
            start = None
    return found


def _words(text: str) -> list[str]:
    return re.sub(r"[^a-z ]", "", text.lower()).split()


RETAKE_GAP = 4.0  # seconds between two attempts at the same sentence


def is_retake(earlier: str, later: str) -> bool:
    """True when `later` says `earlier` again: the same opening (a restart, even reworded a little) or the same statement
    repeated. The later attempt is kept, the creator's usual best take."""
    a, b = _words(earlier), _words(later)
    if min(len(a), len(b)) < 3:
        return False
    head = SequenceMatcher(None, a[:6], b[:6]).ratio()
    whole = SequenceMatcher(None, a, b).ratio()
    # An abandoned attempt is the shorter one; then a slightly reworded opening still counts.
    return head >= 0.7 or (head >= 0.65 and len(a) <= len(b)) or (len(a) >= 4 and whole >= 0.75)


def _features(samples: np.ndarray) -> np.ndarray:
    """25 ms log spectra, normalised to compare phonemes across changes in mic level."""
    frames = np.lib.stride_tricks.sliding_window_view(samples, 400)[::160]
    bands = np.geomspace(3, 166, 23).round().astype(int)
    power = np.abs(np.fft.rfft(frames * np.hanning(400), 512)) ** 2
    x = np.log(np.add.reduceat(power, bands, axis=1)[:, :-1] + 1e-5)
    x -= x.mean(axis=1, keepdims=True)
    x -= x.mean(axis=0, keepdims=True)
    return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-6)


def _similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Time-warp the second opening by at most 250 ms, penalising skipped frames."""
    sims = _features(a) @ _features(b).T
    n, m = sims.shape
    scores = np.full((n + 1, m + 1), -np.inf)
    scores[0, 0] = 0
    for i in range(1, n + 1):
        for j in range(max(1, i - 25), min(m, i + 25) + 1):
            scores[i, j] = max(scores[i-1, j-1] + sims[i-1, j-1],
                               scores[i-1, j] - .18, scores[i, j-1] - .18)
    return float(scores[n, max(1, n-20):].max() / n)


def _merged_restarts(video: Path, gaps: list[tuple[float, float]], captions: list[Cue], keep: float):
    # Translations sometimes collapse two takes into one cue. Require an isolated short attempt,
    # a longer continuation inside that cue and a close acoustic match before dropping any audio.
    for (left, a), (b, retry) in zip(gaps, gaps[1:]):
        length = b - a
        if a-left < 1 or not .9 <= length <= 2 or not .6 <= retry-b <= RETAKE_GAP:
            continue
        if not any(abs(c.start-a) < .3 and c.end >= retry+length+.5 and len(c.text.split()) >= 5
                   for c in captions):
            continue
        result = subprocess.run([tool("ffmpeg"), "-v", "error", "-ss", str(a), "-i", str(video),
                                 "-t", str(retry-a+length+.25), "-vn", "-ar", "16000", "-ac", "1",
                                 "-f", "f32le", "-"], capture_output=True)
        if result.returncode:
            continue
        samples = np.frombuffer(result.stdout, dtype="<f4")
        first, second = samples[:round(length*16000)], samples[round((retry-a)*16000):]
        if len(second) >= len(first) and _similarity(first, second) >= .53:
            yield Cut(left + keep, retry - keep, "retake: repeated audio within one caption")


def plan_cuts(gaps: list[tuple[float, float]], captions: list[Cue], keep: float = 0.25,
              retakes: bool = True, video: Path | None = None) -> list[Cut]:
    """Cuts: the middle of each long silence (keeping `keep` s of breath on both sides), filler-only
    captions, and the first attempt of a restarted sentence."""
    cuts = [Cut(0 if a < .03 else a + keep, b - keep, f"{b - a:.1f}s pause")
            for a, b in gaps if b - a > 2 * keep + 0.15]
    spoken = [c for c in captions if c.text.strip() and not FILLER_ONLY.match(c.text)]
    cuts += [Cut(c.start, c.end, f"filler: {c.text.strip()[:30]}") for c in captions if FILLER_ONLY.match(c.text)]
    if retakes:
        if video:
            cuts[0:0] = _merged_restarts(video, gaps, spoken, keep)
        for i, cur in enumerate(spoken):
            for prev in spoken[max(0, i - 2):i]:  # the attempt just before, or the one before that
                if cur.start - prev.end < RETAKE_GAP and is_retake(prev.text, cur.text):
                    cuts.append(Cut(prev.start, cur.start, f"retake: {' '.join(_words(prev.text)[:4])}"))
                    break
    cuts.sort(key=lambda c: c.start)
    merged: list[Cut] = []
    for c in cuts:
        if merged and c.start <= merged[-1].end:
            merged[-1] = Cut(merged[-1].start, max(merged[-1].end, c.end), merged[-1].why)
        else:
            merged.append(c)
    return [c for c in merged if c.end - c.start >= 0.1]


def remap(t: float, cuts: list[Cut]) -> float:
    """A time on the original take -> the same moment on the tightened take (inside a cut: its start)."""
    shift = 0.0
    for c in cuts:
        if t >= c.end:
            shift += c.end - c.start
        elif t > c.start:
            return c.start - shift
    return t - shift


def remap_captions(captions: list[Cue], cuts: list[Cut]) -> list[Cue]:
    out = []
    for c in captions:
        start, end = remap(c.start, cuts), remap(c.end, cuts)
        if end - start >= 0.2:
            out.append(Cue(start=round(start, 3), end=round(end, 3), text=c.text))
    return out


def render(video: Path, cuts: list[Cut], duration: float, dest: Path) -> Path:
    """Keep everything between the cuts, re-encoded with the same edit-friendly settings as normalize."""
    keeps, cursor = [], 0.0
    for c in cuts:
        if c.start > cursor:
            keeps.append((cursor, c.start))
        cursor = c.end
    if duration > cursor:
        keeps.append((cursor, duration))
    parts = []
    for i, (a, b) in enumerate(keeps):
        fade = min(0.025, (b - a) / 4)
        parts.append(f"[0:v]trim={a:.3f}:{b:.3f},setpts=PTS-STARTPTS[v{i}];[0:a]atrim={a:.3f}:{b:.3f},asetpts=PTS-STARTPTS,"
                     f"afade=t=in:d={fade:.3f},afade=t=out:st={max(0.0, b - a - fade):.3f}:d={fade:.3f}[a{i}]")
    joined = "".join(f"[v{i}][a{i}]" for i in range(len(keeps)))
    graph = ";".join(parts) + f";{joined}concat=n={len(keeps)}:v=1:a=1[v][a]"
    tmp = dest.with_suffix(".partial.mp4")
    subprocess.run([tool("ffmpeg"), "-v", "error", "-y", "-i", str(video), "-filter_complex", graph, "-map", "[v]",
                    "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-g", "30",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart",
                    str(tmp)], check=True, capture_output=True)
    tmp.replace(dest)
    return dest
