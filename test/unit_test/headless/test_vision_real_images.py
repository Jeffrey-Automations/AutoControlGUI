"""Matching, checkbox, wait and diff behaviour on pictures like the ones users hand in. No Qt, no screen."""
import pytest

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")
Image = pytest.importorskip("PIL.Image")

from PIL import ImageDraw  # noqa: E402

from je_auto_control.utils.cv2_utils import template_detection as detection  # noqa: E402
from je_auto_control.utils.exception.exceptions import AutoControlFlatTemplateException  # noqa: E402
from je_auto_control.utils.form_fields.form_fields import checkbox_state  # noqa: E402
from je_auto_control.utils.match_autothresh.match_autothresh import _blob_peaks  # noqa: E402
from je_auto_control.utils.mcp_server.tools._handlers_screen import _connected_component_boxes  # noqa: E402
from je_auto_control.utils.smart_waits import waits  # noqa: E402
from je_auto_control.utils.ssim.ssim import ssim_compare  # noqa: E402
from je_auto_control.utils.visual_match import match_masked, match_template  # noqa: E402
from je_auto_control.utils.visual_regression.compare import MaskRegion, image_difference  # noqa: E402
from je_auto_control.wrapper.device_frame import DeviceFrame  # noqa: E402


def _scene():
    """A window-like picture whose colours round differently in the PNG library's own grey."""
    image = Image.new("RGB", (400, 260), (238, 241, 243))
    draw = ImageDraw.Draw(image)
    for index in range(24):
        x, y = 12 + (index % 6) * 64, 14 + (index // 6) * 60
        fill = ((index * 37) % 256, (index * 91 + 40) % 256, (index * 53 + 90) % 256)
        draw.rounded_rectangle([x, y, x + 52, y + 34], 6, fill=fill, outline=(60, 60, 70))
        draw.text((x + 6, y + 10), f"No {index}", fill=(255, 255, 255))
    return image


_BOX = (76, 74, 130, 110)


@pytest.fixture
def screen(monkeypatch):
    scene = _scene()
    monkeypatch.setattr(detection, "grab_logical", lambda *_args, **_kwargs: (scene.copy(), 0, 0))
    return scene


@pytest.mark.parametrize("save", [{}, {"gamma": 0.45455}], ids=["plain", "gAMA chunk"])
def test_a_template_saved_from_the_screen_is_found_at_the_default_threshold(screen, tmp_path, save):
    from PIL.PngImagePlugin import PngInfo
    info = PngInfo()
    if save:
        info.add(b"gAMA", (45455).to_bytes(4, "big"))
    path = tmp_path / "button.png"
    screen.crop(_BOX).save(path, pnginfo=info)
    assert detection.find_image(str(path)) == [True, list(_BOX)]
    assert list(_BOX) in detection.find_image_multi(str(path))[1]


def test_a_device_frame_finds_its_own_crop(tmp_path):
    scene = _scene()
    path = tmp_path / "button.png"
    scene.crop(_BOX).save(path)
    frame = DeviceFrame(image=scene, point_size=scene.size)
    assert frame.locate_image(str(path)) == ((_BOX[0] + _BOX[2]) // 2, (_BOX[1] + _BOX[3]) // 2)


def test_an_identical_low_contrast_spot_scores_one():
    frame = np.full((60, 60), 200, np.uint8)
    frame[20:30, 20:30] = np.arange(100, dtype=np.uint8).reshape(10, 10) % 3 + 199
    template = frame[18:34, 18:34].copy()
    scores = np.full((45, 45), 0.5, np.float32)
    scores[18, 18], scores[3, 3] = 0.991, 0.992            # what rounding left of a perfect score, and a near miss
    promoted = detection.promote_identical(frame, template, scores)
    assert promoted[18, 18] == 1.0
    assert promoted[3, 3] == np.float32(0.992)


def test_palette_and_grey_alpha_pictures_are_read_by_colour(screen):
    crop = screen.crop(_BOX).quantize(256)
    assert detection.find_image(crop, 0.98) == [True, list(_BOX)]
    grey = screen.convert("L").convert("LA").crop(_BOX)
    assert detection.find_image(grey, 0.98)[0]
    assert ssim_compare(screen.quantize(256), screen.quantize(256).convert("RGB")) == pytest.approx(1.0)


@pytest.mark.parametrize("method", ["ccoeff_normed", "ccorr_normed", "sqdiff_normed"])
def test_every_method_returns_the_best_place(method):
    scene = _scene()
    hit = match_template(scene.crop(_BOX), haystack=scene, method=method)
    assert hit is not None
    assert hit.x == _BOX[0]
    assert hit.y == _BOX[1]
    assert hit.score == pytest.approx(1.0, abs=1e-3)


def _icon(colour):
    icon = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    draw = ImageDraw.Draw(icon)
    draw.rectangle([4, 3, 8, 20], fill=(*colour, 255))
    draw.rectangle([4, 16, 19, 20], fill=(*colour, 255))
    return icon


@pytest.mark.parametrize("colour", [(20, 20, 20), (250, 250, 250), (200, 30, 40)])
def test_a_one_colour_icon_on_transparency_is_found_by_its_shape(colour):
    page = Image.new("RGB", (300, 200), (120, 160, 190))
    ImageDraw.Draw(page).rectangle([10, 10, 120, 90], fill=colour)         # a flat area of the icon's own colour
    page.paste(_icon(colour), (200, 120), _icon(colour))
    hit = match_masked(_icon(colour), haystack=page)
    assert hit is not None
    assert (hit.x, hit.y) == (200, 120)
    blank = Image.new("RGB", (300, 200), colour)
    assert match_masked(_icon(colour), haystack=blank) is None


def test_one_colour_with_nothing_masked_out_has_no_shape():
    solid = Image.new("RGBA", (10, 10), (10, 20, 30, 255))
    scene = _scene()
    with pytest.raises(AutoControlFlatTemplateException):
        match_masked(solid, haystack=scene)


def _checkbox(page, inside, outline, tick=None, side=16):
    image = Image.new("RGB", (60, 60), page)
    draw = ImageDraw.Draw(image)
    draw.rectangle([20, 20, 19 + side, 19 + side], fill=inside, outline=outline)
    if tick is not None:
        draw.line([(23, 28), (26, 32), (32, 23)], fill=tick, width=2)
    return image, {"x": 20, "y": 20, "width": side, "height": side}


@pytest.mark.parametrize("page,inside,outline,tick,expected", [
    ((255, 255, 255), (255, 255, 255), (118, 118, 118), None, "unchecked"),
    ((255, 255, 255), (255, 255, 255), (0, 0, 0), None, "unchecked"),
    ((240, 240, 240), (255, 255, 255), (90, 90, 90), (30, 30, 30), "checked"),
    ((32, 32, 32), (45, 45, 45), (150, 150, 150), None, "unchecked"),
    ((32, 32, 32), (45, 45, 45), (150, 150, 150), (240, 240, 240), "checked"),
    ((32, 32, 32), (255, 255, 255), (150, 150, 150), None, "unchecked"),
    ((243, 243, 243), (0, 95, 184), (0, 95, 184), (255, 255, 255), "checked"),
    ((255, 255, 255), (0, 95, 184), (0, 95, 184), None, "checked"),
])
def test_a_checkbox_is_read_against_its_own_background(page, inside, outline, tick, expected):
    assert checkbox_state(*_checkbox(page, inside, outline, tick)) == expected


def _frame(pixels):
    return waits.Frame(width=pixels.shape[1], height=pixels.shape[0], pixels=pixels.tobytes())


def test_frame_differences_and_colour_shares_count_pixels():
    first = np.zeros((40, 50, 3), np.uint8)
    second = first.copy()
    second[3, 4] = (9, 9, 9)
    second[5, 6, 1] = 1
    assert waits._frame_diff(_frame(first), _frame(second)) == 2
    assert waits._frame_diff(_frame(first), _frame(first)) == 0
    assert waits._color_fraction(_frame(second), (9, 9, 9), 0) == pytest.approx(1 / 2000)
    assert waits._color_fraction(_frame(second), (9, 9, 9), 255) == 1.0


def test_comparing_4k_frames_fits_between_polls():
    import time
    first = np.zeros((2160, 3840, 3), np.uint8)
    second = first.copy()
    second[::2] = 7
    started = time.perf_counter()
    assert waits._frame_diff(_frame(first), _frame(second)) == 1080 * 3840
    assert time.perf_counter() - started < 1.0             # a loop over the pixels took 1.6 s and up


def test_each_blob_gives_its_own_peak():
    scores = np.zeros((12, 12), np.float32)
    scores[1:4, 1:4], scores[2, 3], scores[8:10, 7:11] = 0.6, 0.9, 0.7
    assert _blob_peaks(scores, (scores > 0.5).astype(np.uint8)) == [
        (3, 2, pytest.approx(0.9)), (7, 8, pytest.approx(0.7))]
    assert _blob_peaks(scores, np.zeros((12, 12), np.uint8)) == []


def test_difference_overlay_and_regions():
    first = Image.new("RGB", (30, 20), (10, 10, 10))
    second = first.copy()
    second.paste((10, 60, 10), (4, 5, 8, 9))
    second.paste((200, 10, 10), (20, 0, 30, 3))
    differing, total, overlay = image_difference(first, second, masks=[MaskRegion(20, 0, 29, 2)])
    assert (differing, total) == (16, 570)
    assert overlay.getpixel((4, 5)) == (255, 0, 0)
    assert overlay.getpixel((3, 5)) == (10, 10, 10)
    mask = np.zeros((20, 30), np.uint8)
    mask[5:9, 4:8], mask[9, 8], mask[0:3, 20:30] = 1, 1, 1       # (8, 9) only touches a corner
    assert _connected_component_boxes(mask, 10) == [[20, 0, 10, 3], [4, 5, 4, 4]]


def test_captions_outside_ascii_are_drawn_with_a_font_that_has_them():
    from je_auto_control.utils.annotate import fonts
    from je_auto_control.utils.video_report.video_report import render_overlay_frame
    drawn = []
    for caption in ("登入", "確認"):
        frame = render_overlay_frame(np.zeros((120, 200, 3), np.uint8), caption, "passed")
        drawn.append(frame)
    assert any((frame == 255).all(axis=2).any() for frame in drawn)
    if fonts._covers(fonts.font_for("登入確認", 24), "登入確認"):
        assert not np.array_equal(*drawn)                    # "??" looked the same for both
