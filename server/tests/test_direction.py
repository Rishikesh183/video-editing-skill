import pytest
from PIL import Image
from conftest import make_video, make_png
from hfpipe import art, config, creator, direction, export, halfscreen, illustration, media, planner, store
from hfpipe.models import Job, Plan, Scene, Cue, MediaInfo, AssetSlot


def sample():
    return Job(id="pilot", style="creator-graphics",video=MediaInfo(file="v.mp4",duration_us=8_000_000,mime="video/mp4"),
               captions=[Cue(start=2,end=4,text="Compare 45 runs versus 60 runs")])

def test_lazy_brief(monkeypatch):
    read=direction.read
    paths=[]
    def watch(path):
        paths.append(path)
        return read(path)
    monkeypatch.setattr(direction,"read",watch)
    job=sample()
    job.script="Ink for the memory"
    job.captions.append(Cue(start=4,end=6,text="A statement about the squad announcement"))
    text=planner.build_input(job,"Keynote reveal")
    assert paths==["looks/reveal.md","looks/ink.md"]
    assert "Ink •" in text and "Axis •" not in text
    for style in ("","creator-graphics","half-screen"):
        prompt=planner.system_prompt(style)
        assert all(k+"=" in prompt for k in direction.LOOKS)
        assert len(prompt) < len(read("system.md"))
    job.script=""
    job.captions=[]
    assert not direction.guidance(job,"",None)

@pytest.mark.parametrize("text,choice",[
    ("the final ball","film"),("book typography","press"),("the flight route","route"),
    ("compare 150 vs 165","axis"),("flat illustration","process"),("Vox","paper"),
    ("his retirement and farewell","ink"),("new captain","reveal")])
def test_shortlist(text,choice):
    job=sample()
    job.captions[0].text=text
    assert direction.read(f"looks/{choice}.md") in direction.guidance(job,"",None)

def test_provider_and_replan(monkeypatch):
    job=sample()
    job.style="half-screen"
    job.script="Place the video on top"
    monkeypatch.setattr(planner,"run_claude",lambda *a:{"structured_output":{"scenes":[]}})
    monkeypatch.setattr(planner,"run_codex",lambda *a:{"structured_output":{"scenes":[]}})
    job.plan=planner.plan_job(job)
    assert job.plan.camera_position=="top"
    assert planner.plan_job(job,"keep exact names",provider="codex",revise=True).camera_position=="top"
    assert planner.plan_job(job,"flip the split",provider="codex",revise=True).camera_position=="bottom"
    assert planner.plan_job(job,"graphics on top",revise=True).camera_position=="bottom"

