from PIL import Image
import pytest

from hfpipe import native, speech, export, halfscreen as hs
from hfpipe.models import Cue, Job, Plan, Scene, MediaInfo


def test_fallback_and_no_transcript():
    rapid=[Cue(start=1,end=2,text="one two three four five six seven eight")]
    assert speech.choose([], "punch")=="none"
    assert speech.choose(rapid,existing=True)=="none"
    assert speech.choose(rapid,genre="sports")=="boxed"
    assert speech.choose(rapid,"signal_type")=="signal_type"
    cue=[Cue(start=1,end=4,text="one two three four")]
    assert [speech.choose(cue,genre=g) for g in ("sports","tutorial","history","interview")]==[
        "punch","signal_type","paper_mark","soft_rise"]


@pytest.mark.parametrize("preset", ["boxed","clean","soft_rise","punch","signal_type","paper_mark"])
def test_full_frame_captions_keep_source_words(preset):
    text="They scored 52 runs. The chase starts now"
    job=Job(id="new",video=MediaInfo(file="clip.mp4",mime="video/mp4",duration_us=5_000_000),
            plan=Plan(scenes=[],caption_preset=preset),captions=[Cue(start=0,end=5,text=text)])
    look=speech.style(preset,True)
    out=export._caption_titles(job,5_000_000,portrait=True,style=look)
    assert " ".join(t["text"] for t in out)==text
    assert all(t["entrance"]["preset"]=="none" and t["y"]==.69 for t in out)
    if preset in speech.MOTION:
        assert any("52 runs" in t["text"] for t in out)
        assert all(len(t["text"].split()) <= (3 if preset=="punch" else 4) for t in out)
    assert speech.style(preset,False)["y"]==.81


def test_cutouts_switch_sides_or_keep_the_frame_clear(tmp_path):
    photo=tmp_path/"object.png"
    obj=Image.new("RGBA",(100,120))
    obj.paste("yellow",(20,10,80,110))
    obj.save(photo)
    media=native.Media(lambda _:None,lambda _:None,lambda key,path:key,lambda a,b:(.55,.2,.98,.7),
                       (1080,1920),tmp_path,photo_file=lambda slot:photo)
    scene=Scene(id="obj",start=1,end=4,mode="overlay",template="player-cutout",
                data={"place":"cutout_right","players":["a"],"at":[1.2]})
    def build():
        return native.build(scene,1_000_000,3_000_000,True,9/16,0,media)
    m,_=build()
    assert m.images[0]["x"]<.5 and m.images[0]["startUs"]==1_200_000
    assert "blocked" in build()[1]
    media.occupied.clear()
    media.face=lambda a,b:(.43,.2,.57,.6)
    scene.data.update(players=["a","b"],at=[1.2,2.0])
    m,_=build()
    assert [layer["startUs"] for layer in m.images]==[1_200_000,2_000_000]
    assert m.images[0]["x"]>.5>m.images[1]["x"]
    assert {layer["endUs"] for layer in m.images}=={4_000_000}
    obj.convert("RGB").save(photo)
    assert "transparent" in build()[1]


def test_match_desk_cue_order_without_photos(tmp_path):
    kit=hs.Kit(hs.layout((1080,1920),9/16),hs.theme("teal"),tmp_path,lambda key,p:key,lambda _:None,lambda _:None)
    data={"label":"Powerplay runs","cards":[{"name":"MI","value":"48","at":3},{"name":"CSK","value":"52","at":5}]}
    images,titles,_=hs.build("stage-duel","p",data,0,8_000_000,kit)
    assert len(images)==1
    values=[t for t in titles if t["id"].startswith("sg-value")]
    assert [t["text"] for t in values if t["startUs"]<=4_000_000]==["48"]
    assert [t["text"] for t in values if t["startUs"]<=6_000_000]==["48","52"]
    assert values[0]["x"]<.5<values[1]["x"]
    assert all(t["endUs"]==8_000_000 and t["y"]<.46 for t in values)


