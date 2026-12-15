from types import SimpleNamespace

import numpy as np
import pytest

from hfpipe import editorial, export, halfscreen as hs, tighten
from hfpipe.models import CaptionEdit, Cue, Job, MediaInfo, Plan, Scene
from hfpipe.plan import align_to_mentions, normalize


def test_copy_edits_preserve_facts_and_do_not_overwrite_input():
    originals = ["CSK ki 170 safe", "100/2", "RCB won", "12.5 overs", "10 wickets"]
    changes = ["CSK thought 170 was safe", "They made 100/3", "CSK won", "12 overs", ""]
    job = Job(id="a", video=MediaInfo(file="src.mp4", mime="video/mp4", duration_us=10_000_000),
              captions=[Cue(start=i, end=i+1, text=t) for i, t in enumerate(originals)],
              plan=normalize(Plan(scenes=[], caption_edits=[CaptionEdit(cue=i+1, text=text)
                                                            for i, text in enumerate(changes)]), 10))
    assert [c.text for c in export._edited_captions(job)] == [changes[0], *originals[1:]]
    assert [c.text for c in job.captions] == originals
    assert [len(t.split()) for t, _, _ in export._caption_chunks("the reason their approach", 0, 1_000_000,
                                                                  4, lambda words: len(words) <= 3)] == [2, 2]


def test_unambiguous_score_inside_a_long_cue():
    scene = Scene(id="s", start=1.0333, end=7, mode="overlay", template="stage-duel",
                  data={"cards": [{"value": "212", "at": 1.2}, {"value": "100", "at": 5.2}]})
    line = Cue(start=1.022, end=5, text="they were all ready to chase 212 in that game")
    plan = align_to_mentions(Plan(scenes=[scene]), [line])
    assert 3.3 < plan.scenes[0].data["cards"][0]["at"] < 3.5
    assert scene.data["cards"][0]["at"] == 1.2


def test_stage_checks_warn_without_modifying_the_plan():
    first = Scene(id="a", start=0, end=3, mode="overlay", template="stage-title", data={"title": "CSK"})
    second = first.model_copy(update={"id": "b", "start": 3, "end": 6})
    issues = hs.stage_warnings([first, second])
    assert "opening" in issues[0] and "repeats" in issues[1]
    assert first.data == second.data == {"title": "CSK"}


def test_scoreboard_fallback_has_separate_timed_bars(tmp_path):
    kit = hs.Kit(hs.layout((540, 960), 16/9), hs.theme("gold"), tmp_path, lambda sid, _: sid, lambda _: None, lambda _: None)
    data = {"label": "Targets", "cards": [{"name": "Other teams", "value": 200, "at": 1},
                                           {"name": "CSK", "value": "150–160", "at": 3}]}
    images, titles, sounds = hs.build("stage-duel", "s", data, 0, 5_000_000, kit)
    assert [i["startUs"] for i in images] == [0, 1_000_000, 3_000_000]
    assert [t["startUs"] for t in titles] == [i["startUs"] for i in images]
    assert [(at, sound) for at, sound, _ in sounds] == [(1_000_000, "score_flip"), (3_000_000, "score_flip")]
    assert editorial._bounds("150–160") == (150, 160)
    assert all(editorial._bounds(v) is None for v in ("10/2", "18.4", "-1", "10-1"))
    images, titles, sounds = hs.build("stage-story", "a", {"title": "New staff", "highlight": "Named"}, 0, 3_000_000, kit)
    assert not images and not sounds and len(titles) == 2
    images, _, sounds = hs.build("stage-number", "n", {"value": "4"}, 0, 5_000_000, kit)
    assert images[0]["id"] == "sg-tile-n" and sounds[0][:2] == (1_150_000, "score_flip")


def test_click_is_not_a_separate_pause(monkeypatch, tmp_path):
    log = ("silence_start: -0.00033\nsilence_end: 1.2\nsilence_start: 1.21\nsilence_end: 2.1\n")
    monkeypatch.setattr(tighten.subprocess, "run", lambda *args, **kw: SimpleNamespace(stderr=log))
    assert tighten.silences(tmp_path/"test.mp4") == [(0, 2.1)]


@pytest.mark.parametrize("repeat", [True, False])
def test_restart_within_a_translation_requires_matching_audio(monkeypatch, tmp_path, repeat):
    rng = np.random.default_rng(33)
    first = rng.normal(size=16000)
    second = first*.5 if repeat else rng.normal(size=16000)
    samples = np.concatenate([first, np.zeros(16000), second, np.zeros(4000)]).astype("<f4")
    monkeypatch.setattr(tighten.subprocess, "run", lambda *args, **kw: SimpleNamespace(returncode=0, stdout=samples.tobytes()))
    gaps = [(1, 3), (4, 5)]
    cue = Cue(start=3, end=7, text="the entire coaching staff changed")
    cuts = tighten.plan_cuts(gaps, [cue], video=tmp_path/"test.mp4")
    assert any(c.why.startswith("retake") for c in cuts) == repeat
    assert not any(c.why.startswith("retake") for c in tighten.plan_cuts(gaps, [cue], retakes=False))
