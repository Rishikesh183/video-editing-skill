"""Static video covers. The SEO call supplies the angle and shots. Proofs only typeset them."""
import re

from PIL import Image, ImageDraw

from . import halfscreen as hs


def direct(job, raw, source, notes=""):
    """Recover an explicit opening contrast if a chapter price displaced it."""
    data = dict(raw)
    if job.style=="quiz":
        data.update(scope="feature",layout="news",slot="",support_slots=[],photo="")
        return data
    opening = " ".join(c.text for c in job.captions if c.start < 12) or source[:350]
    copy = f"{data.get('headline','')} {data.get('accent','')}"
    if not notes.strip() and job.plan and (data.get("layout") == "stat" or re.search(r"\d",copy)):
        for scene in job.plan.scenes:
            if not scene.approved or scene.start > 5:
                continue
            topic = str(scene.data.get("title") or "").strip()
            question = str(scene.data.get("highlight") or "").strip()
            pair = re.fullmatch(r"(\w+)\s+(?:or|vs\.?|and|&)\s+(\w+)\??",question,re.I)
            if not topic or not pair:
                continue
            terms = [rf"\b{re.escape(word)}\b" for word in pair.groups()]
            if not all(re.search(t,opening,re.I) for t in terms) or all(re.search(t,copy,re.I) for t in terms):
                continue
            labels = str(scene.data.get("sub") or "").strip()
            teams = re.split(r"\s*·\s*",labels)
            shots = []
            if 2 <= len(teams) <= 3 and all(re.fullmatch(r"[A-Z]{2,5}",t) for t in teams):
                from .render import photo_file
                for team in teams:
                    slot = next((a.slot for a in job.plan.assets_needed
                                 if a.slot.lower().startswith(team.lower()+"_team_")
                                 and photo_file(job,a.slot,False)),None)
                    if slot:
                        shots.append(slot)
            data.update(scope="roundup",headline=topic,accent=question,detail=labels,credit="",
                        slot=shots[0] if shots else "",support_slots=shots[1:],
                        why="Restored the opening question and subjects from the approved edit.")
            break
    if data.get("scope") in ("roundup","comparison"):
        data["layout"] = "split"
    elif data.get("scope"):
        data["support_slots"] = []
        if data.get("scope")!="figure" and data.get("layout")=="stat":
            data["layout"]="news"
    return data


def _type(text, font, color, width, height, *, lean=0):
    """Use the visible ink bounds, including the question mark and descenders."""
    face = hs._font(font,260)
    l,t,r,b = face.getbbox(text)
    pad = 8
    tile = Image.new("RGBA",(r-l+2*pad,b-t+2*pad))
    ImageDraw.Draw(tile).text((pad-l,pad-t),text,font=face,fill=color)
    if lean:
        tile = tile.transform((tile.width+int(lean*tile.height),tile.height), Image.Transform.AFFINE,
                              (1,lean,-lean*tile.height,0,1,0),Image.Resampling.BICUBIC)
    tile = tile.crop(tile.getbbox())
    scale = min(width/tile.width,height/tile.height)
    return tile.resize((max(1,round(tile.width*scale)),max(1,round(tile.height*scale))),Image.Resampling.LANCZOS)


def _center(canvas, tile, x, y):
    canvas.paste(tile,(round(x-tile.width/2),round(y-tile.height/2)),tile)


def _focus(photo, width, height, spec):
    """For a very narrow slice, centre an upper face. A manual pan always wins."""
    if spec.x != .5 or width/height > .5*photo.width/photo.height:
        return spec
    try:
        import numpy as np
        from .layout import _detector
        cv2, detector = _detector()
        small = cv2.resize(np.asarray(photo.convert("L")),(720,max(1,int(720*photo.height/photo.width))))
        boxes = detector.detectMultiScale(small,scaleFactor=1.08,minNeighbors=4,minSize=(31,31))
        faces = [(x+w/2)/720 for x,y,w,h in boxes if y+h/2 < small.shape[0]*.6 and .15 < (x+w/2)/720 < .85]
        if faces:
            center = min(faces,key=lambda x: abs(x-.5))
            span = width/height * photo.height/photo.width/spec.zoom
            pan = max(0.,min(1.,float((center-span/2)/(1-span))))
            return spec.model_copy(update={"x":pan})
    except Exception:  # Face detection is optional, including on hosts missing the OpenCV cascade.
        pass
    return spec


