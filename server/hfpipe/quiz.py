"""Quiz overlays use native text, with one clock face per elapsed second."""
import math
import re

from PIL import Image, ImageDraw

from . import halfscreen as hs


def field(name,lay,size):
    """Print the field once. The editable type and moving clock sit above it."""
    import numpy as np
    hints = name=="quiz-hints"
    paper,ink = ("#F7EBD4","#A82325") if hints else ("#142C91","#FFDA32")
    im = Image.new("RGB",size,paper)
    w,h=size
    x,y,r,b=lay.stage
    x,r=x*w,r*w
    y,b=(y*lay.canvas[1])%h,(b*lay.canvas[1])%h
    sw,sh=r-x,b-y
    d=ImageDraw.Draw(im)
    unit=min(sw,sh)
    line=max(2,round(unit*.004))
    def xy(u,v):
        return x+u*sw,y+v*sh
    if hints:
        # Woodcut cricket ball with a curved seam and three rows of stitches per side.
        side=600
        ball=Image.new("RGBA",(side,side))
        pen=ImageDraw.Draw(ball)
        pen.ellipse((1,1,598,598),fill=ink)
        for k in range(28):
            pen.arc((14+k*5,14+k*4,585,585),5,98,fill="#721D24",width=3)
        for offset in (-40,-27,-14,0,14,27,40):
            points=[(300+offset+72*math.sin(math.pi*j/599),j) for j in range(0,600)]
            for j in range(4,577,20):
                pen.line(points[j:j+(21 if not offset else 13)],paper,4)
        ball=ball.rotate(-37,Image.Resampling.BICUBIC).resize((int(unit*.37),)*2,Image.Resampling.LANCZOS)
        im.paste(ball,(round(r-unit*.235),round(y-unit*.18)),ball)
        d.line([xy(.02,.66),xy(.98,.66)],ink,line)
        d.line([xy(.02,.675),xy(.98,.675)],ink,1)
    else:
        # Three wickets and two bails on a flat floodlit blue field.
        for i in range(3):
            u=.855+i*.047
            d.line([xy(u,.016),xy(u,.18)],ink,line*4)
            if i<2:
                d.line([xy(u,.003),xy(u+.047,.003)],"#FFFFFF",line*2)
        d.line([xy(.81,.18),xy(.995,.18)],"#FFFFFF",line)
        d.rectangle((0,y+.655*sh,w,h),fill="#091540")
        d.line([(0,y+.655*sh),(w,y+.655*sh)],ink,line)
    if not lay.portrait:
        # Leave a clear hinge between the presenter and the scorebook.
        d.line([(x-sw*.025,0),(x-sw*.025,h)],ink,line)
    grain=np.random.default_rng(17).normal(0,4 if hints else 2,(h,w,1)).astype(np.int16)
    return Image.fromarray(np.clip(np.asarray(im)+grain,0,255).astype(np.uint8)).convert("RGBA")


def _time(value):
    try:
        return round(float(value)*1_000_000)
    except (TypeError, ValueError, OverflowError):
        return -1


def _words(text):
    return " ".join(re.findall(r"\w+", text.casefold()))


def rounds(scenes,total,captions):
    """Derive progress after approval. Never move a reveal earlier to fit a trimmed round."""
    turns = sorted((s.model_copy(deep=True) for s in scenes if s.template=="stage-quiz"
                    and str(s.data.get("prompt") or "").strip()),key=lambda s:s.start)
    count = sum(s.data.get("kind")!="score" for s in turns)
    index = 0
    result = []
    if turns and count and turns[0].start >= .65:
        intro = turns[0].model_copy(deep=True)
        intro.id = "open-"+intro.id
        intro.start,intro.end = 0.,turns[0].start
        intro.data = dict(kind="intro",total=count,hints=turns[0].data.get("kind")=="hint")
        result.append(intro)
    for i,s in enumerate(turns):
        d = s.data
        score = d.get("kind")=="score"
        if not score:
            index += 1
        d.update(index=index,total=count)
        start = _time(s.start)
        end = min(total,_time(turns[i+1].start) if i+1<len(turns) else total)
        if end-start < 300_000:
            continue
        s.end = end/1e6
        answer = str(d.get("answer") or "").strip()
        reveal = _time(d.get("reveal_at"))
        # A model-supplied time on its own is not evidence of an answer.
        spoken = next((c for c in captions if start <= _time(c.start) < end-250_000
                       and _time(c.end) >= reveal-150_000 and _words(answer)
                       and f" {_words(answer)} " in f" {_words(c.text)} "),None)
        if (score or (d.get("kind")=="hint" and index!=count) or not spoken
                or not start < reveal <= end-250_000):
            for key in ("answer","reveal_at","photo"):
                d.pop(key,None)
        else:
            d["reveal_at"] = max(reveal,_time(spoken.start))/1e6
            d["_spoken_at"] = spoken.start
        if index==1 and 0<s.start<.65:
            s.start=0.
        result.append(s)
    return result


def protect_answers(titles,turns):
    """A translated cue can include both the question and answer. Don't print it early."""
    for s in turns:
        reveal = _time(s.data.get("reveal_at"))
        words = set(_words(s.data.get("answer","")).split())-{"a","the","an"}
        if reveal <= 0 or not words:
            continue
        for t in titles:
            if (t["endUs"]>_time(s.data.get("_spoken_at",s.start)) and t["startUs"]<reveal
                    and words.intersection(_words(t["text"]).split())):
                t["startUs"]=reveal
                if t.get("wordStartsUs"):
                    n=len(t["wordStartsUs"])
                    t["wordStartsUs"]=[round((t["endUs"]-reveal)*i/n) for i in range(n)]
    return [t for t in titles if t["endUs"]-t["startUs"]>=50_000]


