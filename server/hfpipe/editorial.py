"""Native half-screen layouts. One still per scene, with separately timed, editable Android type."""

from __future__ import annotations

import math
import re

from PIL import Image, ImageDraw, ImageOps

from . import halfscreen as hs

PAPER = "#FFF2DB"
INK = "#071820"


def field(name: str, lay: hs.Layout, size=None):
    """A floodlit oval on the desk, a close-up of the ball seam for the feature."""
    im = hs.backdrop(name, size or lay.canvas)
    w, h = lay.canvas
    marks = Image.new("RGBA", im.size)
    d = ImageDraw.Draw(marks)
    ink = hs._rgb(hs.theme(name)["accent"])
    u = min(w, h)
    if name in {"teal", "gold"}:
        x, y = w * .87, h * .83
        for r in (.35, .65, .67, .92):
            d.ellipse((x-r*u, y-.85*r*u, x+r*u, y+.85*r*u), outline=(*ink, 30), width=max(1, round(u/550)))
        for i in range(180):
            a = math.tau * i / 180
            points = [(x + r*u*math.cos(a), y + .85*r*u*math.sin(a)) for r in (.67, .70 if i % 5 == 0 else .68)]
            d.line(points, fill=(*ink, 50), width=max(1, round(u/400)))
    else:
        _seam(d, w, h, (*ink, 32))
    im.alpha_composite(marks)
    return im


def _seam(d, w, h, ink):
    unit = min(w, h)
    for row in range(-3, 4):
        y = .88*h + row*.019*unit
        slope = .45*h/w
        if row == 0:
            d.line((0, y, w, y-slope*w), fill=ink, width=max(1, round(.005*unit)))
        else:
            for x in range(0, w, max(3, round(.024*unit))):
                d.line((x, y-slope*x, x+.012*unit, y-slope*x-.012*unit), fill=ink, width=max(1, round(.004*unit)))


def _photo(kit, item):
    slot = item.get("photo")
    return kit.photo_file(slot) if isinstance(slot, str) and slot.strip() else None


def _ball(width, height):
    """Printed cricket ball close-up, with the six stitch rows projected onto the sphere."""
    import numpy as np

    y, x = np.mgrid[0:height, 0:width].astype(np.float32)
    radius = min(.68*height, .4*width)
    x, y = (x-.59*width)/radius, (y-.53*height)/radius
    z = np.sqrt(np.maximum(0, 1-x*x-y*y))
    # Local coordinates on the leather, tilted across the spread.
    u, v = .8*x-.6*y, .6*x+.8*y
    latitude = .96*v-.28*z
    angle = np.arctan2(u, .28*v+.96*z)
    light = np.clip(.76*z-.28*x-.52*y, 0, 1)
    ink = np.array([79, 8, 22]) + light[..., None]*[145, 46, 26]
    ink[np.abs(latitude) < .023] *= .6
    for row in (-3, -2, -1, 1, 2, 3):
        offset = latitude-row*.055
        stitch = np.abs((angle*12+offset*6) % 1 - .5) < .34
        ink[(np.abs(offset) < .021) & stitch] *= .6
        ink[(np.abs(offset) < .013) & stitch] = (255, 231, 188)
    paper = np.where(((v*15) % 1 < .10)[..., None], [222, 151, 102], [255, 213, 166])
    plate = np.where((z > 0)[..., None], ink, paper)
    plate += np.random.default_rng(47).normal(0, 5, (height, width, 1))
    return Image.fromarray(np.clip(plate, 0, 255).astype(np.uint8))


def _crop(path, w, h):
    with Image.open(path) as src:
        return hs._cover(ImageOps.exif_transpose(src).convert("RGB"), w, h, hs._subject(path))


def _stamp(path):
    return (str(path), path.stat().st_mtime_ns, path.stat().st_size) if path else None


def _ink(draw, box, text, font, colour):
    x, y, w, h = box
    face = hs._font(font, round(h))
    l, t, r, b = face.getbbox(text)
    scale = min(w/max(1, r-l), h/max(1, b-t))
    face = hs._font(font, max(8, int(h*scale)))
    l, t, r, b = face.getbbox(text)
    draw.text((x+(w-r-l)/2, y+(h-b-t)/2), text, font=face, fill=colour)


