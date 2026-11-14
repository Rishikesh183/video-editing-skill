"""The creator in a speaking circle inside a rendered graphic scene (the striver reference: he keeps talking in a
small frame while the graphics play beside him).

The graphic is rendered full frame by HyperFrames; afterwards the creator's own footage for the same span is cut to
a head-and-shoulders circle with a red ring and composited into the emptiest corner of the graphic. One MP4 comes
out, so the phone still plays one video stream. A scene with no free corner keeps the plain graphic: the circle
must never cover the numbers or the words.
"""

from __future__ import annotations

import hashlib
import subprocess
import tempfile
from pathlib import Path

from . import config

Box = tuple[float, float, float, float]
# (centre x, centre y) candidates, best first; diameter as a fraction of the short side. The bottom band is the
# captions' (portrait from 0.72), so the lower spots stay above it.
SPOTS = {True: [(0.76, 0.2), (0.24, 0.2), (0.76, 0.58), (0.24, 0.58)],
         False: [(0.87, 0.22), (0.13, 0.22), (0.87, 0.66), (0.13, 0.66)]}
DIAMETER = {True: 0.36, False: 0.3}
RING = "#E10600"
RING_PX = 5  # at 720 high; scaled to the canvas
FACE_SHARE = 0.4  # face height / circle diameter
LIFT = 0.1  # the face sits this share of the diameter above the circle's centre
BUSY_LIMIT = 0.015  # share of strong-edge pixels (type, cards, lines) above which a corner holds content
EDGE = 14.0  # gradient strength of a drawn edge (0-255 grey)
# "Desk": a busy graphic shrinks into a rounded card over a blurred copy of itself and the circle takes the band it
# frees (top in 9:16, left in 16:9), like the striver reference: the speaker beside the cards. Nothing is covered.
DESK_SCALE = {True: 0.76, False: 0.78}
SAMPLES = 6


def _frames(video: Path, seconds: float, width: int = 270) -> list:
    """A few grey frames across the clip, as numpy arrays."""
    import numpy as np
    from PIL import Image

    out = []
    with tempfile.TemporaryDirectory() as tmp:
        for i in range(SAMPLES):
            t = seconds * (i + 0.5) / SAMPLES
            dest = Path(tmp) / f"f{i}.png"
            subprocess.run([config.tool("ffmpeg"), "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
                            "-vf", f"scale={width}:-2", str(dest)], check=False, capture_output=True)
            if dest.exists():
                with Image.open(dest) as im:
                    out.append(np.asarray(im.convert("L"), dtype=np.float32))
    return out


def busyness(frames: list, spot: tuple[float, float], diameter: float, portrait: bool) -> float:
    """How much drawn content (edges: type, cards, lines) a circle at `spot` would cover, worst frame first."""
    import numpy as np

    worst = 0.0
    for f in frames:
        h, w = f.shape
        r = diameter * min(w, h) / 2 * 1.6  # a wide margin: the circle must not crowd the graphics either
        cx, cy = spot[0] * w, spot[1] * h
        x0, x1, y0, y1 = int(max(0, cx - r)), int(min(w, cx + r)), int(max(0, cy - r)), int(min(h, cy + r))
        if x1 - x0 < 4 or y1 - y0 < 4:
            continue
        patch = f[y0:y1, x0:x1]
        gy, gx = np.gradient(patch)
        edges = np.hypot(gx, gy)
        yy, xx = np.mgrid[y0:y1, x0:x1]
        inside = (xx - cx) ** 2 + (yy - cy) ** 2 <= r * r
        worst = max(worst, float((edges[inside] > EDGE).mean()))
    return worst


def choose_spot(gfx: Path, seconds: float, portrait: bool) -> tuple[float, float] | None:
    frames = _frames(gfx, seconds)
    if not frames:
        return None
    scored = [(busyness(frames, s, DIAMETER[portrait], portrait), i, s) for i, s in enumerate(SPOTS[portrait])]
    score, _, spot = min(scored)
    return spot if score <= BUSY_LIMIT else None


def _crop(face: Box | None, src: tuple[int, int], diameter_px: int) -> tuple[int, int, int]:
    """(side, x, y) of the square of source pixels that becomes the circle: head and shoulders, face centred."""
    sw, sh = src
    if face is None:
        face = (0.4, 0.18, 0.6, 0.42)
    fx, fy = (face[0] + face[2]) / 2 * sw, (face[1] + face[3]) / 2 * sh
    side = (face[3] - face[1]) * sh / FACE_SHARE
    side = int(min(max(side, diameter_px * 0.5), sw, sh))
    cx, cy = fx, fy + LIFT * side
    x = int(min(max(cx - side / 2, 0), sw - side))
    y = int(min(max(cy - side / 2, 0), sh - side))
    return side - side % 2, x, y