def _shots(canvas, spec, photos, height, *, full=False):
    """An edge-to-edge contact print. Each slice has its own crop and shares a continuous baseline."""
    from .press import _picture
    w,h = canvas.size
    n = len(photos)
    edge = int(w*.033) if n>1 else 0
    for i,photo in enumerate(photos):
        left,right = round(w*i/n),round(w*(i+1)/n)
        x = max(0,left-edge)
        end = min(w,right+edge)
        part = canvas.crop((x,0,end,height))
        if photo.getextrema()[3][0]<20:
            # Trim transparent margins. Leave headroom above a cutout instead of cropping its head.
            photo = photo.crop(photo.getbbox())
            radius = min(part.width*.46,height*.44)
            cx,cy = part.width*.5,height*.5
            ImageDraw.Draw(part).ellipse((cx-radius,cy-radius,cx+radius,cy+radius),
                                         fill=hs.theme(spec.theme)["accent"])
            k = min((end-x)/photo.width, height*1.45/photo.height)*spec.zoom
            pw,ph = max(1,round(photo.width*k)),max(1,round(photo.height*k))
            top = round(max(height*.043,(height-ph)*.72) - max(0,ph-height)*(spec.y-.32))
            _picture(part,photo,(round((end-x-pw)*spec.x),top,pw,ph),
                     spec.model_copy(update={"zoom":1}),False)
        else:
            _picture(part,photo,(0,0,end-x,height),_focus(photo,end-x,height,spec),False)
        mask = Image.new("L",part.size)
        a,b = (left+edge-x,left-edge-x) if i else (0,0)
        ImageDraw.Draw(mask).polygon([(a,0),(part.width,0),(part.width,height),(b,height)],255)
        canvas.paste(part,(x,0),mask)
        if i:
            ImageDraw.Draw(canvas).line((left+edge,0,left-edge,height),fill="#10141C",width=round(w*.006))
    if full:
        return
    # Black levels at the bottom hold captions even over a white shirt or a bright stadium.
    fade = Image.new("L",(1,height))
    fade.putdata([round(255*max(.38*max(0,1-y/height/.24),
                               max(0,(y/height-.44)/.56)**1.15)) for y in range(height)])
    canvas.paste("#090D13",(0,0,w,height),fade.resize((w,height)))


def _tape(canvas, text, cy, color):
    w,h = canvas.size
    unit = min(w,h)
    text = _type(text,"montserrat_black","#0B1019",.78*w,.062*unit,lean=.055)
    bw,bh = text.width+round(.105*unit),text.height+round(.055*unit)
    band = Image.new("RGBA",(bw,bh))
    skew = round(.16*bh)
    ImageDraw.Draw(band).polygon([(skew,0),(bw,0),(bw-skew,bh),(0,bh)],color)
    _center(band,text,bw/2,bh/2)
    _center(canvas,band.rotate(2.5,Image.Resampling.BICUBIC,expand=True),w/2,cy)


def _verdict(canvas, text, box, accent, white):
    """Keep both sides of a question together, in reading order."""
    from .press import _block
    x,y,w,h = box
    match = re.fullmatch(r"(.{2,16}?)\s+(OR|VS\.?|&|V)\s+(.{2,16})",text)
    if not match:
        _block(ImageDraw.Draw(canvas),box,text,hs.DISPLAY,h*.94,white,align="center")
        return
    left,link,right = match.groups()
    stack = h/w > .55
    if stack:
        first = _type(left,hs.DISPLAY,white,w*.96,h*.415,lean=.07)
        last = _type(right,hs.DISPLAY,accent,w*.98,h*.415,lean=.07)
        _center(canvas,first,x+w/2,y+h*.208)
        _center(canvas,last,x+w/2,y+h*.792)
        cx,cy,r = x+w*.5,y+h*.5,min(h*.069,w*.092)
        d = ImageDraw.Draw(canvas)
        for direction in (-1,1):
            d.line((cx+direction*1.45*r,cy,cx+direction*.32*w,cy),fill=accent,width=max(2,round(r*.06)))
    else:
        font = hs._font(hs.DISPLAY,260)
        weight = font.getlength(left)/(font.getlength(left)+font.getlength(right))
        first = _type(left,hs.DISPLAY,white,w*.86*weight,h*.95,lean=.06)
        last = _type(right,hs.DISPLAY,accent,w*.86*(1-weight),h*.95,lean=.06)
        cx,cy,r = x+(w+first.width-last.width)/2,y+h*.5,min(h*.27,w*.055)
        _center(canvas,first,cx-w*.07-first.width/2,cy)
        _center(canvas,last,cx+w*.07+last.width/2,cy)
    d = ImageDraw.Draw(canvas)
    d.ellipse((cx-r,cy-r,cx+r,cy+r),fill="#0B1019",outline=white,width=max(2,round(r*.06)))
    _center(canvas,_type(link,"montserrat_black","#FAF9F4",1.38*r,.82*r,lean=.06),cx,cy)