def _side(path, name, width, height, accent):
    stripe = max(2, round(height*.018))
    cut = round(height*.765)
    card = Image.new("RGB", (width, height), INK)
    d = ImageDraw.Draw(card)
    if path:
        card.paste(_crop(path, width, cut), (0, 0))
    else:
        d.rectangle((0, 0, width, height), accent)
        words = name.split()
        if len(name)>9 and len(words)>1:
            split = min(range(1,len(words)),key=lambda i:abs(len(" ".join(words[:i]))-len(" ".join(words[i:]))))
            for j, line in enumerate((" ".join(words[:split]), " ".join(words[split:]))):
                _ink(d, (.09*width, (.20+.32*j)*height, .82*width, .28*height), line, hs.LABEL, INK)
        else:
            _ink(d, (.09*width, .28*height, .82*width, .44*height), name, hs.LABEL, INK)
        return card
    d.rectangle((0, cut, width, cut+stripe), accent)
    _ink(d, (.045*width, cut+stripe*3, width*.91, height-cut-stripe*5), name, hs.LABEL, PAPER)
    return card


def _pair(kit, cards, width, height):
    paths = [_photo(kit, item) for item in cards]
    names = [str(item["name"]).strip().upper() for item in cards]
    key = hs._key("duel4", names, [_stamp(p) for p in paths], width, height, kit.th["accent"])
    dest = kit.workdir / f"duel-{key}.png"
    if not dest.exists():
        im = Image.new("RGB", (width, height), INK)
        for i, colour in enumerate((PAPER, kit.th["accent"])):
            im.paste(_side(paths[i], names[i], width//2, height, colour), (i*(width-width//2), 0))
        d = ImageDraw.Draw(im)
        mid, y = width//2, height*.4
        d.line((mid, 0, mid, height), fill=INK, width=max(2, round(width*.01)))
        if all(paths):
            r = round(min(width*.064, height*.115))
            d.polygon([(mid-r, y-r*.77), (mid+r*1.22, y-r*.77), (mid+r, y+r*.77), (mid-r*1.22, y+r*.77)], fill=INK)
            _ink(d, (mid-r*.78, y-r*.48, r*1.56, r*.96), "VS", hs.DISPLAY, PAPER)
        im.save(dest)
    return kit.still(f"duel-{key}", dest)


def _line(kit, sid, text, at, end, x, y, width, size, colour, *, font=hs.DISPLAY, entrance="fade", align="center"):
    # Reserve padding at both ends and measure in the same 720-high space as TitleRaster.
    available = width * kit.width_720 - 12
    size = hs._fit(text, size, font, available)
    actual = hs._font(font, int(size)).getlength(text.upper())
    return hs._title(f"sg-{sid}", text, at, end, x, y, size, font, colour, wrapWidth=round(width, 4),
                     alignment=align, stretchX=max(.1, min(1., .92*available/max(actual, 1))),
                     entrance={"preset": entrance, "durationUs": min(300_000, (end-at)//2)})


def _time(value, start, end, fallback):
    # Keep a late reveal readable and never leak a timestamp from an adjacent scene.
    try:
        at = round(float(value)*hs.SECOND)
    except (TypeError, ValueError, OverflowError):
        at = fallback
    if not start <= at <= end:
        at = fallback
    return min(at, end-min(800_000, (end-start)//2))


def _bounds(value):
    # Only plain, comparable quantities. Cricket scores like 72/3 and over notation are not magnitudes.
    match = re.fullmatch(r"(\d{1,6})(?:\s*[-–—]\s*(\d{1,6}))?", value)
    if match:
        low, high = int(match[1]), int(match[2] or match[1])
        if 0 <= low <= high:
            return low, high
    return None


def _chart(sid, start, end, kit, cards, label, values, bounds):
    """One common zero baseline. An outlined tip shows the extent of a range."""
    x, y, right, bottom = kit.lay.stage
    w, h = right-x, bottom-y
    width, height = round(w*kit.lay.canvas[0]), round(.275*h*kit.lay.canvas[1])
    ceiling = max(hi for _, hi in bounds)
    images, titles, hits = [], [], []
    # Both teams are already introduced. Show the empty tracks while the speaker sets up each figure.
    key = hs._key("tracks", width, height, [c["name"] for c in cards], kit.th["accent"])
    dest = kit.workdir / f"tracks-{key}.png"
    if not dest.exists():
        tracks = Image.new("RGBA", (width, round(height*(1+.345/.275))))
        d = ImageDraw.Draw(tracks)
        for i, item in enumerate(cards):
            top = i*(tracks.height-height)
            d.rectangle((0, top, width, top+height-1), INK)
            d.rectangle((.05*width, top+.705*height, .95*width, top+.845*height), "#334554")
            _ink(d, (.045*width, top+.17*height, .39*width, .33*height),
                 hs._clean(item["name"], 24).upper(), hs.LABEL, (PAPER, kit.th["accent"])[i])
        tracks.save(dest)
    images.append(hs._image("sg-tracks-"+sid, kit.still("tracks-"+key, dest), start, end,
                            x+w/2, y+.5425*h, w, "fade", 200_000))
    if label:
        titles.append(_line(kit, "metric-"+sid, label, start, end, x+.5*w, y+.1*h, w, 84*h, PAPER, font=hs.LABEL))
    size = min(hs._fit(v, 112*h, hs.DISPLAY, w*.47*kit.width_720-12) for v in values)
    for i, ((lo, hi), item, value) in enumerate(zip(bounds, cards, values)):
        colour = (PAPER, kit.th["accent"])[i]
        key = hs._key("runs2", width, height, colour, lo, hi, ceiling)
        dest = kit.workdir / f"runs-{key}.png"
        if not dest.exists():
            im = Image.new("RGBA", (width, height))
            d = ImageDraw.Draw(im)
            d.rectangle((0, 0, width*.014, height), colour)
            a, b, u, v = .05*width, .95*width, .705*height, .845*height
            if lo:
                d.rectangle((a, u, a+(b-a)*lo/ceiling, v), colour)
            if hi > lo:
                d.rectangle((a+(b-a)*lo/ceiling, u, a+(b-a)*hi/ceiling, v), outline=colour, width=max(1, width//240))
            im.save(dest)
        at = _time(item.get("at"), start, end, start+(end-start)*(1+3*i)//7)
        hits.append(at)
        cy = y+(.37+.345*i)*h
        images.append(hs._image(f"sg-runs{i}-{sid}", kit.still(f"runs-{key}", dest), at, end,
                                x+w/2, cy, w, "fade", 220_000))
        titles.append(_line(kit, f"value{i}-{sid}", value, at, end, x+.733*w, cy-.044*h, .465*w,
                            size, colour, entrance="pop"))
    return images, titles, [(at, "score_flip", .31) for at in hits]


def duel(sid, data, start, end, kit):
    cards = data.get("cards")
    if not isinstance(cards, list) or len(cards) != 2 or not all(
        isinstance(c, dict) and hs._clean(c.get("name"), 24) and isinstance(c.get("value"), (str, int, float))
        and 0 < len(str(c["value"]).strip()) <= 12 for c in cards
    ):
        # Never invent a missing score or crop a long one. Keep any usable names and photos.
        valid = [c for c in cards if isinstance(c, dict) and c.get("name")] if isinstance(cards, list) else []
        known = [c for c in valid if isinstance(c.get("value"), (int,float,str)) and 0<len(str(c["value"]).strip())<=10]
        if len(known)==1:
            card = known[0]
            images, titles, sounds = hs.build("stage-number", sid, {"label":data.get("label"),
                "value":str(card["value"]), "sub":card["name"], "photo":card.get("photo")}, start, end, kit)
            at = _time(card.get("at"), start, end, start)
            for item in titles+images:
                if item["id"].startswith(("sg-val-", "sg-tile-")):
                    item["startUs"] = max(item["startUs"],at)
            return images, titles, [(max(at,t),name,gain) for t,name,gain in sounds]
        if valid:
            return hs.stage_photos(sid, {"cards": valid[:2], "label": data.get("label")}, start, end, kit)
        return hs.build("stage-text", sid, {"text": data.get("label")}, start, end, kit)
    x, y, right, bottom = kit.lay.stage
    w, h = right-x, bottom-y
    cw, ch = kit.lay.canvas
    cx = x+w/2
    label = hs._clean(data.get("label"), 36)
    values = [str(c["value"]).strip() for c in cards]
    bounds = [_bounds(v) for v in values]
    if (kit.th != hs.theme("teal") and all(bounds) and any(b[1] for b in bounds) and not any(_photo(kit, c) for c in cards)
            and label and not re.search(r"\b(?:over|overs|year|years|rank|position)\b", label, re.I)):
        return _chart(sid, start, end, kit, cards, label, values, bounds)
    top = .18 if label else .04
    source = _pair(kit, cards, round(w*cw), round((.695-top)*h*ch))
    board = hs._image(f"sg-pair-{sid}", source, start, end, cx, y+h*(top+.695)/2, w, "fade", 220_000)
    titles = []
    if label:
        titles.append(_line(kit, "metric-"+sid, label, start, end, cx, y+.078*h, w, 74*h, PAPER, font=hs.LABEL))
    hits = []
    size = min(hs._fit(v, 146*h, hs.DISPLAY, w*.45*kit.width_720-12) for v in values)
    for i, card in enumerate(cards):
        at = _time(card.get("at"), start, end, start+(end-start)*(1+3*i)//7)
        hits.append(at)
        titles.append(_line(kit, f"value{i}-{sid}", values[i], at, end, x+w*(.25+.5*i), y+.847*h, w*.45,
                            size, kit.th["accent"], entrance="pop"))
    return [board], titles, [(max(hits), "score_flip", .32)]


def score_tile(kit, sid, title, end):
    """A mechanical scoreboard behind an editable counter. Side tabs sit outside the digits."""
    w, h = kit.lay.canvas
    height = round(title["size"] * kit.unit * 1.03)
    width = round(height * (.95 if len(title["text"]) == 1 else 1.45))
    key = hs._key("score-tile", width, height, kit.th["accent"])
    path = kit.workdir / f"tile-{key}.png"
    if not path.exists():
        im = Image.new("RGBA", (width, height))
        d = ImageDraw.Draw(im)
        for i, ink in enumerate(("#233347", "#142337")):
            top = i * (height//2 + 1)
            d.rounded_rectangle((0, top, width-1, top+height//2-2), height*.045, ink, outline="#495C70", width=2)
        for x in (.04, .96):
            d.rounded_rectangle(((x-.018)*width, .435*height, (x+.018)*width, .565*height), 2, kit.th["accent"])
        im.save(path)
    return hs._image("sg-tile-"+sid, kit.still("tile-"+key, path), title["startUs"], end,
                     title["x"], title["y"], width/w, "fade", 150_000)


def _movement(visual, width, height, accent):
    """A direction without a fabricated league position, team or historical score."""
    im = Image.new("RGB", (width, height), INK)
    d = ImageDraw.Draw(im)
    for i in range(5):
        y = height*(.1+.17*i)
        d.rectangle((.055*width, y, .945*width, y+.11*height), "#213948")
        d.rectangle((.055*width, y, .082*width, y+.11*height), "#526879")
    for j in range(1 if visual != "change" else 2):
        y = .72 if j else .28
        pts = [(.12, .15), (.38, .15), (.68, .765), (.83, .765)]
        if visual == "change":
            pts = [(.14, y), (.84, y)]
        pts = [(width*(1-x if j else x), height*(1-y if visual == "rise" else y)) for x, y in pts]
        ink = PAPER if j else accent
        d.line(pts, fill=ink, width=max(3, round(.07*height)), joint="curve")
        x, y = pts[-1]
        theta = math.atan2(y-pts[-2][1], x-pts[-2][0])
        d.polygon([(x+height*r*math.cos(theta+a), y+height*r*math.sin(theta+a))
                   for r, a in ((.14, 0), (.14, 2.15), (.14, -2.15))], fill=ink)
    return im


def story(sid, data, start, end, kit):
    story_font = "playfair" if kit.th == hs.theme("claret") else hs.DISPLAY
    x, y, right, bottom = kit.lay.stage
    w, h = right-x, bottom-y
    cw, ch = kit.lay.canvas
    title = hs._clean(data.get("title"), 32)
    payoff = hs._clean(data.get("highlight"), 32)
    kicker = hs._clean(data.get("kicker"), 34)
    path = _photo(kit, data)
    if not title and not payoff:
        title, kicker = kicker, ""
    if not title and not payoff and not path:
        return [], [], []
    visual = data.get("visual")
    subject = " ".join((title, kicker, payoff))
    if not path and visual not in ("rise", "fall", "change") and not re.search(
            r"\b(?:ball|delivery|wickets?|overs?|bowled|swing|seam|spin|yorker)\b", subject, re.I):
        # Keep non-play stories typographic if there is no relevant illustration.
        lines = []
        for part, text, top, size, colour in (("kicker", kicker, .2, 55, kit.th["muted"]),
                                               ("lead", title, .45, 126, PAPER),
                                               ("turn", payoff, .72, 146, kit.th["accent"])):
            if text:
                at = _time(data.get("reveal_at"), start, end, (start+end)//2) if part == "turn" and title else start
                lines.append(_line(kit, part+"-"+sid, text, at, end, x+w/2, y+top*h, w, size*h, colour,
                                   font=hs.LABEL if part == "kicker" else story_font, entrance="slide_up"))
        hs.center_text(lines, kit)
        return [], lines, []
    top = .13 if kicker else .02
    base = .54 if title and payoff else .71 if title or payoff else .96
    width, height = round(w*cw*.975), round((base-top)*h*ch)
    key = hs._key("feature4", visual, _stamp(path), width, height, kit.th["accent"])
    dest = kit.workdir / f"feature-{key}.png"
    if not dest.exists():
        if path:
            im = _crop(path, width, height)
        elif visual in ("rise", "fall", "change"):
            im = _movement(visual, width, height, kit.th["accent"])
        else:
            im = _ball(width, height)
        d = ImageDraw.Draw(im)
        d.rectangle((0, height-max(2, height//34), width, height), kit.th["accent"])
        im.save(dest)
    photo = hs._image(f"sg-feature-{sid}", kit.still(f"feature-{key}", dest), start, end,
                      x+w/2, y+(top+base)*h/2, w*.975, "fade", 260_000,
                      keys=[{"timeUs": 0, "scale": 1., "easing": "ease_out"},
                            {"timeUs": end-start, "scale": 1.025}])
    titles, cues = [], []
    if kicker:
        titles.append(_line(kit, "kicker-"+sid, kicker, start, end, x+w/2, y+.052*h, w*.98, 53*h,
                            kit.th["accent"], font=hs.LABEL, align="left"))
    if title:
        titles.append(_line(kit, "lead-"+sid, title, start, end, x+w/2, y+(.665 if payoff else .85)*h,
                            w*.98, 98*h, PAPER, font=story_font, align="left"))
    if payoff:
        at = _time(data.get("reveal_at"), start, end, start+(end-start)//2) if title else start
        titles.append(_line(kit, "turn-"+sid, payoff, at, end, x+w/2, y+.873*h, w*.98, 117*h,
                            kit.th["accent"], font=story_font, entrance="slide_up", align="left"))
        if visual in ("rise", "fall", "change"):
            cues.append((at, "impact" if visual == "fall" else "page_turn", .22))
        elif path:
            cues.append((start, "shutter", .19))
        elif re.search(r"\bwickets?\b", payoff, re.I):
            cues.append((at, "bails", .24))
    return [photo], titles, cues
