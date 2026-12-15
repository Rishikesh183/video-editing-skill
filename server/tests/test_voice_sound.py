import wave
from array import array

import pytest

from hfpipe import sfx, voice, voice_sound as sound
from hfpipe.models import Cue, Scene


def scene(start=4, end=10):
    return Scene(id="a", start=start, end=end, template="story", mode="fullframe")


def event(name, anchor, at=1.):
    return {"at": at, "sound": name, "anchor": anchor}


def test_no_default_clicks_or_fallback_sounds():
    assert voice.fallback_doc(scene())["sounds"] == []
    assert not sound.scene_cues(scene(), {"sounds": [event("click", ""), event("impact", "#fake")]}, [], False)
    assert not sound.scene_cues(scene(), {"sounds": []}, [], False)
    assert set(sound.LEVELS) <= set(sfx.SOUNDS)


@pytest.mark.parametrize("name,words", [("bat_crack", "he smashes a six"), ("stadium", "India won the final"),
                                         ("bails", "clean bowled him")])
def test_cricket_action_only_on_matching_narration(name, words):
    doc = {"sounds": [event(name, words)]}
    assert sound.scene_cues(scene(), doc, [Cue(start=4.9, end=6, text=words)], False) == [(5., name, sound.LEVELS[name])]
    assert not sound.scene_cues(scene(), doc, [Cue(start=7, end=9, text=words)], False)
    assert not sound.scene_cues(scene(), doc, [Cue(start=4, end=6, text="the standings")], False)
    assert not sound.scene_cues(scene(0), doc, [Cue(start=0, end=2, text=words)], False)


@pytest.mark.parametrize("words", ["six teams left", "needs a six", "no boundary", "four years", "if he hits a six"])
def test_no_shots_for_counts_or_hypotheticals(words):
    doc = {"sounds": [event("bat_crack", words)]}
    assert not sound.scene_cues(scene(), doc, [Cue(start=4, end=6, text=words)], False)


@pytest.mark.parametrize("name,words", [
    ("bat_crack", "CSK hit rock bottom"), ("bat_crack", "the top four"),
    ("bails", "he bowled the opening over"), ("stadium", "the defending champions"),
    ("stadium", "won the toss"), ("stadium", "they won’t lift it"),
])
def test_no_literal_sport_effect_on_non_events(name, words):
    assert not sound.scene_cues(scene(), {"sounds": [event(name, words)]}, [Cue(start=4, end=6, text=words)], False)


def test_screenshot_accents_snap_to_the_visible_annotation():
    doc = {"ring": {"show": True, "at": 1.2, "end": 2.2}, "sounds": [event("marker", "ring"), event("tap", "callout", 3.8)]}
    assert sound.scene_cues(scene(), doc, [], True) == [(5.2, "marker", sound.LEVELS["marker"])]
    doc["ring"]["show"] = False
    assert not sound.scene_cues(scene(), doc, [], True)
    doc["callouts"] = [{"text": "Winner", "at": 3.7, "end": 4.5}]
    assert sound.scene_cues(scene(), doc, [], True)[0][0] == 7.7


def test_typed_text_requires_an_animated_target_and_room_for_tail():
    doc = {"html": '<div id="out"></div>', "js": 'KIT.type(tl, "#out", "Result", 1, 1);',
           "sounds": [event("type_burst", "#out")]}
    assert sound.scene_cues(scene(), doc, [], False) == [(5., "type_burst", sound.LEVELS["type_burst"])]
    assert not sound.scene_cues(scene(end=5.1), doc, [], False)
    doc["js"] = 'KIT.slide(tl, "#out", 1);'
    assert not sound.scene_cues(scene(), doc, [], False)


def test_across_cuts_sport_wins_and_repeated_cues_rest():
    assert sound.select([(4., "tap", .2), (5., "bails", .3), (8., "bails", .3), (9., "marker", .2)]) == [
        (5., "bails", .3), (9., "marker", .2)]


def test_score_lands_at_the_end_of_its_own_counter():
    doc = {"html": '<div id="runs"></div>', "js": 'KIT.count(tl, "#runs", 0, 250, 1.2, .8);',
           "sounds": [event("score_flip", "#runs")]}
    assert sound.scene_cues(scene(), doc, [], False) == [(6., "score_flip", sound.LEVELS["score_flip"])]
    doc["js"] = 'KIT.slide(tl, "#runs", 1);'
    assert not sound.scene_cues(scene(), doc, [], False)


def test_rendered_bed_and_quiet_recording(tmp_path):
    bed = sfx.bed([(0.5, "score_flip", .2), (2., "bails", .25)], 3, tmp_path/"test.wav")
    with wave.open(str(bed)) as src:
        assert src.getframerate() == 48000
        assert not any(src.readframes(23000))
        assert any(src.readframes(10000))
        src.setpos(36000)  # 0.75 s, after the flap and its resampling tail
        assert not any(src.readframes(58000))
        assert any(src.readframes(26000))
    quiet = tmp_path/"quiet.wav"
    with wave.open(str(quiet), "wb") as out:
        out.setparams((1, 2, 8000, 0, "NONE", "NONE"))
        out.writeframes(array("h", [300, -300]*4000).tobytes())
    assert 0 < sound.narration_gain(quiet) < .3
    for name in sound.LEVELS:
        with wave.open(str(sfx.library()/f"{name}.wav")) as clip:
            samples = array("h", clip.readframes(clip.getnframes()))
            assert 0 < max(map(abs, samples)) < 32767
