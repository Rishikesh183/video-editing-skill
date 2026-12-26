import pytest

from conftest import make_png,make_video
from hfpipe import bulletin,config,direction,export,media,planner,store
from hfpipe.models import AssetSlot,Cue,Job,Plan,Scene


def story(i):
    return Scene(id=f"news{i}",start=1+3*i,end=3+3*i,template="stage-news",mode="overlay",
                 data=dict(title="City could change openers",section="Team news",detail="Decision on Sunday",
                           at=2+3*i,photo="player" if i%2 else "team"))


def test_reviewed_stories_renumber_without_changing_the_plan():
    items=[story(i) for i in range(6)]
    items[2].approved=False
    intro,*approved=bulletin.sequence(items,19000000)
    assert intro.start==0 and intro.end==1 and intro.data["total"]==5
    assert [s.data["index"] for s in approved]==[1,2,3,4,5]
    assert approved[1].end==10 and approved[-1].end==19
    assert "index" not in items[0].data and items[1].end==6
    assert "stage-news" in planner.system_prompt(direction.DAILY)


@pytest.mark.parametrize("ratio",["9:16","16:9"])
def test_ten_stories_with_and_without_photos(monkeypatch,ratio):
    folder=store.job_dir("edition")
    video=media.probe(make_video(folder/"in.mp4",31,180,320))
    make_png(folder/"team.png",720,360)
    make_png(folder/"player.png",300,500)
    scenes=[story(i) for i in range(10)]
    scenes[-1].data["source"]="Club statement"
    job=Job(id="edition",video=video,style=direction.DAILY,ratios=[ratio],
            captions=[Cue(start=i*3+1,end=i*3+3,text="The opening pair could change") for i in range(10)],
            plan=Plan(scenes=scenes,assets_needed=[AssetSlot(slot=k,description=k,file=k+".png")
                                                    for k in ("team","player")]))
    monkeypatch.setattr(export.layout,"track",lambda *a:[])
    project,_,_,warnings=export.build(job,ratio)
    assert not warnings
    assert all(12<=t["size"]<=180 for t in project["titles"])
    assert len([i for i in project["images"] if i["id"].endswith("-shot")])==10
    assert any(t["text"]=="10 / 10" for t in project["titles"])
    assert any(t["text"]=="Club statement" for t in project["titles"])
    assert all(t["startUs"]==2_000_000+i*3_000_000 for i,t in enumerate(
        sorted((t for t in project["titles"] if t["id"].endswith("-detail")),key=lambda t:t["startUs"])))
    if config.VALIDATOR.exists():
        export.export_bundle(job,ratio)
    job.plan.assets_needed=[]
    plain,_,_,_=export.build(job,ratio)
    assert not any(i["id"].endswith("-shot") for i in plain["images"])
    assert sum(t["id"].endswith("-detail") for t in plain["titles"])==10
