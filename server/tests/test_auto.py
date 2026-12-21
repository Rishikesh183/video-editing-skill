import pytest
from fastapi.testclient import TestClient
from PIL import Image

from conftest import make_video, make_png
from hfpipe import api, art, config, creator, direction, export, features, media, native, pipeline, planner, render, review, store
from hfpipe.models import AssetSlot, Cue, Job, MediaInfo, Plan, Scene


def job_stub():
    scene = Scene(id="show", mode="overlay", template="creator-stack", start=1.5, end=4,
                  data={"name":"9 teams","value":"Final","photo":"fans","at":3})
    return Job(id="auto",video=MediaInfo(file="v.mp4",mime="video/mp4",duration_us=6_000_000),
               captions=[Cue(start=0,end=4,text="Here are the nine teams in the final")],
               ratios=["9:16"],plan=Plan(caption_preset="clean",scenes=[scene],
                   assets_needed=[AssetSlot(slot="fans",description="crowd",file="fans.png")]))


def test_direction_and_aperture():
    brief=direction.brief("")
    assert all(s in brief for s in ["creator-photo","creator-stack","circle","presenter"])
    s=Scene(id="why",mode="fullframe",template="creator-scene",start=0,end=4)
    assert creator.presenter(s)=="none" and creator.presenter(s,True)=="card"
    s.data["presenter"]="circle"
    assert creator.presenter(s)=="circle"
    path=[creator.ease(i/24) for i in range(25)]
    assert path==sorted(path) and path[0]==0 and path[-1]==1
    assert path[1]<.001 and path[-2]>.999 and path[12]==.5
    for circle in [0.,1.]:
        bg=Image.new("RGB",(270,480),"white")
        creator.morph(Image.new("RGB",(320,180),"red"),bg,1,None,circle)
        assert bg.getpixel((135,362))==(255,0,0)
        assert (bg.getpixel((81,308))[1]>50)==bool(circle)
        expanded=Image.new("RGB",(270,480),"white")
        creator.morph(Image.new("RGB",(320,180),"red"),expanded,1,None,circle,1.)
        assert expanded.getpixel((135,246))==(255,0,0) and bg.getpixel((135,246))[1]>100


def test_sample_schedule_covers_gaps_cues_and_short_edits():
    job=job_stub()
    project={"images":[],"titles":[]}
    frames=review.sample_indices(job.plan.scenes,project,180,30)
    assert frames[0]==0 and frames[-1]==179
    assert any(84<=x<90 for x in frames) and any(95<x<102 for x in frames)
    assert review.sample_indices([],project,1,30)==[0]
    long=review.sample_indices(job.plan.scenes,project,90000,30)
    assert len(long)<=60 and long[-1]==89999 and any(44000<x<46000 for x in long)


def test_caption_mask_and_inset_word_timing():
    cap=dict(id="cap",startUs=0,endUs=2500000,text="Ahead by 3",size=34,y=.69)
    result=features.place_speech([cap],[(700000,1000000)],[(1000000,2100000)],10)
    assert [(c["startUs"],c["endUs"]) for c in result]==[(0,700000),(1000000,2100000),(2100000,2500000)]
    assert result[1]["y"]<.1 and len(result[1]["wordStartsUs"])==3 and result[-1]["y"]==.69


def test_auto_export_and_real_preview_sampling(monkeypatch,tmp_path):
    job=job_stub()
    root=store.job_dir(job.id)
    job.video=media.probe(make_video(root/"v.mp4",6,180,320))
    make_png(root/"fans.png",480,270)
    job.plan.scenes.insert(0,Scene(id="old",mode="overlay",template="creator-camera",start=0,end=1.5,
                                   data={"move":"punch"}))
    job.plan.scenes.append(Scene(id="cut",mode="fullframe",template="creator-photo",start=4,end=6,
                                 data={"photo":"fans","name":"Team","value":"9","at":5}))
    monkeypatch.setattr(export.layout,"track",lambda *a:[])
    project,_,_,warnings=export.build(job,"9:16")
    assert not warnings
    assert any(t["startUs"]==0 and t["endUs"]<=1500000 for t in project["titles"])
    assert any(i["id"]=="feature-img-show" for i in project["images"])
    assert any(i["id"]=="feature-wide-cut" for i in project["images"])
    assert all(not c.get("keys") and not c.get("transition") for c in project["clips"])
    assert all(not i.get("keys") for i in project["images"])
    if config.VALIDATOR.exists():
        rel,issues=export.export_bundle(job,"9:16")
        assert not issues
        n=review.frames(job,root/rel,tmp_path)
        assert 8<=n<=60 and (tmp_path/"edit-01.png").exists()
    job.plan.scenes[-1].data["photo"]="unknown"
    project,_,_,warnings=export.build(job,"9:16")
    assert warnings and not any(i["id"]=="feature-wide-cut" for i in project["images"])


