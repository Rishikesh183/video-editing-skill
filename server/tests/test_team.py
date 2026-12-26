import pytest
from fastapi.testclient import TestClient

from hfpipe import api, config, pipeline, planner, seo, store, team
from hfpipe.api import app
from test_api import _create, _inject_plan


@pytest.fixture
def people(monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "owner-token")
    started = []
    monkeypatch.setattr(pipeline, "submit", lambda fn, *a: started.append((fn.__name__, *a)))
    monkeypatch.setattr(seo, "start", lambda *a, **k: started.append(("seo", *a)) or True)

    def client(token):
        return TestClient(app, headers={"Authorization": f"Bearer {token}"})

    return client("owner-token"), client(team.add("Ravi")[1]), client(team.add("Sita")[1]), started


def _planned(client, tmp_path):
    job = _create(client, tmp_path)
    _inject_plan(job["id"])
    return job["id"]


def _approve(owner, job_id):
    at = next(r["at"] for r in owner.get("/team/requests").json() if r["id"] == job_id)
    return owner.post(f"/team/requests/{job_id}/approve", json={"at": at})


def test_editors_see_only_their_own_jobs(people, tmp_path):
    owner, ravi, sita, _ = people
    mine = _create(owner, tmp_path)["id"]
    his = _create(ravi, tmp_path)["id"]
    assert ravi.get("/health").json()["member"] == "Ravi" and owner.get("/health").json()["member"] == ""
    assert [j["id"] for j in ravi.get("/jobs").json()] == [his] and sita.get("/jobs").json() == []
    assert {j["id"] for j in owner.get("/jobs").json()} == {mine, his}
    for path in (f"/jobs/{his}", f"/jobs/{his}/export/portrait", f"/jobs/{his}/seo.txt"):
        assert sita.get(path).status_code == 404
    assert ravi.get(f"/jobs/{mine}").status_code == 404
    assert ravi.post(f"/jobs/{mine}/render").status_code == 404
    assert sita.post("/press/render", data={"design": '{"headline":"HI"}', "job_id": his}).status_code == 404


def test_every_route_is_closed_to_editors_unless_listed(people):
    _, ravi, _, _ = people
    for method, path in (("get", "/usage"), ("get", "/usage/dashboard"), ("get", "/lessons"), ("get", "/team/requests")):
        assert getattr(ravi, method)(path).status_code == 403, path
    assert ravi.post("/lessons", json={"text": "x"}).status_code == 403
    assert ravi.post("/photo/plan", data={"story": "a long enough story"}).status_code == 403
    assert ravi.post("/team/requests/abc/approve", json={"at": ""}).status_code == 403


def test_a_new_upload_waits_for_the_creator(people, tmp_path):
    import io

    from conftest import make_video
    from test_api import SRT

    owner, ravi, _, started = people
    with make_video(tmp_path / "in.mp4", 3, 320, 568).open("rb") as v:
        job = ravi.post("/jobs", files={"video": ("in.mp4", v, "video/mp4"), "captions": ("c.srt", io.BytesIO(SRT.encode()))},
                        data={"ratios": "9:16", "auto_plan": "true"}).json()  # as the phone sends it
    assert job["status"] == "uploaded" and job["request"]["kind"] == "plan" and started == []
    waiting = owner.get("/team/requests").json()
    assert [(w["by"], w["kind"]) for w in waiting] == [("Ravi", "plan")] and "NAMAN DHIR" in waiting[0]["captions"]
    done = _approve(owner, job["id"]).json()
    assert done["status"] == "planning" and done["request"] is None
    assert [s[:2] for s in started] == [("plan", job["id"])]
    assert owner.post(f"/team/requests/{job['id']}/approve", json={"at": waiting[0]["at"]}).status_code == 409  # a double tap runs once
    assert len(started) == 1


