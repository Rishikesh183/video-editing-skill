"""Camera, stack, illustrated explanation and optional source proof for talking edits."""
from __future__ import annotations

import contextlib
import hashlib
import math
import subprocess
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

from . import art, config, direction, halfscreen as hs, illustration, native


def presenter(scene, creator_mode=False):
    """Old Auto scenes have no presenter. The dedicated recipe keeps its original default."""
    if scene.template != "creator-scene":
        return "none"
    if creator_mode:
        return "card"
    shape = scene.data.get("presenter")
    return shape if shape in ("circle", "card") else "none"


def prepare(scenes, duration, live, warnings):
    """Respect approved cues. Extend a late payoff only into available camera time."""
    result = []
    ordered = sorted(scenes, key=lambda s: s.start)
    last_stack = -10
    for i,s in enumerate(ordered):
        inset = presenter(s, live) != "none"
        if live and s.template == "creator-stack":
            if s.start-last_stack < 6 and not s.data.get("photo"):
                warnings.append(f"{s.id}: left the camera clean between close headlines")
                continue
            last_stack = s.start
        if s.template=="creator-scene" and isinstance(s.data.get("cards"),list):
            tail = max((art.cue(c,int(1e6*s.start),int(1e6*s.end),0) for c in s.data["cards"] if isinstance(c,dict)),default=0)
            limit = ordered[i+1].start if i+1<len(ordered) else duration-.7
            stop = min(limit,tail/1e6+(1.72 if inset else 1.2))
            if stop > s.end:
                s = s.model_copy(update={"end":round(stop*30)/30})
        if (live and s.template in direction.FULL) or inset:
            start,end = max(.7,s.start),min(duration-.7,s.end)
            if end-start < 1.45 or (s.template=="creator-proof" and result and result[-1].template==s.template
                                    and start-result[-1].end < .7):
                warnings.append(f"{s.id}: kept camera to avoid a brief or repeated insert")
                continue
            s = s.model_copy(update={"start":start,"end":end})
        result.append(s)
    if live:
        previous=0.
        for s in result:
            if s.start-previous>5.5:
                warnings.append(f"Review camera hold from {previous:.1f}s to {s.start:.1f}s")
            previous=max(previous,s.end)
        if duration-previous>8:
            warnings.append(f"Review closing camera hold from {previous:.1f}s")
    return result


