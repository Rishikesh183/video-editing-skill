from pathlib import Path

from PIL import Image

from hfpipe import halfscreen as hs
from hfpipe.models import Scene


def _photo(tmp_path: Path, name: str = "p.png", size=(600, 800)) -> Path:
    im = Image.new("RGB", size, (30, 90, 200))
    im.paste((220, 180, 140), (200, 120, 400, 380))
    path = tmp_path / name
    im.save(path)
    return path


def _cut(tmp_path: Path) -> Path:
    im = Image.new("RGBA", (300, 700), (0, 0, 0, 0))
    im.paste((40, 90, 200, 255), (60, 40, 240, 700))
    path = tmp_path / "cut.png"
    im.save(path)
    return path


def _kit(tmp_path, canvas=(1080, 1920), aspect=16 / 9, photos=True):
    lay = hs.layout(canvas, aspect)
    stills = {}

    def still(sid, path):
        stills[sid] = path
        return sid

    photo = _photo(tmp_path)
    cut = _cut(tmp_path)
    kit = hs.Kit(lay, hs.theme("night"), tmp_path / "stage", still,
                 (lambda slot: photo) if photos else (lambda slot: None), (lambda slot: cut) if photos else (lambda slot: None))
    return kit, stills


def test_portrait_is_flush_for_both_source_orientations(tmp_path):
    for aspect in (9 / 16, 16 / 9):
        lay = hs.layout((1080, 1920), aspect)
        assert not lay.circle and lay.window == (0, .5, 1, 1)
        assert 0 < lay.stage[1] < lay.stage[3] < lay.caption_y == .5
        for theme in ("pitch", "teal", "claret"):
            with Image.open(hs.stage_png(theme, lay, tmp_path)) as image:
                alpha = image.getchannel("A")
                assert alpha.crop((0,0,1080,960)).getextrema() == (255,255)
                assert alpha.crop((0,960,1080,1920)).getextrema() == (0,0)


def test_footage_fills_the_window_without_a_gap():
    for aspect, canvas in ((16 / 9, (1080, 1920)), (9 / 16, (1080, 1920)), (16 / 9, (1920, 1080))):
        lay = hs.layout(canvas, aspect)
        g = hs.face_geometry((0.45, 0.2, 0.55, 0.4), aspect, lay)
        c = canvas[0] / canvas[1]
        cover = abs(aspect - c) / c < 0.1
        wide = aspect > c
        fw, fh = ((aspect / c, 1.0) if wide else (1.0, c / aspect)) if cover else ((1.0, c / aspect) if wide else (aspect / c, 1.0))
        vx0, vx1 = g["x"] - fw * g["scale"] / 2, g["x"] + fw * g["scale"] / 2
        vy0, vy1 = g["y"] - fh * g["scale"] / 2, g["y"] + fh * g["scale"] / 2
        x0, y0, x1, y1 = lay.window
        assert vx0 <= x0 + 1e-3 and vx1 >= x1 - 1e-3 and vy0 <= y0 + 1e-3 and vy1 >= y1 - 1e-3


