import io

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import make_png, make_video
from hfpipe import api, config, export, halfscreen as hs, planner, store
from hfpipe.media import probe
from hfpipe.models import Cue, Job, Plan, Scene
from hfpipe.plan import align_to_mentions

DUEL = {"label": "Powerplay runs", "cards": [
    {"name": "Royals", "value": 0, "at": .8, "photo": "royals"},
    {"name": "Kings", "value": "68/2", "at": 2.5, "photo": "kings"}]}
STORY = {"kicker": "Over 18", "title": "One delivery", "highlight": "Two wickets", "reveal_at": 6.3}


def test_only_unique_whole_scores_move_and_finer_timing_survives():
    scene = Scene(id="d", start=0, end=6, mode="overlay", template="stage-duel",
                  data={"cards": [{"value": "52", "at": .1}, {"value": "68/2", "at": 4.25}]})
    cues = [Cue(start=0, end=1, text="152 and 52.3"), Cue(start=2, end=3, text="52 runs"),
            Cue(start=4, end=5, text="68/2")]
    result = align_to_mentions(Plan(scenes=[scene]), cues)
    assert [c["at"] for c in result.scenes[0].data["cards"]] == [2, 4.25]
    story = Scene(id="s", start=0, end=6, mode="overlay", template="stage-story",
                  data={"highlight": "Two wickets", "reveal_at": .7})
    line = Cue(start=3, end=4, text="TWO wickets!")
    align_to_mentions(Plan(scenes=[story]), [line, line])
    assert story.data["reveal_at"] == .7
    assert align_to_mentions(Plan(scenes=[story]), [line]).scenes[0].data["reveal_at"] == 3


def test_verdict_timing_corrected_without_mutating_input():
    scene = Scene(id="q", start=0, end=5, mode="overlay", template="qa-choice",
                  data={"verdict": "KEEP", "verdict_at": .2})
    amended = align_to_mentions(Plan(scenes=[scene]), [Cue(start=3, end=4, text="I would keep him")])
    assert amended.scenes[0].data["verdict_at"] == 3
    assert scene.data["verdict_at"] == .2


@pytest.mark.parametrize("canvas", [(1080, 1920), (1920, 1080)])
@pytest.mark.parametrize("aspect", [9/16, 16/9])
def test_timed_editable_reveals_with_missing_photos(tmp_path, canvas, aspect):
    lay = hs.layout(canvas, aspect)
    kit = hs.Kit(lay, hs.theme("teal"), tmp_path, lambda sid, p: sid, lambda _: None, lambda _: None)
    x, y, r, b = lay.stage
    for template, data, start in [("stage-duel", DUEL, 0), ("stage-story", STORY, 4_000_000)]:
        images, titles, cues = hs.build(template, "x", data, start, start+4_000_000, kit)
        assert len(images) == 1 and len(titles) == 3 and len(cues) == 1
        assert all(x <= t["x"] <= r and y < t["y"] < b for t in images + titles)
        if template == "stage-duel":
            assert [(t["text"], t["startUs"]) for t in titles[1:]] == [("0", 800_000), ("68/2", 2_500_000)]
        else:
            assert titles[-1]["startUs"] == 6_300_000
            assert images[0]["keys"][-1]["timeUs"] == 4_000_000
    for name in hs.EDITIONS.values():
        with Image.open(hs.stage_png(name, lay, tmp_path)) as im:
            a, c, d, e = lay.window
            assert im.getpixel((int((a+d)*im.width/2), int((c+e)*im.height/2)))[3] == 0


def test_bad_or_late_reveal_stays_inside_short_scene(tmp_path):
    kit = hs.Kit(hs.layout((540, 960), 1.5), hs.theme("teal"), tmp_path, lambda sid, p: sid, lambda _: None, lambda _: None)
    for at in ("bad", -100, 1.99, None, [2]):
        _, titles, _ = hs.build("stage-story", "x", {**STORY, "reveal_at": at}, 1_000_000, 2_000_000, kit)
        assert 1_000_000 <= titles[-1]["startUs"] <= 1_500_000
    _, titles, _ = hs.build("stage-duel", "x", {"label": "Final over", "cards": []}, 0, 4_000_000, kit)
    assert all("value" not in t["id"] for t in titles)


@pytest.mark.parametrize("style,ratio", [("match-desk", "9:16"), ("long-read", "16:9")])
def test_new_editions_keep_presenter_and_export(monkeypatch, style, ratio):
    monkeypatch.setattr(export.layout, "track", lambda *a, **k: [])
    folder = store.job_dir("edition")
    video = make_video(folder / "source.mp4", 8, 480, 270)
    make_png(folder / "assets" / "royals.png")
    scenes = [Scene(id="d", start=0, end=4, mode="overlay", template="stage-duel", data=DUEL),
              Scene(id="s", start=4, end=8, mode="overlay", template="stage-story", data={**STORY, "photo": "royals"})]
    job = Job(id="edition", style=style, video=probe(video), plan=Plan(scenes=scenes))
    project, _, _, warnings = export.build(job, ratio)
    assert not warnings
    assert project["images"][0]["id"] == "stage-bg"
    assert len(project["images"]) == 3 and all(c["id"].startswith("face-") for c in project["clips"])
    assert "stage-duel" in planner.system_prompt(style) and "stage-story" in planner.system_prompt(style)
    if config.VALIDATOR.exists():
        export.export_bundle(job, ratio)


def test_catalog_and_revision_preserve_pace_and_style(tmp_path, monkeypatch):
    client = TestClient(api.app)
    catalog = client.get("/styles?details=true").json()
    assert catalog["styles"] == client.get("/styles").json()
    assert catalog["styles"] == ["half-screen", "creator-graphics", "quiz", "daily-cricket"]
    assert "measured" in catalog["paces"]
    video = make_video(tmp_path / "in.mp4", 2, 320, 568)
    with video.open("rb") as src:
        response = client.post("/jobs", files={"video": ("in.mp4", src, "video/mp4"),
            "captions": ("c.srt", io.BytesIO(b"1\n00:00:00,000 --> 00:00:01,000\nThe final over\n"))},
            data={"auto_plan": "false", "pace": "quick", "style": "half-screen"})
    job = response.json()
    assert job["pace"] == "quick" and job["style"] == "half-screen" and "stage-duel" in job["templates"]
    calls = []
    monkeypatch.setattr(api.pipeline, "submit", lambda *args: calls.append(args))
    result = client.post(f"/jobs/{job['id']}/plan", json={"style": "creator-graphics", "pace": "measured"}).json()
    assert result["pace"] == "measured" and result["style"] == "creator-graphics"
    assert "incompatible templates" in calls[0][2]
    assert planner.PACES["measured"] in planner.build_input(store.load(job["id"]))
