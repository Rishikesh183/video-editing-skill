import io
import json
from types import SimpleNamespace

from PIL import Image
import pytest
from fastapi.testclient import TestClient

from hfpipe import api, config, photo, voice

ANSWER = {"tagLeft": "IPL 2026", "tagRight": "MI vs CSK", "headline": "The {GOAT.}", "name": "Jasprit Bumrah",
          "hero": "4/8", "heroLabel": "Best IPL figures", "stats": [{"value": "2.00", "label": "Economy"}],
          "balls": ["0", "W", "4", "x"], "footerLeft": "4 – 1 – 8 – 1", "footerRight": "Overs · Maidens · Runs · Wickets",
          "players": [], "accent": "#D4A017", "base": "not-a-colour", "working": "8/4 = 2.00"}


def test_plan_is_cached_and_cleaned(monkeypatch):
    calls = []

    def ask(job_id, step, system, prompt, schema, **kw):
        calls.append((step, kw["effort"]))
        return dict(ANSWER)
    monkeypatch.setattr(voice, "ask_claude", ask)
    first = photo.plan("Bumrah 4-1-8-1 against CSK")
    again = photo.plan("Bumrah 4-1-8-1 against CSK  ")
    assert calls == [("photo-post", config.PHOTO_EFFORT)]
    assert first["balls"] == ["0", "W", "4"] and first["base"] == "#0b0c0e" and not first["cached"]
    assert again["cached"] and again["hero"] == "4/8"
    photo.plan("Bumrah 4-1-8-1 against CSK", fresh=True)
    assert len(calls) == 2


def test_clean_drops_broken_accent_markup_and_long_fields():
    out = photo.clean({**ANSWER, "headline": "The {big three", "hero": "123456789", "stats": [{"value": ""}]})
    assert out["headline"] == "The big three" and out["hero"] == "1234567" and out["stats"] == []


def test_route(monkeypatch):
    monkeypatch.setattr(config, "API_TOKEN", "test-token")
    monkeypatch.setattr(voice, "ask_claude", lambda *a, **k: dict(ANSWER))
    client = TestClient(api.app)
    client.headers["Authorization"] = "Bearer test-token"
    r = client.post("/photo/plan", data={"story": "Bumrah 4-1-8-1 against CSK"})
    assert r.status_code == 200 and r.json()["headline"] == "The {GOAT.}"
    assert client.post("/photo/plan", data={"story": "short"}).status_code == 422


def _row(name, value, tiles, color="#1E5BC6"):
    return {"name": name, "sub": "IPL", "value": value, "color": color,
            "tiles": [{"top": "IPL", "main": f"'{i:02d}"} for i in range(tiles)]}


def test_rows_are_ranked_and_miscounts_are_flagged():
    out = photo.clean({**ANSWER, "working": "", "rows": [
        _row("Sunrisers", "4", 4, "#E8651E"), _row("Mumbai Indians", "13", 12), _row("Knight Riders", "10", 10, "bad")]})
    assert [r["name"] for r in out["rows"]] == ["Mumbai Indians", "Knight Riders", "Sunrisers"]
    assert out["rows"][1]["color"] == "#D4A017"  # a broken colour falls back to the accent
    assert out["working"] == "Check Mumbai Indians: number 13 but 12 tiles."


def test_one_row_is_not_a_ranking_and_text_values_keep_their_order():
    assert photo.clean({**ANSWER, "rows": [_row("MI", "13", 13)]})["rows"] == []
    out = photo.clean({**ANSWER, "rows": [_row("B", "n/a", 0), _row("A", "9", 0)]})
    assert [r["name"] for r in out["rows"]] == ["B", "A"]


def test_schema_asks_for_the_check_and_message_first():
    assert list(photo.SCHEMA["properties"])[:2] == ["working", "message"]
    assert set(photo.SCHEMA["required"]) == set(photo.SCHEMA["properties"])


