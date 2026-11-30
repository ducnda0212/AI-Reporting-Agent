"""Cửa sổ desktop: tự thu giao diện trên màn nhỏ, tìm đúng control WebView2."""
from types import SimpleNamespace

import pytest

launcher = pytest.importorskip('desktop.launcher')


def test_zoom_for_screen_shrinks_small_laptops_only():
    assert launcher.zoom_for_screen(1280) == 0.8      # 14 inch 1920x1080, Windows phóng 150%
    assert launcher.zoom_for_screen(1536) == 0.96     # phóng 125%
    assert launcher.zoom_for_screen(1920) == 1.0
    assert launcher.zoom_for_screen(900) == 0.75      # không nhỏ hơn 75%
    assert launcher.zoom_for_screen(None) == 1.0 and launcher.zoom_for_screen('x') == 1.0 and launcher.zoom_for_screen(0) == 1.0


def test_webview2_control_found_under_browser_or_form():
    wv = SimpleNamespace(ZoomFactor=1.0)
    assert launcher._webview2_control(SimpleNamespace(native=SimpleNamespace(browser=SimpleNamespace(webview=wv)))) is wv
    assert launcher._webview2_control(SimpleNamespace(native=SimpleNamespace(web_view=wv))) is wv
    assert launcher._webview2_control(SimpleNamespace(native=None)) is None


def test_auto_zoom_keeps_100_percent_on_big_screens_and_on_errors(monkeypatch):
    monkeypatch.delenv('PMO_ZOOM', raising=False)
    big = SimpleNamespace(evaluate_js=lambda js: 1920, native=None)
    assert launcher.apply_auto_zoom(big) == 1.0
    broken = SimpleNamespace(evaluate_js=lambda js: (_ for _ in ()).throw(RuntimeError('x')), native=None)
    assert launcher.apply_auto_zoom(broken) == 1.0
