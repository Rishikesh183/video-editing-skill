"""Q&A moments: the creator answers quick-fire questions on camera (retain or release, trade in, buy or sell, yes or
no) and the graphics play the game show around him. App-native layers over the full face video, so the phone
preview stays one video stream.

From the creator's references (Cricinfo "Quick Singles" retain/release, Cricbuzz trade cards), frame by frame:
- qa-choice: two labelled folders at chest height (green left, red right), a player sticker (white-outlined
  cut-out, blue name plate, yellow price tag) pops in between, and on the verdict it flies into its folder.
- qa-reveal: a dark card in the team colour: label ("TRADE IN"), team logo or name, an arrow, a "?" box and a
  grey question line; on the answer the box fills with the player and the line becomes a name bar.
- qa-title: the series card: a black plate with condensed white and yellow lines.
Every picture is a PNG drawn here once (baked overlays: cheap on the phone). Type is Anton (condensed heavy), like
the references.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import config

QA_TEMPLATES = {"qa-choice", "qa-reveal", "qa-title"}
GREEN, RED, BLUE, YELLOW, INK = "#5E8F5E", "#E8322E", "#1F5FD6", "#FFE23B", "#0C0C10"
OPTION_COLOURS = (GREEN, RED, "#2F6FE0", "#F2A900")
DEFAULT_OPTIONS = ("Retain", "Release")
FLY_US = 450_000  # the sticker's flight into its folder
POP_US = 380_000
TEAM_COLOURS = {  # IPL franchises; anything else falls back to the given hex or blue
    "csk": "#F9CD05", "mi": "#004BA0", "rcb": "#D1171B", "kkr": "#3A225D", "srh": "#F26522", "dc": "#17479E",
    "pbks": "#DD1F2D", "rr": "#EA1A85", "gt": "#B8A26B", "lsg": "#2ABFCB",
}
TEAM_NAMES = {
    "chennai super kings": "csk", "mumbai indians": "mi", "royal challengers bengaluru": "rcb",
    "royal challengers bangalore": "rcb", "kolkata knight riders": "kkr", "sunrisers hyderabad": "srh",
    "delhi capitals": "dc", "punjab kings": "pbks", "rajasthan royals": "rr", "gujarat titans": "gt",
    "lucknow super giants": "lsg",
}


def team_colour(team: str, fallback: str = BLUE) -> str:
    key = str(team or "").strip().lower()
    if key.startswith("#") and len(key) == 7:
        return key.upper()
    key = TEAM_NAMES.get(key, key)
    return TEAM_COLOURS.get(key, fallback)


# ---- drawing ------------------------------------------------------------------------------------------------------


def _font(size: int, name: str = "Anton-Regular.ttf"):
    from PIL import ImageFont

    return ImageFont.truetype(str(config.TEMPLATES / "_shared" / "fonts" / name), max(8, size))


def _fit_font(draw, text: str, max_w: int, size: int, name: str = "Anton-Regular.ttf"):
    while size > 10:
        f = _font(size, name)
        box = draw.textbbox((0, 0), text, font=f)
        if box[2] - box[0] <= max_w:
            return f
        size = int(size * 0.92)
    return _font(10, name)


def _text(draw, xy: tuple[float, float], text: str, font, fill: str, anchor: str = "mm", stroke: int = 0,
          stroke_fill: str = "#000000") -> None:
    draw.text(xy, text, font=font, fill=fill, anchor=anchor, stroke_width=stroke, stroke_fill=stroke_fill)


def _shadow(im, radius: int = 10, offset: tuple[int, int] = (0, 8), opacity: int = 120):
    """The image with a soft drop shadow under it (canvas grown to fit)."""
    from PIL import Image, ImageFilter

    pad = radius * 3
    out = Image.new("RGBA", (im.width + 2 * pad, im.height + 2 * pad), (0, 0, 0, 0))
    alpha = im.getchannel("A").point(lambda a: a * opacity // 255)
    shade = Image.new("RGBA", im.size, (0, 0, 0, 255))
    shade.putalpha(alpha)
    layer = Image.new("RGBA", out.size, (0, 0, 0, 0))
    layer.paste(shade, (pad + offset[0], pad + offset[1]), shade)
    out = Image.alpha_composite(out, layer.filter(ImageFilter.GaussianBlur(radius)))
    out.alpha_composite(im, (pad, pad))
    return out


def _trim(im):
    box = im.getchannel("A").getbbox()
    return im.crop(box) if box else im


def folder_png(label: str, colour: str, dest: Path, width: int = 520) -> Path:
    """A file folder: a pale back sheet with a tab, the coloured front panel leaning back, the label in white."""
    from PIL import Image, ImageDraw

    h = int(width * 0.62)
    im = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    tab_w = int(width * 0.36)
    d.rounded_rectangle((int(width * 0.04), 0, int(width * 0.04) + tab_w, int(h * 0.2)), 10, fill="#E9DFC9")
    d.rectangle((int(width * 0.04), int(h * 0.1), int(width * 0.96), int(h * 0.62)), fill="#F3EBD9")
    d.rectangle((int(width * 0.04), int(h * 0.1), int(width * 0.96), int(h * 0.62)), outline="#C9BC9F", width=3)
    lean = int(width * 0.05)
    front = [(lean, int(h * 0.3)), (width, int(h * 0.3)), (width - lean, h - 4), (0, h - 4)]
    d.polygon(front, fill=colour)
    d.line(front + [front[0]], fill="#1B1B1B", width=5)
    font = _fit_font(d, label, int(width * 0.74), int(h * 0.36))
    _text(d, (width / 2, h * 0.66), label, font, "#FFFFFF", stroke=4, stroke_fill="#1B1B1B")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _shadow(im, 8, (0, 6), 140).save(dest)
    return dest


def sticker_png(cutout: Path | None, name: str, tag: str, colour: str, dest: Path) -> Path:
    """The player as a sticker: the cut-out with a thick white outline, a slanted name plate across its bottom in
    the team colour (yellow name), and a tilted yellow price tag with red figures at its top right."""
    from PIL import Image, ImageDraw, ImageFilter

    body_h = 520
    if cutout and cutout.exists():
        with Image.open(cutout) as src:
            cut = _trim(src.convert("RGBA"))
        if cut.height > 1.25 * cut.width:  # a full-length photo: keep the waist-up part, like a sticker
            cut = _trim(cut.crop((0, 0, cut.width, round(cut.width * 1.15))))
        k = body_h / cut.height
        cut = cut.resize((max(1, round(cut.width * k)), body_h))
        if cut.width > 620:  # a wide crop (arms out): keep the sticker compact
            cut = cut.resize((620, round(body_h * 620 / cut.width)))
    else:  # no photo: a plain silhouette disc with initials
        cut = Image.new("RGBA", (360, 360), (0, 0, 0, 0))
        dd = ImageDraw.Draw(cut)
        dd.ellipse((0, 0, 359, 359), fill=colour)
        initials = "".join(w[0] for w in name.split()[:2]).upper() or "?"
        _text(dd, (180, 180), initials, _font(170), "#FFFFFF")
    outline = 14
    W = cut.width + 2 * outline + 220
    H = cut.height + 2 * outline + 120
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ox, oy = 110, 20
    halo = cut.getchannel("A").point(lambda a: 255 if a > 40 else 0)
    halo_canvas = Image.new("L", (W, H), 0)
    halo_canvas.paste(halo, (ox + outline, oy + outline))
    halo_canvas = halo_canvas.filter(ImageFilter.MaxFilter(2 * outline + 1))
    white = Image.new("RGBA", (W, H), (255, 255, 255, 255))
    white.putalpha(halo_canvas)
    im = Image.alpha_composite(im, white)
    im.alpha_composite(cut, (ox + outline, oy + outline))
    d = ImageDraw.Draw(im)
    # name plate: a parallelogram across the bottom of the cut-out
    if name:
        font = _fit_font(d, name, int(cut.width * 1.05), 64)
        tw = d.textbbox((0, 0), name, font=font)[2]
        pw, ph = max(int(cut.width * 0.82), tw + 70), 86
        cx, top = ox + outline + cut.width / 2, oy + outline + cut.height - ph * 0.55
        slant = 18
        plate = [(cx - pw / 2 + slant, top), (cx + pw / 2 + slant, top), (cx + pw / 2 - slant, top + ph), (cx - pw / 2 - slant, top + ph)]
        d.polygon([(x + 5, y + 6) for x, y in plate], fill=(0, 0, 0, 110))
        d.polygon(plate, fill=colour)
        d.line(plate + [plate[0]], fill="#FFFFFF", width=4)
        _text(d, (cx, top + ph / 2), name, font, YELLOW, stroke=3, stroke_fill="#0B1B3A")
    if tag:
        tag_im = Image.new("RGBA", (260, 120), (0, 0, 0, 0))
        td = ImageDraw.Draw(tag_im)
        td.rectangle((6, 6, 253, 113), fill=YELLOW, outline="#1B1B1B", width=4)
        _text(td, (130, 62), tag, _fit_font(td, tag, 220, 78), "#D7141A")
        tag_im = tag_im.rotate(10, resample=Image.BICUBIC, expand=True)
        im.alpha_composite(tag_im, (min(W - tag_im.width, ox + outline + cut.width - 40), 4))
    dest.parent.mkdir(parents=True, exist_ok=True)
    _shadow(_trim(im), 10, (0, 8), 120).save(dest)
    return dest


def reveal_png(label: str, team: str, logo: Path | None, colour: str, question: str, dest: Path,
               answer: str = "", player: Path | None = None, stamp: str = "") -> Path:
    """The trade card. Without `answer`: label, team, arrow, "?" box and the grey question. With it: the box holds
    the player's cut-out (or a stamp such as NO CHANGE) and the bottom becomes a name bar in the team colour."""
    from PIL import Image, ImageDraw

    W, H = 1000, 380
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, W - 1, H - 1), 22, fill=(12, 12, 16, 236), outline=colour, width=6)
    _text(d, (34, 34), (label or "").upper(), _font(32), colour if colour != "#17479E" else "#8FB4FF", anchor="lm")
    box = (W - 330, 60, W - 70, 300)
    # team side
    if logo and logo.exists():
        with Image.open(logo) as src:
            lg = _trim(src.convert("RGBA"))
        lg.thumbnail((300, 220))
        im.alpha_composite(lg, (int(190 - lg.width / 2), int(180 - lg.height / 2)))
    else:
        words = (team or "").upper().split() or ["?"]
        lines = [" ".join(words[: math.ceil(len(words) / 2)]), " ".join(words[math.ceil(len(words) / 2):])]
        lines = [line for line in lines if line]
        for i, line in enumerate(lines):
            f = _fit_font(d, line, 300, 76 if len(lines) == 1 else 62)
            _text(d, (190, 180 + (i - (len(lines) - 1) / 2) * 66), line, f, "#FFFFFF")
    # arrow pointing from the box to the team (incoming)
    ay = 180
    d.polygon([(372, ay), (410, ay - 26), (410, ay - 9), (470, ay - 9), (470, ay + 9), (410, ay + 9), (410, ay + 26)], fill=YELLOW)
    d.rounded_rectangle(box, 18, fill="#16161C", outline=colour, width=5)
    if answer and player and player.exists():
        with Image.open(player) as src:
            cut = _trim(src.convert("RGBA"))
        bw, bh = box[2] - box[0] - 16, box[3] - box[1] - 10
        cut.thumbnail((bw, bh))
        mask = Image.new("L", (W, H), 0)
        ImageDraw.Draw(mask).rounded_rectangle(box, 18, fill=255)
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        layer.alpha_composite(cut, (int((box[0] + box[2]) / 2 - cut.width / 2), box[3] - 5 - cut.height))
        layer.putalpha(Image.composite(layer.getchannel("A"), Image.new("L", (W, H), 0), mask))
        im = Image.alpha_composite(im, layer)
        d = ImageDraw.Draw(im)
    elif stamp:
        st = Image.new("RGBA", (300, 110), (0, 0, 0, 0))
        sd = ImageDraw.Draw(st)
        sd.rectangle((4, 4, 295, 105), outline=RED, width=7)
        _text(sd, (150, 57), stamp.upper(), _fit_font(sd, stamp.upper(), 260, 70), RED)
        st = st.rotate(8, resample=Image.BICUBIC, expand=True)
        im.alpha_composite(st, (int((box[0] + box[2]) / 2 - st.width / 2), int((box[1] + box[3]) / 2 - st.height / 2)))
    else:
        _text(d, ((box[0] + box[2]) / 2, (box[1] + box[3]) / 2 + 6), "?", _font(170), "#FFFFFF")
    # bottom line: the question, or the answer on a bar in the team colour
    if answer:
        d.rounded_rectangle((0, H - 74, W - 1, H - 1), 22, fill=colour)
        d.rectangle((0, H - 74, W - 1, H - 50), fill=colour)
        ink = "#111111" if colour in (TEAM_COLOURS["csk"], TEAM_COLOURS["gt"]) else "#FFFFFF"
        _text(d, (W / 2, H - 37), answer.upper(), _fit_font(d, answer.upper(), W - 80, 56), ink)
    else:
        _text(d, (W / 2, H - 36), (question or "").upper(), _fit_font(d, (question or "").upper(), W - 120, 50), "#BDBDC4")
    dest.parent.mkdir(parents=True, exist_ok=True)
    _shadow(im, 12, (0, 10), 150).save(dest)
    return dest