def test_successive_comparisons_and_one_supported_score(tmp_path):
    def duel(i, cards):
        return Scene(id=str(i),start=i*5,end=(i+1)*5,mode="overlay",template="stage-duel",
                     data={"label":"Powerplay runs","cards":[dict(name=k,value=v,at=i*5+j+1)
                                                           for j,(k,v) in enumerate(cards)]})
    original=[duel(0,[("MI",48),("CSK",52)]),duel(1,[("CSK",60),("MI",50)]),
              duel(2,[("MI",32),("CSK",40)])]
    scenes=hs.hold_until_next(original)
    assert [[c["name"] for c in s.data["cards"]] for s in scenes]==[["MI","CSK"]]*3
    assert scenes[1].data["cards"][0]["at"]==7
    assert original[1].data["cards"][0]["name"]=="CSK"
    kit=hs.Kit(hs.layout((1080,1920),9/16),hs.theme("teal"),tmp_path,lambda key,p:key,lambda _:None,lambda _:None)
    single=duel(0,[("MI",48),("CSK",None)])
    _,titles,_=hs.build("stage-duel","t",single.data,0,5_000_000,kit)
    assert {t["text"] for t in titles}=={"Powerplay runs","MI","48"}
    assert next(t for t in titles if t["text"]=="48")["startUs"]==1_000_000


def test_long_read_holds_the_turn_and_serif_when_photo_is_skipped(tmp_path):
    kit=hs.Kit(hs.layout((1080,1920),9/16),hs.theme("claret"),tmp_path,lambda key,p:key,lambda _:None,lambda _:None)
    data=dict(title="New staff",highlight="Named",reveal_at=3.75,photo="missing")
    images,titles,_=hs.build("stage-story","t",data,0,6_000_000,kit)
    assert not images and all(t["font"]=="playfair" for t in titles)
    assert [t["startUs"] for t in titles]==[0,3_750_000]
    assert all(t["endUs"]==6_000_000 for t in titles)


def test_paired_title_gives_way_to_verdict_on_the_spoken_cue(tmp_path):
    kit=hs.Kit(hs.layout((1080,1920),9/16),hs.theme("teal"),tmp_path,lambda key,p:key,lambda _:None,lambda _:None)
    data=dict(title="Coaching",highlight="Staff",sub="The call",stamp="Changed",stamp_at=3.5)
    _,titles,_=hs.build("stage-title","a",data,0,5_000_000,kit)
    hs.sequence_titles(titles,kit.lay)
    assert [t["text"] for t in titles if t["startUs"]<=3_400_000<t["endUs"]]==["Coaching","Staff"]
    assert {t["text"] for t in titles if t["startUs"]<=3_500_000<t["endUs"]}=={"The call","Changed"}
    assert max(sum(t["startUs"]<=at<t["endUs"] for t in titles) for at in range(0,5_000_000,50_000))==2


def test_context_stays_readable_in_short_stacks(tmp_path):
    kit=hs.Kit(hs.layout((1080,1920),16/9),hs.theme("gold"),tmp_path,lambda key,p:key,lambda _:None,lambda _:None)
    for template,data,expected in [
            ("stage-title",dict(title="India",highlight="Final?",sub="Three games"),"Final?"),
            ("stage-number",dict(label="Runs",value="8",pill="Why?"),"Runs"),
            ("stage-text",dict(kicker="The fix",text="Entire coaching staff",highlight="Changed"),"Entire coaching staff")]:
        _,titles,_=hs.build(template,"t",data,0,5_000_000,kit)
        hs.sequence_titles(titles,kit.lay)
        assert any(t["text"]==expected and t["endUs"]>=2_500_000 for t in titles)
        assert all(1<=sum(t["startUs"]<=at<t["endUs"] for t in titles)<=2 for at in range(0,5_000_000,50_000))
