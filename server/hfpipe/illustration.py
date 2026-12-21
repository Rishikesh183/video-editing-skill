"""Original cricket illustrations. Shapes are drawn at export resolution on the scene clock."""
import math
import re

from PIL import ImageDraw


def motif(data):
    requested = str(data.get("illustration") or "")
    if requested in ("ground","swing","none"):
        return requested
    text = " ".join(str(data.get(k,"")) for k in ("title","cards"))
    if re.search(r"\b(?:swing|seam|airflow)\b",text,re.I):
        return "swing"
    if re.search(r"\b(?:cricket|batting|openers?|innings|playoffs?|ipl|keeper|overs?|match|last ball|wicket|csk)\b",text,re.I):
        return "ground"
    return "none"


def draw(image, kind, subject, t, area):
    """Reserve the lower margin for illustration. No graphics under the headline or live video."""
    d = ImageDraw.Draw(image)
    w,h = image.size
    y0 = round(area*h)
    u = min(w,h-y0)
    if u < .22*w or subject=="none":
        return

    def ball(x,y,r,angle):
        d.ellipse((x-r,y-r,x+r,y+r),fill="#8B1924")
        d.ellipse((x-r,y-r,x+r*.82,y+r*.77),fill="#CE392C")
        d.arc((x-.82*r,y-.82*r,x+.82*r,y+.82*r),193,251,fill="#EC7461",width=max(1,int(.065*r)))
        def pt(i,j):
            return (x+r*(i*math.cos(angle)-j*math.sin(angle)),y+r*(i*math.sin(angle)+j*math.cos(angle)))
        for j in (-.13,0,.13):
            for i in range(-9,10):
                d.line((pt(i/10,j),pt(i/10+.062,j)),fill="#FFEDC9",width=max(1,round(r*.034)))

    if subject=="swing":
        x,y = .51*w, y0+.48*u
        r=.254*u
        for i in range(-4,5):
            sign=1 if i>=0 else -1
            points=[]
            for j in range(121):
                a=.04*w+.92*w*j/120
                delta=(a-x)/r
                bend=(1.05-.12*abs(i))*math.exp(-delta*delta*.46)
                points.append((a,y+r*(sign*(abs(i)*.32+bend)-.07*max(0,delta))))
            d.line(points,fill="#4B8695",width=2)
            at=int((t*.44+.175*i)%1*105)
            d.line(points[at:at+15],fill="#84EDDB",width=4)
        ball(x,y,r,-.91+.02*math.sin(t*3))
        return

    dark=kind=="film"
    back,mid,front=("#2D3543","#242B35","#121820") if dark else ("#E1D7BB","#B9AE92","#2C3839")
    light="#FFDD85" if dark else "#FAE48C"
    # Oval stands in receding planes. Floodlights and the foreground wicket move at different speeds.
    drift=.014*w*math.sin(t*.83)
    for i,colour in enumerate((back,mid,front)):
        top=[(j*w/80,h-u*(.46+.55*(j/80-.5)**2-.09*i)) for j in range(81)]
        d.polygon([*top,(w,h),(0,h)],colour)
        d.line(top,fill=light,width=max(2,int(.006*u)))
        for x,y in top[2:-2:2]:
            d.rectangle((x,y+.026*u,x+.008*w,y+.041*u),fill=back if i else mid)
    for x in (.135*w+drift,.86*w+drift):
        y=h-.78*u
        d.polygon([(x-.012*u,y),(x+.012*u,y),(x+.02*u,h-.44*u),(x-.02*u,h-.44*u)],mid)
        d.rectangle((x-.155*u,y-.09*u,x+.155*u,y+.09*u),front)
        for i in range(5):
            for j in range(3):
                a,b=x+(i-2)*.06*u,y+(j-1)*.055*u
                d.ellipse((a-.019*u,b-.019*u,a+.019*u,b+.019*u),light)
    x=.5*w-drift
    for i in (-1,0,1):
        a=x+.14*u*i
        d.rectangle((a-.025*u,h-.77*u,a+.025*u,h),fill="#D3984B")
        d.rectangle((a-.023*u,h-.77*u,a+.004*u,h),fill="#FFE39B")
        if i<1:
            d.rounded_rectangle((a-.01*u,h-.81*u,a+.15*u,h-.77*u),radius=5,fill="#F5C779")
    ball(x+.24*u,h-.215*u,.185*u,-.86+.12*math.sin(t*1.6))