def title_png(lines: list[str], highlight: int, dest: Path, width: int = 900) -> Path:
    """The series card: a black rounded plate, centred condensed lines, one of them yellow and bigger."""
    from PIL import Image, ImageDraw

    probe = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
    fonts = [_fit_font(probe, ln.upper(), width - 100, 120 if i == highlight else 84) for i, ln in enumerate(lines)]
    heights = [probe.textbbox((0, 0), ln.upper(), font=f)[3] for ln, f in zip(lines, fonts)]
    H = sum(heights) + 26 * (len(lines) - 1) + 90
    im = Image.new("RGBA", (width, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((0, 0, width - 1, H - 1), 26, fill=(10, 10, 12, 238))
    y = 45
    for i, (ln, f, hgt) in enumerate(zip(lines, fonts, heights)):
        _text(d, (width / 2, y), ln.upper(), f, YELLOW if i == highlight else "#FFFFFF", anchor="mt")
        y += hgt + 26
    dest.parent.mkdir(parents=True, exist_ok=True)
    _shadow(im, 12, (0, 10), 150).save(dest)
    return dest


# ---- layout ---------------------------------------------------------------------------------------------------------


def _size(path: Path) -> tuple[int, int]:
    from PIL import Image

    with Image.open(path) as im:
        return im.size


def _h(path: Path, width: float, canvas: tuple[int, int]) -> float:
    """Canvas-height fraction of a PNG layer `width` (canvas-width fraction) wide."""
    w, h = _size(path)
    return width * canvas[0] / canvas[1] * h / w


def chest(face: tuple[float, float, float, float] | None, portrait: bool) -> float:
    """The first canvas y below the chin: graphics on the chest never cover the face."""
    bottom = face[3] if face else (0.36 if portrait else 0.52)
    bottom += max(0.0, bottom - 0.5) * 0.1  # still clear when a jump zoom (1.1x) tightens the shot
    return min(0.62 if portrait else 0.7, bottom + 0.035)


def option_index(options: list[str], verdict: Any) -> int | None:
    if verdict is None or verdict == "":
        return None
    if isinstance(verdict, (int, float)) and int(verdict) in range(len(options)):
        return int(verdict)
    text = str(verdict).strip().lower()
    for i, o in enumerate(options):
        if o.lower() == text or o.lower().startswith(text) or text.startswith(o.lower()):
            return i
    return None


Still = Callable[[str, Path], str]


def choice(scene_id: str, data: dict[str, Any], start: int, end: int, portrait: bool, canvas: tuple[int, int],
           face, workdir: Path, still: Still, cutout: Path | None) -> tuple[list[dict], list[dict], list[tuple[int, str, float]]]:
    """(images, titles, cues) for one question: folders, the sticker, and the verdict."""
    options = [str(o)[:14] for o in (data.get("options") or DEFAULT_OPTIONS)][:2]
    if len(options) < 2:
        options = list(DEFAULT_OPTIONS)
    colour = team_colour(str(data.get("team") or ""), BLUE)
    name, tag = str(data.get("player") or "").strip()[:24], str(data.get("tag") or "").strip()[:10]
    top = chest(face, portrait)
    sticker = sticker_png(cutout, name, tag, colour, workdir / f"qa-sticker-{scene_id}.png")
    sticker_w = 0.46 if portrait else 0.2
    cap = 0.19 if portrait else 0.36  # tallest the sticker may be (canvas height)
    if _h(sticker, sticker_w, canvas) > cap:
        sticker_w = round(sticker_w * cap / _h(sticker, sticker_w, canvas), 4)
    sh = _h(sticker, sticker_w, canvas)
    if portrait:  # face, then the sticker on his chest, then the folders, then the captions (from 0.72)
        sx, sy = 0.5, min(top + sh / 2, 0.6 - sh / 2)
        fy = min(0.645, sy + sh / 2 + 0.05)
        fx = (0.27, 0.73)
        folder_w = 0.3
    else:  # 16:9: folders at the lower corners, the sticker on the emptier side of the face
        fx, fy, folder_w = (0.12, 0.88), 0.8, 0.16
        right = not face or (face[0] + face[2]) / 2 < 0.5
        sx, sy = (0.72 if right else 0.28), max(0.42, min(0.6, top))
    images: list[dict] = []
    for i, label in enumerate(options):
        png = folder_png(label, OPTION_COLOURS[i], workdir / f"qa-folder-{i}-{label.lower()}.png")
        images.append({"id": f"qf-{i}-{scene_id}", "sourceId": still(f"qa-folder-{i}-{label.lower()}", png),
                       "startUs": start, "endUs": end, "x": fx[i], "y": round(fy, 4), "width": folder_w,
                       "entrance": {"preset": "pop", "durationUs": 300_000}, "exit": {"preset": "fade", "durationUs": 200_000}})
    pick = option_index(options, data.get("verdict"))
    at = start + 250_000
    va = data.get("verdict_at")  # seconds into the video when he says the verdict
    fly = round(float(va) * 1_000_000) if va not in (None, "") else None
    if fly is not None and not at + 600_000 <= fly <= end - 200_000:
        fly = None
    span = end - at
    keys = [{"timeUs": 0, "scale": 0.55, "x": 0.5, "y": 0.5, "opacity": 0.0, "easing": "ease_out"},
            {"timeUs": POP_US, "scale": 1.0, "x": 0.5, "y": 0.5, "opacity": 1.0, "easing": "linear"}]
    cues = [(at, "pop", 0.4)]
    titles: list[dict] = []
    sticker_end = end
    if pick is not None and fly is not None:
        t = fly - at
        dx, dy = fx[pick] - sx, fy - sy
        keys += [{"timeUs": t, "scale": 1.0, "x": 0.5, "y": 0.5, "opacity": 1.0, "easing": "ease_in"},
                 {"timeUs": min(span, t + FLY_US), "scale": 0.3, "x": round(0.5 + dx, 4), "y": round(0.5 + dy, 4),
                  "opacity": 0.0}]
        sticker_end = min(end, fly + FLY_US + 40_000)
        cues.append((fly + FLY_US - 60_000, "click", 0.55))
        label = options[pick].upper()
        titles.append({"id": f"qv-{scene_id}", "text": label, "startUs": fly + FLY_US - 80_000,
                       "endUs": end, "x": fx[pick], "y": round(fy - (0.085 if portrait else 0.11), 4), "size": 40.0,
                       "font": "anton", "bold": True, "color": "#FFFFFF", "capitalize": True, "wrapWidth": 0.4,
                       "decoration": {"background": OPTION_COLOURS[pick], "backgroundOpacity": 1.0, "padding": 6.0,
                                      "cornerRadius": 4.0, "strokeColor": "#000000", "strokeWidth": 0.0},
                       "entrance": {"preset": "slam", "durationUs": 260_000}, "exit": {"preset": "fade", "durationUs": 200_000}})
    else:
        keys.append({"timeUs": span, "scale": 1.03, "x": 0.5, "y": 0.5, "opacity": 1.0})
    images.append({"id": f"qs-{scene_id}", "sourceId": still(f"qa-sticker-{scene_id}", sticker), "startUs": at,
                   "endUs": sticker_end, "x": sx, "y": round(sy, 4), "width": sticker_w, "keys": keys,
                   "exit": {"preset": "fade", "durationUs": 150_000}})
    return images, titles, cues


def reveal(scene_id: str, data: dict[str, Any], start: int, end: int, portrait: bool, canvas: tuple[int, int],
           face, workdir: Path, still: Still, logo: Path | None, cutout: Path | None) -> tuple[list[dict], list[dict], list[tuple[int, str, float]]]:
    colour = team_colour(str(data.get("team") or ""), str(data.get("color") or BLUE))
    label, team = str(data.get("label") or "TRADE IN")[:18], str(data.get("team") or "")[:28]
    question = str(data.get("question") or "WHO COMES IN?")[:28]
    answer, stamp = str(data.get("answer") or "").strip()[:26], str(data.get("stamp") or "").strip()[:14]
    width = 0.9 if portrait else 0.44
    x = 0.5 if portrait else 0.27
    ask = reveal_png(label, team, logo, colour, question, workdir / f"qa-ask-{scene_id}.png")
    h = _h(ask, width, canvas)
    y = (chest(face, portrait) + 0.02 + h / 2) if portrait else 0.74
    y = round(min(0.72 - h / 2 + 0.1, y), 4) if portrait else y
    at = start + 200_000
    va = data.get("answer_at")
    flip = round(float(va) * 1_000_000) if va not in (None, "") and answer else None
    if flip is not None and not at + 500_000 <= flip <= end - 500_000:
        flip = None
    base = {"x": x, "y": y, "width": width}
    images = [{"id": f"qa-{scene_id}", "sourceId": still(f"qa-ask-{scene_id}", ask), "startUs": at,
               "endUs": flip or end, **base, "entrance": {"preset": "zoom_in", "durationUs": 320_000},
               "exit": {"preset": "fade", "durationUs": 120_000} if flip else {"preset": "fade", "durationUs": 220_000}}]
    cues = [(at, "pop", 0.4)]
    if flip is not None:
        done = reveal_png(label, team, logo, colour, question, workdir / f"qa-answer-{scene_id}.png", answer=answer,
                          player=cutout, stamp=stamp if not cutout else "")
        images.append({"id": f"qb-{scene_id}", "sourceId": still(f"qa-answer-{scene_id}", done), "startUs": flip,
                       "endUs": end, **base, "entrance": {"preset": "pop", "durationUs": 260_000},
                       "exit": {"preset": "fade", "durationUs": 220_000}})
        cues.append((flip, "impact" if stamp and not cutout else "ding", 0.45))
    return images, [], cues


def title(scene_id: str, data: dict[str, Any], start: int, end: int, portrait: bool, canvas: tuple[int, int],
          face, workdir: Path, still: Still) -> tuple[list[dict], list[dict], list[tuple[int, str, float]]]:
    lines = [str(s).strip()[:28] for s in (data.get("lines") or []) if str(s).strip()][:3]
    if not lines:
        lines = [str(data.get("text") or "RETAIN OR RELEASE").strip()[:28]]
    hi = int(data.get("highlight", 1 if len(lines) > 1 else 0))
    png = title_png(lines, min(max(0, hi), len(lines) - 1), workdir / f"qa-title-{scene_id}.png")
    width = 0.78 if portrait else 0.4
    h = _h(png, width, canvas)
    y = round(min(0.68, chest(face, portrait) + 0.02 + h / 2), 4) if portrait else 0.7
    return ([{"id": f"qt-{scene_id}", "sourceId": still(f"qa-title-{scene_id}", png), "startUs": start + 150_000,
              "endUs": end, "x": 0.5 if portrait else 0.27, "y": y, "width": width,
              "entrance": {"preset": "zoom_in", "durationUs": 350_000}, "exit": {"preset": "fade", "durationUs": 250_000}}],
            [], [(start + 150_000, "impact", 0.45)])


def merge_folders(images: list[dict[str, Any]], gap_us: int = 1_200_000) -> list[dict[str, Any]]:
    """Back-to-back questions share one pair of folders: the same folder picture continuing within `gap_us` is
    extended instead of popping out and in again."""
    out: list[dict[str, Any]] = []
    folders = sorted((i for i in images if i["id"].startswith("qf-")), key=lambda i: (i["sourceId"], i["startUs"]))
    keep: dict[str, dict[str, Any]] = {}
    drop: set[str] = set()
    for f in folders:
        prev = keep.get(f["sourceId"])
        if prev and f["startUs"] - prev["endUs"] <= gap_us and abs(f["x"] - prev["x"]) < 1e-3 and abs(f["y"] - prev["y"]) < 0.03:
            prev["endUs"] = max(prev["endUs"], f["endUs"])
            drop.add(f["id"])
        else:
            keep[f["sourceId"]] = f
    for i in images:
        if i["id"] not in drop:
            out.append(i)
    return out