def test_stage_png_has_a_transparent_window_and_an_opaque_stage(tmp_path):
    lay = hs.layout((540, 960), 16 / 9)
    im = Image.open(hs.stage_png("pitch", lay, tmp_path)).convert("RGBA")
    w, h = im.size
    cx, cy = round((lay.window[0] + lay.window[2]) / 2 * w), round((lay.window[1] + lay.window[3]) / 2 * h)
    assert im.getpixel((cx, cy))[3] == 0
    r, g, b, a = im.getpixel((w // 2, round(h * 0.45)))
    assert a == 255 and g > r and g > b  # the green stage


def test_every_stage_moment_stays_inside_the_stage_and_the_layer_budget(tmp_path):
    kit, _ = _kit(tmp_path)
    data = {
        "stage-title": {"title": "Usman Khawaja", "sub": "Australia · Test opener", "photo": "khawaja", "stamp": "Retired",
                        "pill": "The real innings?"},
        "stage-photos": {"label": "Punished", "value": "3", "cards": [
            {"photo": "smith", "name": "Steve Smith", "tag": "12-month ban", "at": 12.0},
            {"photo": "bancroft", "name": "Cameron Bancroft", "tag": "9-month ban", "at": 12.6},
            {"photo": "warner", "name": "David Warner", "at": 13.1}]},
        "stage-number": {"label": "Runs", "value": "4.8", "suffix": " CR", "sub": "A powerplay option", "photo": "x", "pill": "Good deal?"},
        "stage-list": {"title": "Timing of the reveal", "rows": [{"text": "Retirement", "tag": "Done", "at": 11},
                                                                  {"text": "South Africa tour", "tag": "Over", "at": 12},
                                                                  {"text": "Book release", "tag": "In 2 days", "at": 13}]},
        "stage-quote": {"kicker": "Sydney Morning Herald report", "title": "Book extract", "source": "Sabr · Usman Khawaja",
                        "quote": "We all did this together", "quote_at": 12.0, "photo": "khawaja"},
        "stage-text": {"kicker": "Where was", "text": "Where was the truth?", "highlight": "Same team", "photo": "x", "pill": "Same team"},
    }
    y0, y1 = kit.lay.stage[1], kit.lay.stage[3]
    for template, d in data.items():
        images, titles, cues = hs.build(template, "s1", d, 10_000_000, 16_000_000, kit)
        assert images or titles, template
        assert len(images) + len(titles) <= 6, template  # + stage + caption stays within the app's 8 layers
        for t in titles:
            assert y0 - 0.01 <= t["y"] <= y1 + 0.01, (template, t["id"], t["y"])
            assert 10_000_000 <= t["startUs"] < t["endUs"] <= 16_000_000
            assert t["font"] in ("anton", "poppins")
        for i in images:
            assert 10_000_000 <= i["startUs"] < i["endUs"] <= 16_000_000
            assert i["id"].startswith("sg-")


def test_photo_cards_land_on_their_words(tmp_path):
    kit, _ = _kit(tmp_path)
    d = {"cards": [{"photo": "a", "name": "Steve Smith", "at": 12.0}, {"photo": "b", "name": "David Warner", "at": 13.5}]}
    images, _, _ = hs.build("stage-photos", "s1", d, 10_000_000, 16_000_000, kit)
    cards = [i for i in images if i["id"].startswith("sg-card-")]
    assert [c["startUs"] for c in cards] == [12_000_000, 13_500_000]
    assert cards[0]["x"] < cards[1]["x"]


def test_anton_headlines_are_one_title_per_line(tmp_path):
    kit, _ = _kit(tmp_path)
    _, titles, _ = hs.build("stage-text", "s1", {"text": "Was it really all about the money in the end?"},
                            10_000_000, 16_000_000, kit)
    lines = [t for t in titles if t["id"].startswith("sg-tx")]
    assert len(lines) == 2 and lines[0]["y"] < lines[1]["y"]


def test_missing_photos_leave_out_the_picture_not_the_moment(tmp_path):
    kit, _ = _kit(tmp_path, photos=False)
    images, titles, _ = hs.build("stage-title", "s1", {"title": "Usman Khawaja", "photo": "missing"},
                                 0, 4_000_000, kit)
    assert not images and len(titles) == 2


def test_stage_moments_run_back_to_back():
    s = [Scene(id="a", start=0, end=3, mode="overlay", template="stage-title", data={}),
         Scene(id="b", start=4.5, end=9, mode="overlay", template="stage-list", data={}),
         Scene(id="c", start=8, end=12, mode="overlay", template="stage-text", data={})]
    out = {x.id: x for x in hs.hold_until_next(s)}
    assert out["a"].end == 4.5 and out["b"].end == 8 and out["c"].end == 12


def test_times_take_bare_numbers():
    from hfpipe.board import _times

    s = 1_000_000
    assert _times({"stamp_at": 9}, "stamp_at", 8 * s, 12 * s, 1, 8 * s) == [9 * s]
    assert _times({"x": [9, "10"]}, "x", 8 * s, 12 * s, 2, 8 * s) == [9 * s, 10 * s]
    assert _times({"x": [{"at": 9}]}, "x", 8 * s, 12 * s, 1, 8 * s) == [9 * s]


def test_qa_moments_become_stage_titles():
    from hfpipe import halfscreen
    from hfpipe.models import Scene

    qa = Scene(id="q", start=30, end=35, mode="overlay", template="qa-choice",
               data={"player": "Jitesh Sharma", "photo": "jitesh_sharma_cutout", "tag": "11 CR",
                     "options": ["Retain", "Release"], "verdict": "Retain", "verdict_at": 33.75})
    out = halfscreen.adapt(qa)
    assert out.template == "stage-title" and out.mode == "overlay"
    assert out.data == {"title": "Jitesh Sharma", "photo": "jitesh_sharma_cutout", "sub": "Retain or Release?",
                        "pill": "11 CR", "stamp": "Retain", "stamp_at": 33.75}
    title = Scene(id="t", start=0, end=3, mode="overlay", template="qa-title",
                  data={"lines": ["RCB", "RETAIN OR RELEASE", "AUCTION CALLS"], "highlight": 1})
    assert halfscreen.adapt(title).data == {"title": "RCB", "highlight": "RETAIN OR RELEASE", "sub": "AUCTION CALLS"}
    other = Scene(id="o", start=0, end=3, mode="overlay", template="stage-number", data={"value": "10"})
    assert halfscreen.adapt(other) is other


def test_stage_is_never_left_empty():
    from hfpipe import halfscreen
    from hfpipe.native import Moment

    def m(a, b):
        x = Moment()
        x.titles = [{"id": f"t{a}", "startUs": a, "endUs": b}, {"id": f"late{a}", "startUs": a + 500, "endUs": b}]
        return x

    s = 1_000_000
    first, second, third = m(2 * s, 5 * s), m(11 * s, 14 * s), m(20 * s, 22 * s)
    halfscreen.fill_stage([second, first, third], 30 * s, taken=[(16 * s, 19 * s)])
    assert first.titles[0]["startUs"] == 0 and first.titles[1]["startUs"] == 2 * s + 500  # timed parts keep their beat
    assert first.titles[0]["endUs"] == 11 * s  # a 6 s gap is held, not left bare
    assert second.titles[0]["endUs"] == 16 * s  # stops where a rendered explainer takes the stage
    assert third.titles[0]["endUs"] == 30 * s  # the last one runs to the end


def test_card_without_photo_is_a_name_tile(tmp_path):
    from PIL import Image

    from hfpipe import halfscreen

    png = halfscreen.card_png(None, "Mohit", "Sharma", "Hero", halfscreen.theme("navy"), 200, tmp_path)
    with Image.open(png) as im:
        assert im.width >= 200 and im.height > 250
        assert im.getpixel((im.width // 2, im.height // 3))[3] == 255  # a drawn tile, not a hole


def test_text_only_moment_sits_in_the_middle_of_the_stage(tmp_path):
    from hfpipe import halfscreen

    lay = halfscreen.layout((1080, 1920), 16 / 9)
    kit = halfscreen.Kit(lay, halfscreen.theme("navy"), tmp_path, lambda name, path: name, lambda slot: None,
                         lambda slot: None)
    images, titles, _ = halfscreen.build("stage-text", "x", {"kicker": "Fact", "text": "Juniors play", "highlight": "Close games",
                                                             "photo": "never_sent"}, 0, 4_000_000, kit)
    assert not images
    x0, y0, x1, y1 = lay.stage
    ys = [t["y"] for t in titles]
    middle = (min(ys) + max(ys)) / 2
    assert abs(middle - (y0 + y1) / 2) < 0.06  # centred, not stuck at the top with an empty half below
    assert max(t["size"] for t in titles) > 52  # bigger type than the 52 used beside a photo


def test_caption_and_paper_ink_have_explicit_android_decoration(tmp_path):
    kit, _ = _kit(tmp_path)
    caption = hs.caption_style(kit.lay)
    assert caption["decoration"]["backgroundOpacity"] >= .9
    assert caption["decoration"]["strokeWidth"] == 0 and caption["decoration"]["shadow"] == "none"
    data = dict(look="paper",title="The Pathirana catch",cards=[
        dict(name="Frontline pacers",value="Already two",at=1.8),
        dict(name="If fully fit",value="Very good pick",at=6.8)])
    _, titles, _ = hs.build("stage-design","paper",data,0,8_000_000,kit)
    assert len(titles)==5
    assert all(t["decoration"]["shadow"]=="none" and t["decoration"]["strokeWidth"]==0 for t in titles)
    assert titles[2]["startUs"]==1_800_000 and titles[4]["startUs"]==6_800_000


def test_photo_has_reserved_space_even_with_extra_copy(tmp_path):
    kit, files = _kit(tmp_path)
    for position in ("top","bottom"):
        kit.lay = hs.layout((1080,1920),.9,position)
        for size in [(600,900),(1100,580)]:
            photo = _photo(tmp_path,size=size)
            for template, data in [
                ("stage-number",dict(label="Pathirana",value="28",suffix=" CR",sub="Best pick")),
                ("stage-text",dict(kicker="MI",text="All bought at",highlight="Base price"))]:
                images,titles,_ = hs.build(template,"shot",{**data,"photo":"player"},0,4_000_000,kit)
                hs.sequence_titles(titles,kit.lay)
                assert len(images)==1 and images[0]["id"]=="sg-ph-shot"
                shot=images[0]
                height=hs._height(files[shot["sourceId"]],shot["width"],kit.lay.canvas)
                assert kit.lay.stage[1]-.001 <= shot["y"]-height/2 < shot["y"]+height/2 <= kit.lay.stage[3]+.001
                for title in titles:
                    assert 0<=title["startUs"]<title["endUs"]<=4_000_000
                    assert (title["x"]-title["wrapWidth"]/2 >= shot["x"]+shot["width"]/2 or
                            title["y"]-.6*title["size"]/720 >= shot["y"]+height/2)
                if template=="stage-text":
                    assert titles[2]["startUs"]>=titles[1]["startUs"]


def test_paper_photo_follows_its_own_row_without_an_extra_layer(tmp_path):
    kit,files=_kit(tmp_path)
    data=dict(look="paper",title="Selection",cards=[
        dict(name="First",value="42",at=1),dict(name="Second",value="55",at=4,photo="second")])
    images,titles,_=hs.build("stage-design","report",data,0,6_000_000,kit)
    assert len(images)==2 and images[0]["endUs"]==images[1]["startUs"]==3_300_000
    for i,image in enumerate(images):
        with Image.open(files[image["sourceId"]]) as page:
            pixel=page.getpixel((round(page.width*.8),round(page.height*.755)))
            # The test portrait has a tan centre and a blue outer field.
            assert (pixel in {(220,180,140),(30,90,200)}) == bool(i)
    assert titles[-1]["wrapWidth"]<titles[1]["wrapWidth"]
    kit.photo_file=lambda slot:None
    _,absent,_=hs.build("stage-design","report",data,0,6_000_000,kit)
    assert absent[-1]["wrapWidth"]==titles[1]["wrapWidth"]


def test_paper_can_continue_a_named_action_shot_once():
    price=Scene(id="price",start=0,end=4,mode="overlay",template="stage-number",
                data=dict(label="Pathirana · MI",photo="pathirana_action"))
    panel=Scene(id="paper",start=4,end=10,mode="overlay",template="stage-design",
                data=dict(title="The Pathirana catch",look="paper",cards=[dict(name="Fit")]))
    assert hs.hold_until_next([price,panel])[1].data["photo"]=="pathirana_action"
    assert "photo" not in panel.data
    again=price.model_copy(update={"id":"later","start":10,"end":14})
    assert "photo" not in hs.hold_until_next([price,panel,again])[1].data
    panel.data["title"]="Another player"
    assert "photo" not in hs.hold_until_next([price,panel])[1].data