def _feature(canvas,spec,photo,headline,hook,accent):
    """Single-shot landscape. Keep a full-height subject beside the copy."""
    from .press import _block, WHITE
    w,h = canvas.size
    panel = canvas.crop((round(w*.45),0,w,h))
    _shots(panel,spec,[photo],h,full=True)
    mask = Image.new("L",panel.size,255)
    ImageDraw.Draw(mask).polygon([(0,0),(.105*w,0),(0,h)],0)
    canvas.paste(panel,(w-panel.width,0),mask)
    draw = ImageDraw.Draw(canvas)
    draw.line((w*.555,0,w*.45,h),accent,round(w*.008))
    if headline:
        _block(draw,(.055*w,.17*h,.439*w,.18*h),headline,"montserrat_black",.092*h,accent,bottom=True)
    start = .39 if headline else .15
    end = .89 - (.145 if spec.detail else 0) - (.08 if spec.credit else 0)
    _block(draw,(.055*w,start*h,.40*w,(end-start)*h),hook,hs.DISPLAY,.39*h,WHITE)
    if spec.detail:
        _block(draw,(.055*w,(end+.02)*h,.386*w,.13*h),spec.detail,hs.LABEL,h*.064,accent)
    if spec.credit:
        _block(draw,(.055*w,.88*h,.38*w,.065*h),spec.credit,hs.LABEL,h*.038,WHITE)


def compose(canvas, spec, photos):
    from .press import _block,WHITE
    w,h = canvas.size
    unit = min(w,h)
    tall = h/w > 1.5
    wide = w>h
    alt = spec.variant=="alternate"
    accent = hs.theme(spec.theme)["accent"]
    headline,hook = spec.headline.strip().upper(),spec.accent.strip().upper()
    if not hook:
        headline,hook = "",headline
    many = len(photos)>1
    if wide and len(photos)==1 and not alt and spec.layout!="split":
        _feature(canvas,spec,photos[0],headline,hook,accent)
        return
    baseline = .465 if tall else .555 if wide else .50
    if photos:
        height = round(h*(baseline+.07))
        _shots(canvas,spec,photos,height)
    else:
        baseline = .28
    draw = ImageDraw.Draw(canvas)
    # The same type hierarchy works without pictures, and remains editable on the phone.
    detail = spec.detail.strip()
    if many and detail:
        labels = re.split(r"\s*[·•|]\s*",detail)
        if len(labels)==len(photos) and all(0<len(label)<=16 for label in labels):
            for i,label in enumerate(labels):
                cx = (i+.5)*w/len(labels) - (.015*w if i else 0)
                tile = _type(label.upper(),"montserrat_black",WHITE,w*.76/len(labels),unit*.052,lean=.08)
                _center(canvas,tile,cx,h*baseline-unit*.135)
            detail = ""
    ink = WHITE
    if alt:
        draw.polygon([(0,h*baseline+.022*w),(w,h*baseline-.022*w),(w,h),(0,h)],accent)
        ink,accent = "#0B1019",WHITE
    if headline:
        _tape(canvas,headline,h*baseline,accent)
    start = baseline+(.082 if tall else .115) if headline else baseline
    bottom = (.875 if tall else .925) - (.078 if detail else 0) - (.058 if spec.credit else 0)
    area = (.056*w,start*h,.888*w,(bottom-start)*h)
    if many or spec.layout=="split":
        _verdict(canvas,hook,area,"#33313B" if alt else accent,ink)
    else:
        _block(draw,area,hook,hs.DISPLAY,h*.32,accent if spec.layout=="stat" and not alt else ink,align="center")
    if detail:
        _block(draw,(.06*w,(bottom+.012)*h,.88*w,.071*h),detail,hs.LABEL,unit*.062,ink,align="center")
    if spec.credit:
        _block(draw,(.06*w,.925*h,.88*w,.049*h),spec.credit,hs.LABEL,unit*.038,ink,align="center")
