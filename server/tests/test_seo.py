import io

from fastapi.testclient import TestClient

from conftest import make_video
from hfpipe import seo, voice
from hfpipe.api import app

SRT = "1\n00:00:00,000 --> 00:00:03,000\nRCB WILL RETAIN JITESH SHARMA\n\n2\n00:00:03,000 --> 00:00:06,000\nRELEASE YASH DAYAL\n"

ANSWER = {
    "youtube": {"title": "RCB Retentions 2026: My Retain or Release Calls " + "x" * 120,
                "alt_titles": ["Who will RCB retain?", "RCB retain list", "a third one"],
                "description": "RCB retentions 2026: Jitesh Sharma stays.\n\nKeywords: rcb retentions 2026",
                "keywords": ["rcb retentions 2026", "#RCB", "RCB retentions 2026", "jitesh sharma"]},
    "instagram": {"caption": "RCB retentions 2026: my calls\nJitesh stays\nComment your list",
                  "keywords": ["rcb retentions", "ipl 2026"], "alt_text": "Creator explaining RCB retentions"},
}


def test_upload_copy_is_written_cleaned_and_downloadable(tmp_path, monkeypatch):
    seen = {}

    def fake_ask(job_id, step, system, prompt, schema, **kw):
        seen.update(step=step, prompt=prompt, **kw)
        return ANSWER

    monkeypatch.setattr(voice, "ask_claude", fake_ask)
    client = TestClient(app)
    video = make_video(tmp_path / "in.mp4", 6, 320, 568)
    with video.open("rb") as v:
        job = client.post("/jobs", files={"video": ("in.mp4", v, "video/mp4"), "captions": ("c.srt", io.BytesIO(SRT.encode()))},
                          data={"auto_plan": "false", "ratios": "9:16"}).json()
    assert job["seo"] is None and job["seo_writing"] is False
    assert client.get(f"/jobs/{job['id']}/seo.txt").status_code == 404

    out = seo.write(job["id"], "shorter title")
    assert seen["step"] == "seo" and seen["model"] == "sonnet" and "JITESH" in seen["prompt"] and "shorter title" in seen["prompt"]
    yt, ig = out["youtube"], out["instagram"]
    assert len(yt["title"]) == 100 and len(yt["alt_titles"]) == 2
    assert yt["keywords"] == ["rcb retentions 2026", "RCB", "jitesh sharma"]  # no "#", no repeats
    assert ig["keywords"] == ["rcb retentions", "ipl 2026"]

    view = client.get(f"/jobs/{job['id']}").json()
    assert view["seo"]["youtube"]["title"] == yt["title"]
    text = client.get(f"/jobs/{job['id']}/seo.txt").text
    assert text.startswith("YOUTUBE") and "INSTAGRAM" in text and "Keywords:" in text and "Jitesh stays" in text
