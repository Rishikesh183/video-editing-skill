from conftest import make_video
from hfpipe import presenter
from hfpipe.media import probe


def test_speaking_circle_composite(tmp_path):
    gfx = make_video(tmp_path / "gfx.mp4", 2, 270, 480)
    src = make_video(tmp_path / "src.mp4", 5, 478, 850)
    out = presenter.composite(gfx, src, 1.0, 2.0, (0.35, 0.1, 0.65, 0.3), (478, 850), (540, 960), tmp_path / "out")
    info = probe(out)
    assert (info.width, info.height) == (540, 960) and info.has_audio
    assert abs(info.duration_us - 2_000_000) < 150_000
    assert presenter.composite(gfx, src, 1.0, 2.0, (0.35, 0.1, 0.65, 0.3), (478, 850), (540, 960), tmp_path / "out") == out


def test_desk_layout_leaves_room_for_the_circle():
    for canvas in ((1080, 1920), (1920, 1080)):
        (x, y, w, h), (cx, cy), dia = presenter.desk(canvas)
        W, H = canvas
        assert 0 <= x and x + w <= W and 0 <= y and y + h <= H
        r = dia * min(W, H) / 2
        if H > W:  # circle above the card
            assert cy * H + r <= y
        else:  # circle left of the card
            assert cx * W + r <= x


def test_crop_frames_head_and_shoulders():
    side, x, y = presenter._crop((0.4, 0.2, 0.6, 0.35), (1080, 1920), 400)
    assert 0 <= x <= 1080 - side and 0 <= y <= 1920 - side
    face_cy = (0.2 + 0.35) / 2 * 1920
    assert y < face_cy < y + side / 2  # face in the upper half of the circle
