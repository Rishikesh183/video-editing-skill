import pytest
from PIL import Image

from conftest import make_png, make_video
from hfpipe import config, export, qa, store
from hfpipe.media import probe
from hfpipe.models import AssetSlot, Cue, Job, Plan, Scene

needs_validator = pytest.mark.skipif(not config.VALIDATOR.exists(), reason="validator not built")


def _qa_job() -> Job:
    jdir = store.job_dir("qa1")
    make_video(jdir / "source.mp4", 20, 478, 850)
    for slot in ("hardik_pandya", "axar_patel", "rr_logo"):
        make_png(jdir / "assets" / f"{slot}.png", 300, 600)
    scenes = [
        Scene(id="title", start=0.0, end=2.5, mode="overlay", template="qa-title",
              data={"lines": ["CSK", "RETAIN OR RELEASE"], "highlight": 1}),
        Scene(id="q1", start=3.0, end=8.0, mode="overlay", template="qa-choice",
              data={"player": "Hardik Pandya", "photo": "hardik_pandya", "tag": "14.2 CR", "team": "MI",
                    "verdict": "Release", "verdict_at": 6.0}),
        Scene(id="q2", start=8.5, end=13.0, mode="overlay", template="qa-choice",
              data={"player": "Axar Patel", "photo": "axar_patel", "tag": "16.5 CR", "team": "dc", "verdict": "50-50"}),
        Scene(id="q3", start=13.5, end=19.0, mode="overlay", template="qa-reveal",
              data={"team": "Rajasthan Royals", "logo": "rr_logo", "answer": "Ishan Kishan", "photo": "axar_patel",
                    "answer_at": 16.0}),
    ]
    slots = ("hardik_pandya", "axar_patel", "rr_logo")
    plan = Plan(scenes=scenes, assets_needed=[AssetSlot(slot=s, description="p", file=f"assets/{s}.png") for s in slots])
    job = Job(id="qa1", video=probe(jdir / "source.mp4"), plan=plan, style="qa-verdict",
              captions=[Cue(start=0.2, end=2.0, text="retain or release"), Cue(start=3.0, end=7.0, text="Hardik release")])
    return store.save(job)


def test_qa_board_layers(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    project, sources, files, warnings = export.build(_qa_job(), "9:16")
    images = {i["id"]: i for i in project["images"]}
    # One pair of folders for the back-to-back questions (no pop out and in between them).
    folders = [i for i in images if i.startswith("qf-")]
    assert sorted(folders) == ["qf-0-q1", "qf-1-q1"]
    assert images["qf-0-q1"]["endUs"] == 13_000_000 and images["qf-0-q1"]["x"] < 0.5 < images["qf-1-q1"]["x"]
    # The verdict: the sticker flies into the Release folder and is gone, with a stamp over that folder.
    s1 = images["qs-q1"]
    end_key = s1["keys"][-1]
    assert end_key["opacity"] == 0.0 and end_key["scale"] < 0.5
    assert s1["x"] + (end_key["x"] - 0.5) == pytest.approx(images["qf-1-q1"]["x"], abs=1e-3)
    stamp = next(t for t in project["titles"] if t["id"] == "qv-q1")
    assert stamp["text"] == "RELEASE" and stamp["x"] == images["qf-1-q1"]["x"]
    # A hedge ("50-50") is not a verdict: the sticker just holds.
    assert all(k["opacity"] > 0 for k in images["qs-q2"]["keys"][1:])
    assert not any(t["id"] == "qv-q2" for t in project["titles"])
    # The trade card swaps to the answer at the moment he says it.
    assert images["qa-q3"]["endUs"] == images["qb-q3"]["startUs"] == 16_000_000
    # Graphics sit below the face and above the captions; the shot never jump-zooms under the board.
    assert all(i["y"] < 0.72 for i in images.values())
    face = [c for c in project["clips"] if c["id"].startswith("face-")]
    assert face and all(k.get("scale", 1.0) == 1.0 for c in face for k in c.get("keys", []))


def test_qa_pictures(tmp_path):
    folder = qa.folder_png("Retain", qa.GREEN, tmp_path / "f.png")
    with Image.open(folder) as im:
        assert im.mode == "RGBA" and im.width > im.height
    cut = make_png(tmp_path / "cut.png", 200, 700)  # a full-length photo becomes a waist-up sticker
    sticker = qa.sticker_png(cut, "Hardik Pandya", "14.2 CR", qa.team_colour("MI"), tmp_path / "s.png")
    with Image.open(sticker) as im:
        assert im.height < 1.6 * im.width
    for answer in ("", "Ishan Kishan"):
        card = qa.reveal_png("TRADE IN", "Rajasthan Royals", None, qa.team_colour("rr"), "Who comes in?",
                             tmp_path / f"r{len(answer)}.png", answer=answer, player=cut if answer else None)
        assert card.exists()
    assert qa.team_colour("Chennai Super Kings") == qa.TEAM_COLOURS["csk"] and qa.team_colour("#123456") == "#123456"
    assert qa.option_index(["Retain", "Release"], "release") == 1 and qa.option_index(["Retain", "Release"], "50-50") is None


@needs_validator
def test_qa_bundle_passes_app_validator(monkeypatch):
    monkeypatch.setattr(export, "cutout_file", lambda photo: photo)
    rel, _ = export.export_bundle(_qa_job(), "9:16")
    assert rel.endswith(".zip")