def test_only_ai_work_waits(people, tmp_path):
    owner, ravi, _, started = people
    job_id = _planned(ravi, tmp_path)
    for path, body, kind in ((f"/jobs/{job_id}/plan", {"notes": "more stats"}, "plan"), (f"/jobs/{job_id}/seo", {"notes": "short"}, "seo"),
                             (f"/jobs/{job_id}/render?visual_review=true", None, "render")):
        assert ravi.post(path, json=body).json()["request"]["kind"] == kind
    assert started == []
    assert _approve(owner, job_id).json()["status"] == "rendering"
    assert started == [("render_and_review", job_id, True)]
    _inject_plan(job_id)
    assert ravi.post(f"/jobs/{job_id}/render?visual_review=false").json()["status"] == "rendering"  # runs on the PC, no AI
    assert started[-1] == ("render_and_review", job_id, False)


def test_voice_render_and_review_wait(people, tmp_path):
    owner, ravi, _, started = people
    job_id = _planned(ravi, tmp_path)
    job = store.load(job_id)
    job.mode, job.exports = "voice", {"9:16": "x.zip"}
    store.save(job)
    assert ravi.post(f"/jobs/{job_id}/render").json()["request"]["kind"] == "render"
    assert ravi.post(f"/jobs/{job_id}/review", json={"fix": True}).json()["request"]["kind"] == "review"
    assert started == []
    _approve(owner, job_id)
    assert started == [("review_job", job_id, True)]


def test_an_editors_render_makes_no_ai_call(people, tmp_path, monkeypatch):
    _, ravi, _, started = people
    job_id = _planned(ravi, tmp_path)
    monkeypatch.setattr(config, "AUTO_REVIEW", True)
    monkeypatch.setattr(pipeline, "prepare", lambda job_id: None)
    monkeypatch.setattr(pipeline.render, "render_scene", lambda job, scene, ratio: {"scene_id": scene.id, "ratio": ratio, "status": "ok"})
    monkeypatch.setattr(pipeline.export, "export_bundle", lambda job, ratio: ("x.zip", []))
    monkeypatch.setattr(pipeline, "review_job", lambda *a: started.append(("review", *a)))
    for choice in (None, False):
        pipeline.render_and_review(job_id, choice)
        assert store.load(job_id).status == "rendered" and started == []


def test_a_changed_request_needs_a_fresh_look(people, tmp_path):
    owner, ravi, _, started = people
    job_id = _planned(ravi, tmp_path)
    seen = ravi.post(f"/jobs/{job_id}/plan", json={"notes": "one"}).json()["request"]["at"]
    ravi.post(f"/jobs/{job_id}/plan", json={"notes": "two"})  # moments later, while the creator reads the first
    assert owner.post(f"/team/requests/{job_id}/approve", json={"at": seen}).status_code == 409 and started == []


def test_decline_and_saved_preferences(people, tmp_path, monkeypatch):
    owner, ravi, _, started = people
    job_id = _planned(ravi, tmp_path)
    monkeypatch.setattr(planner, "remember", lambda text: (_ for _ in ()).throw(AssertionError("saved")))
    assert ravi.post(f"/jobs/{job_id}/plan", json={"notes": "x", "remember": True}).status_code == 403
    ravi.post(f"/jobs/{job_id}/plan", json={"notes": "x"})
    owner.post(f"/team/requests/{job_id}/decline", json={"reason": "Wrong video"})
    job = ravi.get(f"/jobs/{job_id}").json()
    assert job["request"] is None and "Wrong video" in job["request_note"] and started == []


def test_tokens_are_hashed_replaced_and_removed(people):
    _, ravi, _, _ = people
    assert ravi.headers["Authorization"][7:] not in (config.DATA / "team.json").read_text()
    name, fresh = team.add("ravi")  # same person, any case: the old link stops working
    assert name == "Ravi" and team.find(fresh) == "Ravi" and ravi.get("/health").status_code == 401
    assert team.remove("RAVI") and team.find(fresh) is None and not team.remove("Ravi")
    with pytest.raises(ValueError):
        team.add("a&b")


def test_the_join_page_is_public_and_the_token_stays_after_the_hash(people):
    link = team.invite("https://pc.example.ts.net/", "Ravi K", "tok")
    assert link == "https://pc.example.ts.net/join#n=Ravi%20K&t=tok"
    assert "Open CutAgent" in TestClient(app).get("/join").text
    assert api.JOIN.exists()
