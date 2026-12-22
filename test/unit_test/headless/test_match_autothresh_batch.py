"""Headless tests for template matching with an automatic threshold."""
import pytest

import je_auto_control as ac

np = pytest.importorskip("numpy")
pytest.importorskip("cv2")

from je_auto_control.utils.match_autothresh import (  # noqa: E402
    auto_threshold, match_auto,
)


def _template():
    tmpl = np.zeros((24, 24), dtype=np.uint8)
    tmpl[:, :12] = 200
    return tmpl


def _haystack(*tops_lefts):
    hay = np.zeros((160, 220), dtype=np.uint8)
    tmpl = _template()
    for top, left in tops_lefts:
        hay[top:top + 24, left:left + 24] = tmpl
    return hay


def test_auto_threshold_reports_metrics():
    info = auto_threshold(_template(), haystack=_haystack((20, 30), (20, 150)))
    assert set(info) == {"threshold", "separability", "n_above"}
    # ccoeff_normed spans [-1, 1]; the cut-off just has to sit below a perfect
    # match (its exact value depends on the OpenCV build's score distribution).
    assert info["threshold"] < 1.0
    assert info["n_above"] >= 2
    # a clearly bimodal surface (matches vs background) is more separable than a
    # flat one — a relative check that is stable across OpenCV builds
    blank = auto_threshold(_template(), haystack=np.zeros((160, 220), np.uint8))
    assert info["separability"] > blank["separability"]


def _busy_screen(rng, *tops_lefts):
    """Text-like clutter in which nothing equals the target but much resembles it a little."""
    import cv2
    def blobs(height, width):
        noise = cv2.GaussianBlur(rng.integers(0, 255, (height, width), np.uint8), (0, 0), 3)
        return cv2.normalize(noise, None, 0, 255, cv2.NORM_MINMAX)

    target, clutter = blobs(30, 60), blobs(400, 600)
    for top, left in tops_lefts:
        clutter[top:top + 30, left:left + 60] = np.clip(target * 0.9 + 12, 0, 255)
    return target, clutter


@pytest.mark.parametrize("seed", range(5))
def test_the_threshold_lies_between_the_targets_and_the_clutter(seed):
    """Splitting every value of the score map put it near 0, below most of the clutter."""
    target, screen = _busy_screen(np.random.default_rng(seed), (100, 60), (300, 450))
    info = auto_threshold(target, haystack=screen)
    assert info["threshold"] > 0.6
    assert info["n_above"] == 2
    assert sorted(m.x for m in match_auto(target, haystack=screen, floor=0.0)) == [60, 450]


def _threshold_on(rng, *tops_lefts):
    target, screen = _busy_screen(rng, *tops_lefts)
    return auto_threshold(target, haystack=screen)


@pytest.mark.parametrize("seed", range(5))
def test_separability_tells_whether_the_target_is_there(seed):
    present = _threshold_on(np.random.default_rng(seed), (100, 60))
    absent = _threshold_on(np.random.default_rng(seed))
    assert absent["separability"] < present["separability"] - 0.1


def test_a_frame_the_size_of_the_target_is_one_place():
    target = _template()
    info = auto_threshold(target, haystack=target)
    assert info["n_above"] == 1
    assert len(match_auto(target, haystack=target)) == 1


def test_match_auto_finds_both_occurrences():
    matches = match_auto(_template(), haystack=_haystack((20, 30), (20, 150)),
                         floor=0.5)
    assert len(matches) == 2
    xs = sorted(m.x for m in matches)
    assert abs(xs[0] - 30) <= 1
    assert abs(xs[1] - 150) <= 1


def test_floor_prevents_noise_on_blank():
    # a blank haystack has no bimodal split; floor keeps it from matching noise
    matches = match_auto(_template(), haystack=np.zeros((160, 220), np.uint8),
                         floor=0.6)
    assert matches == []


def test_blank_separability_is_low():
    info = auto_threshold(_template(), haystack=np.zeros((160, 220), np.uint8))
    assert info["separability"] < 0.25   # no gap: do not trust the threshold


# --- wiring ---------------------------------------------------------------

def test_wiring():
    known = set(ac.executor.known_commands())
    assert {"AC_match_auto", "AC_auto_threshold"} <= known
    from je_auto_control.utils.mcp_server.tools import build_default_tool_registry
    names = {t.name for t in build_default_tool_registry()}
    assert {"ac_match_auto", "ac_auto_threshold"} <= names
    from je_auto_control.gui.script_builder.command_schema import _build_specs
    specs = {s.command for s in _build_specs()}
    assert {"AC_match_auto", "AC_auto_threshold"} <= specs


def test_facade_exports():
    for name in ("match_auto", "auto_threshold"):
        assert hasattr(ac, name)
        assert name in ac.__all__
