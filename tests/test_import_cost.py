"""Guard against slow optional imports when loading qtextra's config."""

from __future__ import annotations

import subprocess
import sys


def test_config_import_does_not_load_napari() -> None:
    code = "import sys, qtextra.config; print('napari' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"


def test_napari_icons_follow_theme_once_napari_is_loaded() -> None:
    from napari.utils.theme import _themes

    from qtextra.config import THEMES

    THEMES.sync_napari_icons()

    expected = THEMES.get_hex_color("icon")
    for theme in _themes.values():
        assert theme.icon.as_rgb_tuple() == type(theme.icon)(expected).as_rgb_tuple()
