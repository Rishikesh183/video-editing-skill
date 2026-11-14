"""Stat board: the format for ratings, stats lists, rankings and records (the creator's reference
`training_videos/stats_ratings_example.mp4`, "Every edition's sixes king"), frame by frame:

- A white crumpled-paper page fills the frame. A yellow banner across the top holds the series title in heavy black
  italic caps with a small burst after it; it stays put for the whole run of boards.
- Under it, the board's title (the edition, the role, the category) in big black condensed caps, centred. It pops
  in; then a beat of nothing while it is read.
- The player's waist-up cut-out (no outline, soft shadow) appears under the title with a brown pill name plate
  across its bottom (cream ring, white condensed caps).
- The stats land one line at a time, on the words that say them, in black condensed caps ("MATCH - 6",
  "SIX - 13"): no counting, no slide, they simply appear.
- The next board is a hard cut: same paper, same banner, new title. Only the page is shown (the creator's voice
  carries on); captions step aside because the lines are the text.

The page (paper + banner) and the player plate are PNGs drawn here once (baked: cheap on the phone); the title and
lines are app titles so they stay sharp and editable.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from . import config

BOARD = "stat-board"
INK, BANNER, PILL, PILL_RING, HOT = "#111111", "#FFF200", "#7A4A2B", "#F4E3C6", "#D7141A"
TITLE_SIZE = {True: 62.0, False: 58.0}  # app sizes (px at 720 high)
LINE_SIZE = {True: 50.0, False: 46.0}
MAX_LINES = 4
SECOND = 1_000_000


def _fonts() -> Path:
    return config.TEMPLATES / "_shared" / "fonts"


def _font(size: int, name: str = "Anton-Regular.ttf", variation: bytes | None = None):
    from PIL import ImageFont

    f = ImageFont.truetype(str(_fonts() / name), max(8, size))
    if variation:
        try:
            f.set_variation_by_name(variation)
        except (OSError, ValueError):
            pass
    return f


# ---- drawing ------------------------------------------------------------------------------------------------------


def paper(size: tuple[int, int], seed: int = 7):
    """White crumpled paper: the sheet is broken into facets (Voronoi cells) that each catch the light at their own
    angle, with soft shading inside a facet and faint creases where facets meet. Deterministic, so every board
    shares one page."""
    import numpy as np
    from PIL import Image, ImageFilter

    w, h = size
    s = 4  # work at quarter size and scale up: soft folds, fast
    sw, sh = w // s, h // s
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)

    def facets(n: int, level_amp: float, tilt_amp: float, crease: float):
        pts = np.stack([rng.uniform(-10, sw + 10, n), rng.uniform(-10, sh + 10, n)], 1).astype(np.float32)
        d = np.hypot(xx[..., None] - pts[:, 0], yy[..., None] - pts[:, 1])  # (sh, sw, n)
        order = np.argsort(d, axis=2)[..., :2]
        near = np.take_along_axis(d, order, 2)
        cell = order[..., 0]
        # each facet tilts its own way, so the light ramps across it
        tilt = rng.normal(0, 1, (n, 2)).astype(np.float32)
        level = rng.normal(0, 1, n).astype(np.float32)
        dx, dy = xx - pts[cell, 0], yy - pts[cell, 1]
        shade = level_amp * level[cell] + tilt_amp * (tilt[cell, 0] * dx + tilt[cell, 1] * dy)
        edge = np.clip(1 - (near[..., 1] - near[..., 0]) / 1.4, 0, 1)  # 1 on a crease
        return np.clip(shade, -10, 9) - crease * edge

    def blur(a, r: float):  # 8-bit round trip (offset 128): PIL blurs only 8-bit images
        im = Image.fromarray(np.clip(a * 4 + 128, 0, 255).astype(np.uint8), "L").filter(ImageFilter.GaussianBlur(r))
        return (np.asarray(im, np.float32) - 128) / 4

    big = blur(facets(70, 3.0, 0.11, 6.0), 1.1)
    small = blur(facets(260, 1.4, 0.08, 4.0), 0.6)
    base = 241 + big + 0.7 * small
    grey = Image.fromarray(np.clip(base, 210, 252).astype(np.uint8), "L")
    return grey.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(1.0)).convert("RGB")


def _burst(size: int):
    """A small comic burst (the reference's emoji), drawn so no emoji font is needed."""
    import math

    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = size / 2

    def star(r_out: float, r_in: float, fill: str, n: int = 12, turn: float = 0.0) -> None:
        pts = []
        for i in range(n * 2):
            r = r_out if i % 2 == 0 else r_in
            t = turn + math.pi * i / n
            pts.append((c + r * math.cos(t), c + r * math.sin(t)))
        d.polygon(pts, fill=fill)

    star(size * 0.5, size * 0.3, "#E2341D")
    star(size * 0.38, size * 0.22, "#FF9A1F", turn=0.12)
    star(size * 0.24, size * 0.13, "#FFE14D", turn=0.3)
    return im


def page_png(banner: str, canvas: tuple[int, int], dest: Path) -> Path:
    """The board's page: paper with the yellow banner across the top (banner may be empty)."""
    from PIL import Image, ImageDraw

    w, h = canvas
    im = paper(canvas).convert("RGBA")
    banner = banner.strip().upper()[:40]
    if banner:
        top, band = round(h * banner_top(h > w)), round(h * (0.05 if h > w else 0.085))
        ImageDraw.Draw(im).rectangle((0, top, w, top + band), fill=BANNER)
        size = round(band * 0.62)
        font = _font(size, "Montserrat.ttf", b"Black")
        probe = ImageDraw.Draw(Image.new("L", (10, 10)))
        burst = round(band * 0.78)
        while size > 12 and probe.textbbox((0, 0), banner, font=font)[2] + burst * 1.2 > w * 0.9:
            size -= 2
            font = _font(size, "Montserrat.ttf", b"Black")
        box = probe.textbbox((0, 0), banner, font=font)
        tw, th = box[2] - box[0], box[3] - box[1]
        layer = Image.new("RGBA", (tw + 40, th + 40), (0, 0, 0, 0))
        ImageDraw.Draw(layer).text((20 - box[0], 20 - box[1]), banner, font=font, fill=INK)
        k = 0.2  # italic slant
        layer = layer.transform((layer.width + round(layer.height * k), layer.height), Image.AFFINE,
                                (1, k, -layer.height * k, 0, 1, 0), resample=Image.BICUBIC)
        total = layer.width - 40 + burst * 1.15
        x0 = round((w - total) / 2) - 20
        im.alpha_composite(layer, (x0, round(top + band / 2 - layer.height / 2)))
        im.alpha_composite(_burst(burst), (round(x0 + layer.width - 20 + burst * 0.1), round(top + band / 2 - burst / 2)))
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.convert("RGB").save(dest)
    return dest


def _trim(im):
    box = im.getchannel("A").getbbox()
    return im.crop(box) if box else im


def player_png(cutout: Path | None, name: str, dest: Path) -> Path:
    """The player's waist-up cut-out with the brown pill name plate across its bottom and a soft shadow; just the
    pill when there is no cut-out."""
    from PIL import Image, ImageDraw, ImageFilter

    body_h = 560
    cut = None
    if cutout and cutout.exists():
        with Image.open(cutout) as src:
            cut = _trim(src.convert("RGBA"))
        if cut.height > 1.15 * cut.width:  # full length: keep head and chest, like the reference
            cut = _trim(cut.crop((0, 0, cut.width, round(cut.width * 1.05))))
        k = body_h / cut.height
        cut = cut.resize((max(1, round(cut.width * k)), body_h), Image.LANCZOS)
        if cut.width > 760:
            cut = cut.resize((760, round(body_h * 760 / cut.width)), Image.LANCZOS)
    name = name.strip().upper()[:26]
    probe = ImageDraw.Draw(Image.new("L", (10, 10)))
    font = _font(54)
    tw = probe.textbbox((0, 0), name, font=font)[2] if name else 0
    pill_w, pill_h = (max(300, tw + 92), 92) if name else (0, 0)
    cw, ch = (cut.width, cut.height) if cut else (0, 0)
    W = max(cw, pill_w) + 80
    H = ch + (pill_h // 2 if cut else pill_h) + 80
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if cut:
        shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", cut.size, (0, 0, 0, 255))
        sh.putalpha(cut.getchannel("A").point(lambda a: a * 90 // 255))
        shadow.paste(sh, ((W - cw) // 2 + 6, 40 + 10), sh)
        im = Image.alpha_composite(im, shadow.filter(ImageFilter.GaussianBlur(12)))
        im.alpha_composite(cut, ((W - cw) // 2, 40))
    if name:
        top = 40 + ch - pill_h // 2 if cut else 40
        x0 = (W - pill_w) // 2
        box = (x0, top, x0 + pill_w, top + pill_h)
        shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(shade).rounded_rectangle((box[0], box[1] + 8, box[2], box[3] + 8), pill_h // 2, fill=(0, 0, 0, 120))
        im = Image.alpha_composite(im, shade.filter(ImageFilter.GaussianBlur(7)))
        d = ImageDraw.Draw(im)
        d.rounded_rectangle(box, pill_h // 2, fill=PILL)
        inset = 9
        d.rounded_rectangle((box[0] + inset, box[1] + inset, box[2] - inset, box[3] - inset), (pill_h - 2 * inset) // 2,
                            outline=PILL_RING, width=5)
        d.text(((box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + 1), name, font=font, fill="#FFFFFF", anchor="mm")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _trim(im).save(dest)
    return dest


# ---- layout ---------------------------------------------------------------------------------------------------------


def banner_top(portrait: bool) -> float:
    return 0.075 if portrait else 0.05


def _png_h(path: Path, width: float, canvas: tuple[int, int]) -> float:
    from PIL import Image

    with Image.open(path) as im:
        w, h = im.size
    return width * canvas[0] / canvas[1] * h / w


def _times(data: dict[str, Any], key: str, start: int, end: int, n: int, first: int) -> list[int]:
    """When each of `n` items lands: the planner's seconds-into-the-video, kept in order inside the scene; items
    without a usable time share the rest of the scene evenly."""
    raw = data.get(key)
    # Planners write a list of {"at": s}, a list of seconds, or one bare number ("stamp_at": 9).
    raw = raw if isinstance(raw, list) else [] if raw in (None, "") else [raw]
    raw = [x if isinstance(x, dict) else {"at": x} for x in raw]
    out: list[int] = []
    floor = first
    for i in range(n):
        item = raw[i] if i < len(raw) else {}
        at = item.get("at") if isinstance(item, dict) else None
        t = None
        try:
            t = round(float(at) * SECOND) if at not in (None, "") else None
        except (TypeError, ValueError):
            t = None
        if t is not None and start - 1_500_000 <= t <= end:  # said just before the board or late in it: clamp
            t = min(max(t, floor), end - 700_000)
        elif t is not None:
            t = None
        if t is None:
            left = max(1, n - i)
            t = floor + max(300_000, (end - 700_000 - floor) // (left + 1))
            t = min(t, end - 700_000)
        out.append(max(floor, t))
        floor = out[-1] + 300_000
    return out


def lines_of(data: dict[str, Any]) -> list[dict[str, Any]]:
    raw = data.get("lines") or []
    out = []
    for item in raw[:MAX_LINES]:
        if isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            hot = bool(item.get("hot"))
        else:
            text, hot = str(item).strip(), False
        if text:
            out.append({"text": " ".join(text.split())[:24], "hot": hot})
    return out


def build(scene_id: str, data: dict[str, Any], start: int, length: int, canvas: tuple[int, int], workdir: Path,
          still, cutout: Path | None, fit) -> tuple[dict, list[dict], list[dict], list[tuple[int, str, float]]]:
    """(main clip, images, titles, cues) for one board. `fit(text, size, span)` returns the largest app size at
    which one line of Anton fits `span` of the canvas width."""
    w, h = canvas
    portrait = h > w
    end = start + length
    banner = str(data.get("banner") or "").strip()
    key = hashlib.sha256(f"{banner.upper()}:{w}x{h}".encode()).hexdigest()[:10]
    page = workdir / f"board-page-{key}.png"
    if not page.exists():
        page_png(banner, canvas, page)
    main = {"id": f"bd-{scene_id}", "sourceId": still(f"board-page-{key}", page), "inUs": 0, "outUs": length,
            "muted": True}
    images: list[dict] = []
    titles: list[dict] = []
    cues: list[tuple[int, str, float]] = []

    def title(tid: str, text: str, at: int, y: float, size: float, x: float, color: str = INK,
              entrance: dict | None = None) -> dict:
        return {"id": tid, "text": text, "startUs": at, "endUs": end, "x": x, "y": round(y, 4), "size": size,
                "font": "anton", "bold": True, "color": color, "capitalize": True, "wrapWidth": 0.92,
                "decoration": {"strokeColor": "#000000", "strokeWidth": 0.0},
                **({"entrance": entrance} if entrance else {})}

    head = str(data.get("title") or "").strip()[:28]
    title_y = banner_top(portrait) + (0.05 if portrait else 0.085) + (0.075 if portrait else 0.11)
    if head:
        size = fit(head, TITLE_SIZE[portrait], 0.9)
        titles.append(title(f"bt-{scene_id}", head, start + 80_000, title_y, size, 0.5,
                            entrance={"preset": "zoom_in", "durationUs": 220_000}))
        cues.append((start + 80_000, "pop", 0.35))
    rows = lines_of(data)
    slot_name = str(data.get("name") or "").strip()
    first = start + (900_000 if head else 300_000)
    player_at = None
    if cutout or slot_name:
        player_at = _times({"p": [{"at": data.get("photo_at")}]}, "p", start, end, 1, start + 300_000)[0]
        if data.get("photo_at") in (None, ""):
            player_at = min(first, end - 700_000)
    plate = player_png(cutout, slot_name, workdir / f"board-player-{scene_id}.png") if player_at is not None else None
    # Column: title, plate, lines. Portrait stacks; 16:9 puts the plate left and the lines right.
    if portrait:
        px, pw, cap = 0.5, 0.5, 0.25
        p_top = title_y + 0.045
        lx, ly0 = 0.5, p_top + cap + 0.06
    else:
        px, pw, cap = 0.3, 0.26, 0.5
        p_top = title_y + 0.07
        lx, ly0 = 0.66, p_top + 0.12
    if plate is not None:
        if portrait:  # lines stay above the Shorts buttons (captions are off on boards): fewer lines, bigger photo
            step = LINE_SIZE[True] * 1.08 / 720
            cap = max(0.16, min(cap, 0.78 - p_top - 0.05 - max(0, len(rows) - 1) * step))
        ph = _png_h(plate, pw, canvas)
        if ph > cap:
            pw = round(pw * cap / ph, 4)
            ph = cap
        images.append({"id": f"bp-{scene_id}", "sourceId": still(f"board-player-{scene_id}", plate), "startUs": player_at,
                       "endUs": end, "x": px, "y": round(p_top + ph / 2, 4), "width": pw,
                       "keys": [{"timeUs": 0, "scale": 0.9, "opacity": 0.0, "easing": "ease_out"},
                                {"timeUs": 260_000, "scale": 1.0, "opacity": 1.0, "easing": "linear"},
                                {"timeUs": end - player_at, "scale": 1.0, "opacity": 1.0}]})
        cues.append((player_at, "click", 0.4))
        if portrait:
            ly0 = p_top + ph + 0.05
    times = _times(data, "lines", start, end, len(rows), (player_at or first) + 500_000)
    size = min([fit(r["text"], LINE_SIZE[portrait], 0.86 if portrait else 0.5) for r in rows] or [0])
    for i, (row, at) in enumerate(zip(rows, times)):
        titles.append(title(f"bl-{scene_id}-{i}", row["text"], at, ly0 + i * size * 1.08 / 720, size, lx,
                            color=HOT if row["hot"] else INK, entrance={"preset": "pop", "durationUs": 90_000}))
        cues.append((at, "tick" if not row["hot"] else "click", 0.4))
    return main, images, titles, cues
