import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from hfpipe import api, covers, press, seo, store, voice
from hfpipe.models import AssetSlot, Job, MediaInfo, Plan, Scene


@pytest.fixture
def roundup():
    shots = dict(srh_team_huddle="red", mi_team_huddle="lime", pbks_team_huddle="blue", rejected="yellow")
    job = Job(id="cover46",video=MediaInfo(file="in.mp4",mime="video/mp4",duration_us=120000000),
              script="Best and worst picks in the IPL auction for SRH, MI and PBKS. One price was 3.8 crore.",
              withheld_photos={"rejected":"wrong player"},
              plan=Plan(theme="night",scenes=[
                  Scene(id="open",start=0,end=4,mode="overlay",template="stage-title",
                        data={"title":"IPL auction picks","highlight":"Best or worst?","sub":"SRH · MI · PBKS"}),
                  Scene(id="old",start=4,end=8,mode="overlay",template="stage-title",
                        data={"title":"Removed chapter"},approved=False)],
                  assets_needed=[AssetSlot(slot=s,description=s) for s in shots]))
    store.save(job)
    folder = store.job_dir(job.id)/"assets"
    folder.mkdir()
    for slot,color in shots.items():
        Image.new("RGB",(320,180),color).save(folder/(slot+".png"))
    return job


def check_triptych(jpeg,ratio):
    with Image.open(io.BytesIO(jpeg)) as img:
        assert img.size == press.SIZES[ratio]
        for i in range(3):
            rgb = img.getpixel((round(img.width*(i+.5)/3),round(img.height*.23)))
            assert rgb[i] > 225 and sum(rgb)-rgb[i] < 20


def test_retained_photos_and_mobile_proof(roundup,monkeypatch):
    calls = []
    def plan(job,step,system,prompt,schema,**kwargs):
        calls.append(step)
        assert "srh_team_huddle (available)" in prompt and "rejected (available)" not in prompt
        assert "Removed chapter" not in prompt and "IPL auction picks / Best or worst?" in prompt
        return {"youtube":{"title":"IPL Auction Picks"},"instagram":{"caption":"Best or worst?"},
                "thumbnail":{"scope":"roundup","layout":"split","headline":"IPL auction picks",
                             "accent":"Best or worst?","detail":"SRH · MI · PBKS",
                             "slot":"srh_team_huddle","support_slots":["mi_team_huddle","pbks_team_huddle"]}}
    monkeypatch.setattr(voice,"ask_claude",plan)
    meta = seo.write(roundup.id)["thumbnail"]
    assert meta["version"].startswith("cover1-") and meta["hasPhoto"]
    client = TestClient(api.app)
    for orientation,ratio in [("landscape","16:9"),("portrait","9:16")]:
        original = client.get(f"/jobs/{roundup.id}/thumbnail/{orientation}").content
        check_triptych(original,ratio)
        # Android only sends editable fields and the version, never the server's asset list.
        design = press.Design.model_validate(meta).model_copy(update={"headline":"Auction verdict","ratio":ratio})
        data = {"design":design.model_dump_json(),"job_id":roundup.id}
        edited = base64.b64decode(client.post("/press/render",data=data).json()["jpeg"])
        assert edited != original
        check_triptych(edited,ratio)
    removed = client.post("/press/render",data={"design":design.model_dump_json()})
    assert base64.b64decode(removed.json()["jpeg"]) == press.render(design)
    data["design"] = json.dumps(dict(meta,version="cover1-stale"))
    assert client.post("/press/render",data=data).status_code == 422
    assert calls == ["seo"]


def test_incidental_price_and_explicit_rewrite(roundup):
    raw = dict(layout="stat",scope="figure",headline="IPL auction",accent="3.8 crore",slot="player")
    fixed = covers.direct(roundup,raw,roundup.script)
    assert fixed["scope"] == "roundup" and fixed["accent"] == "Best or worst?"
    assert fixed["slot"] == "srh_team_huddle" and fixed["support_slots"] == ["mi_team_huddle","pbks_team_huddle"]
    assert covers.direct(roundup,raw,roundup.script,"Focus on this price")["accent"] == "3.8 crore"
    assert covers.direct(roundup,raw,"About the 3.8 crore auction price")["layout"] == "stat"


def test_unavailable_or_duplicate_photos_are_optional(roundup):
    assert list(press.cover_photos(roundup,dict(slot="rejected",support_slots=["unknown","mi_team_huddle"]))) == ["mi_team_huddle"]
    assert len(press.cover_photos(roundup,dict(slot="mi_team_huddle",support_slots=["mi_team_huddle"]))) == 1
    (store.job_dir(roundup.id)/"assets/mi_team_huddle.png").write_bytes(b"not a photo")
    assert not press.cover_photos(roundup,dict(slot="mi_team_huddle"))


@pytest.mark.parametrize("ratio",list(press.SIZES))
def test_feature_and_type_only_covers(ratio):
    spec = press.Design(version="cover1-current",ratio=ratio,headline="Auction picks",accent="Best or worst?",
                        layout="split",variant="alternate",detail="SRH · MI · PBKS")
    plain = press.render(spec)
    spec = spec.model_copy(update=dict(layout="news",variant="classic",headline="SRH",accent="Shai Hope",detail=""))
    assert Image.open(io.BytesIO(plain)).size == press.SIZES[ratio]
    assert press.render(spec,Image.new("RGBA",(400,500),"red")) != press.render(spec)
