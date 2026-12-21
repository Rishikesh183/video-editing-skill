"""Photo-led moments for Auto. Titles, pictures and their cue times remain native."""
from __future__ import annotations

import hashlib
import random

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from . import art, halfscreen as hs, layout, native

ACCENT = {"gold": "#FFDC45", "mint": "#56F2B1", "coral": "#FF785D"}


def _wash(media, sid, start, end):
    """A transparent lower exposure ramp gives type contrast without a box around it."""
    w, h = media.canvas
    path = media.workdir / "lower-exposure.png"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        grad = Image.new("L", (1,h))
        grad.putdata([round(237*min(1,max(0,(y/h-.42)/.53))**.82) for y in range(h)])
        base = Image.new("RGBA", (w,h), (4,9,16,0))
        base.putalpha(grad.resize((w,h)))
        base.save(path)
    source = media.still("lower-exposure",path)
    return hs._image("dc-wash-"+sid,source,start,end,.5,.5,1.,"none",exit=dict(preset="none"))


def _tile(media, slot, sid, start, end, face, has_text):
    """A real cutout sits on the baseline. An ordinary photo keeps its original aspect."""
    photo = media.photo_file(slot)
    if not photo:
        return None
    with Image.open(photo) as im:
        alpha = im.convert("RGBA").getchannel("A")
        transparent = alpha.getextrema()[0] < 24
    source = media.photo(slot)
    if not source:
        return None
    pw, ph = media.size(source)
    w, h = media.canvas
    portrait = h>w
    # Keep the image and title on opposite sides of the visible speaker.
    right = not face or (face[0]+face[2])*.5 <= .57
    # When the face is large there may be no room below the chin. Use the
    # open side of the canvas, including the margins of a fitted camera shot.
    if face and has_text:
        room = (1-face[2] if right else face[0])-.09
        side_width = min(.38 if portrait else .34,room,.61*h/w*pw/ph)
        if side_width >= .155 and side_width*w/h*ph/pw >= .14:
            cx = 1-.04-side_width/2 if right else .04+side_width/2
            return hs._image("feature-img-"+sid,source,start,end,cx,.49,side_width,"fade",150000)
    narrow = .42 if portrait else .32
    top = max(.48 if portrait else .34, (face[3]+.035) if face else 0)
    bottom = .93 if transparent else .855
    available = bottom-top
    if available < .1:
        return None
    width = min(narrow if has_text else .68, available*h/w*pw/ph)
    height = width*w/h*ph/pw
    if min(width,height)<.065:
        return None
    x = (1-.046-width/2 if right else .046+width/2) if has_text else .5
    y = bottom-height/2 if transparent else top+available*.49
    return dict(id="feature-img-"+sid,sourceId=source,startUs=start,endUs=end,x=x,y=y,width=width,
                rotation=0 if transparent else (-3 if right else 3),
                frame={} if transparent else dict(border=4.,bottom=4.,color="#FFFBF2",shadowOpacity=.42,shadowBlur=9.),
                entrance=dict(preset="fade",durationUs=150000),
                exit=dict(preset="fade",durationUs=140000))


