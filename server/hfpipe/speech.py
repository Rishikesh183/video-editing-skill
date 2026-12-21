"""Editable full-frame speech looks. Presenter layouts own their separate compact captions."""
import re

MOTION = {"paper_mark", "signal_type", "soft_rise", "punch", "gold_focus"}


def choose(cues, requested="auto", genre="", existing=False):
    count = sum(len(c.text.split()) for c in cues)
    if existing or not count:
        return "none"
    if requested != "auto":
        return requested
    # SRT carries phrase times only. Exclude silence between cues.
    seconds = sum(max(0, c.end-c.start) for c in cues if c.text.strip())
    if count >= 8 and count > 5*seconds:
        return "boxed"
    return {"tutorial": "signal_type", "history": "paper_mark", "sports": "punch",
            "hype": "punch"}.get(genre, "soft_rise")


def style(name, portrait):
    font, size, colour = {
        "paper_mark": ("playfair", 32, "#BD1B32"),
        "signal_type": ("mono", 29, "#FFC257"),
        "punch": ("anton", 36, "#BCFF54"),
        "soft_rise": ("montserrat", 29, "#BEE6FF"),
        "boxed": ("montserrat", 30, "#FFFFFF"),
        "clean": ("bricolage", 30, "#FFFFFF")
    }[name]
    if name in ("signal_type", "boxed", "clean"):
        decoration = dict(background="#09131C", backgroundOpacity=.55 if name=="clean" else .92,
                          padding=2, cornerRadius=0 if name=="signal_type" else 2,
                          shadow="none", backgroundMode="lines")
    else:
        decoration = dict(strokeWidth={"paper_mark": 1, "punch": 2, "soft_rise": 1.5}[name], shadow="hard")
    return dict(x=.5, y=.69 if portrait else .81, size=size, wrapWidth=.85, font=font,
                color="#FFF9ED" if name=="paper_mark" else "#FFFFFF", bold=name!="punch",
                capitalize=name not in ("paper_mark", "clean"), decoration=decoration,
                wordStyle=dict(pattern=name if name in MOTION else "none", highlightColor=colour,
                               padding=3, cornerRadius=0, emphasisScale=1.14 if name=="punch" else 1.0))


def groups(text, start, end, pattern, fits, cuts):
    """Keep a number with its unit, within one source cue. Never split a single token."""
    words = text.split()
    goal = 2 if pattern=="punch" else 3
    units = {"runs","run","overs","over","wickets","wicket","balls","ball","crore","cr","lakh",
             "km/h","kph","mph","years","days","seconds","minutes","points","%"}
    weight = sum(map(len, words))
    result, line, at, used = [], [], start, 0
    for i, word in enumerate(words):
        boundary = start+round((end-start)*used/weight)
        cut = next((c for c in cuts if at < c <= boundary), None)
        number = word[-1].isdigit() and i+1<len(words) and words[i+1].lower().strip(".,!?") in units
        pair = line and line[-1][-1].isdigit() and word.lower().strip(".,!?") in units
        candidate = line+[word]+([words[i+1]] if number else [])
        if line and (cut or re.search(r"[.!?…]$", line[-1]) or (not pair and (
                len(candidate)>goal+1 or (len(line)>=goal and i+1<len(words)) or
                len(" ".join(candidate))>19 or not fits(candidate)))):
            result.append((" ".join(line), at, cut or boundary))
            line, at = [], cut or boundary
        line.append(word)
        used += len(word)
    if line:
        result.append((" ".join(line), at, end))
    return result
