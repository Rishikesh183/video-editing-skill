"""Half-screen style: the creator never leaves the screen and the graphics never stop (the creator's reference
`training_videos/half-head.mp4`, analysed frame by frame).

- Vertical exports split exactly halfway. The camera fills the bottom edge to edge. Captions sit at the seam.
- The graphics stage above uses a designed backdrop (dark at the top, glowing toward the bottom, film grain and
  a few specks of dust) in one colour theme for the whole video, so the type, the photos and the background match.
- The stage is never empty for long: name titles with a cut-out of the player, photo cards that fill dashed slots,
  big numbers, check-lists that tick off, a paper card with a quote, a question with a picture.
- Type: Anton for names, numbers and headers (white, the payoff word in the theme's accent), a semi-bold sans for
  labels and lists, white pills with dark type for the tags. No outlines: the stage is calm, so the text needs none.

The window is part of a full-canvas stage PNG with a hole in it; the creator's footage stays the main track (one video
stream on the phone), placed under the hole with clip geometry. Moments are app titles plus baked PNG pieces (cards,
rows, stamps) so the overlay count stays within the phone's limit.
"""

from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

STYLE = "half-screen"
EDITIONS = {"match-desk": "teal", "long-read": "claret"}
TEMPLATES = {"stage-title", "stage-photos", "stage-number", "stage-list", "stage-quote", "stage-text",
             "stage-duel", "stage-story", "stage-design", "stage-quiz", "stage-news"}
STAGE_ID = "stage-bg"
SECOND = 1_000_000

# One theme per video, picked to fit the subject (team colours, mood). bg top/bottom = the vertical gradient, glow =
# the light pooling at the bottom, accent = the payoff word / numbers, muted = labels, ring = the circle's ring.
THEMES: dict[str, dict[str, str]] = {
    "gold": {"top": "#090F19", "bottom": "#102036", "glow": "#224068", "accent": "#FFD52F", "muted": "#D3E0ED",
             "ring": "#FFD52F"},
    "teal": {"top": "#041721", "bottom": "#0C3541", "glow": "#17616A", "accent": "#B9FA68", "muted": "#ACD4D2",
             "ring": "#B9FA68"},
    "claret": {"top": "#190F18", "bottom": "#481925", "glow": "#782934", "accent": "#FFBA85", "muted": "#F4CFC3",
               "ring": "#FFBA85"},
    "pitch": {"top": "#07110A", "bottom": "#173D20", "glow": "#326B39", "accent": "#FFDB52", "muted": "#DAEAD7",
              "ring": "#E10600"},
    "navy": {"top": "#050916", "bottom": "#183477", "glow": "#3255A0", "accent": "#FFDA52", "muted": "#DBE5FF",
             "ring": "#FFC72C"},
    "crimson": {"top": "#120408", "bottom": "#601522", "glow": "#99283B", "accent": "#FFDA52", "muted": "#FFE0E4",
                "ring": "#FFFFFF"},
    "night": {"top": "#07080B", "bottom": "#20232B", "glow": "#3F4656", "accent": "#FFA856", "muted": "#DDE2EB",
              "ring": "#FF7A1A"},
    "royal": {"top": "#0B0616", "bottom": "#432679", "glow": "#7B55C9", "accent": "#FFC72C", "muted": "#BCAEDB",
              "ring": "#FFC72C"},
}
DEFAULT_THEME = "pitch"
PAPER, INK, HOT, PILL_INK = "#ECE3D4", "#151515", "#E5322D", "#111111"
DISPLAY, SANS, LABEL = "anton", "poppins", "barlow_condensed"
FRAME = (255, 255, 255, 225)


def theme(name: str) -> dict[str, str]:
    if name in ("quiz-hints","quiz-questions"):
        accent = "#A82325" if name=="quiz-hints" else "#FFDA32"
        return dict(THEMES["gold"],accent=accent,ring=accent)
    return THEMES.get((name or "").strip().lower(), THEMES[DEFAULT_THEME])


@dataclass(frozen=True)
class Layout:
    """Where everything goes, in canvas fractions. window = (x0, y0, x1, y1); stage = the free area for moments."""
    canvas: tuple[int, int]
    circle: bool
    window: tuple[float, float, float, float]
    stage: tuple[float, float, float, float]
    caption_y: float
    caption_size: float
    caption_span: float

    @property
    def portrait(self) -> bool:
        return self.canvas[1] > self.canvas[0]


def layout(canvas: tuple[int, int], source_aspect: float, camera_position: str = "bottom") -> Layout:
    """Portrait projects use a borderless half, independent of input orientation."""
    w, h = canvas
    portrait = h > w
    circle = source_aspect < 1.0
    if portrait:
        if camera_position == "top":
            return Layout(canvas, False, (0., 0., 1., .5), (.05, .545, .95, .965), .5, 22., .86)
        return Layout(canvas, False, (0., .5, 1., 1.), (.05, .035, .95, .455), .5, 22., .86)
    if circle:
        d = 0.62 * h
        cx, cy = 0.25, 0.43
        win = (cx - d / w / 2, cy - d / h / 2, cx + d / w / 2, cy + d / h / 2)
        return Layout(canvas, True, win, (0.52, 0.08, 0.97, 0.92), win[3] + 0.06, 24.0, 0.42)
    ww = 0.48
    wh = ww * w / (16 / 9) / h
    cy = 0.47
    win = (0.03, cy - wh / 2, 0.03 + ww, cy + wh / 2)
    return Layout(canvas, False, win, (0.55, 0.08, 0.97, 0.92), win[3] - 0.04, 20.0, 0.44)


def face_geometry(face: tuple[float, float, float, float] | None, aspect: float, lay: Layout) -> dict[str, float]:
    """Clip geometry that fills the window with the creator's footage. `face` is the face box in source fractions.
    The band shows the whole take when it is the same shape (no crop); the circle frames head and shoulders."""
    w, h = lay.canvas
    c = w / h
    wide = aspect > c
    cover = abs(aspect - c) / c < 0.1
    if cover:
        fw, fh = (aspect / c, 1.0) if wide else (1.0, c / aspect)
    else:
        fw, fh = (1.0, c / aspect) if wide else (aspect / c, 1.0)
    x0, y0, x1, y1 = lay.window
    ww, wh = x1 - x0, y1 - y0
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    s = max(ww / fw, wh / fh)
    f = face or (0.4, 0.2, 0.6, 0.45)
    fcx, fcy, size = (f[0] + f[2]) / 2, (f[1] + f[3]) / 2, max(0.04, f[3] - f[1])
    lift = .015 * wh if lay.portrait else 0.
    if lay.circle:
        s = max(s, 0.42 * wh / (size * fh))  # face height = 42% of the circle
        lift = 0.1 * wh
    # Source fractions -> offset of the face from the clip centre, in canvas fractions at scale s.
    gx = cx - (fcx - 0.5) * fw * s
    gy = cy - lift - (fcy - 0.5) * fh * s
    gx = min(max(gx, x1 - fw * s / 2), x0 + fw * s / 2)  # no gap inside the window
    gy = min(max(gy, y1 - fh * s / 2), y0 + fh * s / 2)
    return {"scale": round(min(s, 4.0), 4), "x": round(min(max(gx, 0.0), 1.0), 4), "y": round(min(max(gy, 0.0), 1.0), 4)}


def caption_style(lay: Layout) -> dict[str, Any]:
    """One active word, with stable line metrics so a highlight never shifts its neighbours."""
    return {"x": (lay.window[0] + lay.window[2]) / 2, "y": round(lay.caption_y, 4), "size": lay.caption_size,
            "wrapWidth": lay.caption_span, "font": "montserrat_black", "bold": True, "color": "#FFFFFF", "capitalize": True,
            "wordStyle": {"pattern": "karaoke", "highlightColor": "#FFD52F", "emphasisScale": 1.0},
            "decoration": {"strokeWidth": 0., "shadow": "none", "background": "#101318",
                           "backgroundOpacity": .94, "cornerRadius": 5., "padding": 3.}}


# ---- drawing ------------------------------------------------------------------------------------------------------


def _rgb(hex_colour: str) -> tuple[int, int, int]:
    s = hex_colour.lstrip("#")
    return int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16)


def _font(font: str, px: int):
    from . import native

    return native._font(font, max(8, px))


def _key(*parts: Any) -> str:
    return hashlib.sha1(repr((DRAW_VERSION, *parts)).encode()).hexdigest()[:12]


DRAW_VERSION = 6  # bump when a drawing changes so cached PNGs refresh