def _headlines(scene, start, end, media, picture=None, face=None):
    data=scene.data
    name,detail,value=(art.clean(data.get(k)) for k in ("name","detail","value"))
    if not (name or value):
        return []
    portrait=media.canvas[1]>media.canvas[0]
    serif=data.get("treatment")=="editorial"
    accent=ACCENT.get(art.clean(data.get("accent")),"#FFDC45")
    first=art.cue(data,start,end,start+min(450000,(end-start)//4)) if name else start
    span=.455 if picture else (.88 if portrait else .66)
    left=.057 if not picture or picture["x"]>=.5 else .49
    bottom=face[3] if face else .38
    cy=max(.72 if scene.template=="creator-photo" else .665 if portrait else .69, bottom+.15)
    if cy>.815:
        # A tight close-up with space above the head can carry a top title.
        if face and face[1]>.33:
            cy=.174
        else:
            return []
    width=span*720*media.canvas[0]/media.canvas[1]
    scale=1. if portrait else 1.36
    result=[]
    def line(key, body, at, y, font, preferred, colour, caps):
        if not body or end-at<50000:
            return
        size=hs._fit(body,preferred*scale,font,width,upper=caps)
        words=body.split()
        if picture and portrait and key!="detail" and size<25 and len(words)>1 and not detail and cy<.76:
            # Balance a two-line lockup instead of shrinking a phrase to fine print.
            pairs=[(" ".join(words[:i])," ".join(words[i:])) for i in range(1,len(words))]
            def fitted(pair):
                return min(hs._fit(part,27 if serif else 31,font,width,upper=caps) for part in pair)
            pair=max(pairs,key=fitted)
            if fitted(pair)>size*1.23:
                body="\n".join(pair)
                size=fitted(pair)
                y+=(-1 if key=="name" else 1)*.022 if value and name else 0
        if key=="value" and not serif:
            size=min(size,54)
        entrance=dict(preset="none")
        if key=="value" and at>start and end-at>=500000:
            effect=data.get("effect")
            if effect=="fade":
                entrance=dict(preset="fade",durationUs=150000)
            elif (effect=="word_reveal" and 2<=len(words)<=4 and end-at>=1200000
                  and not any(c.isdigit() for c in body) and "\n" not in body):
                entrance=dict(preset="word_reveal",durationUs=len(words)*125000)
        result.append(hs._title(f"sg-feature-{scene.id}-{key}",body,at,end,left+span/2,y,size,font,colour,
            wrapWidth=span,alignment="left",capitalize=caps,decoration=dict(shadow="soft",strokeWidth=.65),
            entrance=entrance,exit=dict(preset="none")))
    # Reserve space for the payoff from the first frame. The name never jumps as it arrives.
    line("name",name,start,cy-(.068 if detail else .044)*scale if value else cy,
         "playfair" if serif else "kanit_italic",42 if value else 52,"#FFF9EB",not serif)
    if detail and name and value:
        line("detail",detail,start+120000,cy-.007*scale,"inter",14,"#FFFEF8",True)
    line("value",value,first,cy+(.065 if detail else .046)*scale if name else cy,
         "playfair" if serif else "anton",43 if serif else 53,accent,not serif)
    return result


def _card_picture(path,print_border=False):
    """Square editorial crop. Keep the face in the upper half and support transparent portraits."""
    with Image.open(path) as source:
        photo = ImageOps.exif_transpose(source).convert("RGBA")
    w,h = photo.size
    face = layout.face_on_still(path)
    cx,cy = ((face[0]+face[2])/2,(face[1]+face[3])/2) if face else (.5,.36)
    side = min(w,h)
    x = max(0,min(w-side,round(cx*w-side*.5)))
    y = max(0,min(h-side,round(cy*h-side*.39)))
    tile = photo.resize((480,480),Image.Resampling.LANCZOS,box=(x,y,x+side,y+side))
    base = Image.new("RGBA",tile.size,"#DDE7EF")
    base.alpha_composite(tile)
    if print_border:
        return ImageOps.expand(base,border=10,fill="#F7F1E2")
    mask = Image.new("L",tile.size)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,479,479),radius=32,fill=255)
    base.putalpha(mask)
    return base


def _paper_strip(width, height, color):
    """Irregular cut edges, deterministic across preview, export and seeks."""
    rng = random.Random(12)
    im = Image.new("RGBA",(width,height))
    draw = ImageDraw.Draw(im)
    for x in range(width):
        draw.line((x,rng.randrange(5),x,height-1-rng.randrange(5)),fill=color)
    return im


