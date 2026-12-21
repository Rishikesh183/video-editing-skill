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
