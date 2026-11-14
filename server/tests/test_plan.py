from hfpipe.models import AssetSlot, Plan, Scene
from hfpipe.plan import normalize, slug
from hfpipe.srt import parse_srt, to_srt


def scene(id, start, end, mode="fullframe", **kw):
    return Scene(id=id, start=start, end=end, mode=mode, template="innings-compare", **kw)


def test_parse_srt_round_trip():
    text = "1\n00:00:00,000 --> 00:00:01,269\nNAMAN DHIR WHAT A MAN\n\n2\n00:01:00,000 --> 00:01:00,442\nHE HAS\nFULL PRESSURE\n"
    cues = parse_srt(text)
    assert [(c.start, c.end, c.text) for c in cues] == [(0.0, 1.269, "NAMAN DHIR WHAT A MAN"), (60.0, 60.442, "HE HAS FULL PRESSURE")]
    assert parse_srt(to_srt(cues)) == cues


def test_overlaps_trimmed_and_short_scenes_dropped():
    plan = Plan(scenes=[scene("a", 2, 6), scene("b", 5, 9), scene("c", 8.5, 9.2), scene("d", 20, 20.5)])
    out = normalize(plan, 30)
    assert [(s.id, s.start, s.end) for s in out.scenes] == [("a", 2, 6), ("b", 6, 9)]


def test_face_slivers_absorbed_and_edges_snapped():
    plan = Plan(scenes=[scene("a", 0.3, 5), scene("b", 5.4, 9), scene("c", 9.9, 29.7)])
    out = normalize(plan, 30)
    assert [(s.start, s.end) for s in out.scenes] == [(0.0, 5.4), (5.4, 9.0), (9.9, 30.0)]


def test_edges_land_on_30fps_frames():
    out = normalize(Plan(scenes=[scene("a", 1.2689, 5.0123)]), 30)
    s = out.scenes[0]
    assert abs(s.start * 30 - round(s.start * 30)) < 1e-3
    assert abs(s.end * 30 - round(s.end * 30)) < 1e-3


def test_overlays_may_overlap_fullframe_and_slots_are_slugged():
    plan = Plan(
        scenes=[scene("a", 2, 6), scene("o", 4, 8, mode="overlay", data={"photo": "Sanju Samson"})],
        assets_needed=[AssetSlot(slot="Sanju Samson", description="photo")],
    )
    out = normalize(plan, 30)
    assert [s.id for s in out.scenes] == ["a", "o"]
    assert out.scenes[1].data["photo"] == "sanju_samson"
    assert out.assets_needed[0].slot == "sanju_samson"
    assert slug("Bhuvneshwar  Kumar!") == "bhuvneshwar_kumar"


def test_visuals_move_onto_the_spoken_mention():
    from hfpipe.models import Cue
    from hfpipe.plan import align_to_mentions

    plan = Plan(scenes=[
        Scene(id="a", start=12.2, end=17.0, mode="fullframe", template="photo-frames", data={"photos": ["matt_renshaw"]}),
        Scene(id="b", start=17.6, end=19.8, mode="overlay", template="player-cutout", data={"players": ["temba_bavuma"]}),
    ])
    captions = [Cue(start=14.0, end=15.9, text="AUSTRALIA SAVED MATT RENSHAW"),
                Cue(start=17.0, end=18.6, text="SOUTH AFRICA SAVED TEMBA BAHOMA")]  # misspelt by translation
    out = {s.id: s for s in align_to_mentions(plan, captions).scenes}
    assert out["a"].start == 14.0 and out["b"].start == 17.0
    assert out["a"].end <= out["b"].start  # the overlay is not swallowed


