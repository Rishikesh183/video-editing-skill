import base64
import io
import json

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from hfpipe import api, config, press, seo, store, voice
from hfpipe.models import AssetSlot, Job, MediaInfo, Plan


@pytest.mark.parametrize("ratio", list(press.SIZES))
@pytest.mark.parametrize("layout", press.LAYOUTS)
def test_all_sizes_and_templates(ratio, layout):
    spec = press.Design(layout=layout, ratio=ratio, headline="Zimbabwe", accent="ODI squad", credit="Zimbabwe Cricket",
                        detail="A three match series against India", names=["Tadiwanashe Marumani"]*15 if layout=="squad" else [])
    photo = Image.new("RGBA", (650, 360), "green")
    data = press.render(spec, photo)
    with Image.open(io.BytesIO(data)) as jpg:
        assert jpg.size == press.SIZES[ratio] and jpg.format == "JPEG"


def test_cover_uses_job_photo_and_survives_seo_rewrites(monkeypatch):
    job = Job(id="post1",video=MediaInfo(file="in.mp4",mime="video/mp4",duration_us=30000000),
              script="India name squad",ratios=["9:16"],plan=Plan(scenes=[],theme="navy",
              assets_needed=[AssetSlot(slot="player",description="batting",file="assets/player.png")]))
    store.save(job)
    folder=store.job_dir(job.id)/"assets"
    folder.mkdir()
    Image.new("RGB",(500,500),"red").save(folder/"player.png")
    called=[]
    def ask(*args, **kwargs):
        called.append(args[1])
        return {"youtube":{"title":"India name squad"},"instagram":{"caption":"Details"},
                "thumbnail":{"slot":"player","layout":"split","headline":"INDIA","accent":"SQUAD"}}
    monkeypatch.setattr(voice,"ask_claude",ask)
    out=seo.write(job.id)
    assert called == ["seo"] and out["thumbnail"]["theme"]=="navy" and out["thumbnail"]["hasPhoto"]
    client=TestClient(api.app)
    for fmt,shape in [("portrait","9:16"),("landscape","16:9")]:
        result=client.get(f"/jobs/{job.id}/thumbnail/{fmt}")
        assert result.headers["content-type"]=="image/jpeg"
        image=Image.open(io.BytesIO(result.content))
        assert image.size==press.SIZES[shape]
        assert image.getpixel((int(image.width*.85), int(image.height*.25)))[0]>230
    assert client.get(f"/jobs/{job.id}/thumbnail/other").status_code==404
    assert client.get("/jobs/post2/thumbnail/portrait").status_code==404
    assert client.get("/jobs/post1").json()["seo"]["thumbnail"]["version"] == out["thumbnail"]["version"]
    monkeypatch.setattr(press,"render",lambda *a: (_ for _ in ()).throw(ValueError("bad picture")))
    assert seo.write(job.id)["thumbnail_error"]
    assert seo.load(job.id)["instagram"]["caption"]=="Details"
    assert client.get(f"/jobs/{job.id}/thumbnail/portrait").status_code==404


def test_design_auth_and_proof_does_not_call_planner(monkeypatch):
    client=TestClient(api.app)
    monkeypatch.setattr(config,"API_TOKEN","test-token")
    assert client.post("/press/plan",data={"story":"Sunil Gavaskar"}).status_code==401
    client.headers["Authorization"]="Bearer test-token"
    story='Sunil Gavaskar said, "Nitish should bat at 6."'
    def ask(*args,**kwargs):
        assert args[1]=="news-post" and "Gavaskar" in args[3] and kwargs["model"]==config.SEO_MODEL
        return {"layout":"quote","headline":"Batting order","detail":"Nitish should bat at 6.","credit":"Sunil Gavaskar"}
    monkeypatch.setattr(voice,"ask_claude",ask)
    result=client.post("/press/plan",data={"story":story})
    assert result.status_code==200 and result.json()["layout"]=="quote"
    monkeypatch.setattr(voice,"ask_claude",lambda *a,**k:pytest.fail("AI during proof"))
    data={"design":result.text}
    response=client.post("/press/render",data=data)
    assert response.status_code==200
    jpeg=base64.b64decode(response.json()["jpeg"])
    assert Image.open(io.BytesIO(jpeg)).size==(1080,1350)
    buf=io.BytesIO()
    Image.new("RGB",(320,500),"blue").save(buf,"PNG")
    photo=client.post("/press/render",data=data,files={"photo":("p.png",buf.getvalue(),"image/png")})
    assert photo.status_code==200 and photo.json()["jpeg"] != response.json()["jpeg"]
    assert client.post("/press/render",data=data,files={"photo":("p.png",b"bad","image/png")}).status_code==422
    assert client.post("/press/render",data={"design":json.dumps({"zoom":9})}).status_code==422


def test_no_fabricated_squad_number_or_quote():
    with pytest.raises(ValueError):
        press.from_ai({"headline":"News","layout":"quote","detail":"scores runs","credit":"Captain"},
                      "Captain scores runs")
    assert press.from_ai({"headline":"News","layout":"quote","detail":"We will bat","credit":"Captain"},
                         "Captain said “We will bat”").detail=="We will bat"
    for bad in [{"names":["Unknown"],"layout":"squad"},{"detail":"Made 150"},
                {"layout":"quote","detail":"Different words","credit":"Captain"}]:
        with pytest.raises(ValueError):
            press.from_ai({"headline":"News",**bad},"Captain scores runs")
    with pytest.raises(ValueError):
        press.render(press.Design(layout="news",headline="Runs",names=["Player"]))
    with pytest.raises(ValueError):
        press.resolve_story("https://somewhere.invalid/status/123456789")


def test_cached_background_never_carries_over_a_photo():
    spec=press.Design(layout="split", headline="India")
    plain=press.render(spec)
    assert plain!=press.render(spec, Image.new("RGBA",(300,600),"red"))
    assert plain==press.render(spec)


def test_x_import_is_text_only_and_keeps_pasted_roster(monkeypatch):
    def fetch(url,timeout):
        assert url.startswith("https://cdn.syndication.twimg.com/tweet-result?") and url.endswith("123456789")
        return io.BytesIO(b'{"text":"India squad https://t.co/abc"}')
    monkeypatch.setattr("urllib.request.urlopen",fetch)
    assert press.resolve_story("https://x.com/cricmawa/status/123456789?a=1\nA\nB")=="India squad\nA\nB"
