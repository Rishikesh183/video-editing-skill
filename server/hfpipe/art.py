"""Illustrated beats. The artwork has no lettering. Every label remains a native title."""
from __future__ import annotations

import math
import random
import re

import numpy as np
from PIL import Image, ImageDraw

from . import halfscreen as hs

# paper, text ink, emphasis, display type
STYLES = {
    "paper": ("#EFE9D8", "#161915", "#B42918", "anton"),
    "ink": ("#F4ECD8", "#202C29", "#AA3828", "playfair"),
    "axis": ("#0E1B2A", "#F4F4E8", "#72E1CD", "inter"),
    "process": ("#182D46", "#F2FAEF", "#FFC854", "montserrat_black"),
    "route": ("#122F2C", "#F2F1D9", "#FFB368", "barlow_condensed"),
    "reveal": ("#F7F5EE", "#14161A", "#194CB4", "inter"),
    "press": ("#F7F0DE", "#182C43", "#973527", "playfair"),
    "film": ("#111520", "#EEEADD", "#FFDA89", "barlow_condensed"),
}


def ease(v):
    return 1 - (1 - min(1., max(0., v))) ** 3


def cue(item, start, end, default):
    try:
        val = round(float(item["at"]) * 1e6)
    except (KeyError, ValueError, TypeError, OverflowError):
        val = default
    return min(max(start, val), end - 50_000)


def clean(v):
    return " ".join(str(v).split()) if isinstance(v, (str, int, float)) else ""


def ratios(cards):
    """Avoid graphing dates, scores with wickets or mixed units as distances."""
    if len(cards) != 2:
        return []
    nums = [re.fullmatch(r"(\d{1,8}(?:\.\d+)?)\s*(%|runs?|balls?|points?|km/h|cr)?", v, re.I) for _,v,_ in cards]
    if not all(nums) or (nums[0][2] or "").lower().rstrip("s") != (nums[1][2] or "").lower().rstrip("s"):
        return []
    a,b = [float(n[1]) for n in nums]
    if max(a,b) <= 0 or (1900 <= a <= 2100 and 1900 <= b <= 2100):
        return []
    return [a/max(a,b), b/max(a,b)]


