"""Verify startup title type-scale rules apply immediately on first window show."""
from __future__ import annotations

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

QtWidgets = pytest.importorskip("PySide6.QtWidgets")


def test_startup_applies_type_scale_to_home_brand_and_page_titles():
    from je_auto_control.gui.main_window import AutoControlGUIUI

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = AutoControlGUIUI()
    try:
        window.show()
        app.processEvents()
        expected_base = window._user_font_pt if window._user_font_pt > 0 else window._detect_auto_font_pt()
        brand = window.findChild(QtWidgets.QLabel, "FeatureHomeBrand")
        assert brand is not None
        assert brand.font().pointSize() == expected_base + 6

        titles = [lb for lb in window.findChildren(QtWidgets.QLabel) if lb.property("role") == "pageTitle"]
        assert titles
        assert all(lb.font().pointSize() == expected_base + 6 for lb in titles)
    finally:
        window.close()
