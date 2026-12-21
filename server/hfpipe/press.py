"""Single-frame versions of the motion desk. Only supplied photography and native type."""
import io
import json
import re
import threading
import uuid
from functools import lru_cache
from typing import Literal, get_args

from PIL import Image, ImageDraw, ImageEnhance, ImageOps
from pydantic import BaseModel, Field

from . import config, halfscreen as hs, store

SIZES = {"4:5": (1080, 1350), "1:1": (1080, 1080), "16:9": (1280, 720), "9:16": (1080, 1920)}
Layout = Literal["news", "quote", "squad", "split", "stat", "breaking", "statement", "announcement", "report"]
LAYOUTS = get_args(Layout)
WHITE, INK = "#FAF9F4", "#09121D"


class Design(BaseModel):
    layout: Layout = "news"
    variant: Literal["classic", "alternate"] = "classic"
    theme: str = Field(default="gold", max_length=20)
    headline: str = Field(default="", max_length=90)
    accent: str = Field(default="", max_length=48)
    detail: str = Field(default="", max_length=360)
    credit: str = Field(default="", max_length=88)
    names: list[str] = Field(default_factory=list, max_length=24)
    photo: str = Field(default="", max_length=220)
    why: str = Field(default="", max_length=240)
    ratio: Literal["4:5", "1:1", "16:9", "9:16"] = "4:5"
    x: float = Field(default=.5, ge=0, le=1)
    y: float = Field(default=.32, ge=0, le=1)
    zoom: float = Field(default=1, ge=1, le=3)
    tone: Literal["natural", "mono", "punch"] = "natural"
    version: str = ""  # Returned by the phone with edits, even after replacing/removing a cover photo.


def schema(cover=False):
    fields = {k: {"type": "string"} for k in ("headline", "accent", "detail", "credit", "photo", "why")}
    fields["theme"] = {"type": "string", "enum": list(hs.THEMES)}
    fields["layout"] = {"type": "string", "enum": ["news", "split", "stat"] if cover else list(LAYOUTS)}
    if cover:
        fields["slot"] = {"type": "string"}
        fields["support_slots"] = {"type":"array", "items":{"type":"string"}, "maxItems":2}
        fields["scope"] = {"type":"string", "enum":["roundup","comparison","feature","figure"]}
    else:
        fields["names"] = {"type": "array", "items": {"type": "string"}}
    return {"type": "object", "additionalProperties": False, "required": list(fields), "properties": fields}


def _clean(value):
    return " ".join(str(value or "").split())


_UNCONFIRMED = re.compile(
    r"\b(?:unconfirmed|rumou?rs?|rumou?red|reportedly|speculation|in talks|linked with|"
    r"could (?:join|sign|leave|move|replace)|may (?:join|sign|leave|move|replace)|"
    r"(?:has|have|is|are) (?:yet to confirm|not confirmed)|neither (?:club|side|team) has confirmed)\b")
_URGENT = re.compile(r"\b(?:breaking|just (?:in|confirmed|announced|suspended|called off)|"
                     r"effective immediately|(?:play|match|game) (?:has been |is )?(?:suspended|halted|abandoned))\b")


def _editorial_layout(kind, evidence, fields, names):
    # A reported transfer must not acquire a confirmed badge just because a post starts with BREAKING.
    if kind == "quote" or names:
        return kind
    if _UNCONFIRMED.search(evidence) and kind in ("breaking", "announcement", "news", "split"):
        kind = "report"
    if kind == "breaking" and not _URGENT.search(evidence):
        kind = "news"
    if kind == "report":
        if fields["credit"] and fields["credit"].casefold() not in evidence:
            raise ValueError("The report source was not in the story. Paste the original attribution.")
        title = (fields["headline"]+" "+fields["accent"]).casefold()
        if re.search(r"\b(?:confirmed|official|signs|signed|appointed|joins|leaves)\b", title) and not re.search(
                r"\b(?:not|might|may|could|reportedly|would)\b", title):
            raise ValueError("The headline presents an unconfirmed report as fact. Keep the qualification.")
    if kind == "squad" and re.search(r"\b(?:list|names|players|roster)\b.{0,32}\b(?:not available|not yet|pending|awaited)\b", evidence):
        if not re.search(r"\b(?:not|awaited|pending|unavailable|yet)\b", fields["detail"], re.I):
            fields["detail"] = (fields["detail"].rstrip(".")+". " if fields["detail"] else "")+"Player list pending."
    return kind