def _ring(path: Path, diameter: int, ring: int) -> None:
    """The red ring with a soft shadow, as a transparent PNG a little larger than the circle."""
    from PIL import Image, ImageDraw, ImageFilter

    pad = ring * 4
    size = diameter + 2 * pad
    shadow = Image.new("L", (size, size), 0)
    ImageDraw.Draw(shadow).ellipse((pad - ring, pad - ring + ring // 2, pad + diameter + ring, pad + diameter + ring + ring // 2), fill=150)
    ImageDraw.Draw(shadow).ellipse((pad, pad, pad + diameter, pad + diameter), fill=0)
    shadow = shadow.filter(ImageFilter.GaussianBlur(ring))
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    im.putalpha(shadow)
    ImageDraw.Draw(im).ellipse((pad - ring, pad - ring, pad + diameter + ring, pad + diameter + ring), outline=RING, width=ring)
    im.save(path)


def _mask(path: Path, diameter: int) -> None:
    from PIL import Image, ImageDraw

    m = Image.new("L", (diameter * 4, diameter * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, diameter * 4 - 1, diameter * 4 - 1), fill=255)
    m.resize((diameter, diameter), Image.LANCZOS).save(path)


def _card_mask(path: Path, w: int, h: int, radius: int) -> None:
    from PIL import Image, ImageDraw

    m = Image.new("L", (w * 2, h * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, w * 2 - 1, h * 2 - 1), radius * 2, fill=255)
    m.resize((w, h), Image.LANCZOS).save(path)


def desk(canvas: tuple[int, int]) -> tuple[tuple[int, int, int, int], tuple[float, float], float]:
    """((card x, y, w, h) in pixels, circle centre as fractions, circle diameter / short side) for the desk layout."""
    w, h = canvas
    portrait = h > w
    k = DESK_SCALE[portrait]
    cw, ch = int(w * k) // 2 * 2, int(h * k) // 2 * 2
    if portrait:
        cx, cy = (w - cw) // 2, h - ch - int(h * 0.02)
        band = cy  # free band above the card
        return (cx, cy, cw, ch), (0.5, band / 2 / h), min(0.36, band * 0.86 / min(w, h))
    cx, cy = w - cw - int(w * 0.02), (h - ch) // 2
    band = cx
    return (cx, cy, cw, ch), (band / 2 / w, 0.32), min(0.3, band * 0.82 / min(w, h))


def composite(gfx: Path, source: Path, start_s: float, seconds: float, face: Box | None, src_size: tuple[int, int],
              canvas: tuple[int, int], dest_dir: Path) -> Path:
    """The graphic with the creator's speaking circle: in its emptiest corner when one is free, else the desk
    layout (graphic as a card, circle beside it). `face` is the face box in source-frame fractions."""
    portrait = canvas[1] > canvas[0]
    spot = choose_spot(gfx, seconds, portrait)
    card = None
    diameter = DIAMETER[portrait]
    if spot is None:
        card, spot, diameter = desk(canvas)
    w, h = canvas
    dia = int(diameter * min(w, h)) // 2 * 2
    ring = max(4, round(RING_PX * h / 720))
    side, x, y = _crop(face, src_size, dia)
    key = hashlib.sha256(f"{gfx.stat().st_size}:{gfx.stat().st_mtime_ns}:{source.name}:{start_s:.3f}:{seconds:.3f}:"
                         f"{spot}:{card}:{side},{x},{y}:{dia}:{ring}".encode()).hexdigest()[:16]
    dest = dest_dir / f"{gfx.stem}-presenter-{key}.mp4"
    if dest.exists():
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        mask, ring_png, card_png = Path(tmp) / "mask.png", Path(tmp) / "ring.png", Path(tmp) / "card.png"
        _mask(mask, dia)
        _ring(ring_png, dia, ring)
        pad = ring * 4
        cx, cy = round(spot[0] * w), round(spot[1] * h)
        if card:
            kx, ky, kw, kh = card
            _card_mask(card_png, kw, kh, round(min(w, h) * 0.035))
            base = (f"[0:v]scale={w}:{h},setsar=1,split[g1][g2];[g1]scale={w // 6}:-2,boxblur=12:2,scale={w}:{h},eq=brightness=-0.22:saturation=0.8[bg];"
                    f"[g2]scale={kw}:{kh},format=rgba[gc];[4:v]format=gray[cm];[gc][cm]alphamerge[card];"
                    f"[bg][card]overlay={kx}:{ky}[base];")
            stage = "[base]"
        else:
            base, stage = f"[0:v]scale={w}:{h},setsar=1[g0];", "[g0]"
        graph = (f"{base}[1:v]setpts=PTS-STARTPTS,crop={side}:{side}:{x}:{y},scale={dia}:{dia},format=rgba[face];"
                 f"[2:v]format=gray[m];[face][m]alphamerge[disc];"
                 f"{stage}[disc]overlay={cx - dia // 2}:{cy - dia // 2}:shortest=1[a];"
                 f"[a][3:v]overlay={cx - dia // 2 - pad}:{cy - dia // 2 - pad},format=yuv420p[v]")
        partial = dest.with_suffix(".partial.mp4")
        cmd = [config.tool("ffmpeg"), "-v", "error", "-y", "-i", str(gfx),
               "-ss", f"{start_s:.3f}", "-t", f"{seconds + 0.2:.3f}", "-i", str(source),
               "-loop", "1", "-i", str(mask), "-loop", "1", "-i", str(ring_png),
               *(["-loop", "1", "-i", str(card_png)] if card else []),
               "-filter_complex", graph, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium", "-crf", "18",
               "-c:a", "copy", "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(partial)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        if proc.returncode != 0 or not partial.exists():
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"presenter composite failed: {proc.stderr[-400:]}")
        partial.replace(dest)
    return dest