def backdrop(theme_name: str, canvas: tuple[int, int], seed: int = 11):
    """The stage: a vertical gradient (dark top, theme colour below), light pooling at the bottom centre, a soft
    vignette, film grain and a few specks of dust. RGBA, opaque."""
    import numpy as np
    from PIL import Image

    t = theme(theme_name)
    w, h = canvas
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    v = (yy / (h - 1)) ** 1.25
    top, bottom, glow = (np.array(_rgb(t[k]), np.float32) for k in ("top", "bottom", "glow"))
    img = top[None, None, :] * (1 - v[..., None]) + bottom[None, None, :] * v[..., None]
    # light pooling at the bottom centre
    dx, dy = (xx - w * 0.5) / (w * 0.75), (yy - h * 1.02) / (h * 0.55)
    pool = np.clip(1 - np.sqrt(dx * dx + dy * dy), 0, 1) ** 1.6 * 0.45
    img = img * (1 - pool[..., None]) + glow[None, None, :] * pool[..., None]
    # vignette
    vx, vy = (xx / (w - 1) - 0.5) * 2, (yy / (h - 1) - 0.5) * 2
    img *= (1 - 0.28 * np.clip((vx * vx * 0.8 + vy * vy * 0.35), 0, 1))[..., None]
    img += rng.normal(0, 3.2, (h, w, 1)).astype(np.float32)  # grain
    im = Image.fromarray(np.clip(img, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    # dust: a few soft specks, brighter lower down
    from PIL import ImageDraw, ImageFilter

    specks = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(specks)
    unit = h / 1280
    for _ in range(46):
        x, y = rng.uniform(0, w), rng.uniform(h * 0.25, h)
        r = rng.uniform(1.0, 2.6) * unit
        a = int(rng.uniform(30, 90) * (0.5 + 0.5 * y / h))
        d.ellipse((x - r, y - r, x + r, y + r), fill=(255, 255, 255, a))
    im.alpha_composite(specks.filter(ImageFilter.GaussianBlur(0.8 * unit)))
    return im


def stage_png(theme_name: str, lay: Layout, dest_dir: Path) -> Path:
    """The full-canvas stage with the window cut out (transparent) and framed: the creator's footage shows through."""
    from PIL import Image, ImageDraw, ImageFilter

    w, h = lay.canvas
    dest = dest_dir / f"stage-{_key(theme_name, lay)}.png"
    if dest.exists():
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    field_size = (w, h // 2) if lay.portrait else lay.canvas
    if theme_name=="daily-cricket":
        from .bulletin import field
        im = field(lay,field_size)
    elif theme_name.startswith("quiz-"):
        from .quiz import field
        im = field(theme_name,lay,field_size)
    elif theme_name in EDITIONS.values() or theme_name == "gold":
        from .editorial import field
        im = field(theme_name, lay, field_size)
    else:
        im = backdrop(theme_name, field_size)
    if lay.portrait:
        # Keep all four camera corners transparent. No antialiased mask, border or shadow.
        stage = Image.new("RGBA", lay.canvas)
        stage.paste(im, (0, h // 2 if lay.window[1] == 0 else 0))
        stage.save(dest)
        return dest
    x0, y0, x1, y1 = (round(lay.window[0] * w), round(lay.window[1] * h), round(lay.window[2] * w), round(lay.window[3] * h))
    unit = h / 1280
    shadow = Image.new("L", (w, h), 0)
    sd = ImageDraw.Draw(shadow)
    off = round(10 * unit)
    if lay.circle:
        sd.ellipse((x0, y0 + off, x1, y1 + off), fill=170)
    else:
        sd.rounded_rectangle((x0, y0 + off, x1, y1 + off), round(8 * unit), fill=170)
    shadow = shadow.filter(ImageFilter.GaussianBlur(18 * unit))
    dark = Image.new("RGBA", (w, h), (0, 0, 0, 255))
    dark.putalpha(shadow)
    im.alpha_composite(dark)
    # the hole (drawn at 2x and scaled down for a clean edge)
    hole = Image.new("L", (w * 2, h * 2), 255)
    hd = ImageDraw.Draw(hole)
    if lay.circle:
        hd.ellipse((x0 * 2, y0 * 2, x1 * 2, y1 * 2), fill=0)
    else:
        hd.rounded_rectangle((x0 * 2, y0 * 2, x1 * 2, y1 * 2), round(16 * unit), fill=0)
    alpha = hole.resize((w, h), Image.LANCZOS)
    im.putalpha(alpha)
    ring = Image.new("RGBA", (w * 2, h * 2), (0, 0, 0, 0))
    rd = ImageDraw.Draw(ring)
    if lay.circle:
        width = round(7 * unit * 2)
        rd.ellipse((x0 * 2 - width // 2, y0 * 2 - width // 2, x1 * 2 + width // 2, y1 * 2 + width // 2),
                   outline=(*_rgb(theme(theme_name)["ring"]), 255), width=width)
    else:
        width = round(2.2 * unit * 2)
        rd.rounded_rectangle((x0 * 2 - width // 2, y0 * 2 - width // 2, x1 * 2 + width // 2, y1 * 2 + width // 2),
                             round(16 * unit) + width // 2, outline=theme(theme_name)["ring"] if theme_name == "gold" else FRAME, width=width)
    im.alpha_composite(ring.resize((w, h), Image.LANCZOS))
    im.save(dest)
    return dest


def _shadowed(card, unit: float, blur: float = 14, alpha: int = 150, dy: float = 8):
    """The card on a transparent sheet with a soft drop shadow (the sheet is padded to hold it)."""
    from PIL import Image, ImageFilter

    pad = round(blur * 2.2 * unit)
    out = Image.new("RGBA", (card.width + pad * 2, card.height + pad * 2), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    mask = card.getchannel("A").point(lambda a: alpha if a > 8 else 0)
    sh.paste((0, 0, 0, 255), (pad, pad + round(dy * unit)), mask)
    out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur * unit)))
    out.alpha_composite(card, (pad, pad))
    return out, pad


def _cover(photo, box_w: int, box_h: int, subject: tuple[float, float, float, float] | None):
    """Crop a photo to box_w:box_h around its subject (face) and resize."""
    from PIL import Image

    pw, ph = photo.size
    target = box_w / box_h
    if pw / ph > target:
        cw, chh = round(ph * target), ph
    else:
        cw, chh = pw, round(pw / target)
    fx = ((subject[0] + subject[2]) / 2 * pw) if subject else pw / 2
    fy = ((subject[1] + subject[3]) / 2 * ph) if subject else ph * 0.38
    left = min(max(round(fx - cw / 2), 0), pw - cw)
    top = min(max(round(fy - chh * 0.42), 0), ph - chh)
    return photo.crop((left, top, left + cw, top + chh)).resize((box_w, box_h), Image.LANCZOS)


def _subject(path: Path):
    try:
        from .export import photo_subject

        return photo_subject(path)
    except Exception:  # noqa: BLE001 - a centred crop is fine
        return None


def name_tile(first: str, last: str, th: dict[str, str], w: int, h: int, unit: float):
    """What a card shows when its photo never arrived: the player's initials in Anton on a theme-coloured panel with
    an accent ring, so the slot still reads as a designed card, never a hole."""
    from PIL import Image, ImageDraw

    top, bottom = _rgb(th["bottom"]), _rgb(th["top"])
    tile = Image.new("RGB", (w, h))
    d = ImageDraw.Draw(tile)
    for yy in range(h):
        k = yy / max(1, h - 1)
        d.line([(0, yy), (w, yy)], fill=tuple(round(a + (b - a) * k) for a, b in zip(top, bottom)))
    initials = "".join(p[0] for p in (first + " " + last).split() if p[:1].isalnum())[:2].upper() or "?"
    r = round(min(w, h) * 0.34)
    cx, cy = w / 2, h * 0.46
    d.ellipse((cx - r, cy - r, cx + r, cy + r), outline=th["accent"], width=max(3, round(4 * unit)))
    f = _font(DISPLAY, round(r * 0.95))
    d.text((cx, cy), initials, font=f, fill=th["accent"], anchor="mm")
    return tile


def _rgb(colour: str) -> tuple[int, int, int]:
    c = colour.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def card_png(photo: Path | None, first: str, last: str, tag: str, th: dict[str, str], width_px: int, dest_dir: Path,
             ratio: float = 0.78, unit: float = 1.0) -> Path:
    """A photo card: the photo (rounded, thin white border) with the name under it (first name small, surname in
    Anton) and an optional dark tag pill. Without a photo, a name tile takes its place."""
    from PIL import Image, ImageDraw

    stamp = (str(photo), photo.stat().st_mtime) if photo else ("no-photo", th["glow"], th["top"])
    dest = dest_dir / f"card-{_key(*stamp, first, last, tag, th['accent'], width_px, ratio)}.png"
    if dest.exists():
        return dest
    border = max(3, round(4 * unit))
    pw, ph = width_px, round(width_px / ratio)
    if photo is None:
        pic = name_tile(first, last, th, pw - 2 * border, ph - 2 * border, unit)
    else:
        with Image.open(photo) as src:
            pic = _cover(src.convert("RGB"), pw - 2 * border, ph - 2 * border, _subject(photo))
    f_small, f_big, f_tag = _font(LABEL, round(17 * unit)), _font(DISPLAY, round(30 * unit)), _font(LABEL, round(17 * unit))
    gap = round(10 * unit)
    name_h = (round(19 * unit) if first else 0) + (round(36 * unit) if last else 0)
    tag_h = round(34 * unit) if tag else 0
    total = ph + (gap + name_h if name_h else 0) + (gap + tag_h if tag else 0)
    card = Image.new("RGBA", (pw, total), (0, 0, 0, 0))
    m = Image.new("L", (pw * 2, ph * 2), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, pw * 2 - 1, ph * 2 - 1), round(12 * unit) * 2, fill=255)
    frame = Image.new("RGBA", (pw, ph), (255, 255, 255, 255))
    frame.putalpha(m.resize((pw, ph), Image.LANCZOS))
    inner = Image.new("L", (pic.width * 2, pic.height * 2), 0)
    ImageDraw.Draw(inner).rounded_rectangle((0, 0, pic.width * 2 - 1, pic.height * 2 - 1), round(9 * unit) * 2, fill=255)
    pic = pic.convert("RGBA")
    pic.putalpha(inner.resize(pic.size, Image.LANCZOS))
    frame.alpha_composite(pic, (border, border))
    card.alpha_composite(frame)
    d = ImageDraw.Draw(card)
    y = ph + gap
    if first:
        d.text((pw / 2, y), first.upper(), font=f_small, fill=th["muted"], anchor="mt")
        y += round(19 * unit)
    if last:
        d.text((pw / 2, y), last.upper(), font=f_big, fill="#FFFFFF", anchor="mt")
        y += round(36 * unit)
    if tag:
        y += gap
        tw = d.textlength(tag.upper(), font=f_tag) + round(28 * unit)
        x0 = (pw - tw) / 2
        d.rounded_rectangle((x0, y, x0 + tw, y + tag_h), tag_h / 2, fill=(14, 14, 14, 235),
                            outline=(255, 255, 255, 60), width=max(1, round(unit)))
        d.text((pw / 2, y + tag_h / 2), tag.upper(), font=f_tag, fill="#FFFFFF", anchor="mm")
    out, _ = _shadowed(card, unit)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out.save(dest)
    return dest


def slots_png(n: int, slot_w: int, slot_h: int, gap: int, th: dict[str, str], dest_dir: Path, unit: float) -> Path:
    """Empty dashed slots the photo cards drop into (the reference shows the empty frames first)."""
    from PIL import Image, ImageDraw

    dest = dest_dir / f"slots-{_key(n, slot_w, slot_h, gap, th['muted'])}.png"
    if dest.exists():
        return dest
    w = n * slot_w + (n - 1) * gap
    im = Image.new("RGBA", (w * 2, slot_h * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    col = (*_rgb(th["muted"]), 110)
    dash, space, lw = round(14 * unit) * 2, round(9 * unit) * 2, max(2, round(2 * unit)) * 2
    r = round(12 * unit) * 2
    for i in range(n):
        x0 = i * (slot_w + gap) * 2
        x1, y1 = x0 + slot_w * 2 - lw, slot_h * 2 - lw
        # dashed rectangle (corners drawn as quarter arcs)
        for a, b, horizontal, fixed in ((x0 + r, x1 - r, True, lw // 2), (x0 + r, x1 - r, True, y1),
                                        (r, y1 - r, False, x0 + lw // 2), (r, y1 - r, False, x1)):
            p = a
            while p < b:
                q = min(b, p + dash)
                d.line(((p, fixed), (q, fixed)) if horizontal else ((fixed, p), (fixed, q)), fill=col, width=lw)
                p = q + space
        for cx, cy, start in ((x0 + r, r, 180), (x1 - r, r, 270), (x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90)):
            d.arc((cx - r, cy - r, cx + r, cy + r), start, start + 90, fill=col, width=lw)
    dest_dir.mkdir(parents=True, exist_ok=True)
    im.resize((w, slot_h), Image.LANCZOS).save(dest)
    return dest


GOOD_STAMPS = {"RETAIN", "RETAINED", "KEEP", "YES", "BUY", "IN", "STAYS", "SAFE", "PICK", "SIGN"}
GOOD = "#2FB35A"


def stamp_png(text: str, dest_dir: Path, unit: float) -> Path:
    """A rubber stamp (outlined box, Anton caps), tilted: green for a keep/yes verdict, red otherwise."""
    from PIL import Image, ImageDraw

    ink = GOOD if text.strip().upper() in GOOD_STAMPS else HOT
    dest = dest_dir / f"stamp-{_key(text, unit, ink)}.png"
    if dest.exists():
        return dest
    f = _font(DISPLAY, round(40 * unit))
    tw = round(f.getlength(text.upper()))
    pad, lw = round(14 * unit), max(3, round(4 * unit))
    w, h = tw + 2 * pad + 2 * lw, round(62 * unit)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((lw // 2, lw // 2, w - lw, h - lw), round(6 * unit), outline=ink, width=lw)
    d.text((w / 2, h / 2), text.upper(), font=f, fill=ink, anchor="mm")
    im = im.rotate(-7, resample=Image.BICUBIC, expand=True)
    dest_dir.mkdir(parents=True, exist_ok=True)
    im.save(dest)
    return dest


def row_png(i: int, text: str, tag: str, lit: bool, th: dict[str, str], width_px: int, dest_dir: Path,
            unit: float) -> Path:
    """One check-list row: "01  Retirement  [DONE] ✓". Unlit = the dim placeholder of the same row."""
    from PIL import Image, ImageDraw

    dest = dest_dir / f"row-{_key(i, text, tag, lit, th['accent'], th['muted'], width_px)}.png"
    if dest.exists():
        return dest
    h = round(64 * unit)
    im = Image.new("RGBA", (width_px, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    num, f_tag = _font(DISPLAY, round(40 * unit)), _font(SANS, round(16 * unit))
    mute = (*_rgb(th["muted"]), 255 if lit else 95)
    d.text((0, h / 2), f"{i + 1:02d}", font=num, fill=mute, anchor="lm")
    x = round(58 * unit)
    tag_h = round(38 * unit)
    tag_w = max(round(84 * unit), round(d.textlength(tag.upper(), font=f_tag) + 30 * unit)) if tag else round(84 * unit)
    tx = width_px - round(40 * unit) - tag_w
    size = 26
    while size > 14 and d.textlength(text, font=_font(SANS, round(size * unit))) > tx - x - 12 * unit:
        size -= 1
    body = _font(SANS, round(size * unit))
    if lit:
        d.text((x, h / 2), text, font=body, fill=(255, 255, 255, 255), anchor="lm")
    ty = (h - tag_h) / 2
    if lit and tag:
        d.rounded_rectangle((tx, ty, tx + tag_w, ty + tag_h), tag_h / 2, fill="#FFFFFF")
        d.text((tx + tag_w / 2, ty + tag_h / 2), tag.upper(), font=f_tag, fill=PILL_INK, anchor="mm")
        cx, cy, s = width_px - round(17 * unit), h / 2, round(10 * unit)
        d.line(((cx - s, cy), (cx - s * 0.35, cy + s * 0.65), (cx + s, cy - s * 0.8)), fill=th["accent"],
               width=max(3, round(4 * unit)), joint="curve")
    elif not lit:  # the empty dashed tag slot
        col = (*_rgb(th["muted"]), 90)
        dash = round(9 * unit)
        x0 = tx
        while x0 < tx + tag_w:
            d.line(((x0, ty), (min(tx + tag_w, x0 + dash), ty)), fill=col, width=max(1, round(2 * unit)))
            d.line(((x0, ty + tag_h), (min(tx + tag_w, x0 + dash), ty + tag_h)), fill=col, width=max(1, round(2 * unit)))
            x0 += dash * 2
    dest_dir.mkdir(parents=True, exist_ok=True)
    im.save(dest)
    return dest


def paper_png(title: str, source: str, width_px: int, height_px: int, dest_dir: Path, unit: float) -> Path:
    """A cream paper card (a book page, a report): header in Anton, the source on the right, a rule, grey text lines."""
    from PIL import Image, ImageDraw

    dest = dest_dir / f"paper-{_key(title, source, width_px, height_px)}.png"
    if dest.exists():
        return dest
    im = Image.new("RGBA", (width_px, height_px), PAPER)
    d = ImageDraw.Draw(im)
    pad = round(26 * unit)
    head = _font(DISPLAY, round(32 * unit))
    d.text((pad, pad), title.upper(), font=head, fill=INK, anchor="lt")
    small = _font(SANS, round(13 * unit))
    if source and d.textlength(title.upper(), font=head) + d.textlength(source, font=small) + 20 * unit < width_px - 2 * pad:
        d.text((width_px - pad, pad + round(12 * unit)), source, font=small, fill="#6B655C", anchor="rt")
    elif source:  # no room beside the header: under it
        d.text((pad, pad + round(40 * unit)), source, font=small, fill="#6B655C", anchor="lt")
    y = pad + round(62 * unit)
    d.line(((pad, y), (width_px - pad, y)), fill="#CFC5B4", width=max(1, round(2 * unit)))
    y += round(round(150 * unit))  # room for the quote
    k = 0
    while y < height_px - pad - round(10 * unit):
        frac = 0.62 if k % 4 == 2 else 1.0
        d.rounded_rectangle((pad, y, pad + (width_px - 2 * pad) * frac, y + round(7 * unit)), round(4 * unit), fill="#CFC6B6")
        y += round(24 * unit)
        k += 1
    out, _ = _shadowed(im, unit, blur=18, alpha=170, dy=10)
    out = out.rotate(2, resample=Image.BICUBIC, expand=True)
    dest_dir.mkdir(parents=True, exist_ok=True)
    out.save(dest)
    return dest


def faded_cutout(cutout: Path, dest_dir: Path) -> Path:
    """The player's cut-out with the bottom fading out, so a waist-up crop never ends in a hard line."""
    import numpy as np
    from PIL import Image

    dest = dest_dir / f"cut-{_key(str(cutout), cutout.stat().st_mtime)}.png"
    if dest.exists():
        return dest
    with Image.open(cutout) as src:
        im = src.convert("RGBA")
    a = np.asarray(im.getchannel("A"), dtype=np.float32)
    h = a.shape[0]
    ramp = np.clip((h - np.arange(h)) / (h * 0.16), 0, 1)[:, None]
    im.putalpha(Image.fromarray((a * ramp).astype(np.uint8), "L"))
    dest_dir.mkdir(parents=True, exist_ok=True)
    im.save(dest)
    return dest


# ---- moments ------------------------------------------------------------------------------------------------------


@dataclass
class Kit:
    """What a stage moment needs from the exporter."""
    lay: Layout
    th: dict[str, str]
    workdir: Path
    still: Callable[[str, Path], str]
    photo_file: Callable[[str], Path | None]
    cutout_file: Callable[[str], Path | None]

    @property
    def unit(self) -> float:
        """Pixels per 720-high design pixel."""
        return self.lay.canvas[1] / 720

    @property
    def width_720(self) -> float:
        return 720 * self.lay.canvas[0] / self.lay.canvas[1]


def _title(tid: str, text: str, start: int, end: int, x: float, y: float, size: float, font: str, color: str,
           **extra: Any) -> dict[str, Any]:
    t = {"id": tid, "text": text, "startUs": start, "endUs": end, "x": round(x, 4), "y": round(y, 4), "size": size,
         "font": font, "color": color, "bold": True, "capitalize": font != SANS, "wrapWidth": 0.86,
         "decoration": {"strokeColor": "#000000", "strokeWidth": 0.0},
         "exit": {"preset": "fade", "durationUs": 200_000}}
    t.update(extra)
    return t


def _pill(tid: str, text: str, start: int, end: int, x: float, y: float, size: float = 18.0) -> dict[str, Any]:
    return _title(tid, text, start, end, x, y, size, SANS, PILL_INK, capitalize=True, wrapWidth=0.0,
                  decoration={"background": "#FFFFFF", "backgroundOpacity": 1.0, "padding": 9.0, "cornerRadius": 40.0,
                              "strokeColor": "#000000", "strokeWidth": 0.0},
                  entrance={"preset": "pop", "durationUs": 260_000})


def _fit(text: str, preferred: float, font: str, width_720: float, upper: bool = True) -> float:
    """Largest size (<= preferred) at which `text` fits on one line `width_720` wide (design pixels)."""
    from . import native

    size = int(preferred)
    while size > 14:
        box = native._font(font, size).getbbox(text.upper() if upper else text)
        if box[2] - box[0] <= width_720 * 0.92:
            break
        size -= 1
    return float(size)


def _image(iid: str, source: str, start: int, end: int, x: float, y: float, width: float, enter: str = "pop",
           enter_us: int = 320_000, **extra: Any) -> dict[str, Any]:
    out = {"id": iid, "sourceId": source, "startUs": start, "endUs": end, "x": round(x, 4), "y": round(y, 4),
           "width": round(width, 4), "entrance": {"preset": enter, "durationUs": enter_us},
           "exit": {"preset": "fade", "durationUs": 200_000}}
    out.update(extra)
    return out


def _png_h(path: Path) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as im:
        return im.size


def _height(path: Path, width: float, canvas: tuple[int, int]) -> float:
    """Canvas-height fraction of a PNG shown `width` (canvas fraction) wide."""
    pw, ph = _png_h(path)
    return width * canvas[0] * ph / pw / canvas[1]


def _when(data: dict[str, Any], key: str, start: int, end: int, n: int, first: int) -> list[int]:
    from .board import _times

    return _times(data, key, start, end, n, first)


def _clean(value: Any, limit: int) -> str:
    return " ".join(str(value or "").split())[:limit]


def _name_parts(name: str) -> tuple[str, str]:
    words = name.split()
    if len(words) <= 1:
        return "", name
    return " ".join(words[:-1]), words[-1]


def _number(value: Any) -> tuple[float, int] | None:
    from .native import _number as parse

    return parse(value)


Built = tuple[list[dict[str, Any]], list[dict[str, Any]], list[tuple[int, str, float]]]


def stage_title(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """The name title: two lines of Anton (white, then the accent), a sub-line, an optional red stamp and question
    pill; the player's cut-out rises on the right."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    line1, line2 = _clean(data.get("title"), 24), _clean(data.get("highlight"), 24)
    if line1 and not line2 and len(line1.split()) > 1:
        line1, line2 = _name_parts(line1)
    sub, stamp, pill = _clean(data.get("sub"), 40), _clean(data.get("stamp"), 14), _clean(data.get("pill"), 26)
    slot = str(data.get("photo") or "")
    cut = kit.cutout_file(slot) if slot else None
    col = (x1 - x0) * (0.56 if cut else 1.0)
    cx = x0 + col / 2
    align = "left" if cut else "center"
    span = col * kit.width_720
    if not cut and line1 and line2 and not (stamp or pill) and len(line1) <= 5:
        # A short team name can carry a poster on its own when no cut-out was supplied.
        from .editorial import _line
        h = y1-y0
        titles = [_line(kit, "t1-"+sid, line1, start, end, cx, y0+.30*h, col, 255*h, "#FFFFFF"),
                  _line(kit, "t2-"+sid, line2, start+150_000, end, cx, y0+.63*h, col, 147*h, kit.th["accent"],
                        entrance="slide_up")]
        if sub:
            titles.append(_line(kit, "sub-"+sid, sub, start+350_000, end, cx, y0+.82*h, col, 55*h,
                                kit.th["muted"], font=SANS))
        return [], titles, []
    size = min(_fit(w, 76.0, DISPLAY, span) for w in (line1, line2) if w) if (line1 or line2) else 76.0
    y = y0 + (0.075 if kit.lay.portrait else 0.12)
    step = size * 0.98 / 720
    extra = {"alignment": align, "wrapWidth": round(col, 4)}
    bottom = y
    for k, (text, colour) in enumerate(((line1, "#FFFFFF"), (line2, kit.th["accent"]))):
        if not text:
            continue
        titles.append(_title(f"sg-t{k + 1}-{sid}", text, start + 150_000 * k, end, cx, y, size, DISPLAY, colour,
                             entrance={"preset": "slide_up", "durationUs": 380_000}, **extra))
        bottom = y + size * 0.45 / 720
        y += step
    y = bottom + 0.012
    if sub:
        from . import native

        n = len(native._wrap(sub, 17.0, SANS, span * 0.92)) if hasattr(native, "_wrap") else 1
        block = n * 17.0 * 1.25 / 720
        titles.append(_title(f"sg-sub-{sid}", sub, start + 350_000, end, cx, y + 0.008 + block / 2, 17.0, SANS,
                             kit.th["muted"], entrance={"preset": "fade", "durationUs": 300_000}, **extra))
        y += 0.016 + block
    left = x0 + 0.01 if cut else None
    if stamp:
        # A tilted verdict plate drawn as a title, not a picture: the phone allows 32 pictures per project and a
        # run of retain/release calls would use them all up (job 915bcf2b67cd lost 7 of 8 verdicts that way).
        from . import native

        size, pad = 30.0, 10.0
        ink = GOOD if stamp.upper() in GOOD_STAMPS else HOT
        width = (native._font(DISPLAY, round(size)).getlength(stamp.upper()) + 2 * (pad + 6)) / kit.width_720
        sh = (size * 1.17 + 2 * pad) / 720
        at = _when(data, "stamp_at", start, end, 1, start + 900_000)[0] if data.get("stamp_at") else min(end - 700_000, start + 1_400_000)
        sx = (left + width / 2 + 0.01) if left is not None else cx
        titles.append(_title(f"sg-stamp-{sid}", stamp, at, end, sx, y + 0.02 + sh / 2, size, DISPLAY, "#FFFFFF",
                             wrapWidth=0.0, rotation=-6.0,
                             decoration={"background": ink, "backgroundOpacity": 1.0, "padding": pad,
                                         "cornerRadius": 6.0, "strokeColor": "#000000", "strokeWidth": 0.0},
                             entrance={"preset": "pop", "durationUs": 220_000}))
        y += 0.04 + sh
    if pill:
        at = min(end - 600_000, start + 2_000_000)
        px = cx if left is None else left + _pill_width(pill, 17.0, kit) / 2
        titles.append(_pill(f"sg-pill-{sid}", pill, at, end, px, y + 0.035, 17.0))
    if cut:
        png = faded_cutout(cut, kit.workdir)
        pw, ph = _png_h(png)
        max_h = (y1 - y0) + (.02 if kit.lay.portrait else .08)
        width = min((x1 - x0) * 0.62, max_h * kit.lay.canvas[1] * pw / ph / kit.lay.canvas[0])
        h = _height(png, width, kit.lay.canvas)
        cx2 = x1 - width / 2 + 0.03
        cy2 = min(y1+.015 if kit.lay.portrait else 1., y1 + .06) - h / 2
        images.insert(0, _image(f"sg-cut-{sid}", kit.still(f"stage-cut-{slot}", png), start + 200_000, end, cx2, cy2,
                                width, "slide_left", 520_000))
    return images, titles, []


def _pill_width(text: str, size: float, kit: Kit) -> float:
    """Canvas-width fraction of a pill title (text + the plate's padding)."""
    from . import native

    px = native._font(SANS, round(size)).getlength(text.upper()) + 2 * (9.0 + 6)
    return px / kit.width_720


def stage_photos(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """A label and a big accent number over 1-3 dashed slots; the photo cards drop into them as each is named."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    cards = [c for c in (data.get("cards") or []) if isinstance(c, dict) and (c.get("photo") or c.get("name"))][:3]
    found = [(c, kit.photo_file(str(c["photo"])) if c.get("photo") else None) for c in cards]
    label, value = _clean(data.get("label"), 26), _clean(data.get("value"), 8)
    y = y0 + 0.035
    if label:
        titles.append(_title(f"sg-lb-{sid}", label, start, end, (x0 + x1) / 2, y, 26.0, SANS, kit.th["muted"],
                             capitalize=True, entrance={"preset": "fade", "durationUs": 250_000}))
        y += 0.045
    if value:
        parsed = _number(value)
        extra: dict[str, Any] = {"entrance": {"preset": "pop", "durationUs": 300_000}}
        if parsed:
            extra = {"entrance": {"preset": "count_up", "durationUs": 700_000},
                     "counter": {"from": 0.0, "to": parsed[0], "decimals": parsed[1], "prefix": "", "suffix": ""}}
        titles.append(_title(f"sg-val-{sid}", value, start + 200_000, end, (x0 + x1) / 2, y + 0.03, 70.0, DISPLAY,
                             kit.th["accent"], **extra))
        y += 0.09
    if not found:
        return images, titles, []
    n = max(len(found), int(data.get("slots") or 0) if str(data.get("slots") or "").isdigit() else 0)
    n = min(3, max(1, n))
    w, h = kit.lay.canvas
    gap = 0.03
    slot_w = min({1: 0.46, 2: 0.36, 3: 0.27}[n] * (1 if kit.lay.portrait else 0.9), ((x1 - x0) - gap * (n - 1)) / n)
    ratio = 0.78
    top = y + 0.02
    slot_w = min(slot_w, (y1-top)*h*ratio/w)
    slot_px = round(slot_w * w)
    slot_h_px = round(slot_px / ratio)
    xs = [(x0 + x1) / 2 + (i - (n - 1) / 2) * (slot_w + gap) for i in range(n)]
    if n > 1 or len(found) < n:
        png = slots_png(n, slot_px, slot_h_px, round(gap * w), kit.th, kit.workdir, kit.unit)
        images.append(_image(f"sg-slots-{sid}", kit.still(f"stage-slots-{_key(n, slot_px)}", png), start, end,
                             (x0 + x1) / 2, top + slot_h_px / h / 2, (n * slot_px + (n - 1) * round(gap * w)) / w,
                             "fade", 250_000))
    times = _when(data, "cards", start, end, len(found), start + 500_000)
    for i, ((c, path), at) in enumerate(zip(found, times)):
        name = _clean(c.get("name") or str(c["photo"]).replace("_", " "), 28)
        first, last = _name_parts(name)
        png = card_png(path, first, last, _clean(c.get("tag"), 16), kit.th, slot_px, kit.workdir, ratio, kit.unit)
        pw, ph = _png_h(png)
        pad = (pw - slot_px) / 2
        width = pw / w
        cy = top - pad / h + ph / h / 2
        images.append(_image(f"sg-card-{sid}-{i}", kit.still(f"stage-card-{_key(str(path), name, c.get('tag'))}", png),
                             at, end, xs[i], cy, width, "pop", 300_000))
    return images, titles, []


def photo_crop(kit, path, width, height):
    """Cache a fixed crop around the subject, refreshing it when the upload changes."""
    from .editorial import _crop, _stamp
    out = kit.workdir / f"shot-{_key(_stamp(path), width, height)}.png"
    if not out.exists():
        _crop(path, width, height).save(out)
    return out


def _photo_beat(sid, path, start, end, kit, titles):
    """Reserve the photograph first. Wide scenes span the stage, portraits sit beside the type."""
    x,y,r,b = kit.lay.stage
    w,h = kit.lay.canvas
    sw,sh = r-x,b-y
    pw,ph = _png_h(path)
    # Long claims need a full line even with a portrait source.
    side = pw/ph < 1.25 and all(
        _font(t["font"],14).getlength(t["text"].upper() if t["capitalize"] else t["text"])
        <= .92*(sw*.52*kit.width_720-10) for t in titles
    ) and sum(t["id"].startswith("sg-tx") for t in titles)<=1
    photo_w = sw*(.43 if side else 1.)
    photo_h = sh*(.86 if side else .51)
    px,py = x+photo_w/2,y+(sh if side else photo_h)/2
    png = photo_crop(kit,path,round(photo_w*w),round(photo_h*h))
    layer = _image(f"sg-ph-{sid}",kit.still(png.stem,png),start,end,px,py,photo_w,
                   "none",exit={"preset":"none"})
    span = sw*(.52 if side else 1.)
    cx = r-span/2
    # A short context line and the fact share two fixed baselines. The payoff never reflows.
    lines = [t for t in titles if t["id"].startswith("sg-tx")]
    if len(lines)>1:
        lines[0]["text"]=" ".join(t["text"] for t in lines)
        for t in lines[1:]:
            titles.remove(t)
    for t in titles:
        payoff = t["id"].startswith(("sg-val-","sg-hl-"))
        small = t["id"].startswith(("sg-kk-","sg-lb-","sg-sub-","sg-pill-"))
        at = (.62 if payoff else .34) if side else (.85 if payoff else .63)
        if len(titles)==1:
            at = .5 if side else .76
        t.update(x=round(cx,4),y=round(y+at*sh,4),wrapWidth=round(span,4))
        size = (24 if small else 66 if payoff else 42) if side else (22 if small else 56 if payoff else 33)
        t["size"] = _fit(t["text"],size,t["font"],span*kit.width_720-(26 if t["decoration"].get("background") else 8),t["capitalize"])
        if "counter" not in t:
            t["entrance"]={"preset":"fade","durationUs":140000}
        t["exit"]={"preset":"none"}
    # Keep an optional label long enough to read. Successive labels replace one another.
    labels = [t for t in titles if not t["id"].startswith(("sg-val-","sg-hl-"))]
    hold = min(850000 if lines else 1800000,(end-start)//max(1,len(labels)))
    for index,(prev,nxt) in enumerate(zip(labels,labels[1:]),1):
        switch = min(end-hold*(len(labels)-index),max(nxt["startUs"],prev["startUs"]+hold))
        prev["endUs"] = nxt["startUs"] = switch
    if lines:
        for t in titles:
            if t["id"].startswith("sg-hl-"):
                t["startUs"] = min(end-100000,max(t["startUs"],lines[0]["startUs"]+180000))
    return [layer],titles,[]


def stage_number(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """A big number counting up in the accent colour, a label above it, a line under it, a photo card below."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    cx = (x0 + x1) / 2
    label, sub, pill = _clean(data.get("label"), 30), _clean(data.get("sub"), 40), _clean(data.get("pill"), 26)
    prefix, suffix = str(data.get("prefix") or "")[:6], str(data.get("suffix") or "")[:10]
    value = _clean(data.get("value"), 10)
    slot = str(data.get("photo") or "")
    path = kit.photo_file(slot) if slot else None
    y = y0 + 0.04
    if label:
        titles.append(_title(f"sg-lb-{sid}", label, start, end, cx, y, 28.0, SANS, "#FFFFFF",
                             entrance={"preset": "fade", "durationUs": 250_000}))
        y += 0.06
    if value:
        final = f"{prefix}{value}{suffix}"
        size = _fit(final, 80.0 if path else 124.0, DISPLAY, (x1 - x0) * kit.width_720)
        parsed = _number(value)
        extra: dict[str, Any] = {"entrance": {"preset": "pop", "durationUs": 300_000}}
        if parsed:
            count = min(1_000_000, max(500_000, (end - start) // 4))
            extra = {"entrance": {"preset": "count_up", "durationUs": count},
                     "counter": {"from": 0.0, "to": parsed[0], "decimals": parsed[1], "prefix": prefix, "suffix": suffix}}
        titles.append(_title(f"sg-val-{sid}", final, start + 150_000, end, cx, y + size / 720 * 0.45, size, DISPLAY,
                             kit.th["accent"], **extra))
        y += size / 720 * 0.95 + 0.03
    if sub:
        titles.append(_title(f"sg-sub-{sid}", sub, start + 500_000, end, cx, y, 18.0, SANS, kit.th["muted"],
                             entrance={"preset": "fade", "durationUs": 300_000}))
        y += 0.035
    if path and not kit.lay.portrait:
        room = y1 - y - (0.07 if pill else 0.02)
        w, h = kit.lay.canvas
        width = min(0.66 if kit.lay.portrait else 0.32, room * h * 1.3 / w * 0.85)
        if width > 0.33 * (x1 - x0):  # a thumbnail reads as a mistake (relative to the stage: 16:9 stages are narrow)
            png = card_png(path, "", "", "", kit.th, round(width * w), kit.workdir, 1.3, kit.unit)
            ph = _height(png, _png_h(png)[0] / w, kit.lay.canvas)
            at = min(end - 600_000, start + 600_000)
            images.append(_image(f"sg-ph-{sid}", kit.still(f"stage-photo-{_key(str(path), width)}", png), at, end, cx,
                                 y + ph / 2 - 0.01, _png_h(png)[0] / w, "slide_up", 450_000))
            y += ph
    if pill:
        at = min(end - 500_000, start + 1_500_000)
        titles.append(_pill(f"sg-pill-{sid}", pill, at, end, cx, min(y1, y + 0.02)))
    if path and kit.lay.portrait:
        return _photo_beat(sid,path,start,end,kit,titles)
    return images, titles, []


def stage_list(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """A heading and up to four numbered rows; every row shows dim from the start and lights up (tag + tick) when
    it is said."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    rows = []
    for r in (data.get("rows") or [])[:4]:
        if isinstance(r, str):
            r = {"text": r}
        if isinstance(r, dict) and _clean(r.get("text"), 28):
            rows.append(r)
    heading = _clean(data.get("title"), 32)
    w, h = kit.lay.canvas
    y = y0 + 0.035
    if heading:
        titles.append(_title(f"sg-hd-{sid}", heading, start, end, (x0 + x1) / 2, y, 30.0, SANS, "#FFFFFF",
                             alignment="left", wrapWidth=round(x1 - x0, 4),
                             entrance={"preset": "slide_up", "durationUs": 350_000}))
        y += 0.07
    if not rows:
        return images, titles, []
    width_px = round((x1 - x0) * w)
    step = 0.072 if kit.lay.portrait else 0.12
    times = _when({"rows": rows}, "rows", start, end, len(rows), start + 600_000)
    rw = width_px / w
    # Every row dim from the start (one picture: the phone's image budget is small), each lit copy lands on top.
    from PIL import Image

    dims = [row_png(i, "", _clean(r.get("tag"), 10), False, kit.th, width_px, kit.workdir,
                    kit.unit) for i, r in enumerate(rows)]
    row_h = _png_h(dims[0])[1]
    step_px = round(step * h)
    sheet = kit.workdir / f"rows-{_key([str(d) for d in dims], step_px)}.png"
    if not sheet.exists():
        im = Image.new("RGBA", (width_px, step_px * (len(dims) - 1) + row_h), (0, 0, 0, 0))
        for i, d in enumerate(dims):
            with Image.open(d) as part:
                im.alpha_composite(part.convert("RGBA"), (0, i * step_px))
        im.save(sheet)
    top = y + 0.03 - row_h / h / 2
    images.append(_image(f"sg-dim-{sid}", kit.still(f"stage-rows-{_key(str(sheet))}", sheet), start + 200_000, end,
                         (x0 + x1) / 2, top + _png_h(sheet)[1] / h / 2, rw, "fade", 250_000))
    for i, (r, at) in enumerate(zip(rows, times)):
        text, tag = _clean(r.get("text"), 28), _clean(r.get("tag"), 10)
        lit = row_png(i, text, tag, True, kit.th, width_px, kit.workdir, kit.unit)
        images.append(_image(f"sg-row-{sid}-{i}", kit.still(f"stage-row-{_key(str(lit))}", lit), at, end,
                             (x0 + x1) / 2, top + (i * step_px + row_h / 2) / h, rw, "fade", 220_000))
    return images, titles, []


def stage_quote(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """A dark kicker pill, a paper card (a book page, a report) and the quoted words landing in red on it; the
    speaker's cut-out leans in from the bottom right."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    w, h = kit.lay.canvas
    cx = (x0 + x1) / 2
    kicker, header = _clean(data.get("kicker"), 32), _clean(data.get("title"), 20) or "REPORT"
    source, quote = _clean(data.get("source"), 34), _clean(data.get("quote"), 40)
    y = y0 + 0.03
    if kicker:
        titles.append(_title(f"sg-kk-{sid}", kicker, start, end, cx, y, 15.0, SANS, "#FFFFFF", wrapWidth=0.0,
                             decoration={"background": "#0E0E0E", "backgroundOpacity": 0.92, "padding": 9.0,
                                         "cornerRadius": 40.0, "strokeColor": "#000000", "strokeWidth": 0.0},
                             entrance={"preset": "fade", "durationUs": 250_000}))
        y += 0.045
    card_w = 0.8 if kit.lay.portrait else 0.4
    card_h = min(y1 - y - 0.02, 0.36 if kit.lay.portrait else 0.6)
    unit = min(kit.unit, card_h*h/244)
    png = paper_png(header, source, round(card_w * w), round(card_h * h), kit.workdir, unit)
    pw, ph = _png_h(png)
    images.append(_image(f"sg-paper-{sid}", kit.still(f"stage-paper-{_key(str(png))}", png), start + 150_000,
                         end, cx, y + card_h/2, pw / w, "fade", 300_000))
    if quote:
        at = _when({"q": [{"at": data.get("quote_at")}]}, "q", start, end, 1, start + 900_000)[0]
        size = 44.0
        while size > 24 and len(_wrap_lines(f"“{quote}”", size, (card_w * kit.width_720 - 56) * 0.9)) > 2:
            size -= 2
        lines = _wrap_lines(f"“{quote}”", size, (card_w * kit.width_720 - 56) * 0.9)
        size = min(size, (card_h*h-100*unit)/kit.unit/max(1,len(lines)))
        qy = y + (card_h + 90*unit/h - len(lines)*size/720)/2
        for k, line in enumerate(lines):
            titles.append(_title(f"sg-q{k}-{sid}", line, at + 250_000 * k, end, cx, qy + (k + 0.5) * size / 720, size,
                                 DISPLAY, HOT, alignment="left", wrapWidth=round(card_w - 56 / kit.width_720, 4),
                                 entrance={"preset": "pop", "durationUs": 220_000}))
    slot = str(data.get("photo") or "")
    cut = kit.cutout_file(slot) if slot else None
    if cut:
        png = faded_cutout(cut, kit.workdir)
        cw = 0.34 if kit.lay.portrait else 0.16
        ch = _height(png, cw, kit.lay.canvas)
        if ch > 0.3:
            cw *= 0.3 / ch
            ch = 0.3
        at = min(end - 600_000, start + 1_200_000)
        images.append(_image(f"sg-cut-{sid}", kit.still(f"stage-cut-{slot}", png), at, end, x1 - cw / 2,
                             min(y1+.015 if kit.lay.portrait else 1., y1 + .08) - ch / 2, cw, "fade", 350_000))
    return images, titles, []


def _wrap_lines(text: str, size: float, width_720: float) -> list[str]:
    from . import native

    return native._wrap(text, size, DISPLAY, width_720)


def stage_text(sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    """A question or claim: a small kicker, the line in white Anton with the payoff in the accent, an optional
    photo card under it with a pill."""
    images, titles = [], []
    x0, y0, x1, y1 = kit.lay.stage
    cx = (x0 + x1) / 2
    kicker, text, high, pill = (_clean(data.get(k), n) for k, n in (("kicker", 24), ("text", 60), ("highlight", 24), ("pill", 26)))
    y = y0 + 0.035
    if kicker:
        titles.append(_title(f"sg-kk-{sid}", kicker, start, end, cx, y, 22.0, SANS, kit.th["muted"],
                             entrance={"preset": "fade", "durationUs": 250_000}))
        y += 0.045
    span = (x1 - x0) * kit.width_720
    slot = str(data.get("photo") or "")
    path = kit.photo_file(slot) if slot else None
    if text:
        size = 52.0 if path else 66.0  # no photo coming: the words carry the stage
        while size > 26 and len(_wrap_lines(text, size, span * 0.92)) > 2:
            size -= 2
        # One title per line: the stack's spacing is then ours, not the font's (Anton's line gap is huge).
        for k, line in enumerate(_wrap_lines(text, size, span * 0.92)):
            y += size / 720 * 0.5
            titles.append(_title(f"sg-tx{k}-{sid}", line, start + 100_000 + 120_000 * k, end, cx, y, size, DISPLAY,
                                 "#FFFFFF", wrapWidth=round(x1 - x0, 4),
                                 entrance={"preset": "slide_up", "durationUs": 380_000}))
            y += size / 720 * 0.5
        y += 0.006
    if high:
        size = _fit(high, 72.0 if path else 96.0, DISPLAY, span)
        y += size / 720 * 0.55
        titles.append(_title(f"sg-hl-{sid}", high, start + 450_000, end, cx, y, size, DISPLAY, kit.th["accent"],
                             entrance={"preset": "pop", "durationUs": 280_000}))
        y += size / 720 * 0.55
    w, h = kit.lay.canvas
    if path and not kit.lay.portrait:
        room = y1 - y - (0.07 if pill else 0.02)
        width = min(0.6 if kit.lay.portrait else 0.3, room * h * 1.3 / w * 0.85)
        if width > 0.33 * (x1 - x0):  # a thumbnail reads as a mistake (relative to the stage: 16:9 stages are narrow)
            png = card_png(path, "", "", "", kit.th, round(width * w), kit.workdir, 1.3, kit.unit)
            ph = _height(png, _png_h(png)[0] / w, kit.lay.canvas)
            at = min(end - 600_000, start + 700_000)
            images.append(_image(f"sg-ph-{sid}", kit.still(f"stage-photo-{_key(str(path), width)}", png), at, end, cx,
                                 y + ph / 2, _png_h(png)[0] / w, "slide_up", 450_000))
            y += ph
    if pill:
        at = min(end - 500_000, start + 1_500_000)
        titles.append(_pill(f"sg-pill-{sid}", pill, at, end, cx, min(y1, y + 0.02)))
    if path and kit.lay.portrait:
        return _photo_beat(sid,path,start,end,kit,titles)
    return images, titles, []


BUILDERS = {"stage-title": stage_title, "stage-photos": stage_photos, "stage-number": stage_number,
            "stage-list": stage_list, "stage-quote": stage_quote, "stage-text": stage_text}


def stage_warnings(scenes: list) -> list[str]:
    """Cheap checks for exports even when visual review is switched off."""
    issues = []
    previous = None
    for i, scene in enumerate(scenes):
        d = scene.data
        if i == 0 and scene.template == "stage-title" and not any(d.get(k) for k in ("pill", "stamp", "sub")):
            heading = " ".join(str(d.get(k) or "") for k in ("title", "highlight")).strip()
            if heading and "?" not in heading and len(heading.split()) <= 2:
                issues.append(f"{scene.id}: short opening nameplate. Check that the stakes are clear.")
        if scene.template in {"stage-title", "stage-text", "stage-story", "stage-number"}:
            lines = [_clean(d.get(k), 80).casefold() for k in
                     ("title", "highlight", "text", "kicker", "sub", "pill", "stamp", "label", "value") if d.get(k)]
            if len(set(lines)) < len(lines):
                issues.append(f"{scene.id}: repeated wording in the same graphic")
            current = (scene.template, lines, d.get("photo"))
            if lines and current == previous:
                issues.append(f"{scene.id}: repeats the preceding graphic")
            previous = current
        else:
            previous = None
    return issues


def build(template: str, sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    kit.workdir.mkdir(parents=True, exist_ok=True)
    images,titles,cues = _build(template,sid,data,start,end,kit)
    for title in titles:
        # Android defaults to a soft black drop shadow even at zero stroke width.
        # Our stage already provides the backing, including paper, stamps and pills.
        title.setdefault("decoration",{})["shadow"]="none"
    return images,titles,cues


def _build(template: str, sid: str, data: dict[str, Any], start: int, end: int, kit: Kit) -> Built:
    if template == "stage-news":
        from .bulletin import build
        return build(sid,data,start,end,kit)
    if template == "stage-quiz":
        from .quiz import build
        return build(sid,data,start,end,kit)
    if template == "stage-design":
        from .art import stage
        return stage(sid, data, start, end, kit)
    if template in {"stage-duel", "stage-story"}:
        from .editorial import duel, story
        return (duel if template == "stage-duel" else story)(sid, data, start, end, kit)
    images, titles, _ = BUILDERS[template](sid, data, start, end, kit)
    if not images:
        center_text(titles, kit)
        if template == "stage-number":
            from .editorial import score_tile
            for title in titles:
                if title["id"].startswith("sg-val-") and title["text"].isdigit() and len(title["text"]) <= 2:
                    images.append(score_tile(kit, sid, title, end))
    # Use actual rendered events. A missing photo or a plain line of copy should be silent.
    cues = []
    for t in titles:
        if t["id"].startswith("sg-stamp-"):
            cues.append((t["startUs"], "impact", .29))
        elif t["id"].startswith("sg-val-"):
            settle = t["entrance"]["durationUs"] if "counter" in t else 0
            if t["startUs"] + settle < end:
                cues.append((t["startUs"] + settle, "score_flip", .32))
    if images and not cues:
        first = images[0]
        if first["id"].startswith(("sg-cut-", "sg-ph-")):
            cues.append((first["startUs"], "shutter", .19))
        elif first["id"].startswith("sg-paper-"):
            cues.append((first["startUs"], "page_turn", .24))
    return images, titles, cues


def center_text(titles: list[dict[str, Any]], kit: Kit) -> None:
    """A moment with no picture (its photo missing or too small) would sit at the top of the stage and leave the
    lower half bare (the review flagged five such moments on 2026-11-23): move its text block to the middle."""
    if not titles:
        return
    x0, y0, x1, y1 = kit.lay.stage
    top = min(t["y"] - t["size"] * 0.6 / 720 for t in titles)
    bottom = max(t["y"] + t["size"] * 0.6 / 720 for t in titles)
    shift = ((y0 + y1) / 2 - (top + bottom) / 2)
    if shift > 0.01:
        for t in titles:
            t["y"] = round(t["y"] + shift, 4)


def composite(gfx: Path, source: Path, start_s: float, seconds: float, face: tuple[float, float, float, float] | None,
              src_size: tuple[int, int], lay: Layout, theme_name: str, dest_dir: Path) -> Path:
    """A rendered graphic inside the half-screen frame: the creator's footage in the window, the stage around it,
    the graphic shrunk into the stage area (rounded). One MP4, so the phone keeps one video stream and the frame
    never jumps between a graphic and the face."""
    import subprocess
    import tempfile

    from PIL import Image, ImageDraw

    from . import config

    w, h = lay.canvas
    sw, sh = src_size
    geo = face_geometry(face, sw / sh, lay)
    c = w / h
    aspect = sw / sh
    wide = aspect > c
    if abs(aspect - c) / c < 0.1:
        fw, fh = (aspect / c, 1.0) if wide else (1.0, c / aspect)
    else:
        fw, fh = (1.0, c / aspect) if wide else (aspect / c, 1.0)
    vw, vh = round(fw * geo["scale"] * w) // 2 * 2, round(fh * geo["scale"] * h) // 2 * 2
    vx, vy = round(geo["x"] * w - vw / 2), round(geo["y"] * h - vh / 2)
    sx0, sy0, sx1, sy1 = lay.stage
    bw, bh = round((sx1 - sx0) * w), round((sy1 - sy0 + (0 if lay.portrait else .05)) * h)
    gw = min(bw, round(bh * w / h)) // 2 * 2
    gh = round(gw * h / w) // 2 * 2
    gx, gy = round((sx0 + sx1) / 2 * w - gw / 2), round((sy0 if lay.portrait else sy0+.01) * h)
    stage = stage_png(theme_name, lay, dest_dir)
    key = hashlib.sha256(f"{gfx.stat().st_size}:{gfx.stat().st_mtime_ns}:{source.name}:{start_s:.3f}:{seconds:.3f}:"
                         f"{lay}:{theme_name}:{vw},{vh},{vx},{vy}".encode()).hexdigest()[:16]
    dest = dest_dir / f"{gfx.stem}-half-{key}.mp4"
    if dest.exists():
        return dest
    dest_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        mask = Path(tmp) / "round.png"
        m = Image.new("L", (gw * 2, gh * 2), 0)
        ImageDraw.Draw(m).rounded_rectangle((0, 0, gw * 2 - 1, gh * 2 - 1), 0 if lay.portrait else round(18 * h / 720), fill=255)
        m.resize((gw, gh), Image.LANCZOS).save(mask)
        graph = (f"color=c=black:s={w}x{h}:r=30[base];"
                 f"[1:v]setpts=PTS-STARTPTS,scale={vw}:{vh},setsar=1[me];"
                 f"[base][me]overlay={vx}:{vy}:shortest=1[a];"
                 f"[a][2:v]overlay=0:0[b];"
                 f"[0:v]scale={gw}:{gh},setsar=1,format=rgba[g];[3:v]format=gray[gm];[g][gm]alphamerge[gr];"
                 f"[b][gr]overlay={gx}:{gy}:shortest=1,format=yuv420p[v]")
        partial = dest.with_suffix(".partial.mp4")
        cmd = [config.tool("ffmpeg"), "-v", "error", "-y", "-i", str(gfx),
               "-ss", f"{start_s:.3f}", "-t", f"{seconds + 0.2:.3f}", "-i", str(source),
               "-loop", "1", "-i", str(stage), "-loop", "1", "-i", str(mask),
               "-filter_complex", graph, "-map", "[v]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium",
               "-crf", "18", "-c:a", "copy", "-t", f"{seconds:.3f}", "-movflags", "+faststart", str(partial)]
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
        if proc.returncode != 0 or not partial.exists():
            partial.unlink(missing_ok=True)
            raise RuntimeError(f"half-screen composite failed: {proc.stderr[-400:]}")
        partial.replace(dest)
    return dest


def hold_until_next(scenes: list, gap: float = float("inf")) -> list:
    """Stage moments run on until the next one starts, however far away it is, so the stage is never left empty
    (a 6 s gap showed a bare backdrop on 2026-11-15). Overlaps end where the next moment begins."""
    from .plan import scene_photo_slots
    ordered = sorted(scenes, key=lambda s: s.start)
    uses = Counter(slot for scene in ordered for slot in set(scene_photo_slots(scene)))
    columns = {}
    out = []
    for i, scene in enumerate(ordered):
        cards = scene.data.get("cards")
        if (i and scene.template=="stage-design" and scene.data.get("look")=="paper"
                and cards and not scene_photo_slots(scene) and scene.data.get("photo") is None):
            # A price followed by analysis of that same named player can share the shot.
            # Require the name in the slot, previous label AND new headline. No fuzzy matches.
            prev = ordered[i-1]
            slot = prev.data.get("photo")
            if (prev.template=="stage-number" and isinstance(slot,str) and slot.endswith("_action")
                    and uses[slot]==1 and abs(prev.end-scene.start)<.2):
                def words(text):
                    return set(re.findall(r"[a-z]{4,}",str(text).lower()))
                subject = words(slot[:-7]) - {"team","players","player","match","cricket","batting","bowling","field","photo"}
                if subject & words(prev.data.get("label")) & words(scene.data.get("title")):
                    scene = scene.model_copy(update={"data":{**scene.data,"photo":slot}})
                    uses[slot]+=1
        if scene.template == "stage-duel" and isinstance(cards,list) and len(cards)==2 and all(
                isinstance(c,dict) and c.get("name") for c in cards):
            sides = [str(c["name"]).strip().casefold() for c in cards]
            if columns.get(sides[0]) == 1 or columns.get(sides[1]) == 0:
                scene = scene.model_copy(update={"data":{**scene.data, "cards":cards[::-1]}})
                sides.reverse()
            columns = {name:idx for idx,name in enumerate(sides)}
        nxt = ordered[i + 1] if i + 1 < len(ordered) else None
        if scene.template in TEMPLATES and nxt is not None and nxt.start - scene.end <= gap:
            scene = scene.model_copy(update={"end": nxt.start})
        out.append(scene)
    return out


def sequence_titles(titles, lay):
    """Show supporting lines on the next beat. Keep a spoken score or verdict on its own cue."""
    if not titles or titles[0]["id"].startswith(("sg-art-","sg-quiz-","sg-news-")):
        return
    start = min(t["startUs"] for t in titles)
    end = max(t["endUs"] for t in titles)
    # A short question can introduce the next scene, but the number needs its unit for most of this shot.
    if any(t["id"].startswith("sg-val-") for t in titles) and any(t["id"].startswith("sg-lb-") for t in titles):
        for t in titles:
            if t["id"].startswith("sg-pill-") and not t.get("wrapWidth"):
                t["startUs"] = max(t["startUs"],end-min(1_100_000,(end-start)//4))
    # Lines from the same sentence belong in a single editable text item. Never retire a word mid-thought.
    lines = [t for t in titles if t["id"].startswith("sg-tx")]
    if len(lines)>1 and len(titles)>2:
        lead = lines[0]
        lead["text"] = " ".join(t["text"] for t in lines)
        lead["y"] = round((lead["y"]+lines[-1]["y"])/2,4)
        lead["size"] = _fit(lead["text"],lead["size"],lead["font"],lead["wrapWidth"]*720*lay.canvas[0]/lay.canvas[1])
        for line in lines[1:]:
            titles.remove(line)
    pair = [t for t in titles if t["id"].startswith(("sg-t1-", "sg-t2-"))]
    details = [t for t in titles if t not in pair]
    if len(pair)==2 and len(details)==1 and details[0]["id"].startswith("sg-sub-"):
        if pair[1]["text"].endswith("?"):
            change = (start+end)//2
            pair[1]["endUs"] = change
            details[0]["startUs"] = max(change,details[0]["startUs"])
            details[0]["y"] = pair[1]["y"]
            details[0]["color"] = pair[1]["color"]
            return
        # Keep a name and its role together for the whole shot, even without the optional picture.
        name, second = pair
        name["text"] += " " + second["text"]
        span = name["wrapWidth"]*720*lay.canvas[0]/lay.canvas[1]
        name["size"] = _fit(name["text"],name["size"],name["font"],span)
        name["y"] = round((lay.stage[1]+lay.stage[3])/2-.04,4)
        details[0]["y"] = round(name["y"]+name["size"]*.6/720+.045,4)
        details[0]["color"] = second["color"]
        titles.remove(second)
        return
    if len(pair)==2 and details:
        # Give the opener a full reading interval. If a verdict has a cue, it owns the cut.
        change = next((t["startUs"] for t in details if t["id"].startswith("sg-stamp-")), (start+end)//2)
        change = max(change, max(t["startUs"] for t in pair)+50_000)
        if len(details)==1:
            change = max(change, details[0]["startUs"])
        for t in pair:
            t["endUs"] = min(t["endUs"],change)
        for t in details:
            t["startUs"] = max(change,t["startUs"])
        # Centre the second beat in the same text column, keeping a cutout beside it.
        top, bottom = lay.stage[1], lay.stage[3]
        for i,t in enumerate(details):
            t["y"] = round((top+bottom)/2 + (i-(len(details)-1)/2)*.11,4)
            if t["id"].startswith("sg-sub-"):
                span = t["wrapWidth"]*720*lay.canvas[0]/lay.canvas[1]
                t["size"] = _fit(t["text"],32,t["font"],span,upper=False)
    # The shared metric introduces the comparison, then gives way to the two values.
    # Retire a kicker first so that a timed payoff stays paired with its lead.
    active = []
    for title in sorted(titles,key=lambda t:t["startUs"]):
        at = title["startUs"]
        active = [t for t in active if t["endUs"] > at]
        if len(active)>=2:
            old = next((t for t in active if t["id"].startswith(("sg-kk-", "sg-kicker-", "sg-metric-", "sg-sub-"))),active[0])
            old["endUs"] = at
            active.remove(old)
        active.append(title)


def fill_stage(moments: list, total: int, taken: list[tuple[int, int]] = ()) -> None:
    """Last guard after building: whatever was skipped or planned short, the previous moment holds over the gap, the
    first one is up from 0 and the last one runs to the end. Moves only the edges that sat on a moment's own ends.
    `taken` = spans where a rendered explainer already fills the stage (never covered)."""
    spans = []
    for m in moments:
        items = [x for x in m.images + m.titles]
        if items:
            spans.append((min(x["startUs"] for x in items), max(x["endUs"] for x in items), items))
    spans.sort(key=lambda s: s[0])
    for i, (start, end, items) in enumerate(spans):
        until = spans[i + 1][0] if i + 1 < len(spans) else total
        until = min([until] + [a for a, b in taken if a >= end])
        if end < until:
            for x in items:
                if x["endUs"] == end:
                    x["endUs"] = until
        if i == 0 and start > 0:
            since = max([0] + [b for a, b in taken if b <= start])
            for x in items:
                if x["startUs"] == start:
                    x["startUs"] = since


def adapt(scene):
    """Moments made for the full-frame styles, redrawn as stage moments so a half-screen video never loses them:
    qa-choice/qa-reveal -> stage-title (player cut-out, verdict stamp on the word), qa-title -> stage-title,
    headline -> stage-text. Anything else is returned unchanged."""
    d, kind = scene.data, scene.template
    new: dict[str, Any] | None = None
    if kind == "qa-choice":
        options = [str(o) for o in d.get("options") or ["Retain", "Release"]][:2]
        new = {"title": str(d.get("player") or ""), "photo": d.get("photo") or "",
               "sub": " or ".join(options) + "?", "pill": str(d.get("tag") or "")}
        if d.get("verdict"):
            new |= {"stamp": str(d["verdict"]), "stamp_at": d.get("verdict_at")}
    elif kind == "qa-reveal":
        new = {"title": str(d.get("answer") or d.get("team") or ""), "photo": d.get("photo") or "",
               "sub": str(d.get("question") or "Who comes in?"), "pill": str(d.get("label") or ""),
               "stamp": str(d.get("stamp") or ""), "stamp_at": d.get("answer_at")}
    elif kind == "qa-title":
        lines = [str(x) for x in d.get("lines") or [] if str(x).strip()]
        if lines:
            hi = d.get("highlight") if isinstance(d.get("highlight"), int) and 0 <= d["highlight"] < len(lines) else len(lines) - 1
            rest = [x for i, x in enumerate(lines) if i != hi]
            new = {"title": rest[0] if rest else "", "highlight": lines[hi], "sub": " · ".join(rest[1:])}
    elif kind == "headline":
        text = str(d.get("text") or d.get("title") or "")
        if text:
            new = {"text": text, "highlight": str(d.get("highlight") or ""), "kicker": str(d.get("kicker") or "")}
            return scene.model_copy(update={"template": "stage-text", "mode": "overlay", "data": new})
    if new is None:
        return scene
    return scene.model_copy(update={"template": "stage-title", "mode": "overlay",
                                    "data": {k: v for k, v in new.items() if v not in (None, "")}})
