import json
import zipfile

import pytest

from conftest import make_png, make_video
from hfpipe import config, export, native, store
from hfpipe.media import probe
from hfpipe.models import AssetSlot, Cue, Job, Plan, RenderResult, Scene

needs_validator = pytest.mark.skipif(not config.VALIDATOR.exists(), reason="validator not built")


def test_still_budget_and_reserved_stage():
    layers = [{"id": f"photo-{i}", "sourceId": "pic"} for i in range(64)]
    warnings = []
    sources = [{"id": "pic", "mime": "image/png"}]
    assert export._fit_overlays(layers, sources, 0, warnings) == layers
    assert export._fit_overlays(layers[:63], sources, 1, warnings) == layers[:63]
    assert not warnings
    layers[0]["id"] = "sg-dim-0"
    assert export._fit_overlays(layers, sources, 1, warnings) == layers[1:]
    assert "dropped 1 " in warnings[0]


def test_extra_slots_keep_video_and_concurrent_limits():
    videos = [{"id": f"vid-{i}", "sourceId": "vid"} for i in range(33)]
    stills = [{"id": f"photo-{i}", "sourceId": "pic"} for i in range(32)]
    sources = [{"id": "pic", "mime": "image/png"}, {"id": "vid", "mime": "video/mp4"}]
    warnings = []
    assert export._fit_overlays(videos + stills, sources, 0, warnings) == videos[:32] + stills
    assert "video overlays: dropped 1 " in warnings[0]
    caption = {"startUs": 0, "endUs": 1}
    assert export._fit_captions([caption], [(0, 1)] * 7) == [caption]
    assert not export._fit_captions([caption], [(0, 1)] * 8)