def stack(s,start,end,portrait):
    m = native.Moment()
    for i,key in enumerate(("name","value")):
        word = art.clean(s.data.get(key))
        if not word:
            continue
        at = start if not i else art.cue(s.data,start,end,start+min(600000,(end-start)//3))
        face = "inter" if not i else "barlow_condensed"
        size = hs._fit(word,(25,45)[i] if portrait else (36,68)[i],face,305 if portrait else 740,bool(i))
        span=.8 if portrait else .6
        m.titles.append(hs._title(f"stack-{s.id}-{i}",word,at,end,.06+span/2,(.602,.675)[i],size,face,
                                 "#FFDA55" if i else "#FFFFFF",capitalize=bool(i),alignment="left",wrapWidth=span,
                                 decoration=dict(strokeWidth=1.2,shadow="hard"),entrance=dict(preset="fade",durationUs=180000)))
    return m


def proof(scene,start,end,media,*,steady=False):
    photo=media.photo(art.clean(scene.data.get("photo")))
    if not photo:
        return None
    w,h=media.canvas
    pw,ph=media.size(photo)
    # An editable original image, fitted over a neutral still. No crop or second camera.
    path=media.workdir/"matte.png"
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        Image.new("RGB",(w,h),"#111A2C").save(path)
    matte=media.still("proof-matte",path)
    bg_slot=art.clean(scene.data.get("bg_photo"))
    bg=media.photo(bg_slot) if bg_slot else None
    # Reduce the document only when the whole text can still be seen at full width.
    context=bool(bg and ph*w/(pw*h)<.55)
    main=dict(id="proof-"+scene.id,sourceId=bg if context else matte,inUs=0,outUs=end-start,muted=True)
    if context:
        main["effects"]=dict(brightness=-.22)
        if not steady:
            main["keys"]=[dict(timeUs=0,scale=1.0,easing="ease_in_out"),dict(timeUs=end-start,scale=1.08)]
    return native.Moment(main=main,
        images=[dict(id="proof-img-"+scene.id,sourceId=photo,startUs=start,endUs=end,x=.5,y=.62 if context else .5,width=min(.96,.96*h*pw/(ph*w)))],
        cues=[(start,"soft_click",.25)])


def ease(t):
    """Minimum jerk trajectory, with zero velocity and acceleration at both ends."""
    t = max(0.,min(1.,t))
    return t*t*t*(10+t*(-15+6*t))


def morph(frame, base, progress, face, circle=0., room=0.):
    """One moving aperture for the original take. The radius changes with the crop."""
    sw,sh=frame.size
    w,h=base.size
    p=progress
    portrait=h>w
    tw,th=(.51*w,.35*h) if portrait else (.32*w,.66*h)
    # When the second clipping is still hidden, the speaker can occupy its space.
    if portrait:
        tw+=.1*w*room
        th+=.105*h*room
    diameter=min(w,h)*(.52+.16*room if portrait else .43)
    tw,th=tw+(diameter-tw)*circle,th+(diameter-th)*circle
    cx,cy=(.5*w,(.755-.09*room)*h) if portrait else (.775*w,.52*h)
    aw,ah=round(w+(tw-w)*p),round(h+(th-h)*p)
    x0,y0=round(w/2+(cx-w/2)*p-aw/2),round(h/2+(cy-h/2)*p-ah/2)
    x,y,r,b=face or (.4,.22,.6,.46)
    # Keep the camera scale and window in lockstep throughout a centre crop.
    z=max(aw/sw,ah/sh)
    fx,fy=(x+r)*sw/2,(y+b)*sh/2
    sx= min(sw-aw/z,max(0,(sw/2-aw/z/2)*(1-p)+(fx-.5*aw/z)*p))
    sy= min(sh-ah/z,max(0,(sh/2-ah/z/2)*(1-p)+(fy-.39*ah/z)*p))
    # Pillow requires a crop inside the source, including at fractional-pixel boundaries.
    box=(max(0,sx),max(0,sy),min(sw,sx+aw/z),min(sh,sy+ah/z))
    tile=frame.resize((aw,ah),Image.Resampling.BILINEAR,box=box)
    radius=round(((1-circle)*min(w,h)*.04+circle*min(aw,ah)/2)*p)
    if radius<1:
        base.paste(tile,(x0,y0))
        return
    mask=Image.new("L",(aw,ah),0)
    ImageDraw.Draw(mask).rounded_rectangle((0,0,aw-1,ah-1),radius=radius,fill=255)
    mask=mask.filter(ImageFilter.GaussianBlur(.8))
    # Blur the contact shadow at reduced resolution, including a margin outside the aperture.
    swidth,sheight=w//6,h//6
    shadow=Image.new("L",(swidth,sheight))
    ImageDraw.Draw(shadow).rounded_rectangle((x0/6,y0/6+2,(x0+aw)/6,(y0+ah)/6+2),
                                           radius=radius/6,fill=round(85*p))
    base.paste((0,0,0),(0,0,w,h),shadow.filter(ImageFilter.GaussianBlur(4)).resize((w,h)))
    base.paste(tile,(x0,y0),mask)


def render(panel,source,src_size,face,shape,enter,leave,dest,subject,previous):
    """Cache only a muted art/camera plate. Keep speech and all text out of the encode."""
    w,h=panel.canvas
    sw,sh=src_size
    live=shape!="none"
    key=(11,subject,panel.canvas,panel.rect,panel.start,panel.end,panel.cards,panel.kind,source.name,source.stat().st_mtime_ns,
         face,shape,previous,enter,leave)
    file=dest/("plate-"+hashlib.sha256(repr(key).encode()).hexdigest()[:18]+".mp4")
    if file.is_file():
        return file
    dest.mkdir(parents=True,exist_ok=True)
    n=max(1,round((panel.end-panel.start)*30/1e6))
    ff=[config.tool("ffmpeg"),"-loglevel","error","-nostdin"]
    with tempfile.TemporaryDirectory(dir=dest) as td, contextlib.ExitStack() as ctx:
        tmp=Path(td)/"plate.mp4"
        if live:
            cam=ctx.enter_context(subprocess.Popen(ff+["-ss",str(panel.start/1e6),"-i",str(source),
                "-vf","fps=30","-frames:v",str(n),"-an","-pix_fmt","rgb24","-f","rawvideo","-"],stdout=subprocess.PIPE))
        writer=ctx.enter_context(subprocess.Popen(ff+["-f","rawvideo","-pix_fmt","rgb24","-s",f"{w}x{h}",
            "-r","30","-i","-","-an","-c:v","libx264","-preset","veryfast","-crf","16",
            "-g","15","-bf","0","-movflags","+faststart","-pix_fmt","yuv420p",str(tmp)],
            stdin=subprocess.PIPE))
        for i in range(n):
            at=panel.start+round(i*1e6/30)
            base=Image.new("RGB",(w,h),panel.bg)
            base.paste(panel.draw(at,enter=enter,leave=leave),(round(w*panel.rect[0]),round(h*panel.rect[1])))
            if not live and h>w:
                illustration.draw(base,panel.kind,subject,i/30,panel.rect[3])
            if live:
                raw=cam.stdout.read(sw*sh*3)
                if len(raw)!=sw*sh*3:
                    raise RuntimeError("Creator camera ended before the requested scene")
                img=Image.frombytes("RGB",src_size,raw)
                span=min(24,max(1,(n-3)//2))
                t=min(1,i/span if enter else 1,(n-1-i)/span if leave else 1)
                circle=float(shape=="circle")
                if previous in ("circle","card") and previous!=shape:
                    circle=(1-circle)+(2*circle-1)*ease(i/15)
                room=0.
                if (h>w and panel.kind=="paper" and len(panel.cards)==2 and enter
                        and panel.label_at(1)-panel.start>=2200000):
                    room=ease((panel.label_at(1)-at)/700000)
                morph(img,base,ease(t),face,circle,room)
            writer.stdin.write(base.tobytes())
        # One frame of source handle keeps microsecond rounding out of the edit.
        writer.stdin.write(base.tobytes())
        writer.stdin.close()
        if writer.wait()!=0 or (live and cam.wait()!=0):
            raise RuntimeError("Could not render the creator scene")
        tmp.replace(file)
    return file


def paper_photos(panel,media,enter,leave):
    """A supplied picture shares the clipping with its label and remains editable."""
    images={}
    x,y,r,b=panel.rect
    for i,(slot,cy) in enumerate(zip(panel.photos,panel.rows())):
        at=max(panel.start+enter,panel.label_at(i))
        stop=panel.end-leave
        if not slot or stop-at<380000:
            continue
        source=media.photo(slot)
        if not source:
            continue
        pw,ph=media.size(source)
        width=min(.26*panel.w,.275*panel.h*pw/ph)/media.canvas[0]
        if panel.bars:
            width=min(.135*panel.w,.155*panel.h*pw/ph)/media.canvas[0]
        images[i]=hs._image(f"feature-img-row-{panel.sid}-{i}",source,at,stop,
                            x+(.145 if panel.bars else .803)*(r-x),y+cy*(b-y),width,"fade",190000,
                            rotation=0 if panel.bars else (-2 if i else 2))
    return images


def scene(s,start,end,media,video,src_size,face,shape,left,right,add,*,steady=False):
    portrait=media.canvas[1]>media.canvas[0]
    live=shape!="none"
    subject=illustration.motif(s.data)
    if s.data.get("look") not in ("process","paper","film"):
        subject="none"
    if live:
        rect=(0,.14,1,.555) if portrait else (.025,.132,.59,.92)
    else:
        rect=((0,.085,1,.66) if subject!="none" else (0,.15,1,.85)) if portrait else (.14,.105,.86,.8)
    panel=art.Panel(s.id,s.data,start,end,media.canvas,rect)
    # Auto cuts directly to the settled composition. The card is stationary while
    # rows appear, even when the previous shot used a different aperture.
    enter=540000 if live and not steady and not left else 0
    leave=540000 if live and not steady and not right else 0
    # Some plans name the subject once on the scene, others on each row.
    # Prefer specific row assignments and reserve space in the type for both.
    slot=art.clean(s.data.get("photo"))
    if not panel.bars and slot and slot not in panel.photos and "" in panel.photos:
        panel.photos[panel.photos.index("")]=slot
    images=paper_photos(panel,media,enter,leave)
    if slot and not images and (panel.bars or not panel.cards):
        source=media.photo(slot)
        if source:
            pw,ph=media.size(source)
            x,y,r,b=rect
            width=min(.2*panel.w,.20*panel.h*pw/ph)/media.canvas[0]
            images["header"]=hs._image(f"feature-img-head-{s.id}",source,start,end,
                                        x+.86*(r-x),y+.13*(b-y),width,"fade",160000)
    titles=panel.titles(enter,leave,images)
    if not titles:
        return None
    plate=render(panel,video,src_size,face,shape,enter,leave,media.workdir,subject,"" if steady else left)
    src=add("design-"+s.id,plate)
    return native.Moment(main=dict(id="design-"+s.id,sourceId=src,inUs=0,outUs=end-start,muted=True),
                         images=list(images.values()),titles=titles,cues=[(start,"soft_click",.25)])


def speech_style(portrait):
    return dict(x=.5,y=.775 if portrait else .82,size=24 if portrait else 33,wrapWidth=.87,font="inter",bold=True,
                capitalize=False,color="#FFFFFF",wordStyle=dict(pattern="gold_focus",highlightColor="#FFDA55"),
                decoration=dict(strokeWidth=1.3,shadow="hard"))


def position_captions(captions,spans):
    for cap in captions:
        if any(cap["startUs"] < b and a < cap["endUs"] for a,b in spans):
            cap.update(y=.085,font="inter",size=min(cap["size"],23),capitalize=False,bold=True,
                       wordStyle=dict(pattern="gold_focus",highlightColor="#FFDA55"),
                       decoration=dict(background="#09131C",backgroundOpacity=.92,padding=3,
                                       cornerRadius=3,backgroundMode="lines"))