@pytest.mark.parametrize("aspect",[.5625,16/9])
def test_split(tmp_path,aspect):
    w,h=360,640
    assert halfscreen.layout((640,360),aspect,"top")==halfscreen.layout((640,360),aspect)
    for side,top in [("top",0),("bottom",320)]:
        lay=halfscreen.layout((w,h),aspect,side)
        stage=Image.open(halfscreen.stage_png("pitch",lay,tmp_path))
        assert lay.caption_y==.5 and not lay.circle
        assert stage.crop((0,top,w,top+h//2)).getchannel("A").getextrema()==(0,0)
        assert stage.getpixel((1,h-1 if not top else 0))[3]==255
        assert (lay.stage[1]>.5)==(side=="top")

@pytest.mark.parametrize("look,inside", [("paper",False),("axis",False),("axis",True)])
def test_creator_scene_keeps_subject_and_reserves_type_space(tmp_path,monkeypatch,look,inside):
    from hfpipe import native
    monkeypatch.setattr(creator,"render",lambda *args:tmp_path/"scene.mp4")
    kit=native.Media(lambda slot:slot,None,None,None,(1920,1080),tmp_path,size=lambda src:(360,400))
    cards=[dict(name="RCB",value="42",at=1),dict(name="MI",value="37",at=2)]
    data=dict(title="Powerplay",look=look,cards=cards)
    if inside:
        cards[0]["photo"]="rcb"
        cards[1]["photo"]="mi"
    else:
        data["photo"]="rcb"
    s=Scene(id="compare",mode="fullframe",template="creator-scene",start=0,end=5,data=data)
    moment=creator.scene(s,0,5000000,kit,None,(1920,1080),None,"card","","",lambda key,path:key,steady=True)
    assert [i["sourceId"] for i in moment.images]==(["rcb","mi"] if inside else ["rcb"])
    for i in moment.images:
        for t in moment.titles:
            if abs(t["y"]-i["y"])<.065:
                assert abs(t["x"]-i["x"]) >= (t["wrapWidth"]+i["width"])/2-.001


def rows():
    return [dict(name="Side A",value="45",at=2),dict(name="Side B",value="60",at=4)]

def test_treatment_artwork_and_cues():
    drawings=set()
    assert set(art.STYLES)==set(direction.LOOKS)
    for k in art.STYLES:
        panel=art.Panel("pair",dict(look=k,title="Powerplay",cards=rows()),1000000,5500000,(360,640),(0,.15,1,.6))
        text=panel.titles()
        assert [t["startUs"] for t in text if t["text"] in ("45","60")]==[2000000,4000000]
        assert len({t["endUs"] for t in text})==1
        drawing=panel.draw(4600000).tobytes()
        drawings.add(drawing)
        panel.draw(1100000)
        assert panel.draw(4600000).tobytes()==drawing
    assert len(drawings)==8
    assert art.ratios([("A","45",1),("B","60",2)])==[.75,1]
    for v in ("52/1","170–180","-5","8.4 overs","10%"):
        assert not art.ratios([("A",v,1),("B","60",2)])

def test_morph_has_no_gaps():
    for size in ((180,320),(320,180)):
        src=Image.new("RGB",size,"red")
        for progress in (0,.25,.5,.99,1):
            bg=Image.new("RGB",(180,320),"white")
            creator.morph(src,bg,progress,(0,.1,.12,.4))
            assert bg.getpixel((90,round(160+88*progress)))==(255,0,0)
            assert bg.getpixel((0,0))==((255,0,0) if progress==0 else (255,255,255))


def test_subject_illustrations_and_camera_gaps():
    assert illustration.motif({"title":"A swing delivery"})=="swing"
    assert illustration.motif({"title":"Powerplay overs"})=="ground"
    assert illustration.motif({"title":"Vote today"})=="none"
    assert illustration.motif({"title":"Powerplay overs","illustration":"none"})=="none"
    for kind in ("swing","ground"):
        img=Image.new("RGB",(360,640),"white")
        illustration.draw(img,"process",kind,0,.66)
        assert img.crop((0,0,360,405)).getextrema()[0]==(255,255)
        first=img.tobytes()
        illustration.draw(img,"process",kind,.8,.66)
        assert first!=img.tobytes()
    issues=[]
    creator.prepare([],12,True,issues)
    assert "camera hold" in issues[0]

@pytest.mark.parametrize("ratio",["9:16","16:9"])
def test_native_bundle(tmp_path,monkeypatch,ratio):
    job=sample()
    path=store.job_dir(job.id)
    job.video=media.probe(make_video(path/"v.mp4",8,320,180))
    make_png(path/"proof.png",600,220)
    job.plan=Plan(scenes=[
        Scene(id="stack",mode="overlay",template="creator-stack",start=0,end=1,data={"name":"Intro","value":"Example"}),
        Scene(id="beat",mode="fullframe",template="creator-scene",start=1,end=4.5,data=dict(look="axis",cards=rows(),title="Powerplay")),
        Scene(id="proof",mode="fullframe",template="creator-proof",start=5.6,end=7.25,data={"photo":"screen"})],
        assets_needed=[AssetSlot(slot="screen",description="source",file="proof.png")])
    monkeypatch.setattr(export.layout,"track",lambda *args:[])
    project,sources,_,warnings=export.build(job,ratio)
    assert not warnings
    # The late second figure holds into the free space. No flash of camera before the proof.
    assert [c["id"].split("-")[0] for c in project["clips"]]==["face","design","proof","face"]
    assert project["music"][0]["endUs"]==job.video.duration_us
    assert all(c["muted"] and "transition" not in c for c in project["clips"])
    assert project["images"][0]["sourceId"]=="photo-screen"
    captions=[t for t in project["titles"] if t.get("captionGroupId")]
    assert captions and all(t["y"]==.085 and t["wordStyle"]["pattern"]=="gold_focus" for t in captions)
    assert any(t["text"]=="60" and t["endUs"]-t["startUs"]>1000000 for t in project["titles"])
    if config.VALIDATOR.exists():
        export.export_bundle(job,ratio)
    job.plan.assets_needed[0].file=None
    project,_,_,warnings=export.build(job,ratio)
    assert warnings and len(project["clips"])==3 and not project["images"]