def test_team_sheet_preserves_roles_order_and_uncertainty():
    names = ["Rao (C)", "Lee (WK)"] + [f"Player {i}" for i in range(3, 12)]
    source = "Predicted XI: " + ", ".join(names) + ". Impact sub: Khan"
    data = {**ANSWER, "layout": "xi", "lineup": names, "headline": "Predicted XI", "dek": "Impact sub: Khan"}
    result = photo.clean(data, source)
    assert result["lineup"] == names and not result["hero"] and not result["balls"]
    assert result["dek"] == "Impact sub: Khan"
    for invalid in (names[::-1], names + ["Khan"], ["Invented"], []):
        with pytest.raises(ValueError):
            photo.clean({**data, "lineup": invalid}, source)
    partial = photo.clean({**data, "lineup": names[:3]}, source)
    assert "Partial" in partial["tagLeft"] and "3 starters" in partial["working"]
    assert photo.clean({**data, "layout": "squad", "lineup": names + ["Khan"]}, source)["lineup"][-1] == "Khan"


def test_exact_quote_and_report_guards():
    data = {"layout": "quote", "credit": "Rao", "dek": "We will bat."}
    assert photo.clean(data, 'Rao said “We will bat.”')["dek"] == "We will bat."
    for bad in ('Rao said they would bat.', 'Lee said "We will bat."', 'Rao said "We could bat."'):
        with pytest.raises(ValueError):
            photo.clean(data, bad)
    assert photo.clean({**data, "layout": "statement"}, "Rao said they would bat.")["credit"] == "Rao"
    assert photo.clean({"layout": "news", "tagLeft": "Breaking"}, "Training resumes")["tagLeft"] == "News"
    with pytest.raises(ValueError):
        photo.clean({"layout": "news", "headline": "Rao out for 6 weeks"}, "Rao out for 3 weeks")
    news = {"layout": "news", "headline": "Rao could join North"}
    assert photo.clean(news, "Rao is reportedly in talks with North")["tagLeft"] == "Unconfirmed report"
    with pytest.raises(ValueError):
        photo.clean({**news, "headline": "Rao joins North"}, "Rao could join North")


def test_preview_upload_is_bounded_and_never_uses_story_cache(monkeypatch):
    client = TestClient(api.app)
    monkeypatch.setattr(config, "API_TOKEN", "test-token")
    client.headers["Authorization"] = "Bearer test-token"
    calls = []

    def fake(*args, **kwargs):
        calls.append(kwargs.get("images", []))
        return {"layout": "news", "headline": "Rain delays toss", "leadPhoto": 2, "showFull": True, "focusX": 75, "focusY": -1}
    monkeypatch.setattr(voice, "ask_claude", fake)
    buf = io.BytesIO()
    Image.new("RGB", (160, 120), "blue").save(buf, "JPEG")
    part = ("previews", ("one.jpg", buf.getvalue(), "image/jpeg"))
    data = {"story": "Toss delayed due to rain"}
    def send(files):
        return client.post("/photo/plan", data=data, files=files)
    assert not send([]).json()["reviewed"]
    assert send([part]).json()["leadPhoto"] == 0
    two = send([part, part]).json()
    assert two["leadPhoto"] == 2 and two["showFull"] and two["focusX"] == 75 and two["focusY"] == 35
    assert send([]).json()["cached"]
    assert send([part]*4).status_code == 422
    assert send([("previews", ("bad.jpg", b"broken"))]).status_code == 422
    assert [len(c) for c in calls] == [0, 1, 2]


def test_previews_sent_inline_without_read_tools(monkeypatch):
    def run(cmd, **kwargs):
        assert cmd[cmd.index("--tools")+1] == ""
        for flag in ("--input-format", "--output-format"):
            assert cmd[cmd.index(flag)+1] == "stream-json"
        content = json.loads(kwargs["input"])["message"]["content"]
        assert content[-1]["source"]["media_type"] == "image/jpeg"
        return SimpleNamespace(returncode=0, stdout='{"type":"system"}\n{"type":"result","structured_output":{"layout":"news"}}\n')
    monkeypatch.setattr(config, "run_claude_cli", run)
    monkeypatch.setattr(voice.usage, "record", lambda *args: None)
    assert photo.plan("The toss was delayed", previews=[b"jpeg"])["layout"] == "news"