def _info_card(scene,start,end,media,face):
    """One stable lower-third, measured on an 810 x 360 grid. All copy and the photo are separate tracks."""
    data = scene.data
    name,detail,value = (art.clean(data.get(k)) for k in ("name","detail","value"))
    if not name:
        return None
    w,h = media.canvas
    clipping = data.get("treatment")=="clipping"
    width = (.88 if h>w else .46) if clipping else (.78 if h>w else .40)
    unit = width*w/h/810
    cy = max(.675 if h>w else .69, (face[3]+.035+180*unit) if face else 0)
    if cy+180*unit > .88:
        if clipping or not face or face[1] < .11+360*unit:
            return native.Moment()
        cy = .075+180*unit
    slot = art.clean(data.get("photo"))
    photo = media.photo_file(slot) if slot else None
    left = (298 if photo else 26) if clipping else (342 if photo else 48)
    room = (790 if clipping else 774)-left
    start_x = .5-width/2
    moment = native.Moment()
    ink,blue = "#111C2B","#075395"
    pos,total = data.get("position"),data.get("total")
    progress = type(pos) is int and type(total) is int and 1 <= pos <= total and 2 <= total <= 20

    def label(key,text,at,y,size,color,upper=False,font="inter"):
        if not text:
            return True
        # Leave padding for the phone's StaticLayout and the preview's drawtext.
        span = room*width/810
        max_width = span*720*w/h-6
        rendered = text.upper() if upper else text
        for px in range(round(size*unit*720),11,-1):
            if all(native._font(font,px).getlength(line) <= max_width*.93 for line in rendered.splitlines()):
                break
        else:
            return False
        moment.titles.append(hs._title(f"sg-info-{scene.id}-{key}",text,at,end,
            start_x+left*width/810+span/2,cy+(y-180)*unit,px,font,color,
            alignment="left",wrapWidth=span,capitalize=upper,
            entrance=dict(preset="fade",durationUs=120000) if not clipping and at>start and end-at>=400000 else dict(preset="none"),
            exit=dict(preset="none")))
        return True

    def still(key,image,x,span,at=start,y=180):
        tag = hashlib.sha256(scene.id.encode()).hexdigest()[:16]
        path = media.workdir / f"info-{key}-{tag}.png"
        path.parent.mkdir(parents=True,exist_ok=True)
        image.save(path)
        src = media.still(path.stem,path)
        moment.images.append(hs._image(path.stem,src,at,end,start_x+x*width/810,cy+(y-180)*unit,
                                       span*width/810,"none",exit=dict(preset="none")))

    at = art.cue(data,start,end,start)
    if clipping:
        # Preserve the live shot above the fold. The lower exposure follows the card,
        # so a face low in the frame doesn't get covered by a fixed black rectangle.
        mood = data.get("mood")
        paper,ink = {"news":("#BB3026","#FFFFFF"),"opinion":("#F4ECDB","#231F1B")}.get(
            mood,("#FFDB53","#191B1F"))
        font = "inter" if mood=="news" else "playfair"
        headline_y = 144 if value else 206 if detail else 180
        if not (label("detail",detail,start,55 if value else 104,36,"#F7EEDB",True,"barlow_condensed")
                and label("name",name,start,headline_y,76 if value else 65,"#FFFBED" if value else ink,False,font)
                and label("value",value,at,262,65,ink,False,"inter")):
            return None
        alpha = Image.new("L",(1,h))
        top = cy-180*unit
        ramp = max(top-.15,face[3]-.025) if face else top-.15
        alpha.putdata([round(222*art.ease((row/h-ramp)/(top+.05-ramp))**2) for row in range(h)])
        wash = Image.new("RGBA",(w,h),(7,7,9))
        wash.putalpha(alpha.resize((w,h)))
        still("shade",wash,405,810/width,y=180+(.5-cy)/unit)
        if photo:
            still("print",_card_picture(photo,print_border=True),135,254)
        # Mark the spoken payoff, or the subject itself in a single-line clipping.
        marked = moment.titles[-1]
        length = native._font(marked["font"],marked["size"]).getlength(marked["text"])/(720*unit)
        span = min(room+34,round(length+54))
        still("paper",_paper_strip(span,101,paper),left-18+span/2,span,
              marked["startUs"],262 if value else headline_y)
        return moment

    # A second line keeps longer player names legible without moving the name on the payoff.
    words = name.split()
    split = photo and 2 <= len(words) <= 4 and len(name)>10
    if split:
        parts = [(" ".join(words[:i])," ".join(words[i:])) for i in range(1,len(words))]
        name = "\n".join(min(parts,key=lambda pair:max(map(len,pair))))
    middle = 166 + (30 if detail and not value else -25 if value and not detail else 0)
    value_y = 282 if progress else 295
    if not split and not detail and value:
        value_y = 228
    if not (label("detail",detail,start,48,34,blue,True)
            and label("name",name,start,middle,57 if split else 78,ink)
            and label("value",value,at,value_y,42,blue)):
        return None  # A long sentence belongs in the regular headline layout.

    # The outer 32px are transparent space for the shadow. No colour sampling from footage.
    plate = Image.new("RGBA",(874,424))
    ImageDraw.Draw(plate).rounded_rectangle((32,42,841,401),30,fill=(5,16,32,94))
    plate = plate.filter(ImageFilter.GaussianBlur(11))
    draw = ImageDraw.Draw(plate)
    draw.rounded_rectangle((32,32,841,391),30,fill="#FAFAF9")
    if progress:
        for i in range(total):
            x = 32+left+i*room/total
            color = blue if i<pos-1 else "#E6A924" if i==pos-1 else "#D0D7DF"
            draw.rounded_rectangle((x,355,x+room/total-6,367),5,fill=color)
    still("plate",plate,405,874)
    if photo:
        still("photo",_card_picture(photo),174,288)
    return moment