def _progress(kit,index,total):
    path = kit.workdir / f"rounds-{index}-{total}-{kit.th['accent'][1:]}.png"
    if not path.exists():
        im = Image.new("RGBA",(900,14))
        draw = ImageDraw.Draw(im)
        for i in range(total):
            left,right=round(i*900/total)+5,round((i+1)*900/total)-5
            draw.rounded_rectangle((left,0,right,13),radius=6,
                                   fill=kit.th["accent"] if i<index else ("#CBBCA4" if kit.th["accent"]=="#A82325" else "#677DC6"))
        im.save(path)
    return kit.still(path.stem,path)


def _ring(kit,remaining,steps):
    path = kit.workdir / f"clock-{remaining}-{steps}-{kit.th['accent'][1:]}.png"
    if not path.exists():
        im = Image.new("RGBA",(320,320))
        draw = ImageDraw.Draw(im)
        draw.ellipse((8,8,312,312),fill="#FFF7E5" if kit.th["accent"]=="#A82325" else "#091540",outline="#A9A292",width=19)
        draw.arc((8,8,312,312),-90,-90+360*remaining/steps,fill=kit.th["accent"],width=19)
        im.save(path)
    return kit.still(path.stem,path)


def build(sid,data,start,end,kit):
    x,y,r,b = kit.lay.stage
    sw,sh = r-x,b-y
    aspect = kit.width_720/720
    scale = min(sw*kit.width_720,sh*720)
    accent = kit.th["accent"]
    paper = accent=="#A82325"
    ink = "#22221F" if paper else "#FCFAF3"
    kind = data.get("kind")
    score = kind=="score"
    index,total = data.get("index",1),data.get("total",1)
    title = ("YOUR SCORE" if score else
             f"{'HINT' if kind=='hint' else 'QUESTION'}  {index:02d} / {total:02d}")
    images,titles,cues = [],[],[]
    prefix = "sg-quiz-"+sid+"-"
    def put(key,text,a,z,cy,size,color,font="anton",cx=.5,width=.96,left=False):
        if z-a<50_000 or not text:
            return
        size=hs._fit(text,size*scale,font,sw*width*kit.width_720,upper=font!="playfair")
        titles.append(hs._title(prefix+key,text,a,z,x+cx*sw,y+cy*sh,size,font,color,
                                wrapWidth=width*sw,capitalize=font!="playfair",alignment="left" if left else "center",exit={"preset":"none"},
                                entrance={"preset":"fade","durationUs":min(130000,(z-a)//3)}))
    if kind=="intro":
        put("game","Guess the player" if data["hints"] else "PLAY ALONG",start,end,.265,.09,ink,"playfair" if paper else "montserrat_black")
        unit = "HINT" if data["hints"] else "QUESTION"
        put("count",f"{total} {unit}{'S' if total!=1 else ''}",start,end,.48,.20,accent)
        put("brand","WHO AM I?" if data["hints"] else "KEEP SCORE",start,end,.84,.052,accent,"montserrat_black")
        return images,titles,cues
    put("progress",title,start,end,.065,.059,accent,"montserrat_black",.36,.68,True)
    if 1<total<=12:
        images.append(hs._image(prefix+"track",_progress(kit,index,total),start,end,
                                x+.36*sw,y+.155*sh,.68*sw,"none",exit={"preset":"none"}))
    # Balance the two lines by measured width instead of breaking on a fixed word count.
    prompt = str(data["prompt"])
    words = re.sub(r"^\s*(?:hint|clue|question|q)\s*#?\d+\s*[:.)–-]?\s*","",prompt,flags=re.I).split() or prompt.split()
    face = "playfair" if paper else "anton"
    font = hs._font(face,60)
    if len(words)>2 and font.getlength(" ".join(words).upper())>420:
        halves = [(" ".join(words[:i])," ".join(words[i:])) for i in range(1,len(words))]
        first,last = min(halves,key=lambda pair:max(font.getlength(line.upper()) for line in pair))
        put("ask",first,start,end,.325,.125,ink,face,left=True)
        put("ask2",last,start,end,.50,.125,ink if paper else accent,face,left=True)
    else:
        put("ask"," ".join(words),start,end,.41,.15,ink,face,left=True)
    if score:
        put("score",f"? / {total}",start,end,.845,.18,accent)
        return images,titles,cues
    reveal = _time(data.get("reveal_at"))
    show = bool(data.get("answer")) and start<reveal<=end-250_000
    stop = reveal if show else end
    wait = _time(data.get("wait_at"))
    steps = min(5,(stop-wait)//1_000_000) if start<wait<stop else 0
    clock = stop-steps*1_000_000
    put("guess","GUESS THE PLAYER" if kind=="hint" else "YOUR GUESS?",start,clock,.84,.065,accent,"montserrat_black")
    for n in range(steps,0,-1):
        a = stop-n*1_000_000
        images.append(hs._image(prefix+f"ring{n}",_ring(kit,n,steps),a,a+1_000_000,
                                x+.5*sw,y+.84*sh,.275*sh/aspect,"none",exit={"preset":"none"}))
        put(f"timer{n}",str(n),a,a+1_000_000,.84,.132,ink)
    if show:
        photo = kit.photo_file(data["photo"]) if data.get("photo") else None
        if photo:
            pw,ph = hs._png_h(photo)
            width = min(.245*sw,.29*sh/aspect*pw/ph)
            images.append(hs._image(prefix+"photo",kit.still("quiz-photo-"+sid,photo),reveal,end,
                                    x+.17*sw,y+.84*sh,width,"fade",140000))
        put("answer",str(data["answer"]),reveal,end,.84,.13,accent,cx=.64 if photo else .5,width=.62 if photo else .92)
        cues.append((reveal,"soft_click",.22))
    return images,titles,cues
