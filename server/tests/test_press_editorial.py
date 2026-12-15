import io
import json

from PIL import Image
import pytest

from hfpipe import config, press, voice


def test_recent_layouts_are_bounded_anonymous_and_do_not_change_repeated_proofs(monkeypatch):
    prompts = []

    def plan(job_id, step, system, prompt, schema, **kwargs):
        prompts.append(json.loads(prompt))
        return {"layout":"announcement", "theme":"navy", "headline":"Private name",
                "accent":"New coach", "photo":"Private picture", "credit":"Private source"}

    monkeypatch.setattr(voice, "ask_claude", plan)
    first = press.plan("Private story")
    original = press.render(first)
    second = press.plan("Next story")
    assert prompts[0]["recent_designs"] == []
    assert prompts[1]["recent_designs"] == [["announcement","classic","navy"]]
    assert second.variant == "alternate"
    assert press.render(first) == original != press.render(second)
    assert len(press._recent()) == 2
    for _ in range(8):
        press.plan("Another appointment")
    history = config.DATA / "press-history.json"
    assert len(json.loads(history.read_text())) == 6
    assert "Private" not in history.read_text()
    history.write_text("incomplete")
    assert press.plan("New appointment").variant == "classic"


@pytest.mark.parametrize("layout", ["breaking", "news", "announcement", "split"])
def test_sensational_rumour_does_not_get_breaking_or_announcement(layout):
    source = "BREAKING: The Ledger reports that Noor could join North CC. There is no confirmation."
    data = {"layout":layout, "headline":"Noor", "accent":"Could join North CC", "credit":"The Ledger"}
    assert press.from_ai(data,source).layout == "report"
    with pytest.raises(ValueError, match="unconfirmed"):
        press.from_ai({**data,"accent":"Joins North CC"},source)
    with pytest.raises(ValueError, match="source"):
        press.from_ai({**data,"credit":"Someone else"},source)


def test_news_is_not_upgraded_to_an_alert_or_a_pending_squad_without_evidence():
    alert = {"layout":"breaking","headline":"Training resumes"}
    assert press.from_ai(alert,"The club resumes training.").layout == "news"
    assert press.from_ai(alert,"BREAKING: Training resumes.").layout == "breaking"
    squad = {"layout":"squad", "headline":"North CC", "accent":"Squad", "detail":"For the final"}
    assert press.from_ai(squad,"North CC announced a squad.").detail == squad["detail"]
    waiting = press.from_ai(squad,"North CC announced a squad. The list is not available yet.")
    assert "pending" in waiting.detail and waiting.names == []
    assert press.render(waiting) != press.render(waiting.model_copy(update={"layout":"news"}))


@pytest.mark.parametrize("layout", press.LAYOUTS)
@pytest.mark.parametrize("ratio", list(press.SIZES))
def test_both_compositions_fit_and_retain_optional_photos(layout, ratio):
    spec = press.Design(layout=layout, ratio=ratio, theme="navy", headline="North County", accent="New captain",
                        detail="The club announced the change on Monday.", credit="County Cricket",
                        names=["A very long player name"] * 15 if layout=="squad" else [])
    classic = press.render(spec)
    alt = spec.model_copy(update={"variant":"alternate"})
    alternate = press.render(alt)
    assert classic != alternate
    with Image.open(io.BytesIO(alternate)) as image:
        assert image.size == press.SIZES[ratio]
    photo=Image.new("RGBA",(310,470),"red")
    assert press.render(alt,photo) != alternate


@pytest.mark.parametrize("layout", ["breaking","announcement","squad","news","split"])
def test_single_line_heading_only_prints_once(layout, monkeypatch):
    from hfpipe import press_art
    original = press_art._block
    labels = []

    def capture(draw, box, text, *args, **kwargs):
        labels.append(text.strip().upper())
        return original(draw, box, text, *args, **kwargs)

    monkeypatch.setattr(press_art, "_block", capture)
    for variant in (["alternate"] if layout in ("news","split") else ["classic","alternate"]):
        for key in ("headline","accent"):
            labels.clear()
            press.render(press.Design(layout=layout, variant=variant, **{key:"North CC"}))
            assert labels.count("NORTH CC") == 1


def test_cover_schema_stays_independent():
    assert press.schema(True)["properties"]["layout"]["enum"] == ["news", "split", "stat"]
    assert "breaking" in press.schema()["properties"]["layout"]["enum"]
    assert press.from_ai({"headline":"Runs", "layout":"news"},"BREAKING: test",cover=True).layout == "news"
