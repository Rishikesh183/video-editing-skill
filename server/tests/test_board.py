from pathlib import Path

from PIL import Image

from hfpipe import board, native
from hfpipe.models import Scene


def _fit(portrait):
    return lambda text, size, span: native._fit_size(text, portrait, size, lines=1, font=native.DISPLAY, span=span)


def _cutout(tmp_path: Path) -> Path:
    im = Image.new("RGBA", (300, 700), (0, 0, 0, 0))
    im.paste((40, 90, 200, 255), (60, 40, 240, 700))
    path = tmp_path / "cut.png"
    im.save(path)
    return path


def _build(tmp_path, data, canvas=(1080, 1920), cutout=None, length=6_000_000):
    stills = {}

    def still(sid, path):
        stills[sid] = path
        return sid

    out = board.build("s1", data, 10_000_000, length, canvas, tmp_path, still, cutout, _fit(canvas[1] > canvas[0]))
    return (*out, stills)


def test_board_stacks_title_player_and_lines_in_order(tmp_path):
    data = {"banner": "Team India ratings", "title": "Opener", "name": "Sanju Samson", "photo_at": 10.6,
            "lines": [{"text": "1st T20 - good", "at": 12.0}, {"text": "Rating - 3/10", "at": 13.5, "hot": True}]}
    main, images, titles, cues, stills = _build(tmp_path, data, cutout=_cutout(tmp_path))
    assert main["id"] == "bd-s1" and main["outUs"] == 6_000_000 and main["muted"]
    head = next(t for t in titles if t["id"] == "bt-s1")
    lines = [t for t in titles if t["id"].startswith("bl-")]
    plate = next(i for i in images if i["id"] == "bp-s1")
    assert head["y"] < plate["y"] < lines[0]["y"] < lines[1]["y"] < 0.78  # above the Shorts buttons
    assert plate["startUs"] == 10_600_000
    assert [t["startUs"] for t in lines] == [12_000_000, 13_500_000]
    assert lines[1]["color"] == board.HOT and lines[0]["color"] == board.INK
    assert len({t["size"] for t in lines}) == 1  # one size for every line
    assert all(t["font"] == "anton" for t in titles)
    assert all(t["endUs"] == 16_000_000 for t in titles)


def test_lines_without_times_spread_after_the_player(tmp_path):
    data = {"title": "T20 WC 2009", "lines": ["Match - 5", "Six - 9"]}
    _, images, titles, _, _ = _build(tmp_path, data, cutout=None)
    assert not images  # no photo and no name: no plate
    starts = [t["startUs"] for t in titles if t["id"].startswith("bl-")]
    assert starts == sorted(starts) and starts[0] > 10_300_000 and starts[-1] <= 16_000_000 - 700_000


def test_out_of_scene_times_are_ignored(tmp_path):
    data = {"title": "Captain", "name": "Shreyas Iyer", "lines": [{"text": "Rating - 4/10", "at": 99.0}]}
    _, images, titles, _, _ = _build(tmp_path, data)
    line = next(t for t in titles if t["id"] == "bl-s1-0")
    assert images[0]["startUs"] < line["startUs"] <= 16_000_000 - 700_000


def test_boards_share_one_page_per_banner(tmp_path):
    a = _build(tmp_path, {"banner": "Sixes king", "title": "2007"})
    b = _build(tmp_path, {"banner": "SIXES KING", "title": "2009"})
    assert a[0]["sourceId"] == b[0]["sourceId"]
    page = Image.open(a[4][a[0]["sourceId"]])
    assert page.size == (1080, 1920)
    r, g, bl = page.convert("RGB").getpixel((540, round(1920 * (board.banner_top(True) + 0.004))))
    assert r > 230 and g > 220 and bl < 60  # the yellow banner


def test_landscape_puts_the_player_left_and_lines_right(tmp_path):
    data = {"title": "Opener", "name": "Sanju Samson", "lines": ["Rating - 3/10"]}
    _, images, titles, _, _ = _build(tmp_path, data, canvas=(1920, 1080), cutout=_cutout(tmp_path))
    line = next(t for t in titles if t["id"] == "bl-s1-0")
    assert images[0]["x"] < 0.5 < line["x"]


def test_native_build_uses_the_slot_as_the_name(tmp_path):
    scene = Scene(id="b1", start=1, end=6, mode="fullframe", template="stat-board",
                  data={"banner": "Ratings", "title": "Opener", "photo": "sanju_samson", "lines": ["Rating - 3/10"]})
    media = native.Media(photo=lambda s: None, decor=lambda n: None, still=lambda sid, p: sid,
                         face=lambda a, b: None, canvas=(1080, 1920), workdir=tmp_path)
    m, problem = native.build(scene, 1_000_000, 5_000_000, True, 9 / 16, 0, media)
    assert not problem and m.main["id"] == "bd-b1"
    assert any(i["id"] == "bp-b1" for i in m.images)  # the name pill even without a cut-out
    assert "stat-board" in native.TEXT_MOMENTS and "stat-board" in native.NATIVE_FULLFRAME


def test_captions_never_run_to_a_third_line():
    from hfpipe import export

    style = export.caption_style(True)
    chunks = export._caption_chunks("SO LETS START WITH THE OPENERS FIRST CAME SANJU SAMSON", 0, 4_000_000, 4,
                                    lambda w: native._lines(" ".join(w), style["size"], True, font=export.CAPTION_FONT,
                                                            span=style["wrapWidth"] - 0.04) <= 2)
    assert all(native._lines(t, style["size"], True, font=export.CAPTION_FONT, span=0.76) <= 2 for t, _, _ in chunks)
    assert " ".join(t for t, _, _ in chunks) == "SO LETS START WITH THE OPENERS FIRST CAME SANJU SAMSON"
    assert chunks[-1][2] == 4_000_000


def test_a_time_said_just_before_the_board_is_clamped_not_dropped(tmp_path):
    data = {"title": "Opener", "name": "Sanju", "photo_at": 9.9, "lines": [{"text": "Rating - 3/10", "at": 10.1}]}
    _, images, titles, _, _ = _build(tmp_path, data)
    assert images[0]["startUs"] == 10_300_000
    assert next(t for t in titles if t["id"] == "bl-s1-0")["startUs"] == 10_800_000


def test_board_gaps_close_but_other_scenes_stay():
    from hfpipe.models import Plan
    from hfpipe.plan import close_board_gaps

    s = [Scene(id="a", start=2, end=6.7, mode="fullframe", template="stat-board", data={}),
         Scene(id="b", start=8, end=17, mode="fullframe", template="stat-board", data={}),
         Scene(id="c", start=30, end=34, mode="fullframe", template="stat-board", data={})]
    out = {x.id: x for x in close_board_gaps(Plan(story="", scenes=s)).scenes}
    assert out["a"].end == 8 and out["b"].end == 17