def from_ai(data, source, cover=False):
    fields = {k: _clean(data.get(k)) for k in ("headline", "accent", "detail", "credit", "photo", "why", "theme")}
    types = schema(cover)["properties"]["layout"]["enum"]
    kind = data.get("layout") if data.get("layout") in types else "news"
    if fields["theme"] not in hs.THEMES:
        fields["theme"] = "gold"
    evidence = _clean(source).casefold()
    quoted = re.findall(r'["“]([^"”]+)["”]', evidence)
    if kind == "quote" and (not fields["credit"] or not any(fields["detail"].casefold() in q for q in quoted)
                            or fields["credit"].casefold() not in evidence or not fields["detail"]):
        raise ValueError("Could not verify a direct quote. Paste the exact words with the speaker's name.")
    names = [] if cover else [_clean(n) for n in data.get("names", []) if _clean(n)]
    if any(n.casefold() not in evidence for n in names) or len(names) > 24 or (kind != "squad" and names):
        raise ValueError("Check the squad list. Paste up to 24 player names, one per line.")
    for key in ("headline", "accent", "detail", "credit"):
        if not set(re.findall(r"\d+(?:[./]\d+)*", fields[key])) <= set(re.findall(r"\d+(?:[./]\d+)*", evidence)):
            raise ValueError("The design included a figure missing from the story. Please check the numbers.")
    if not fields["headline"] and not fields["accent"]:
        raise ValueError("The story needs a headline.")
    if not cover:
        kind = _editorial_layout(kind, evidence, fields, names)
    return Design(layout=kind, names=names, **fields)


_history_lock = threading.Lock()


def _recent():
    """Six design choices for this PC. No stories, photos, names, identifiers or credits."""
    try:
        items = json.loads((config.DATA / "press-history.json").read_text(encoding="utf8"))
        return [item for item in items[-6:] if isinstance(item, list) and len(item)==3
                and item[0] in LAYOUTS and item[1] in ("classic", "alternate")
                and isinstance(item[2], str) and item[2] in hs.THEMES]
    except (OSError, ValueError, TypeError):
        return []


def _sequence(spec):
    with _history_lock:
        recent = _recent()
        last = next((v for k, v, _ in reversed(recent) if k == spec.layout), None)
        variant = "alternate" if last == "classic" else "classic"
        recent.append([spec.layout, variant, spec.theme])
        try:
            config.DATA.mkdir(parents=True, exist_ok=True)
            path = config.DATA / "press-history.json"
            tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(recent[-6:]), encoding="utf8")
            tmp.replace(path)
        except OSError:
            pass  # A read-only history must not lose a completed plan.
    return spec.model_copy(update={"variant":variant})


def plan(story: str) -> Design:
    from .voice import ask_claude
    system = (config.PLANNER_DIR / "press.md").read_text(encoding="utf-8")
    brief = json.dumps({"story": story, "recent_designs": _recent()}, ensure_ascii=False)
    result = ask_claude("post-"+store.new_id(), "news-post", system, brief,
                        schema(), model=config.SEO_MODEL, effort=config.SEO_EFFORT)
    return _sequence(from_ai(result, story))


def resolve_story(story):
    """Only fetch public post text from X's fixed syndication host, never a caller-supplied URL."""
    import urllib.request
    story = story.strip()
    if not story.startswith(("https://", "http://")):
        return story
    link, _, notes = story.partition("\n")
    match = re.fullmatch(r"https?://(?:www\.)?(?:x|twitter)\.com/[\w]+/status/(\d{8,22})/?(?:[?#]\S*)?", link.strip())
    if not match:
        raise ValueError("Paste the news text or one public X post link.")
    url = "https://cdn.syndication.twimg.com/tweet-result?lang=en&token=1&id="+match[1]
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            data = json.loads(response.read(512_000))
        text = re.sub(r"https://t\.co/\w+", "", data["text"]).strip()
        if text:
            return (text+"\n"+notes.strip()).strip()
    except (OSError, ValueError, KeyError, TypeError):
        pass
    raise ValueError("X did not return the story. Paste its text instead.")


