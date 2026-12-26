"""Small talking-video style index. Only the shortlisted cards enter the model context."""
import re
from . import config

CREATOR = "creator-graphics"
QUIZ = "quiz"
DAILY = "daily-cricket"
# id -> (editor's shorthand, explicit aliases, situational cues)
LOOKS = {
    "paper": ("Vox / evidence and decisions", r"vox|cut[ -]paper|paper collage", r"reports?|selectors?|decision|reason|policy|retention|evidence|contract|auction|playoffs?|qualification"),
    "ink": ("ink / memory, legacy", r"ink|hand[ -]?drawn|brushwork", r"remember|legacy|flashback|retired?|farewell|childhood|memories|debut"),
    "process": ("Kurzgesagt / how parts interact", r"kurzgesagt|flat illustration", r"mechanism|how|why|process|steps?|strategy|works?|tactics?|formation"),
    "axis": ("3Blue1Brown / comparable quantities", r"3blue1brown|3b1b|math animation", r"versus|vs|compare|average|percent|rate|runs?|overs?|ratio|points?|more than|fewer|chase|score"),
    "reveal": ("Keynote / one reveal", r"(?:apple )?keynote|minimal reveal", r"announc\w+|reveals?|launched?|confirmed|unveiled?|new captain|squad"),
    "press": ("Stripe Press / context or quote", r"stripe press|book typography", r"quote|said|statement|according|explained|opinion|history"),
    "route": ("investigation / journey between places", r"investigati\w+|map animation|route map", r"travel\w*|tour|venues?|moved from|route|flight|journey|relocated?|stadiums?"),
    "film": ("cinematic / turning point", r"cinematic|film title", r"final ball|last over|climax|comeback|turning point|turnaround|dramatic|decider"),
}
OVERLAYS = {"creator-camera", "creator-stack"}
FULL = {"creator-scene", "creator-proof", "creator-photo"}


def check_auto_card(scene):
    """Check new planner output. Rendering an already approved timeline preserves its old choices."""
    if scene.template != "creator-stack":
        return
    data = scene.data
    treatment = data.get("treatment")
    if treatment not in ("card", "clipping"):
        return
    name = str(data.get("name") or "").strip()
    value = str(data.get("value") or "").strip()
    mood = data.get("mood")
    if mood in ("story", "opinion", "news") and name:
        data["treatment"] = "clipping"
        return
    purpose = data.get("purpose")
    if treatment == "card" and name and len(value.split()) <= 4:
        if purpose == "lineup":
            return
        if purpose == "player_stat" and re.search(r"\d", value):
            data.pop("position", None)
            data.pop("total", None)
            return
    # Unclassified or crowded material can still use the photo and regular headline.
    data["treatment"] = "editorial"


def read(name):
    return (config.PLANNER_DIR / name).read_text(encoding="utf-8").strip()


def brief(style):
    if style == DAILY:
        return read("talking.md").split("Use the compact visual index")[0] + read("daily-cricket.md")
    if style == QUIZ:
        return read("talking.md").split("Use the compact visual index")[0] + read("quiz.md")
    text = read("talking.md") + "\n" + " · ".join(f"{k}={v[0]}" for k,v in LOOKS.items())
    if not style or style == CREATOR:
        text += "\n" + read("photo-direction.md")
    if style == "half-screen":
        return text + "\nThe designed explanation format is stage-design, overlay."
    if style == CREATOR:
        return text + "\n" + read("creator.md") + "\nKeep the creator live in a bottom card for SCENE. Speech uses the compact gold treatment unless caption_preset is none."
    return text + "\n" + read("auto.md")


def guidance(job, notes, current):
    if job.style in (QUIZ,DAILY):
        return ""
    transcript = " ".join(c.text for c in job.captions)
    existing = {s.data.get("look") for s in current.scenes if isinstance(s.data.get("look"), str)} if current else set()
    def hits(pattern, text):
        return len(re.findall(r"\b(?:" + pattern + r")\b", text, re.I))
    scores = {}
    for key, (_, alias, words) in LOOKS.items():
        explicit = key + "|" + alias
        score = 100 * bool(hits(explicit, notes)) + 50 * bool(hits(explicit, job.script))
        score += 20 * (key in existing) + 3 * bool(hits(alias, transcript))
        score += min(10, hits(words, transcript + " " + job.script + " " + notes))
        if score:
            scores[key] = score
    chosen = sorted(scores, key=scores.get, reverse=True)[:2]
    return "\n".join(read(f"looks/{key}.md") for key in chosen)


def placement(job, notes, proposed, current):
    """Keep revisions stable. Explicit common phrases win even if a model omits the field."""
    for text in (notes, "" if current else job.script):
        for side, pattern in (("top", "top|above|upper"), ("bottom", "bottom|below|lower")):
            opposite = "bottom|below|lower" if side=="top" else "top|above|upper"
            if re.search(rf"\b(?:(?:video|camera|presenter|speaker|face|me) (?:on |at |in |to )?(?:the )?(?:{pattern})|graphics? (?:on |at |in |to )?(?:the )?(?:{opposite}))\b", text, re.I):
                return side
    if current and re.search(r"\b(?:swap|flip|reverse)\b", notes, re.I) and not re.search(
            r"\b(?:teams?|sides?|columns?|photos?)\b", notes, re.I):
        return "bottom" if current.camera_position=="top" else "top"
    if current and current.camera_position and not re.search(
            r"\b(?:camera|presenter|video|graphics?|top|bottom|above|below|upper|lower|position)\b",notes,re.I):
        return current.camera_position
    return proposed or (current.camera_position if current else "") or "bottom"