def overlay(scene,start,end,media):
    """A missing image widens the typography. A missing image-only beat leaves clean camera."""
    face=media.face(start,end)
    if scene.data.get("treatment") in ("card","clipping"):
        card = _info_card(scene,start,end,media,face)
        if card is not None and (card.images or card.titles or not scene.data.get("photo")):
            return card
    text=bool(scene.data.get("name") or scene.data.get("value"))
    slot=art.clean(scene.data.get("photo"))
    tile=_tile(media,slot,scene.id,start,end,face,text) if slot else None
    titles=_headlines(scene,start,end,media,tile,face)
    images=[_wash(media,scene.id,start,end)] if titles else []
    if tile:
        images.append(tile)
    return native.Moment(images=images,titles=titles)


def photograph(scene,start,end,media):
    slot=art.clean(scene.data.get("photo"))
    src=media.photo(slot) if slot else None
    if not src:
        return None
    w,h=media.canvas
    pw,ph=media.size(src)
    length=end-start
    # Keep group photographs and wide locations intact over a matching soft background.
    aspect=(pw/ph)/(w/h)
    wide=aspect>1.48 or aspect<.68
    main=dict(id="feature-"+scene.id,sourceId=src,inUs=0,outUs=length,muted=True)
    images=[]
    if wide:
        main["effects"]=dict(effect="blur",effectAmount=.6,brightness=-.32)
        images.append(dict(id="feature-wide-"+scene.id,sourceId=src,startUs=start,endUs=end,
                           width=min(1.42,aspect*.56) if aspect>1 else min(1.,aspect*1.3),
                           x=.5,y=.394 if scene.data.get("name") and aspect>1 else .5))
    titles=_headlines(scene,start,end,media)
    if titles:
        images.append(_wash(media,scene.id,start,end))
    return native.Moment(main=main,images=images,titles=titles,cues=[(start,"soft_click",.19)])


def place_speech(captions, quiet, panels, budget):
    """Mask phrases after grouping so a headline never erases speech on a neighbouring shot."""
    result=[]
    for cap in captions:
        start,end=cap["startUs"],cap["endUs"]
        times={start,end}
        for a,b in quiet+panels:
            times.update(t for t in (a,b) if start<t<end)
        times=sorted(times)
        for index,(a,b) in enumerate(zip(times,times[1:])):
            if b-a<160000 or any(l<=a<r for l,r in quiet):
                continue
            piece=dict(cap,id=cap["id"]+f"-{index}",startUs=a,endUs=b)
            if any(l<=a<r for l,r in panels):
                from .creator import position_captions
                position_captions([piece],panels)
                piece["entrance"]=dict(preset="none")
            if piece.get("wordStyle",{}).get("pattern") in ("gold_focus","karaoke"):
                weights=[max(3,min(9,len(word)+1)) for word in piece["text"].split()]
                piece["wordStartsUs"]=[round((b-a)*sum(weights[:j])/sum(weights)) for j in range(len(weights))]
            result.append(piece)
    return result[:max(0,budget)]