def test_delayed_type_can_reveal_a_phrase_but_never_split_a_score(tmp_path):
    kit=native.Media(None,None,None,None,(1080,1920),tmp_path)
    scene=job_stub().plan.scenes[0]
    for text,requested,expected in [("Last over","word_reveal","word_reveal"),("170 to 180","word_reveal","none"),
                                    ("No playoffs","fade","fade"),("Last over","zoom","none")]:
        scene.data.update(value=text, effect=requested)
        title=features._headlines(scene,0,5_000_000,kit)[-1]
        assert title["entrance"]["preset"]==expected and title["startUs"]==3_000_000


@pytest.mark.parametrize("canvas",[(1080,1920),(1920,1080)])
def test_white_card_uses_editable_layers_and_reserves_the_payoff(canvas,tmp_path):
    scene=job_stub().plan.scenes[0]
    scene.data.update(treatment="card",name="Naman Dhir",detail="Batting No. 5",
                      value="Middle order",position=5,total=12)
    photo=tmp_path/"portrait.png"
    make_png(photo,480,720)
    kit=native.Media(None,None,lambda key,path:key,lambda *_:(.25,.13,.7,.46),
                     canvas,tmp_path,photo_file=lambda _:photo)
    m=features.overlay(scene,1500000,4000000,kit)
    assert [i["sourceId"].split("-")[1] for i in m.images]==["plate","photo"]
    assert [t["startUs"] for t in m.titles]==[1500000,1500000,3000000]
    assert all(t["y"]>.46 and t["endUs"]==4000000 for t in m.titles)
    assert all(i["entrance"]["preset"]=="none" and not i.get("keys") for i in m.images)
    with Image.open(tmp_path/(m.images[0]["sourceId"]+".png")) as im:
        assert im.getpixel((546,360))[:3]==(230,169,36)
    kit.photo_file=lambda _:None
    scene.data["total"]=0
    missing=features.overlay(scene,1500000,4000000,kit)
    assert len(missing.images)==1 and missing.titles[1]["wrapWidth"]>m.titles[1]["wrapWidth"]
    kit.face=lambda *_:(.1,.04,.9,.84)
    blocked=features.overlay(scene,1500000,4000000,kit)
    assert not blocked.images and not blocked.titles


def test_white_card_bundle_survives_import_validation(monkeypatch):
    job=job_stub()
    root=store.job_dir(job.id)
    job.video=media.probe(make_video(root/"v.mp4",6,180,320))
    make_png(root/"fans.png",480,270)
    job.plan.scenes[0].data.update(treatment="card",purpose="player_stat",name="Naman Dhir",detail="Innings",value="45 runs")
    monkeypatch.setattr(export.layout,"track",lambda *a:[])
    project,_,_,warnings=export.build(job,"9:16")
    assert not warnings
    assert len([t for t in project["titles"] if t["id"].startswith("sg-info-")])==3
    assert not any(t.get("captionGroupId") and 1500000<=t["startUs"]<4000000 for t in project["titles"])
    if config.VALIDATOR.exists():
        _,issues=export.export_bundle(job,"9:16")
        assert not issues


@pytest.mark.parametrize("data,expected",[
    (dict(purpose="lineup",name="Naman Dhir",value="No. 5"),"card"),
    (dict(purpose="player_stat",name="Naman Dhir",value="152.6 SR"),"card"),
    (dict(name="CSK",value="No playoffs"),"editorial"),
    (dict(purpose="player_stat",value="No playoffs"),"editorial"),
    (dict(purpose="player_stat",value="52 runs in a really long innings"),"editorial"),
    (dict(purpose="team_stat",value="250 runs"),"editorial"),
    (dict(name="CSK",mood="story",value="No playoffs"),"clipping"),
    (dict(mood="opinion",value="Too soon"),"clipping"),
    (dict(mood="news",name="Injury",value="Out for 3 weeks"),"clipping"),
])
def test_auto_player_card_scope(data,expected,monkeypatch):
    job=job_stub()
    scene=job.plan.scenes[0]
    scene.data.update(treatment="card",**data)
    monkeypatch.setattr(planner,"run_claude",lambda *args: {"structured_output":job.plan.model_dump()})
    plan=planner.plan_job(job,provider="claude")
    assert plan.scenes[0].data["treatment"]==expected
    assert scene.data["treatment"]=="card"  # previously approved projects are unchanged