def _block(draw, box, text, font, cap, color, *, align="left", bottom=False, minimum=18):
    """Optical bounds, word wrap and a measured fit. Never drop a roster name or clip a quote."""
    x, y, width, height = box
    if not text.strip():
        return
    for size in range(min(int(cap), int(height*1.65)), minimum-1, -2):
        face = hs._font(font, size)
        lines, line = [], ""
        for word in text.split():
            candidate = (line+" "+word).strip()
            if line and face.getlength(candidate) > width-4:
                lines.append(line)
                line = word
            else:
                line = candidate
        lines.append(line)
        boxes = [face.getbbox(line) for line in lines]
        advance = int(size*(1.04 if font == hs.DISPLAY else 1.14))
        total = (len(lines)-1)*advance + boxes[-1][3]-boxes[0][1]
        if total > height or any(r-l > width for l, _, r, _ in boxes):
            continue
        pen = y + (height-total if bottom else (height-total)/2) - boxes[0][1]
        for line, (l, _, r, _) in zip(lines, boxes):
            shift = (width-r+l) * {"left": 0, "center": .5, "right": 1}[align]
            draw.text((round(x+shift-l), round(pen)), line, font=face, fill=color)
            pen += advance
        return
    raise ValueError("Too much text for this layout. Shorten the copy or choose a taller format.")


def open_photo(stream):
    with Image.open(stream) as src:
        if src.width*src.height > 48_000_000:
            raise ValueError("Use a photo under 48 megapixels.")
        src.thumbnail((2800, 2800))
        return ImageOps.exif_transpose(src).convert("RGBA")


def _picture(canvas, photo, rect, spec, shade=True):
    if photo is None:
        return
    x, y, w, h = map(round, rect)
    ratio = max(w/photo.width, h/photo.height)*spec.zoom
    u, v = w/ratio, h/ratio
    a, b = (photo.width-u)*spec.x, (photo.height-v)*spec.y
    crop = photo.resize((w, h), Image.Resampling.LANCZOS, box=(max(0,a), max(0,b), min(photo.width,a+u), min(photo.height,b+v)))
    if spec.tone == "mono":
        crop = ImageEnhance.Color(crop).enhance(0)
    if spec.tone == "punch":
        crop = ImageEnhance.Contrast(ImageEnhance.Color(crop).enhance(1.22)).enhance(1.14)
    canvas.paste(crop, (x,y), crop)
    if shade:
        fade = Image.new("L", (1,h))
        fade.putdata([int(245 * max(0, (i/h-.26)/.74)**.75) for i in range(h)])
        canvas.paste(INK, (x,y,x+w,y+h), fade.resize((w,h)))