class Panel:
    def __init__(self, sid, data, start, end, canvas, rect):
        self.sid, self.start, self.end = sid, start, end
        self.canvas, self.rect = canvas, rect
        x,y,r,b = rect
        self.w, self.h = round((r-x)*canvas[0]), round((b-y)*canvas[1])
        self.title = clean(data.get("title") or data.get("text"))
        self.cards = []
        self.photos = []
        items = data.get("cards")
        for i,item in enumerate(items[:2] if isinstance(items,list) else [data]):
            if isinstance(item,dict) and (clean(item.get("name")) or clean(item.get("value"))):
                default = start + (end-start)*(1+2*i)//5
                self.cards.append((clean(item.get("name")), clean(item.get("value")), cue(item,start,end,default)))
                self.photos.append(clean(item.get("photo")))
        k = clean(data.get("look"))
        self.kind = k if k in STYLES else ("axis" if ratios(self.cards) else "press")
        if self.kind == "route" and len(self.cards) != 2:
            self.kind = "press"
        self.bg, self.fg, self.accent, self.font = STYLES[self.kind]
        self.bars = ratios(self.cards) if self.kind == "axis" else []
        self.base = self._field()

    def _field(self):
        w,h = self.w,self.h
        image = Image.new("RGB",(w,h),self.bg)
        d = ImageDraw.Draw(image)
        if self.kind in ("paper","ink","press","film"):
            rgb = np.asarray(image,dtype=np.int16)
            rng = np.random.default_rng(31)
            rgb += rng.normal(0,3,(h,w,1)).astype(np.int16)
            image = Image.fromarray(rgb.clip(0,255).astype("uint8"))
        if self.kind in ("axis","route"):
            grid = "#193044" if self.kind=="axis" else "#22443E"
            for i in range(0,w,max(1,w//14)):
                d.line((i,0,i,h),fill=grid,width=2)
            for i in range(0,h,max(1,w//14)):
                d.line((0,i,w,i),fill=grid,width=2)
        return image

    def rows(self):
        return [.56] if len(self.cards)==1 else [.405,.755]

    def label_at(self,i):
        _,value,at = self.cards[i]
        if not value:
            return at
        if not i:
            return self.start
        return max(self.start,at-700000)

    def draw(self, at, *, enter=0, leave=0):
        """Recompute from absolute time. No cumulative state across frames or seeks."""
        im = self.base.copy()
        w,h = im.size
        d = ImageDraw.Draw(im)
        t = (at-self.start)/1e6
        k = self.kind
        rng = random.Random(61)
        def p(x,y):
            return round(w*x),round(h*y)
        def line(a,b,colour,wt=.004):
            d.line((p(*a),p(*b)),fill=colour,width=max(1,round(w*wt)))
        def circle(x,y,r,c):
            x,y = p(x,y)
            d.ellipse((x-w*r,y-w*r,x+w*r,y+w*r),fill=c)
        if k=="ink":
            # A dry brush across the page and distant, successively darker ridgelines.
            circle(.83,.18,.065,"#C34C37")
            for j,fill in enumerate(("#E4DCC9","#C1C6B7","#8A9E90","#495F57")):
                ridge = [p(i/100,.79+.06*j+.06*math.sin(i*.074+j*4+t*.12)+rng.uniform(-.009,.009)) for i in range(101)]
                d.polygon([*ridge,(w,h),(0,h)],fill)
            for _ in range(95):
                y = .247+rng.random()*.024
                line((rng.uniform(.05,.14),y),(.1+ease(t*2+.16)*rng.uniform(.34,.61),y-.024),rng.choice(["#28342D","#60685D","#8B9081"]),.001)
        elif k=="paper":
            shift=.04*(1-ease(t*1.7))
            if self.start+min(enter,340000)<=at<self.end-min(leave,360000):
                d.polygon([p(.03,.05),p(.89+shift,.03),p(.92,.215),p(.045,.23)],"#FFCF36")
            for i,y in enumerate(self.rows()):
                if at < max(self.start+enter,self.label_at(i)) or at >= self.end-leave:
                    continue
                drift=.009*math.sin(1.4*t+i)
                pts=[p(.04+drift,y-.135),p(.96+drift,y-.16)]
                pts.extend(p(.96-j*.0092+drift,y+.15+rng.uniform(-.012,.012)) for j in range(101))
                d.polygon(pts,"#FFFDF5")
                line((.055+drift,y-.09),(.055+drift,y+.10),self.accent,.009)
                # A halftone screen travels with the clipping, clear of the type.
                for col in range(8):
                    for row in range(10):
                        circle(.824+col*.015+drift,y-.114+row*.024,.0007+col*.00065,"#DCCDAC")
        elif k=="press":
            for y in (.031,.043,.945):
                line((.06,y),(.94,y),self.fg,.0025)
            line((.07,.235),(.07+.86*ease(t*1.7+.12),.235),self.accent)
            if len(self.cards)==2:
                line((.07,.58),(.22,.58),self.accent)
        elif k=="route":
            for j in range(16):
                d.line([p(.89+.012*j+.085*math.sin(i/16+j*.12+t*.16),i/100) for i in range(101)],fill="#396454",width=2)
        elif k=="film":
            for j in range(48):
                off = .29+j*.009+t*.028
                line((off,0),(off-.51,1),f"#{22+j//3:02x}{26+j//4:02x}{36+j//6:02x}",.012)
            for y in (.046,.946):
                line((.5-.38*ease(.2+t),y),(.5+.38*ease(.2+t),y),self.accent,.002)
        for i,((_,_,a),y) in enumerate(zip(self.cards,self.rows())):
            u = ease((at-a)/430000)
            if k=="axis":
                line((.075,y+.112),(.92,y+.112),"#385067")
                if u and self.bars:
                    line((.075,y+.112),(.075+.845*u*self.bars[i],y+.112),self.accent if not i else "#FFD26A",.025)
            elif k=="process":
                if len(self.cards)==2:
                    line((.165,.405),(.165,.755),"#487792",.009)
                for j in range(3):
                    angle=t*.6+j*math.tau/3
                    circle(.165+.05*math.cos(angle),y+.05*w/h*math.sin(angle),.038,["#F57855","#61D6C4","#F7BB4F"][j])
                circle(.165,y,.044,"#102535")
                circle(.165,y,.025*u,"#FFF7CF")
            elif k=="route":
                if i:
                    line((.14,.405),(.14,.405+.35*ease(1-(a-at)/800000)),self.accent,.008)
                if u:
                    circle(.14,y,.035*u,self.accent)
                    circle(.14,y,.017*u,self.bg)
            elif k=="reveal" and u:
                line((.50-.08*u,y+.175),(.5+.08*u,y+.175),self.accent,.006)
        return im

    def titles(self, enter=0, leave=0, illustrated=(), *, stage_paper=False):
        x,y,r,b = self.rect
        k = self.kind
        result = []
        scale = min((r-x)*self.canvas[0]/self.canvas[1],(b-y))*720
        def put(key,text,at,cy,left,right,factor,font,colour,center=False):
            # The header clears the moving aperture first and can hold longer than lower rows.
            stop = self.end-(min(leave,360000) if key=="h" else leave)
            if not text or stop-at<50_000:
                return
            span = (right-left)*(r-x)
            upper = font in ("anton","barlow_condensed")
            size = hs._fit(text,max(12,scale*factor),font,span*720*self.canvas[0]/self.canvas[1],upper)
            result.append(hs._title(f"sg-art-{self.sid}-{key}",text,at,stop,x+(r-x)*(left+right)/2,y+(b-y)*cy,
                                    size,font,colour,wrapWidth=span,alignment="center" if center else "left",
                                    capitalize=upper,exit={"preset":"none"},
                                    entrance={"preset":"fade","durationUs":max(50000,min(230000,(stop-at)//2))}))
        first = self.start+enter
        center = k in ("reveal","film")
        put("h",self.title,self.start+min(enter,340000),.133 if self.cards else .48,.07,.72 if "header" in illustrated else .89 if k=="paper" else .76 if k=="ink" else .93,
            .094 if stage_paper else .109 if not center else .077,"inter" if stage_paper else self.font,self.fg,center)
        for i,((name,value,at),cy) in enumerate(zip(self.cards,self.rows())):
            a = max(first,at)
            left = {"route":.24,"process":.29,"paper":.1}.get(k,.075)
            name_at = max(first,self.label_at(i))
            if stage_paper:
                right = .615 if i in illustrated else .81
                put(f"n{i}",name,name_at,cy-.069 if value else cy,left,right,.064,"inter","#303842")
                put(f"v{i}",value,a,cy+.049 if name else cy,left,right,.084,"inter","#98271F")
            elif self.bars:
                put(f"n{i}",name,name_at,cy,.24 if i in illustrated else .07,.58,.08,"inter",self.fg)
                put(f"v{i}",value,a,cy,.6,.94,.104,"inter",self.accent if i==0 else "#FFD26A",True)
            else:
                right = .655 if i in illustrated else .81 if k=="paper" else .93
                put(f"n{i}",name,name_at,cy-.075 if value else cy,left,right,.067,"inter",self.fg,center)
                put(f"v{i}",value,a,cy+.048 if name else cy,left,right,.15 if center else .112,self.font,self.accent,center)
        return result


def stage(sid,data,start,end,kit):
    """Overlay the illustrated area in the free half only. Change the drawing on each cue."""
    rect=kit.lay.stage
    panel=Panel(sid,data,start,end,kit.lay.canvas,rect)
    kit.workdir.mkdir(parents=True,exist_ok=True)
    x,y,r,b=rect
    images=[]
    times=[start]
    shots = {}
    shared = None
    if panel.kind=="paper":
        # Place each photo in its existing page texture. Even with both rows visible
        # there is still a layer free for speech under the phone's eight-layer limit.
        slot = clean(data.get("photo"))
        shared = kit.photo_file(slot) if slot and panel.cards else None
        if shared:
            shots = {i:shared for i in range(len(panel.cards))}
        else:
            shots = {i:path for i,slot in enumerate(panel.photos)
                     if slot and (path:=kit.photo_file(slot)) and panel.label_at(i)<end-50000}
        times+=sorted({panel.label_at(i) for i in range(len(panel.cards)) if start+50000<=panel.label_at(i)<end-50000})
    elif panel.bars or panel.kind in ("process","route","reveal"):
        times+=sorted({a for _,_,a in panel.cards if start+50000<=a<end-50000})
    for i,(a,stop) in enumerate(zip(times,times[1:]+[end])):
        stamps = [(j,str(p),p.stat().st_mtime_ns) for j,p in shots.items()]
        path=kit.workdir/f"art-{hs._key(4,data,start,end,rect,kit.lay.canvas,a,stamps)}.png"
        page = panel.draw(stop-1 if panel.kind=="paper" else min(a+500000,stop-1))
        for j,photo in shots.items():
            if not shared and panel.label_at(j)>a:
                continue
            cy = .58 if shared else panel.rows()[j]
            pw,ph = round(.307*panel.w),round((.598 if shared else .245)*panel.h)
            px,py = round(.633*panel.w),round(cy*panel.h-ph/2)
            edge = max(1,round(.006*panel.w))
            ImageDraw.Draw(page).rectangle((px-edge,py-edge,px+pw+edge,py+ph+edge),"#FFFFFF")
            with Image.open(hs.photo_crop(kit,photo,pw,ph)) as shot:
                page.paste(shot,(px,py))
            if shared:
                break
        page.save(path)
        source=kit.still(f"art-{sid}-{i}",path)
        images.append({"id":f"sg-art-{sid}-{i}","sourceId":source,"startUs":a,"endUs":stop,
                       "x":(x+r)/2,"y":(y+b)/2,"width":r-x})
    return images,panel.titles(illustrated=shots,stage_paper=panel.kind=="paper"),[(start,"soft_click",.25)]