@pytest.mark.parametrize("mood,rgb",[("story",(255,219,83)),("news",(187,48,38)),("opinion",(244,236,219))])
@pytest.mark.parametrize("canvas",[(1080,1920),(1920,1080)])
def test_clipping_reveals_only_on_cue_and_respects_face(canvas,mood,rgb,tmp_path):
    scene=job_stub().plan.scenes[0]
    scene.data.update(treatment="clipping",mood=mood,name="Selection",value="Too soon",detail="My view")
    photo=tmp_path/"photo.png"
    make_png(photo,480,270)
    kit=native.Media(None,None,lambda key,path:key,lambda *_:(.25,.14,.77,.45),
                     canvas,tmp_path,photo_file=lambda _:photo)
    m=features.overlay(scene,1500000,4000000,kit)
    shade,portrait,strip=m.images
    assert strip["startUs"]==m.titles[-1]["startUs"]==3000000
    assert strip["y"]==m.titles[-1]["y"] and portrait["y"]>.45
    assert shade["y"]==.5 and shade["width"]==1
    assert all(t["y"]>.45 and t["endUs"]==4000000 for t in m.titles)
    with Image.open(tmp_path/(strip["sourceId"]+".png")) as im:
        assert im.getpixel((12,45))[:3]==rgb
    kit.photo_file=lambda _:None
    no_photo=features.overlay(scene,1500000,4000000,kit)
    assert len(no_photo.images)==2 and no_photo.titles[1]["wrapWidth"]>m.titles[1]["wrapWidth"]
    del scene.data["value"]
    single=features.overlay(scene,1500000,4000000,kit)
    assert single.images[-1]["startUs"]==1500000
    assert single.images[-1]["y"]==single.titles[-1]["y"]
    with Image.open(tmp_path/(single.images[0]["sourceId"]+".png")) as im:
        assert im.getpixel((10,round(.40*canvas[1])))[3]==0
    kit.face=lambda *_:(.1,.04,.91,.78)
    assert not features.overlay(scene,1500000,4000000,kit).images


@pytest.mark.parametrize("value",[True,False,None])
def test_phone_opt_in(monkeypatch,value):
    job=store.save(job_stub())
    called=[]
    monkeypatch.setattr(pipeline,"submit",lambda *args:called.append(args))
    query="" if value is None else f"?visual_review={value}"
    response=TestClient(api.app).post("/jobs/auto/render"+query)
    assert response.status_code==200 and response.json()["visual_review_available"]
    assert called==[(pipeline.render_and_review,job.id,value)]


def test_explicit_choice_uses_selected_provider_and_keeps_busy(monkeypatch):
    job=job_stub()
    job.provider="codex"
    store.save(job)
    calls=[]
    def render(key,done="rendered"):
        current=store.load(key)
        current.status=done
        current.exports={"9:16":"exports/export.zip"}
        store.save(current)
    monkeypatch.setattr(pipeline,"render_and_export",render)
    monkeypatch.setattr(config,"AUTO_REVIEW",True)
    monkeypatch.setattr(pipeline,"review_job",lambda key,fix:calls.append((store.load(key).status,fix)))
    pipeline.render_and_review(job.id,False)
    assert not calls
    pipeline.render_and_review(job.id,True)
    assert calls==[("reviewing",True)]


def test_codex_receives_sheets_only(monkeypatch,tmp_path):
    job=job_stub()
    job.provider="codex"
    def frames(j,b,work,*args):
        make_png(work/"edit.png")
        return 11
    monkeypatch.setattr(review,"frames",frames)
    def run(prompt,schema,images):
        assert [p.name for p in images]==["edit.png"] and schema==review.SCHEMA
        return {"structured_output":{"summary":"OK","edit_issues":[],"photo_issues":[]},"provider":"codex"}
    monkeypatch.setattr(review,"codex_answer",run)
    result=review.review(job,tmp_path/"test.zip")
    assert result["sample_count"]==11


