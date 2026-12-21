import pytest

from conftest import make_png,make_video
from hfpipe import config, direction, export, media, planner, quiz, store
from hfpipe.models import AssetSlot,CaptionEdit,Cue,Job,Plan,Scene


def turn(i,kind="question"):
    start = i*7
    return Scene(id=f"turn{i}",start=start,end=start+7,template="stage-quiz",mode="overlay",
                 data=dict(kind=kind,prompt="Who opened the batting?",wait_at=start+2,
                           answer="Arjun Rao",reveal_at=start+5,photo="opener"))


def test_hint_guards_and_missing_answer():
    turns=[turn(i,"hint") for i in range(5)]
    cues=[Cue(start=7*i+5,end=7*i+6,text="Arjun Rao") for i in range(5)]
    prepared=quiz.rounds(turns,35_000_000,cues)
    assert all("photo" not in s.data and "answer" not in s.data for s in prepared[:-1])
    assert prepared[-1].data["answer"]=="Arjun Rao" and prepared[-1].data["index"]==5
    assert all("answer" not in s.data for s in quiz.rounds(turns,35_000_000,[]))
    assert turns[0].data["photo"]=="opener"
    assert "stage-quiz" in planner.system_prompt(direction.QUIZ)


def test_intro_and_split_subtitles_cannot_give_away_answer():
    s=turn(0)
    s.start=1
    prepared=quiz.rounds([s],7000000,[Cue(start=4,end=6,text="The answer is Arjun Rao")])
    assert prepared[0].data["kind"]=="intro" and prepared[0].end==1
    titles=[dict(text="The answer is",startUs=4000000,endUs=4600000),
            dict(text="Arjun",startUs=4600000,endUs=4900000),
            dict(text="Rao",startUs=4900000,endUs=6000000,wordStartsUs=[0])]
    safe=quiz.protect_answers(titles,prepared)
    assert [t["startUs"] for t in safe]==[4000000,5000000]


def test_agent_caption_edits_preserve_negation():
    from types import SimpleNamespace
    job=SimpleNamespace(captions=[Cue(start=0,end=2,text="I didn't pick him")],
                        plan=Plan(scenes=[],caption_edits=[CaptionEdit(cue=1,text="I picked him")]))
    assert export._edited_captions(job)[0].text=="I didn't pick him"
    job.plan.caption_edits[0].text="I did not pick him"
    assert export._edited_captions(job)[0].text=="I did not pick him"


@pytest.mark.parametrize("ratio",["9:16","16:9"])
def test_timed_quiz_bundle(ratio,monkeypatch):
    folder=store.job_dir("play")
    video=media.probe(make_video(folder/"v.mp4",9,180,320))
    make_png(folder/"opener.png",240,320)
    closer=turn(1,"score")
    closer.data={"kind":"score","prompt":"How many did you get?"}
    job=Job(id="play",style="quiz",video=video,ratios=[ratio],
            plan=Plan(scenes=[turn(0),closer],theme="teal",assets_needed=[
                AssetSlot(slot="opener",description="Opening player",file="opener.png")]),
            captions=[Cue(start=0,end=2,text="Who opened the batting?"),Cue(start=5,end=6,text="Arjun Rao")])
    monkeypatch.setattr(export.layout,"track",lambda *args:[])
    project,_,_,warnings=export.build(job,ratio)
    assert not warnings
    layers=project["titles"]+project["images"]
    def by_id(part):
        return [t for t in layers if t["id"].startswith("sg-quiz-") and part in t["id"]]
    assert sorted((t["startUs"],t["text"]) for t in by_id("-timer"))==[(2000000,"3"),(3000000,"2"),(4000000,"1")]
    assert len(by_id("-ring"))==3 and max(t["endUs"] for t in by_id("-ring"))==5000000
    assert by_id("-photo")[0]["startUs"]==by_id("-answer")[0]["startUs"]==5000000
    assert by_id("-score")[0]["text"]=="? / 1"
    if config.VALIDATOR.exists():
        export.export_bundle(job,ratio)
    job.plan.scenes[0].data["wait_at"]=4.7
    project,_,_,_=export.build(job,ratio)
    assert not any("-timer" in t["id"] for t in project["titles"])


@pytest.mark.parametrize("style",["","creator-graphics"])
def test_steady_stacks_retain_photos_on_tight_shots(style,monkeypatch):
    folder=store.job_dir("still")
    video=media.probe(make_video(folder/"v.mp4",5,320,320))
    make_png(folder/"player.png",240,320)
    job=Job(id="still",style=style,video=video,
            plan=Plan(scenes=[Scene(id="zoom",mode="overlay",template="creator-camera",
                                     start=0,end=1,data={"move":"punch"}),
                              Scene(id="player",mode="overlay",template="creator-stack",start=1,end=5,
                                    data={"name":"Opener","photo":"player","treatment":"card"})],
                      assets_needed=[AssetSlot(slot="player",description="Player",file="player.png")]))
    monkeypatch.setattr(export.layout,"track",lambda *a:[(2,(.22,.08,.78,.79))])
    project,_,_,_=export.build(job,"16:9")
    assert not project["output"]["cover"] and not any(c.get("keys") for c in project["clips"])
    assert any(i["sourceId"]=="photo-player" for i in project["images"])
