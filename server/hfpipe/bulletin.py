"""Daily Cricket News. One editorial spread per approved spoken update."""
from PIL import Image, ImageDraw, ImageOps
import numpy as np

from . import art, halfscreen as hs
from .editorial import _stamp

INK, RED, STOCK = "#111D26", "#AE291C", "#F6F1E6"


def sequence(scenes,total):
    stories = sorted((s.model_copy(deep=True) for s in scenes if s.approved and
                      s.template=="stage-news" and art.clean(s.data.get("title"))
                      and s.start < total/1e6),key=lambda s:s.start)
    out=[]
    for s in stories:
        if not out or s.start-out[-1].start>=.5:
            out.append(s)
    for i,s in enumerate(out):
        s.data.update(index=i+1,total=len(out))
        s.end = out[i+1].start if i+1<len(out) else total/1e6
    if out:
        if out[0].start>=1:
            intro=out[0].model_copy(deep=True)
            intro.id="open-"+intro.id
            intro.start,intro.end=0.,out[0].start
            intro.data=dict(intro=True,total=len(out))
            out.insert(0,intro)
        else:
            out[0].start=0
    return out


def field(lay,size):
    w,h=size
    x,y,r,b=lay.stage
    left,top=round(x*w),round(y*lay.canvas[1])%h
    sw,sh=round((r-x)*w),round((b-y)*lay.canvas[1])
    im=Image.new("RGB",size,STOCK)
    d=ImageDraw.Draw(im)
    unit=min(sw,sh)
    # The masthead stays fixed through cuts. Three leaning strokes echo the stumps.
    d.rectangle((0,0,w,top+.114*sh),INK)
    for i in range(3):
        a=left+i*.022*unit
        d.polygon([(a,top+.078*sh),(a+.016*unit,top+.006*sh),
                   (a+.029*unit,top+.006*sh),(a+.013*unit,top+.078*sh)],"#FF6746")
    d.text((left+.088*unit,top+.044*sh),"DAILY CRICKET",anchor="lm",
           font=hs._font("montserrat_black",round(unit*.058)),fill=STOCK)
    d.line((left,top+.248*sh,left+sw,top+.248*sh),INK,max(2,round(unit*.003)))
    d.line((left,top+sh,left+sw,top+sh),INK,max(2,round(unit*.004)))
    grain=np.random.default_rng(24).normal(0,3,(h,w,1)).astype(np.int16)
    return Image.fromarray(np.clip(np.asarray(im)+grain,0,255).astype(np.uint8)).convert("RGBA")


def _picture(kit,path,w,h):
    dest=kit.workdir/f"news-{hs._key(_stamp(path),w,h)}.png"
    if not dest.exists():
        with Image.open(path) as src:
            pic=ImageOps.exif_transpose(src).convert("RGBA")
        if pic.getchannel("A").getextrema()[0]<24:
            tile=Image.new("RGB",(w,h),"#DCD5C4")
            pic=pic.crop(pic.getbbox())
            scale=min(w/pic.width,h*1.32/pic.height)
            pic=pic.resize((max(1,round(pic.width*scale)),max(1,round(pic.height*scale))),Image.Resampling.LANCZOS)
            tile.paste(pic,((w-pic.width)//2,max(round(.03*h),h-pic.height)),pic)
        else:
            tile=hs._cover(pic.convert("RGB"),w,h,hs._subject(path))
        tile.save(dest)
    return dest


def build(sid,data,start,end,kit):
    x,y,r,b=kit.lay.stage
    sw,sh=r-x,b-y
    w,h=kit.lay.canvas
    unit=min(sw*kit.width_720,sh*720)
    images,titles=[],[]
    prefix="sg-news-"+sid+"-"
    def put(key,text,cy,size,font=hs.DISPLAY,color=INK,left=0,width=1,at=start):
        if not text or end-at<50000:
            return
        upper=font!="inter"
        size=hs._fit(text,min(180,unit*size),font,width*sw*kit.width_720,upper)
        titles.append(hs._title(prefix+key,text,at,end,x+sw*(left+width/2),y+cy*sh,size,font,color,
                                wrapWidth=sw*width,alignment="left",capitalize=upper,
                                entrance=dict(preset="fade",durationUs=min(140000,(end-at)//3)),
                                exit=dict(preset="none")))
    total=data.get("total",1)
    if data.get("intro"):
        put("lead","TODAY’S EDITION",.18,.052,"montserrat_black",RED)
        put("count",f"{total:02d}",.52,.42,color=RED,width=.46)
        put("intro","STORIES" if total!=1 else "STORY",.55,.15,left=.47,width=.53)
        put("sub","Around the grounds",.86,.085,"inter")
        return images,titles,[]
    index=data.get("index",1)
    section=art.clean(data.get("section")) or "Cricket"
    put("index",f"{index:02d} / {total:02d}",.044,.058,"montserrat_black",STOCK,.72,.28)
    put("section",section,.18,.054,"montserrat_black",RED,width=.62)
    # Source credit replaces the progress strip to keep the layout uncluttered.
    source=art.clean(data.get("source"))
    if source:
        put("source",source,.18,.043,"inter",INK,.65,.35)
    else:
        path=kit.workdir/f"news-run-{index}-{total}.png"
        if not path.exists():
            strip=Image.new("RGBA",(600,18))
            pen=ImageDraw.Draw(strip)
            for i in range(total):
                a,bx=round(600*i/total),round(600*(i+1)/total)
                pen.rectangle((a,0,max(a,bx-6),17),RED if i<index else "#CDC9BE")
            strip.save(path)
        images.append(hs._image(prefix+"run",kit.still(path.stem,path),start,end,
                                x+.84*sw,y+.18*sh,.32*sw,"none",exit={"preset":"none"}))
    slot=art.clean(data.get("photo"))
    photo=kit.photo_file(slot) if slot else None
    narrow=False
    if photo:
        pw,ph=hs._png_h(photo)
        narrow=pw/ph<1.24
        width,height=(.395,.68) if narrow else (1.,.345)
        crop=_picture(kit,photo,round(sw*w*width),round(sh*h*height))
        images.append(hs._image(prefix+"shot",kit.still("news-shot-"+sid,crop),start,end,
                                x+sw*(1-width/2),y+sh*(.28+height/2),width*sw,"fade",140000,
                                exit={"preset":"none"}))
    span=.565 if narrow else 1.
    text=art.clean(data.get("title"))
    detail=art.clean(data.get("detail"))
    wide=photo and not narrow
    cy=(.752 if detail else .805) if wide else (.525 if detail else .615)
    size=.107 if wide else .147 if narrow else .178
    words=text.split()
    face=hs._font(hs.DISPLAY,60)
    measure=lambda s:face.getlength(s.upper())
    if len(words)>1 and measure(text)*unit*size/60>.94*span*sw*kit.width_720:
        parts=[(" ".join(words[:i])," ".join(words[i:])) for i in range(1,len(words))]
        lines=min(parts,key=lambda pair:max(map(measure,pair)))
        size=min(size,.89*span*sw*kit.width_720*60/max(map(measure,lines))/unit)
        gap=min(.063 if wide else .112,.61*size)
        for i,line in enumerate(lines):
            put(f"title{i}",line,cy+(-gap if not i else gap),size,width=span)
    else:
        put("title",text,cy,size,width=span)
    if detail:
        at=art.cue(data,start,end,start)
        put("detail",detail,.93 if wide else .847,.062 if wide else .074,"inter",RED,
            width=span,at=at)
    return images,titles,[]