def test_failed_recheck_restores_original_zip_and_plan(monkeypatch):
    job=job_stub()
    job.status="reviewing"
    job.exports={"9:16":"v.zip"}
    store.save(job)
    path=store.job_dir(job.id)/"v.zip"
    path.write_bytes(b"first edit")
    found={"edit_issues":[dict(scene_id="show",problem="text",fix="shorten")],"photo_issues":[]}
    monkeypatch.setattr(review,"bundle_for",lambda j:path)
    monkeypatch.setattr(review,"review",lambda j,b:found)
    def revise(*args,**kwargs):
        changed=store.load(job.id)
        changed.plan.scenes[0].data["name"]="shorter"
        changed.exports={}
        store.save(changed)
    def broken(*args,**kwargs):
        path.write_bytes(b"broken")
        raise RuntimeError("test failure")
    monkeypatch.setattr(pipeline,"plan",revise)
    monkeypatch.setattr(pipeline,"render_and_export",broken)
    pipeline.review_job(job.id)
    result=store.load(job.id)
    assert result.status=="rendered" and result.plan==job.plan and result.exports==job.exports
    assert "test failure" in result.error and path.read_bytes()==b"first edit"


def test_fix_cannot_rewrite_unflagged_camera():
    job=job_stub()
    job.plan.scenes.append(Scene(id="hold",mode="overlay",template="creator-camera",start=4,end=6))
    change=job.plan.model_copy(deep=True)
    change.scenes[1].data={"move":"push"}
    change.scenes[0].start=0
    change.scenes[0].data["name"]="Revised"
    result=review.restrict_fixes(job.plan,change,{"edit_issues":[{"scene_id":"show"}],"photo_issues":[]})
    assert result.scenes[0].data["name"]=="Revised" and result.scenes[0].start==1.5
    assert result.scenes[1]==job.plan.scenes[1]


def test_only_named_caption_gets_corrected():
    from hfpipe.models import CaptionEdit
    plan=job_stub().plan
    revised=plan.model_copy(deep=True)
    revised.caption_edits=[CaptionEdit(cue=i,text="Final") for i in [1,2]]
    found={"edit_issues":[{"scene_id":"show","fix":"Caption cue 1, shorten"}],"photo_issues":[]}
    assert [e.cue for e in review.restrict_fixes(plan,revised,found).caption_edits]==[1]


def test_rejected_photo_keeps_binding_for_replacement(tmp_path,monkeypatch):
    job=job_stub()
    job.status="reviewing"
    job.exports={"9:16":"old.zip"}
    store.save(job)
    make_png(store.job_dir(job.id)/"fans.png")
    monkeypatch.setattr(review,"bundle_for",lambda j:None)
    checks=iter([{"photo_issues":[{"slot":"fans","problem":"solid orange"}],"edit_issues":[]},
                 {"photo_issues":[],"edit_issues":[]}])
    monkeypatch.setattr(review,"review",lambda *args:next(checks))
    monkeypatch.setattr(pipeline,"render_and_export",lambda *args,**kw:None)
    monkeypatch.setattr(pipeline,"plan",lambda *args,**kw:pytest.fail("unneeded rewrite"))
    pipeline.review_job(job.id)
    paused=store.load(job.id)
    assert paused.plan==job.plan and render.photo_file(paused,"fans") is None
    assert not api.view(paused)["assets"][0]["ready"]
    new=make_png(tmp_path/"new.png")
    result=TestClient(api.app).post("/jobs/auto/assets/fans",files={"photo":("new.png",new.read_bytes(),"image/png")})
    assert result.status_code==200 and result.json()["assets"][0]["ready"]
    assert render.photo_file(store.load(job.id),"fans").name=="fans.png"


def test_paper_photos_stay_on_their_own_rows(tmp_path):
    panel=art.Panel("paper",dict(look="paper",title="Compare",cards=[
        dict(name="A",value="12",at=2,photo="fans"),dict(name="B",value="18",at=4,photo="absent")]),
        0,6000000,(1080,1920),(0,.14,1,.555))
    kit=native.Media(lambda s:s if s=="fans" else None,None,None,None,(1080,1920),tmp_path)
    images=creator.paper_photos(panel,kit,540000,540000)
    assert list(images)==[0] and images[0]["startUs"]==540000
    titles=panel.titles(540000,540000,images)
    first,second=[t for t in titles if "-v" in t["id"]]
    assert first["wrapWidth"]<second["wrapWidth"]
    assert first["x"]+first["wrapWidth"]/2 < images[0]["x"]-images[0]["width"]/2