def _job_with_renders() -> Job:
    job_id = "exp1"
    jdir = store.job_dir(job_id)
    make_video(jdir / "source.mp4", 12, 478, 850)
    renders = []
    for ratio, (w, h), orient in (("9:16", (1080, 1920), "portrait"), ("16:9", (1920, 1080), "landscape")):
        for sid, secs in (("intro", 3), ("stats", 4)):
            rel = f"renders/{sid}-{orient}.mp4"
            make_video(jdir / rel, secs, w // 4, h // 4, audio=False)
            renders.append(RenderResult(scene_id=sid, ratio=ratio, file=rel, status="ok"))
    make_png(jdir / "assets" / "sanju_samson.png")
    plan = Plan(
        scenes=[
            Scene(id="intro", start=0, end=3, mode="fullframe", template="innings-compare"),
            Scene(id="stats", start=5, end=9, mode="fullframe", template="innings-compare"),
            Scene(id="potm", start=9.5, end=11.5, mode="overlay", template="photo-overlay",
                  data={"photo": "sanju_samson", "caption": "Sanju Samson"}),
            Scene(id="off", start=10, end=11, mode="fullframe", template="innings-compare", approved=False),
        ],
        assets_needed=[AssetSlot(slot="sanju_samson", description="photo", file="assets/sanju_samson.png")],
    )
    captions = [Cue(start=0, end=2, text="NAMAN DHIR"), Cue(start=2, end=4.5, text="15 BALLS 42 RUNS"), Cue(start=30, end=31, text="past the end")]
    job = Job(id=job_id, video=probe(jdir / "source.mp4"), plan=plan, renders=renders, captions=captions)
    return store.save(job)


def test_timeline_keeps_voice_in_sync():
    job = _job_with_renders()
    project, sources, files, warnings = export.build(job, "9:16")
    clips = project["clips"]
    assert [c["id"] for c in clips] == ["gfx-intro", "face-1", "gfx-stats", "face-3"]
    # Face clips read the source at the same time they occupy on the timeline.
    t = 0
    for c in clips:
        if c["sourceId"] == export.VIDEO_ID:
            assert c["inUs"] == t
        t += c["outUs"] - c["inUs"]
    assert t == job.video.duration_us
    assert project["music"][0] == {"id": "voice", "sourceId": "video-src", "inUs": 0, "startUs": 0, "endUs": t, "volume": 1.0}
    assert [m["sourceId"] for m in project["music"][1:]] == ["sfx-shutter"]  # one sound for the photo, no rushing air
    assert all(c["muted"] for c in clips if c["sourceId"] == "video-src")
    assert clips[0]["transition"]["rightId"] == "face-1" and clips[0]["transition"]["preset"].startswith("whip_")
    assert clips[1]["transition"]["preset"] == "zoom_punch"
    # Every whip runs the same way (no ping-pong), and the film keeps to three join types.
    presets = {c["transition"]["preset"] for c in clips if "transition" in c}
    assert {p for p in presets if p.startswith("whip_")} <= {"whip_left"}
    assert presets <= {"whip_left", "zoom_punch", "flash_zoom"}
    assert project["images"][0]["sourceId"] == "photo-sanju_samson"
    assert project["titles"][0]["text"] == "Sanju Samson"
    captions = [t for t in project["titles"] if t.get("captionGroupId") == "ai-captions"]
    assert [c["text"] for c in captions] == ["NAMAN DHIR", "15 BALLS 42 RUNS"]
    assert captions[1]["startUs"] == 2_000_000 and captions[1]["endUs"] == 4_500_000
    assert project["output"]["cover"] is True
    assert {s["id"] for s in sources} == {"video-src", "gfx-intro", "gfx-stats", "photo-sanju_samson", "sfx-shutter"}
    assert set(files) == {s["path"] for s in sources}
    assert warnings == []


def test_landscape_from_portrait_source_letterboxes():
    project, *_ = export.build(_job_with_renders(), "16:9")
    assert project["output"] == {"width": 1920, "height": 1080, "fps": 30, "cover": False, "ratio": "16:9", "background": "#000000"}


@needs_validator
@pytest.mark.parametrize("ratio", ["9:16", "16:9"])
def test_bundle_passes_app_validator(ratio):
    job = _job_with_renders()
    rel, _ = export.export_bundle(job, ratio)
    with zipfile.ZipFile(store.job_dir(job.id) / rel) as z:
        names = set(z.namelist())
        manifest = json.loads(z.read("manifest.json"))
    assert {"manifest.json", "project.json", "sources.json"} <= names
    assert {m["path"] for m in manifest["media"]} <= names


@needs_validator
def test_validator_rejects_bad_project(tmp_path):
    (tmp_path / "p.json").write_text('{"format":"cutagent-native","version":14,"clips":[],"extra":1}')
    (tmp_path / "s.json").write_text("[]")
    verdict = export.validate(tmp_path / "p.json", tmp_path / "s.json")
    assert verdict["ok"] is False and "extra" in verdict["error"]


def test_photo_behind_puts_the_creator_in_a_ringed_circle():
    job = _job_with_renders()
    job.plan.scenes.append(Scene(id="pb", start=9.5, end=12, mode="fullframe", template="photo-behind",
                                 data={"photo": "sanju_samson", "caption": "Sanju"}))
    job.plan.scenes = [s for s in job.plan.scenes if s.id != "potm"]
    project, sources, _, warnings = export.build(store.save(job), "9:16")
    assert [c["id"] for c in project["clips"]] == ["gfx-intro", "face-1", "gfx-stats", "face-3", "pip-pb"]
    pip = project["clips"][-1]
    # The creator's own video, same source time as the voice, shrunk onto the circle: one video stream in preview.
    assert pip["sourceId"] == export.VIDEO_ID and pip["inUs"] == 9_500_000 and pip["outUs"] == 12_000_000 and pip["muted"]
    g = pip["geometry"]
    assert 0.1 <= g["scale"] < 1 and 0 <= g["x"] <= 1 and 0 <= g["y"] <= 1
    window = next(i for i in project["images"] if i["id"] == "ph-pb")
    m = window["mask"]
    assert window["sourceId"] == "photo-sanju_samson" and window["width"] == 1.0
    assert m["shape"] == "circle" and m["invert"] and m["stroke"] > 0 and m["strokeColor"] == native.RED
    # The video fills the whole circle (no black inside the ring).
    w, h = 1080, 1920
    rx, ry = m["size"] * w / 2 / w, m["size"] * w / 2 / h
    half = g["scale"] / 2
    assert g["x"] - half <= m["x"] - rx and g["x"] + half >= m["x"] + rx
    assert g["y"] - half <= m["y"] - ry and g["y"] + half >= m["y"] + ry
    assert all(i["sourceId"] != export.VIDEO_ID for i in project["images"])  # no second video stream
    # Text keeps out of the circle.
    circle = (m["x"] - rx, m["y"] - ry, m["x"] + rx, m["y"] + ry)
    for t in project["titles"]:
        if t["startUs"] < window["endUs"] and window["startUs"] < t["endUs"]:
            assert not export._hits(export._title_box(t, (w, h)), circle), t["id"]


def test_porthole_centres_the_face_and_fills_the_circle():
    for portrait, canvas in ((True, (1080, 1920)), (False, (1920, 1080))):
        aspect = canvas[0] / canvas[1]
        face = (0.3, 0.2, 0.5, 0.4) if portrait else (0.55, 0.15, 0.68, 0.45)
        g, m = native.porthole(face, portrait, aspect, canvas)
        cx_face = g["x"] + ((face[0] + face[2]) / 2 - 0.5) * g["scale"]
        assert abs(cx_face - m["x"]) < 0.02  # face centred horizontally in the circle
        cy_face = g["y"] + ((face[1] + face[3]) / 2 - 0.5) * g["scale"]
        assert cy_face < m["y"]  # a little above the centre: room for shoulders
        g2, _ = native.porthole(None, portrait, aspect, canvas)  # no face found: still a valid framing
        assert 0.1 <= g2["scale"] <= 4
        # The circle takes the top corner away from the photo's subject.
        assert native._circle_side((0.6, 0.1, 0.9, 0.4), portrait, canvas) is True
        assert native._circle_side((0.1, 0.1, 0.4, 0.4), portrait, canvas) is False
        assert native._circle_side(None, portrait, canvas) is False
        _, left = native.porthole(face, portrait, aspect, canvas, left=True)
        assert left["x"] < 0.5


def test_photo_behind_cutout_style_shrinks_face_over_photo(monkeypatch):
    monkeypatch.setattr(native, "PHOTO_BEHIND", "cutout")
    job = _job_with_renders()
    job.plan.scenes.append(Scene(id="pb", start=9.5, end=12, mode="fullframe", template="photo-behind",
                                 data={"photo": "sanju_samson", "caption": "Sanju"}))
    job.plan.scenes = [s for s in job.plan.scenes if s.id != "potm"]
    project, sources, _, _ = export.build(store.save(job), "9:16")
    assert [c["id"] for c in project["clips"]] == ["gfx-intro", "face-1", "gfx-stats", "face-3", "bg-pb"]
    bg = project["clips"][-1]
    assert bg["sourceId"] == "photo-sanju_samson" and bg["outUs"] == 2_500_000
    me = next(i for i in project["images"] if i["id"] == "me-pb")
    assert me["sourceId"] == export.SILENT_ID and me["inUs"] == 9_500_000 and me["sourceOutUs"] == 12_000_000
    assert me["cutout"] == {"mode": "people"}
    scales = [k["scale"] for k in me["keys"]]
    assert scales[0] == scales[1] == 1.0 and scales[2] < 1 and scales[-1] == 1.0  # full size, shrink, back
    assert me["keys"][2]["timeUs"] - me["keys"][1]["timeUs"] >= 600_000  # smooth, not a snap
    assert bg["keys"][0]["x"] != bg["keys"][1]["x"] and bg["keys"][1]["scale"] > bg["keys"][0]["scale"]  # pan + zoom
    assert not any("whoosh" in m["sourceId"] for m in project["music"])


@needs_validator
def test_photo_behind_bundle_passes_app_validator():
    job = _job_with_renders()
    job.plan.scenes.append(Scene(id="pb", start=9.5, end=12, mode="fullframe", template="photo-behind",
                                 data={"photo": "sanju_samson"}))
    job.plan.scenes = [s for s in job.plan.scenes if s.id != "potm"]
    rel, _ = export.export_bundle(store.save(job), "9:16")
    assert rel.endswith(".zip")


def _all_native_job() -> Job:
    job = _job_with_renders()
    jdir = store.job_dir(job.id)
    for slot in ("axar_patel", "nithish_reddy"):
        make_png(jdir / "assets" / f"{slot}.png", 500, 400)
        job.plan.assets_needed.append(AssetSlot(slot=slot, description="p", file=f"assets/{slot}.png"))
    job.plan.scenes = [s for s in job.plan.scenes if s.id == "intro"] + [
        Scene(id="pf", start=3.0, end=5.0, mode="fullframe", template="photo-full", data={"photo": "sanju_samson", "caption": "Sanju"}),
        Scene(id="fr", start=9.0, end=10.5, mode="fullframe", template="photo-frames",
              data={"title": "Depth", "photos": ["sanju_samson", "axar_patel", "nithish_reddy"], "labels": ["S", "A", "N"]}),
        Scene(id="tp", start=10.5, end=12.0, mode="fullframe", template="text-punch", data={"text": "Auction on 15 Nov", "style": "typewriter", "bg": "face"}),
        Scene(id="ov", start=5.5, end=8.0, mode="overlay", template="photo-overlay", data={"photo": "axar_patel", "caption": "Axar"}),
    ]
    return store.save(job)


def test_native_moments_are_layers_not_renders():
    project, sources, _, warnings = export.build(_all_native_job(), "9:16")
    ids = [c["id"] for c in project["clips"]]
    assert ids == ["gfx-intro", "bg-pf", "face-2", "bg-fr", "bg-tp"], (ids, warnings)
    tp = next(c for c in project["clips"] if c["id"] == "bg-tp")
    assert "background" not in tp  # never a flat colour: own shot defocusing, a photo or the ground
    assert tp["sourceId"] == "video-src" and tp["inUs"] == 10_500_000 and tp["keys"][-1]["blur"] > 0
    typed = next(t for t in project["titles"] if t["id"] == "tp-tp")
    assert typed["entrance"]["preset"] == "typewriter" and typed["text"] == "Auction on 15 Nov"
    frames = [i for i in project["images"] if i["id"].startswith("fr-")]
    assert len(frames) == 3 and len({f["rotation"] for f in frames}) == 3
    assert all(f["frame"]["border"] > 0 and f["keys"][0]["opacity"] == 0 for f in frames)  # polaroids fade in
    ov = next(i for i in project["images"] if i["id"] == "ov-ov")
    assert ov["keys"][0]["x"] > 0.5 and ov["keys"][1]["x"] == 0.5  # slides in from the right
    pf = next(c for c in project["clips"] if c["id"] == "bg-pf")
    assert "blur" not in pf["keys"][0] and pf["keys"][0]["opacity"] < 1 and pf["pointEffects"][0]["preset"] == "flash"  # settles in + flash
    assert "effect" not in pf["effects"], "no per-frame shader the phone has to pay for"
    assert project["version"] == 15


def _text_job() -> Job:
    job = _job_with_renders()
    job.plan.scenes = [
        Scene(id="hook", start=0.0, end=2.0, mode="overlay", template="headline",
              data={"text": "Not only flat pitches", "highlight": "Depth", "style": "slam"}),
        Scene(id="st", start=4.0, end=7.0, mode="fullframe", template="stat-count",
              data={"value": "8", "prefix": "No. ", "label": "Batting depth", "bg": "field"}),
        Scene(id="sl", start=9.0, end=12.0, mode="fullframe", template="text-punch",
              data={"text": "2024", "highlight": "SRH effect", "style": "slam", "kicker": "Fact", "bg": "field"}),
        Scene(id="tb", start=7.2, end=9.0, mode="fullframe", template="text-punch",
              data={"text": "Auction", "highlight": "15 Nov"}),
    ]
    return store.save(job)


def test_text_moments_count_slam_and_punch_in():
    project, sources, _, warnings = export.build(_text_job(), "9:16")
    count = next(t for t in project["titles"] if t["id"] == "st-st")
    # A small whole number (a rating, a batting position) lands as itself: a count-up would flash wrong values.
    assert count["entrance"]["preset"] == "slam" and "counter" not in count and count["text"] == "No. 8"
    st = next(c for c in project["clips"] if c["id"] == "bg-st")
    assert st["sourceId"] == "decor-field_portrait"
    tb = [i["id"] for i in project["images"] if i["id"].endswith("-tb")]
    assert tb == ["tb-tb", "me-tb"], tb  # words behind, the creator's cut-out above them
    me = next(i for i in project["images"] if i["id"] == "me-tb")
    assert me["cutout"] == {"mode": "people"} and me["keys"][1]["scale"] < 1
    sl = next(c for c in project["clips"] if c["id"] == "bg-sl")
    assert {e["preset"] for e in sl["pointEffects"]} == {"flash", "shake"}
    assert any(i["id"] == "dc-mk-sl" for i in project["images"])  # marker stroke behind the highlight
    first = project["clips"][0]
    assert first["id"].startswith("face-") and first["outUs"] == 4_000_000, "the punch-in is keyframed inside one clip"
    assert first["keys"][0]["scale"] >= export.TIGHT_SCALE > 1.0
    assert first["keys"][2]["timeUs"] == 2_000_000 and first["keys"][2]["scale"] == 1.0
    # captions step aside under big text
    for t in project["titles"]:
        if t.get("captionGroupId"):
            assert not (t["startUs"] < 7_000_000 and 4_000_000 < t["endUs"]), t


def test_a_face_stretch_is_one_clip_with_jumps_inside_it():
    clip = export._face_clip("f", 2_000_000, [(2_000_000, 5_000_000, False), (5_000_000, 8_000_000, True), (8_000_000, 9_000_000, False)])
    assert (clip["inUs"], clip["outUs"]) == (2_000_000, 9_000_000)
    times = [k["timeUs"] for k in clip["keys"]]
    assert times == sorted(set(times)) and times[-1] == 7_000_000, "the app needs rising key times inside the clip"
    assert [k["scale"] for k in clip["keys"]][:3] == [1.0, 1.06, export.TIGHT_SCALE]


def test_a_short_plain_stretch_needs_no_keys():
    assert "keys" not in export._face_clip("f", 0, [(0, 1_000_000, False)])


def test_a_cut_out_keeps_only_the_main_person():
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rectangle((20, 120, 180, 290), fill=(255, 0, 0, 255))  # the player
    draw.rectangle((60, 10, 120, 60), fill=(0, 255, 0, 255))  # a fragment of someone else, well clear of them
    alpha = export._main_subject(im).getchannel("A")
    assert alpha.getpixel((100, 200)) == 255 and alpha.getpixel((90, 30)) == 0


def test_a_bat_close_to_the_body_stays_on():
    from PIL import Image, ImageDraw

    im = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    draw = ImageDraw.Draw(im)
    draw.rectangle((20, 120, 150, 290), fill=(255, 0, 0, 255))
    draw.rectangle((154, 100, 180, 290), fill=(0, 255, 0, 255))
    assert export._main_subject(im).getchannel("A").getpixel((170, 200)) == 255


def test_long_face_stretch_gets_jump_zooms():
    pieces = export._face_pieces(0, 12_000_000, [], [3_000_000, 6_000_000, 9_000_000, 11_000_000])
    assert [(a, b) for a, b, _ in pieces] == [(0, 3_000_000), (3_000_000, 6_000_000), (6_000_000, 9_000_000), (9_000_000, 12_000_000)]
    pieces = export._face_pieces(0, 5_000_000, [(1_000_000, 2_500_000)], [])
    assert [p[2] for p in pieces] == [None, True, None]


@needs_validator
def test_text_bundle_passes_app_validator():
    export.export_bundle(_text_job(), "9:16")
    export.export_bundle(_text_job(), "16:9")


@needs_validator
def test_native_bundle_passes_app_validator():
    rel, warnings = export.export_bundle(_all_native_job(), "9:16")
    with zipfile.ZipFile(store.job_dir("exp1") / rel) as z:
        project = json.loads(z.read("project.json"))
    assert len(project["music"]) <= 8


def _reference_job() -> Job:
    job = _job_with_renders()
    job.plan.scenes = [
        Scene(id="pc", start=0.5, end=3.0, mode="overlay", template="player-cutout", data={"players": ["sanju_samson"]}),
        Scene(id="sp", start=3.5, end=7.0, mode="fullframe", template="split",
              data={"photo": "sanju_samson", "callouts": ["Look at this screenshot", "22.3 overs left"]}),
        Scene(id="nc", start=7.5, end=11.5, mode="fullframe", template="news-cards",
              data={"cards": [{"photo": "sanju_samson", "tag": "Reports", "text": "Sanju could open in NZ"}]}),
    ]
    return store.save(job)


def test_reference_moments(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)  # skip background removal in tests
    project, sources, _, warnings = export.build(_reference_job(), "9:16")
    pc = next(i for i in project["images"] if i["id"] == "pc-pc-0")
    assert pc["sourceId"] == "cut-sanju_samson" and pc["keys"][0]["y"] > 0.5  # rises from below
    sp = next(c for c in project["clips"] if c["id"] == "bg-sp")
    assert sp["sourceId"] == "video-src" and sp["keys"][-1]["y"] > 0.5  # creator in the lower half
    assert {"dc-grid-sp", "sp-sp"} <= {i["id"] for i in project["images"]}
    pills = [t for t in project["titles"] if t["id"].startswith("pl-sp")]
    assert len(pills) == 2 and pills[-1]["decoration"]["background"] == "#E10600"
    assert any(t["id"] == "ng-nc-0" and t["font"] == native.DISPLAY for t in project["titles"])
    face = next(c for c in project["clips"] if c.get("transition", {}).get("rightId") == "bg-nc")
    assert face["transition"]["preset"] == "flash_zoom"


@needs_validator
def test_reference_bundle_passes_app_validator(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    export.export_bundle(_reference_job(), "9:16")
    export.export_bundle(_reference_job(), "16:9")


def _app_batches(titles):
    """CutAgent's old TitleTracks.batches: a new batch whenever a title overlaps the current one."""
    out, batch = [], []
    for t in titles:
        if any(b["startUs"] < t["endUs"] and t["startUs"] < b["endUs"] for b in batch):
            out.append(batch)
            batch = []
        batch.append(t)
    return out + ([batch] if batch else [])


def test_text_stays_under_the_apps_overlay_limit(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    for job in (_text_job(), _reference_job(), _all_native_job()):
        project, *_ = export.build(job, "9:16")
        assert len(_app_batches(project["titles"])) <= 8, len(_app_batches(project["titles"]))


def test_decorations_become_cached_stills_on_top(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    for job in (_text_job(), _reference_job(), _all_native_job()):
        project, *_ = export.build(job, "9:16")
        ids = [i["id"] for i in project["images"]]
        decor = [i for i in project["images"] if i["id"].startswith(export.STATIC_DECOR)]
        assert all(not set(i) & set(export._ANIMATION_KEYS) for i in decor)  # cache-eligible in the app
        assert ids[len(ids) - len(decor):] == [i["id"] for i in decor]  # a contiguous run on top
        assert len(decor) + export._title_groups(project["titles"]) <= export.OVERLAY_SLOTS


def test_cutout_overlays_use_video_without_audio(monkeypatch):
    monkeypatch.setattr(native, "PHOTO_BEHIND", "cutout")
    job = _job_with_renders()
    job.plan.scenes = [s for s in job.plan.scenes if s.id != "potm"] + [
        Scene(id="pb", start=9.5, end=12, mode="fullframe", template="photo-behind", data={"photo": "sanju_samson"})]
    project, sources, files, _ = export.build(store.save(job), "9:16")
    me = next(i for i in project["images"] if i["id"] == "me-pb")
    src = next(s for s in sources if s["id"] == me["sourceId"])
    assert me["sourceId"] == export.SILENT_ID and src["hasAudio"] is False and src["mime"].startswith("video/")
    assert all(i["sourceId"] != export.VIDEO_ID for i in project["images"])


def test_short_audio_is_padded_to_video_length(tmp_path):
    import subprocess

    from hfpipe import media

    clip = tmp_path / "short.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=red:s=64x64:r=30:d=2",
                    "-f", "lavfi", "-i", "sine=d=1.9", "-c:v", "libx264", "-c:a", "aac", str(clip)], check=True)
    media.match_audio_length(clip)
    d = media._durations(clip)
    assert d["audio"] >= d["video"] - 0.0005


def test_still_images_get_their_used_length_not_minutes(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    for job in (_text_job(), _reference_job(), _all_native_job()):
        project, sources, *_ = export.build(job, "9:16")
        used = {}
        for c in project["clips"]:
            used[c.get("sourceId")] = max(used.get(c.get("sourceId"), 0), c["outUs"])
        for s in sources:
            if s["mime"].startswith("image/"):
                assert s["durationUs"] == max(export.STILL_MIN_US, used.get(s["id"], 0)), s


def test_two_photo_frames_become_a_duel(monkeypatch):
    job = _all_native_job()
    for s in job.plan.scenes:
        if s.id == "fr":
            s.data = {"title": "2018 vs Now", "photos": ["sanju_samson", "axar_patel"], "labels": ["ABD · 2018", "Head · Now"]}
    store.save(job)
    for ratio in ("9:16", "16:9"):
        project, *_ = export.build(job, ratio)
        cards = [i for i in project["images"] if i["id"].startswith("du-fr-")]
        assert len(cards) == 2 and {c["frame"]["color"] for c in cards} == set(native.DUEL_COLORS)
        a, b = cards
        if ratio == "9:16":  # one above the other, entering from opposite edges
            assert a["y"] < b["y"] and a["keys"][0]["y"] < 0.5 < b["keys"][0]["y"]
        else:
            assert a["x"] < b["x"] and a["keys"][0]["x"] < 0.5 < b["keys"][0]["x"]
        assert any(t["id"] == "vs-fr" for t in project["titles"])


def test_captions_that_overlap_each_other_still_respect_the_layer_limit():
    scene = [(0, 1_000_000)] * 7  # a full scene: seven layers at once
    caps = [{"startUs": 0, "endUs": 600_000}, {"startUs": 500_000, "endUs": 1_000_000}]
    kept = export._fit_captions(caps, scene)
    assert export._max_active(scene + [(c["startUs"], c["endUs"]) for c in kept]) <= export.MAX_LAYERS
    assert len(kept) == 1


def _t(tid, y, start=0, end=2_000_000, text="BIG HEADLINE", size=60.0, **extra):
    return {"id": tid, "text": text, "startUs": start, "endUs": end, "x": 0.5, "y": y, "size": size,
            "font": "montserrat_black", "wrapWidth": 0.86, "decoration": {"strokeWidth": 3.0}, **extra}


def test_lines_of_one_scene_never_sit_on_each_other():
    kicker, head = _t("kk-s3", 0.30, text="12 DAYS", size=40.0), _t("tx-s3", 0.32, text="THE TRADE WINDOW")
    export._declutter([kicker, head], [], [], lambda a, b: None, (1080, 1920), None, [])
    assert not export._hits(export._title_box(kicker, (1080, 1920)), export._title_box(head, (1080, 1920)))


def test_text_moves_off_the_creators_face_and_stays_out_of_the_captions():
    title = _t("tx-s2", 0.32)
    face = (0.3, 0.2, 0.7, 0.45)
    warnings = []
    export._declutter([title], [], [(0, 5_000_000)], lambda a, b: face, (1080, 1920), (0.7, 0.82), warnings)
    box = export._title_box(title, (1080, 1920))
    assert not export._hits(box, face) and box[3] <= 0.7 and not warnings


def test_two_scenes_on_screen_together_do_not_overlap():
    a, b = _t("tx-s4", 0.3), _t("tx-s5", 0.31, start=1_000_000)
    export._declutter([a, b], [], [], lambda x, y: None, (1080, 1920), None, [])
    assert not export._hits(export._title_box(a, (1080, 1920)), export._title_box(b, (1080, 1920)))


def test_captions_come_a_few_words_at_a_time():
    runs = export._caption_chunks("this is the deal that changes the whole auction", 0, 4_500_000, 4)
    assert [len(t.split()) for t, _, _ in runs] == [4, 5]
    assert runs[0][1] == 0 and runs[-1][2] == 4_500_000 and runs[0][2] == runs[1][1]


def test_captions_look_like_shorts_captions():
    style = export.caption_style(True)
    assert style["font"] == "montserrat_black" and style["decoration"]["strokeWidth"] >= 3
    assert style["wordStyle"]["pattern"] == "spotlight" and "background" not in style["decoration"]


def test_plates_are_tight():
    from hfpipe import native

    assert native._plate("#FFFFFF")["padding"] <= 8


def test_every_cut_in_the_take_changes_the_framing():
    pieces = export._face_pieces(0, 10_000_000, [], [], [4_000_000, 4_500_000])
    starts = [p[0] for p in pieces]
    assert 4_000_000 in starts and 4_500_000 in starts, "a cut is never hidden inside one framing"


def _half_job(w: int = 960, h: int = 540) -> Job:
    """A landscape take edited in the half-screen style: stage moments only, plus one rendered explainer."""
    job_id = "half1"
    jdir = store.job_dir(job_id)
    make_video(jdir / "source.mp4", 12, w, h)
    make_png(jdir / "assets" / "steve_smith.png", 500, 600)
    rel = "renders/map-portrait.mp4"
    make_video(jdir / rel, 3, 270, 480, audio=False)
    plan = Plan(theme="navy", scenes=[
        Scene(id="t", start=0, end=3, mode="overlay", template="stage-title",
              data={"title": "Steve Smith", "sub": "Australia captain", "photo": "steve_smith"}),
        Scene(id="map", start=4, end=7, mode="fullframe", template="ground-map"),
        Scene(id="p", start=7, end=10, mode="overlay", template="stage-photos",
              data={"label": "Banned", "cards": [{"photo": "steve_smith", "name": "Steve Smith", "tag": "12 months", "at": 7.5}]}),
        Scene(id="h", start=10, end=12, mode="overlay", template="headline", data={"text": "Not allowed here"}),
    ], assets_needed=[AssetSlot(slot="steve_smith", description="p", file="assets/steve_smith.png")])
    captions = [Cue(start=0, end=2, text="STEVE SMITH WAS THE CAPTAIN"), Cue(start=7, end=9, text="BANNED FOR A YEAR")]
    job = Job(id=job_id, video=probe(jdir / "source.mp4"), plan=plan, captions=captions, style="half-screen",
              renders=[RenderResult(scene_id="map", ratio="9:16", file=rel, status="ok")])
    return store.save(job)


def test_half_screen_keeps_the_creator_in_the_window_all_the_way(monkeypatch):
    monkeypatch.setattr(export.layout, "track", lambda *a, **k: [(0.5, (0.42, 0.2, 0.58, 0.5))])
    project, sources, _, warnings = export.build(_half_job(), "9:16")
    clips = project["clips"]
    faces = [c for c in clips if c["id"].startswith("face-")]
    assert faces and all(c["geometry"]["y"] >= .5 for c in faces)
    assert all("transition" not in c for c in clips)  # the frame never jumps
    assert all("keys" not in c for c in faces)
    stages = [(s["startUs"], s["endUs"]) for s in project["images"] if s["id"].startswith("stage-bg")]
    assert stages == [(0, 4_000_000), (7_000_000, 12_000_000)]
    assert any(c["id"] == "gfx-map" for c in clips)  # the explainer is framed, not dropped
    # a full-frame headline is redrawn on the stage, never over the face
    assert not any("headline" in w for w in warnings) and not any(t["id"].startswith("tp-") for t in project["titles"])
    assert any(t["id"].startswith("sg-") and t["id"].endswith("-h") for t in project["titles"])
    caps = [t for t in project["titles"] if t.get("captionGroupId")]
    assert caps and all(t["y"] == .5 and t["font"] == "montserrat_black" for t in caps)
    assert all(t["y"] < .47 for t in project["titles"] if t["id"].startswith("sg-"))
    assert all(t["wordStyle"]["pattern"] == "karaoke" and t["capitalize"] for t in caps)
    assert all(len(t["wordStartsUs"]) == len(t["text"].split()) for t in caps)
    assert any(i["id"].startswith("sg-card-") for i in project["images"])
    # the stage moment held until the next one (no empty stage between 3 s and 4 s)
    title = next(t for t in project["titles"] if t["id"] == "sg-t1-t")
    assert title["endUs"] == 4_000_000


@needs_validator
def test_half_screen_bundle_passes_app_validator(monkeypatch):
    monkeypatch.setattr(export.layout, "track", lambda *a, **k: [(0.5, (0.42, 0.2, 0.58, 0.5))])
    export.export_bundle(_half_job(), "9:16")
    export.export_bundle(_half_job(540, 960), "9:16")
