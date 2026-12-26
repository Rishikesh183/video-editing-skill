import io

from PIL import Image
import pytest

from hfpipe import press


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
    assert press.cover_schema()["properties"]["layout"]["enum"] == ["news", "split", "stat"]
    assert press.cover_from_ai({"headline":"Runs", "layout":"news"},"BREAKING: test").layout == "news"