def _roster(draw, spec, w, h, start, accent):
    pad = .055*w
    alt = spec.variant == "alternate"
    rows = (len(spec.names)+1)//2
    step = (h*.935-start)/rows
    for i, name in enumerate(spec.names):
        x = pad + (i%2)*.46*w
        y = start + (i//2)*step
        draw.line((x,y,x+.43*w,y), fill="#ABB2AE" if alt else "#48515D", width=2)
        _block(draw, (x,y,.048*w,step), f"{i+1:02}", hs.LABEL, min(w*.028,step*.53), INK if alt else accent, minimum=12)
        _block(draw, (x+.055*w,y,.373*w,step), name, hs.LABEL, min(w*.041,step*.74),
               INK if alt else accent if re.search(r"\(c\)", name, re.I) else WHITE, minimum=14)


@lru_cache(maxsize=5)
def _plate(theme: str, size: tuple[int, int]):
    # Cache only the grain and team colours. Always draw on a copy.
    return hs.backdrop(theme, size).convert("RGB")


def render(spec: Design, photo=None, support=()) -> bytes:
    w, h = SIZES[spec.ratio]
    wide = w > h
    pad = round(.055*w)
    inner = w-2*pad
    theme = hs.theme(spec.theme)
    accent = theme["accent"]
    canvas = _plate(spec.theme, (w,h)).copy()
    d = ImageDraw.Draw(canvas)
    headline, payoff = spec.headline.strip().upper(), spec.accent.strip().upper()
    if not headline and not payoff:
        raise ValueError("Add a headline or a highlight.")
    if spec.names and spec.layout != "squad":
        raise ValueError("Keep the squad layout to show the names, or clear the list.")
    if spec.layout == "quote" and not (spec.detail.strip() and spec.credit.strip()):
        raise ValueError("Enter the exact quote and its speaker.")
    side = False
    desk = (spec.layout in {"breaking", "statement", "announcement", "report", "stat"}
            or (spec.layout == "squad" and not spec.names)
            or (spec.variant == "alternate" and spec.layout != "squad"))
    is_cover = spec.version.startswith("cover1-") and spec.layout in ("news","split","stat")
    if is_cover:
        from .covers import compose
        compose(canvas, spec, [p for p in (photo,*support) if p is not None])
        desk = True  # The cover composer places its own credit.
    elif desk:
        from .press_art import compose
        compose(canvas, spec, photo)
    elif spec.layout == "squad" and spec.names:
        if any(not n.strip() or len(n)>65 for n in spec.names):
            raise ValueError("Enter one player per line, up to 65 characters each.")
        start = h * (.46 if len(spec.names) > 16 else .52)
        edge = int(w*.52) if photo else int(w*.69)
        _picture(canvas, photo, (edge,0,w-edge,start-.025*h), spec, False)
        d.rectangle((0,start-.035*h,w,h), fill="#F4F0E5" if spec.variant=="alternate" else INK)
        d.rectangle((0,start-.035*h,w,start-.03*h), fill=accent)
        span = edge-pad-.025*w
        if not photo:
            # A roster count carries the image side when the captain portrait is missing.
            _block(d,(edge,.10*h,w-edge-pad,.19*h),str(len(spec.names)),hs.DISPLAY,w*.23,accent,align="right")
            _block(d,(edge,.30*h,w-edge-pad,.034*h),"PLAYERS",hs.LABEL,w*.041,WHITE,align="right")
        _block(d, (pad,h*.119,span,h*.128), headline, hs.DISPLAY, w*.134, WHITE, bottom=True)
        _block(d, (pad,h*.262,span,h*.087), payoff, hs.DISPLAY, w*.092, accent)
        _block(d, (pad,h*.36,span,start-.41*h), spec.detail, hs.LABEL, w*.036, WHITE)
        _roster(d, spec, w, h, start, accent)
    elif spec.layout == "quote":
        paper = "#F2EEE4"
        boundary = round(w*.43) if wide else 0
        top = 0 if wide else round(h*(.43 if photo else .31))
        _picture(canvas, photo, (0,0,boundary or w,h if wide else top), spec)
        d.rectangle((boundary,top,w,h), fill=paper)
        x = boundary+pad
        span = w-x-pad
        # A pull quote and a separately attributed speaker, without synthetic quotation text.
        d.rectangle((boundary,top,w,top+round(.012*h)), fill=accent)
        section = h-top
        if not wide:
            _block(d, (pad,top-h*.17,inner,h*.13), (headline+" "+payoff).strip(), hs.DISPLAY, w*.096, WHITE, bottom=True)
        else:
            _block(d, (pad,.5*h,boundary-2*pad,.37*h), headline+" "+payoff, hs.DISPLAY, w*.07, WHITE, bottom=True)
        _block(d, (x,top+.068*section,span,.66*section), "“"+spec.detail.strip().strip('“”"')+"”",
               hs.LABEL, min(w*.074,h*.105), INK)
        d.line((x,top+.782*section,w-pad,top+.782*section), fill="#B1AEA7",width=2)
    elif spec.layout == "split":
        # A wide action shot in a narrow column would crop away most of the play.
        side = photo is not None and (wide or (h<=w*1.25 and photo.width <= photo.height))
        width = round(.53*w) if side else w
        if side:
            _picture(canvas, photo, (width,0,w-width,h), spec, False)
            d.polygon([(width,0),(width+.033*w,0),(width-.015*w,h),(width-.04*w,h)],fill=theme["top"])
            d.polygon([(width+.032*w,0),(width+.04*w,0),(width-.008*w,h),(width-.016*w,h)],fill=accent)
        elif photo:
            _picture(canvas, photo, (0,0,w,.49*h), spec, False)
            d.polygon([(0,.49*h),(w,.435*h),(w,.495*h),(0,.495*h)], fill=theme["top"])
            d.polygon([(0,.482*h),(w,.427*h),(w,.435*h),(0,.49*h)], fill=accent)
        left = pad
        span = width-2*pad
        top = .50*h if photo and not side else .145*h
        space = (.87 if spec.detail else .93)*h-top
        first, second = headline, payoff
        if not first:
            first, second = second, ""
        height = space*(.40 if second else .70)
        _block(d, (left,top,span,height), first, hs.DISPLAY, w*.15, WHITE, bottom=True)
        _block(d, (left,top+height+.016*h,span,space*(.74 if spec.detail else .87)-height), second, hs.DISPLAY, w*.16,
               accent)
        _block(d, (left,top+.8*space,span,.2*space), spec.detail, hs.LABEL, w*.044, WHITE)
    else:
        _picture(canvas, photo, (0,0,w,h), spec)
        if photo:
            fade = Image.linear_gradient("L").resize((w,h)).point(lambda i: min(185,max(0,(i-75)*2)))
            canvas.paste(INK,(0,0,w,h),fade)
        start = (.4 if photo else .19)*h
        end = h*(.755 if spec.detail else .88)
        split = start+(end-start)*(.55 if payoff and headline else 1)
        _block(d, (pad,start,inner,split-start), headline or payoff, hs.DISPLAY, w*.19, WHITE, bottom=True)
        if payoff and headline:
            _block(d, (pad,split+.02*h,inner,end-split-.02*h), payoff, hs.DISPLAY, w*.17, accent)
        _block(d, (pad,.78*h,inner,.105*h), spec.detail, hs.LABEL, w*.048, WHITE)
    # Keep the identity quiet. A solid backing is needed over a light sky or jersey.
    mark = "CRICMAWA"
    u = min(w,h)
    f = hs._font("montserrat_black", round(u*.027))
    tw = f.getlength(mark)
    y = round(.047*h)
    if is_cover and h/w > 1.5 and not spec.credit:
        pad = round((w-tw-.032*u)/2)
        y = round(.914*h)
    d.rectangle((pad,y,pad+tw+.032*u,y+.048*u),INK)
    d.rectangle((pad,y,pad+.006*u,y+.048*u),accent)
    d.text((pad+.019*u,y+.024*u),mark,font=f,anchor="lm",fill=WHITE)
    if not desk and spec.credit and (spec.layout == "quote" or spec.credit.casefold() not in spec.detail.casefold()):
        quote = spec.layout == "quote"
        x = pad+(.43*w if quote and wide else 0)
        span = w-pad-x
        if side:
            span = .53*w-2*pad
        _block(d,(x,h*(.84 if quote and wide else .9 if quote else .944 if spec.names else .906),
                  span,h*(.07 if quote else .043)),spec.credit.upper(),hs.LABEL,
               u*(.046 if quote else .031),INK if quote or spec.variant=="alternate" else accent)
    result = io.BytesIO()
    canvas.save(result,"JPEG",quality=94,subsampling=0,optimize=True)
    return result.getvalue()


def job_photo(job, slot):
    from .render import photo_file
    if slot and job.plan and any(a.slot == slot for a in job.plan.assets_needed):
        path = photo_file(job, slot)
        if path:
            return open_photo(path)
    return None


def cover_photos(job, metadata):
    """Use only approved slots from this job, including files retained after a revision."""
    from .render import photo_file
    allowed = {a.slot for a in job.plan.assets_needed} if job.plan else set()
    photos = {}
    paths = set()
    for slot in [metadata.get("slot"), *(metadata.get("support_slots") or [])[:2]]:
        if not isinstance(slot,str) or slot not in allowed:
            continue
        path = photo_file(job,slot,False)
        if path and path not in paths:
            try:
                photos[slot] = open_photo(path)
                paths.add(path)
            except (ValueError,OSError):
                continue
    return photos


def thumbnail(job, raw, title, source, notes=""):
    """Stage each file before publishing. The SEO response points only to completed covers."""
    from .covers import direct
    raw = direct(job,raw,source,notes)
    try:
        spec = from_ai(raw, source, cover=True)
    except (ValueError, TypeError):
        spec = Design(layout="news", headline=title[:90].rsplit(" ",1)[0] if len(title)>90 else title,
                      photo="Choose an action shot or a portrait from this story.")
    if job.plan and job.plan.theme in hs.THEMES:
        spec.theme = job.plan.theme
    spec.ratio = "9:16" if job.ratios[:1] == ["9:16"] else "16:9"
    photos = cover_photos(job,raw)
    slots = list(photos)
    photo = photos[slots[0]] if slots else None
    support = list(photos.values())[1:]
    spec.version = ("cover1-" if raw.get("scope") else "") + uuid.uuid4().hex[:12]
    for ratio, name in (("16:9","landscape"), ("9:16","portrait")):
        data = render(spec.model_copy(update={"ratio": ratio}), photo, support)
        path = store.job_dir(job.id) / f"thumbnail-{name}.jpg"
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(data)
        tmp.replace(path)
    return {**spec.model_dump(), "slot": slots[0] if slots else "", "support_slots":slots[1:],
            "scope":raw.get("scope",""), "hasPhoto": photo is not None}
