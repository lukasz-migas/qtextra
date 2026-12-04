import pytest
from qtpy import API_NAME, PYQT_VERSION, PYSIDE_VERSION

from qtextra.utils import utilities
from qtextra.utils.qt import qt_might_be_rich_text
from qtextra.utils.utilities import get_system_info


def test_system_info_includes_binding_version() -> None:
    version = PYSIDE_VERSION if API_NAME == "PySide6" else PYQT_VERSION
    assert version
    assert f"{API_NAME}: {version}" in get_system_info()


def test_system_info_skips_opengl_query_without_opengl(monkeypatch: pytest.MonkeyPatch) -> None:
    """On platforms without OpenGL (e.g. 'offscreen') vispy's GL query segfaults, so it must not run."""
    vispy = pytest.importorskip("vispy")

    def _fail() -> str:
        raise AssertionError("vispy.sys_info must not be called without OpenGL")

    monkeypatch.setattr(utilities, "_has_opengl", lambda: False)
    monkeypatch.setattr(vispy, "sys_info", _fail)
    get_system_info.cache_clear()
    try:
        assert "OpenGL is not available on this Qt platform" in get_system_info()
    finally:
        get_system_info.cache_clear()


def test_has_opengl_returns_bool(qapp) -> None:
    assert isinstance(utilities._has_opengl(), bool)


def test_rich_text_detection() -> None:
    assert qt_might_be_rich_text("<b>text</b>")
    assert not qt_might_be_rich_text("plain text")