def test_a_visual_never_slides_back_into_the_hook_before_it():
    """Trial 2026-11-08: the planner put a hook headline at 0-3.3 and the photo at 3.3-7; aligning the photo to the
    first "INDIA" (1.7 s) swallowed the hook and the exporter dropped it."""
    from hfpipe.models import Cue
    from hfpipe.plan import align_to_mentions

    plan = Plan(scenes=[
        Scene(id="hook", start=0.0, end=3.333, mode="overlay", template="headline", data={"text": "INDIA BEAT NZ"}),
        Scene(id="win", start=3.333, end=7.0, mode="fullframe", template="photo-behind", data={"photo": "india_series_win"}),
        Scene(id="promise", start=7.0, end=10.0, mode="overlay", template="headline", data={"text": "RATING"}),
        Scene(id="claim", start=10.0, end=13.0, mode="fullframe", template="kinetic-statement",
              data={"text": "impact", "photo": "india_series_win"}),
    ])
    captions = [Cue(start=0.0, end=1.7, text="SO HELLO GUYS FINALLY TEAM"), Cue(start=1.7, end=3.3, text="INDIA WON THE T20 SERIES"),
                Cue(start=8.4, end=10.0, text="TEAM INDIAN PLAYERS PERFORMANCE")]
    out = {s.id: s for s in align_to_mentions(plan, captions).scenes}
    assert out["hook"].end <= out["win"].start and out["win"].start >= 3.3
    assert out["promise"].end <= out["claim"].start
    for over in ("hook", "promise"):
        for full in ("win", "claim"):
            o, f = out[over], out[full]
            assert o.end <= f.start or f.end <= o.start, (over, full)


def _photo_scene(id, start, template, **data):
    return Scene(id=id, start=start, end=start + 3, mode="overlay", template=template, data=data)


def test_no_photo_shows_more_than_twice():
    plan = Plan(scenes=[_photo_scene(f"s{i}", i * 4, "stage-number", photo="Virat Kohli") for i in range(5)],
                assets_needed=[AssetSlot(slot="virat_kohli", description="Virat Kohli batting; waist-up")])
    out = normalize(plan, 30)
    assert [s.data["photo"] for s in out.scenes] == ["virat_kohli", "virat_kohli", "virat_kohli_alt2",
                                                     "virat_kohli_alt2", "virat_kohli_alt3"]
    asks = {a.slot: a for a in out.assets_needed}
    assert set(asks) == {"virat_kohli", "virat_kohli_alt2", "virat_kohli_alt3"}
    assert "DIFFERENT" in asks["virat_kohli_alt2"].description and "waist-up" in asks["virat_kohli_alt2"].description
    assert normalize(out, 30).scenes == out.scenes  # editing a scene later keeps the same slots


def test_cutouts_are_their_own_request():
    plan = Plan(scenes=[_photo_scene("a", 0, "stage-title", photo="rohit_sharma"),
                        _photo_scene("b", 4, "stage-number", photo="rohit_sharma"),
                        _photo_scene("c", 8, "player-cutout", players=["rohit_sharma", "Shubman Gill"])],
                assets_needed=[AssetSlot(slot="rohit_sharma", description="Rohit Sharma; waist-up")])
    out = normalize(plan, 30)
    assert out.scenes[0].data["photo"] == "rohit_sharma_cutout"
    assert out.scenes[1].data["photo"] == "rohit_sharma"
    assert out.scenes[2].data["players"] == ["rohit_sharma_cutout", "shubman_gill_cutout"]
    asks = {a.slot: a for a in out.assets_needed}
    assert asks["rohit_sharma_cutout"].cutout and asks["rohit_sharma_cutout"].description.startswith("CUT-OUT")
    assert not asks["rohit_sharma"].cutout
    assert asks["shubman_gill_cutout"].cutout


def test_missing_cutout_or_second_photo_borrows_the_plain_one(tmp_path, monkeypatch):
    from PIL import Image

    from hfpipe import config, render
    from hfpipe.models import Job

    (tmp_path / "job" / "assets").mkdir(parents=True)
    Image.new("RGB", (40, 60), "red").save(tmp_path / "job" / "assets" / "rohit_sharma.png")
    job = Job.model_construct(id="nojob", plan=None)
    monkeypatch.setattr(render, "job_dir", lambda _id: tmp_path / "job")
    assert render.photo_file(job, "rohit_sharma_cutout_alt2") == tmp_path / "job" / "assets" / "rohit_sharma.png"
    assert render.photo_file(job, "rohit_sharma_cutout", fallback=False) is None


def test_a_ready_cutout_is_not_cut_again(tmp_path):
    from PIL import Image

    from hfpipe import render

    cut = Image.new("RGBA", (100, 160), (0, 0, 0, 0))
    cut.paste((200, 50, 50, 255), (30, 20, 70, 160))
    cut.save(tmp_path / "cut.png")
    Image.new("RGB", (100, 160), "white").save(tmp_path / "photo.png")
    assert render.already_cut(tmp_path / "cut.png")
    assert render.cutout_file(tmp_path / "cut.png") == tmp_path / "cut.png"
    assert not render.already_cut(tmp_path / "photo.png")
