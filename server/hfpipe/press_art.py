"""News desk compositions. The coordinates below refer to the live text area of a post."""
from PIL import ImageDraw

from . import halfscreen as hs
from .press import INK, WHITE, _block, _picture

PAPER = "#F4F0E5"
RED = "#CB2035"
AMBER = "#FFCA62"


def compose(canvas, spec, photo):
    w, h = canvas.size
    d = ImageDraw.Draw(canvas)
    theme = hs.theme(spec.theme)
    accent = theme["accent"]
    kind = spec.layout
    alt = spec.variant == "alternate"
    wide = w > h
    title, focus = spec.headline.strip(), spec.accent.strip()
    paired = bool(title and focus)
    main = (focus or title).upper()
    credit = spec.credit.strip()
    # Masthead stays on the solid part of the frame. The photographer's crop never contains text.
    paper = (kind == "statement" and not alt) or (kind == "report" and alt)
    if paper:
        canvas.paste(PAPER, (0,0,w,h))
    if kind == "breaking" and alt:
        canvas.paste(RED,(0,0,w,h))
    ink = INK if paper else WHITE
    x, y, width, height = .055*w, .135*h, .89*w, .815*h
    if photo is not None:
        if wide or (photo.width < photo.height*.9 and h <= 1.25*w):
            # Portrait on the right, or swap the two columns for the second treatment.
            px = .055 if alt else .535
            _picture(canvas, photo, (px*w, y, .41*w, height), spec, False)
            x = (.50 if alt else .055)*w
            width = .445*w
        else:
            bottom = alt and kind in ("statement", "announcement", "squad", "report")
            ph = .34*h
            _picture(canvas, photo, (x, y+height-ph if bottom else y, width, ph), spec, False)
            if not bottom:
                y += ph+.025*h
            height -= ph+.025*h
    unit = min(width, height)

    def text(a, b, value, cap, colour=ink, font=hs.DISPLAY, align="left", bottom=False):
        _block(d, (x, y+a*height, width, (b-a)*height), value, font, cap*unit, colour,
               align=align, bottom=bottom, minimum=16)

    def rule(at, colour, stroke=2):
        line = y+at*height
        d.line((x,line,x+width,line),colour,width=stroke)

    def band(a, b, value, bg, fg, *, align="center", font=hs.DISPLAY):
        d.rectangle((x, y+a*height, x+width, y+b*height), bg)
        inset = .035*width
        _block(d, (x+inset, y+(a+.13*(b-a))*height, width-2*inset, .74*(b-a)*height),
               value, font, unit*.19, fg, align=align, minimum=16)

    def tag(value, colour):
        _block(d,(w*.39,h*.042,w*.555,h*.054),value,hs.LABEL,min(w,h)*.046,colour,align="right")

    def footer(colour, position=.89):
        if credit:
            rule(position,colour)
            text(position+.018,1,credit.upper(),.063,colour,hs.LABEL)
        elif not spec.detail:
            rule(.98,colour,4)

    if kind=="breaking":
        # A stopped match and a routine statement should be distinguishable even when blurred.
        if alt:
            tag("BREAKING NEWS",WHITE)
            rule(.01,WHITE,5)
            if paired:
                text(.045,.225,title.upper(),.154,WHITE,hs.LABEL)
            band(.275 if paired else .08,.655,main,WHITE,INK,align="left")
        else:
            tag("NEWS DESK",WHITE)
            band(0,.139,"BREAKING",RED,WHITE,align="left",font=hs.LABEL)
            for i in range(4):
                a,b=x+width*(.79+.047*i),y+.024*height
                d.polygon([(a,b+.09*height),(a+.023*width,b+.09*height),
                           (a+.049*width,b),(a+.026*width,b)],fill=WHITE)
            if paired:
                text(.175,.378,title.upper(),.19,WHITE,bottom=True)
            text(.40 if paired else .175,.689,main,.213,WHITE)
        text(.705,.86 if credit else .985,spec.detail,.068,WHITE,hs.LABEL)
        footer(WHITE if alt else "#FF6575")
    elif kind=="statement":
        tag("STATEMENT",ink)
        rule(.01,ink,3)
        if credit:
            text(.041,.124,credit.upper(),.06,INK if paper else accent,hs.LABEL)
        # A restrained two-line heading and a separate reading area for the actual statement.
        text(.15,.355,title,.131,ink,"montserrat_black",bottom=True)
        text(.37,.56,focus,.122,theme["bottom"] if paper else accent,hs.LABEL)
        rule(.61,ink)
        text(.65,.95,spec.detail,.079,ink,hs.LABEL)
        rule(.997,theme["bottom"] if paper else accent,8)
    elif kind=="report":
        tag("REPORT",ink)
        # The caveat belongs above the claim. Keep the original publication easy to find.
        band(.005,.139,"UNCONFIRMED",INK if paper else AMBER,AMBER if paper else INK,align="left",font=hs.LABEL)
        text(.185,.38,title.upper(),.18,ink,bottom=True)
        text(.397,.58,focus,.167,ink,hs.LABEL)
        text(.599,.797 if credit else .96,spec.detail,.072,ink,hs.LABEL)
        if credit:
            rule(.837,ink,2)
            _block(d,(x,y+.86*height,.19*width,.12*height),"SOURCE",hs.LABEL,.051*unit,
                   INK if paper else AMBER)
            _block(d,(x+.21*width,y+.86*height,.79*width,.12*height),credit,hs.LABEL,.093*unit,ink,align="right")
    elif kind in ("announcement","squad"):
        # Put the role on its own team-coloured banner, separated from the succession/context line.
        tag("SQUAD NEWS" if kind=="squad" else "ANNOUNCEMENT",accent)
        align = "left" if alt else "center"
        if not paired:
            band(.07,.56,main,accent,INK,align=align)
        elif alt:
            band(.01,.304,main,accent,INK,align=align)
            text(.35,.608,title.upper(),.21,WHITE,align=align)
        else:
            rule(.012,accent,5)
            text(.042,.356,title.upper(),.205,WHITE,align=align)
            band(.385,.625,main,accent,INK)
        text(.655,.858 if credit else .958,spec.detail,.073,WHITE,hs.LABEL,align)
        if credit:
            rule(.88,accent)
            text(.9,.993,credit.upper(),.059,accent,hs.LABEL,align)
    elif kind=="stat":
        tag("IN NUMBERS",accent)
        rule(.01,accent,4)
        align = "center" if alt else "left"
        value = (focus or title).upper()
        if alt:
            text(.046,.24,title.upper() if focus else "",.142,WHITE,hs.LABEL,align)
            band(.264,.661,value,accent,INK)
        else:
            text(.042,.44,value,.36,accent,align=align)
            rule(.46,accent)
            text(.49,.678,title.upper() if focus else "",.132,WHITE,hs.LABEL,align)
        text(.704,.86 if credit else .975,spec.detail,.066,WHITE,hs.LABEL,align)
        footer(accent)
    elif kind=="quote":
        tag("IN THEIR WORDS",accent)
        text(.007,.135,(title+" "+focus).upper(),.086,accent,hs.LABEL)
        rule(.155,accent)
        text(.192,.797,"“"+spec.detail.strip().strip('“”"')+"”",.104,WHITE,hs.LABEL)
        rule(.84,accent)
        text(.868,1,credit.upper(),.079,accent,hs.LABEL,"right")
    else:
        # Alternate treatment for general match news and player profiles.
        rule(.01,accent,4)
        if paired:
            text(.049,.32,title.upper(),.19,WHITE,align="center")
        band(.337 if paired else .09,.638,main,accent,INK)
        text(.668,.856 if credit else .975,spec.detail,.077,WHITE,hs.LABEL,"center")
        footer(accent)
