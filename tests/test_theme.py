"""Test theme."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from qtextra.assets import ICON_PATH, STYLE_PATH, THEME_PATH
from qtextra.config import theme as theme_module
from qtextra.config.theme import DARK_THEME, LIGHT_THEME, THEMES, Theme, Themes, get_builtin_theme_data


@pytest.mark.parametrize(
    ("scheme", "expected", "expected_dark"),
    [("Dark", "dark", True), ("Light", "light", False), ("Unknown", None, None)],
)
def test_system_theme_color_scheme(
    qapp: Any, monkeypatch: Any, scheme: str, expected: str | None, expected_dark: bool | None
) -> None:
    class ColorScheme:
        Dark = 1
        Light = 2
        Unknown = 3

    class FakeApp:
        def styleHints(self) -> FakeApp:
            return self

        def colorScheme(self) -> int:
            return getattr(ColorScheme, scheme)

    monkeypatch.setattr(theme_module, "Qt", type("FakeQt", (), {"ColorScheme": ColorScheme}))
    monkeypatch.setattr(theme_module, "QApplication", type("FakeQApplication", (), {"instance": staticmethod(FakeApp)}))
    assert theme_module.get_system_theme() == expected
    assert theme_module.is_system_dark() is expected_dark


def test_system_theme_unavailable(qapp: Any, monkeypatch: Any) -> None:
    monkeypatch.setattr(theme_module, "Qt", object())
    assert theme_module.get_system_theme() is None
    assert theme_module.is_system_dark() is None


def test_system_theme_without_style_hint(qapp: Any, monkeypatch: Any) -> None:
    class FakeApp:
        def styleHints(self) -> object:
            return object()

    monkeypatch.setattr(theme_module, "Qt", type("FakeQt", (), {"ColorScheme": object()}))
    monkeypatch.setattr(theme_module, "QApplication", type("FakeQApplication", (), {"instance": staticmethod(FakeApp)}))
    assert theme_module.get_system_theme() is None


def test_system_theme_without_application(monkeypatch: Any) -> None:
    monkeypatch.setattr(
        theme_module, "QApplication", type("FakeQApplication", (), {"instance": staticmethod(lambda: None)})
    )
    assert theme_module.get_system_theme() is None


def test_themes(qtbot):
    assert THEMES, "THemes should initialized"
    assert len(THEMES.themes) >= 2, "Expected at least two themes"
    assert "dark" in THEMES.themes, "Expected theme dark"
    assert "light" in THEMES.themes, "Expected theme light"

    theme = THEMES["dark"]

    assert theme.font_size.endswith("pt")
    theme.font_size = 14
    assert theme.font_size == "14pt"

    THEMES.theme = "dark"
    theme = THEMES.active
    assert theme.name == "dark"
    assert THEMES.is_dark, "Expect dark theme."

    THEMES.theme = "light"
    theme = THEMES.active
    assert theme.name == "light"
    assert not THEMES.is_dark, "Expected light theme."
    theme.font_size = 10
    assert THEMES.get_font_size() == 10
    theme.success = "#FF00FF"
    assert THEMES.get_hex_color("success") == "#ff00ff"
    assert THEMES.get_rgb_color("success") == "rgb(255, 0, 255)"

    qss = THEMES.get_theme_stylesheet()
    assert isinstance(qss, str), "QSS should be a string"

    with qtbot.waitSignals([THEMES.evt_theme_icon_changed], timeout=500):
        theme.icon = "#00ff00"
    with qtbot.waitSignals([THEMES.evt_theme_changed], timeout=500):
        theme.font_size = 16


def test_builtin_theme_assets_are_discoverable_and_loaded():
    themes = Themes()

    asset_names = {path.stem for path in THEME_PATH.glob("*.json")}

    assert asset_names
    assert asset_names <= set(themes.available_themes())
    assert themes.available_themes()[:2] == ("light", "dark")


def test_get_builtin_theme_data_matches_compatibility_constants():
    assert get_builtin_theme_data("dark") == DARK_THEME
    assert get_builtin_theme_data("light") == LIGHT_THEME


def test_get_theme_as_dict_returns_serialized_colors():
    themes = Themes()

    theme = themes.get_theme("dark", as_dict=True)

    assert isinstance(theme["success"], str)
    assert theme["success"] == "#1ed760"
    assert isinstance(theme["info"], str)


def test_qsplitter_stylesheet_uses_centered_line_handles() -> None:
    """Ensure splitter handles are rendered as full-length lines, not icons."""
    stylesheet = Themes().get_theme_stylesheet("dark")

    vertical_start = stylesheet.index("QSplitter::handle:vertical")
    horizontal_start = stylesheet.index("QSplitter::handle:horizontal", vertical_start)
    background_start = stylesheet.index("QSplitter#with_background::handle", horizontal_start)
    splitter_handle_rules = stylesheet[vertical_start:background_start]

    assert "image:" not in splitter_handle_rules
    assert "horizontal_separator.svg" not in splitter_handle_rules
    assert "vertical_separator.svg" not in splitter_handle_rules
    assert "height: 2px;" in splitter_handle_rules
    assert "margin: 1px 0px 1px 0px;" in splitter_handle_rules
    assert "width: 2px;" in splitter_handle_rules
    assert "margin: 0px 1px 0px 1px;" in splitter_handle_rules
    assert "background: #bd93f9;" in splitter_handle_rules


def test_loading_legacy_theme_config_without_info_keeps_default(tmp_path):
    themes = Themes()
    legacy_dark = dict(DARK_THEME)
    legacy_dark.pop("info")

    config_path = tmp_path / "themes-config.json"
    config_path.write_text(
        json.dumps(
            {
                "settings": {"theme": "dark", "sync_with_time": False},
                "themes": {"dark": legacy_dark},
            }
        )
    )

    themes.load_config(config_path)

    assert themes["dark"].info.as_hex() == Theme(**DARK_THEME).info.as_hex()


def test_added_theme_emits_theme_changed(qtbot):
    themes = Themes()
    custom_theme = Theme(**{**LIGHT_THEME, "name": "custom"})
    themes.add_theme("custom", custom_theme)

    with qtbot.waitSignal(themes.evt_theme_changed, timeout=500):
        custom_theme.font_size = 16


def test_added_theme_emits_theme_added(qtbot):
    themes = Themes()

    with qtbot.waitSignal(themes.evt_theme_added, timeout=500):
        themes.add_theme("custom", Theme(**{**LIGHT_THEME, "name": "custom"}))


def test_loading_multiple_new_themes_binds_icon_updates_to_correct_theme(monkeypatch):
    themes = Themes()
    recorded = []
    monkeypatch.setattr(themes, "register_themes", lambda names=None: recorded.extend(names or []))

    themes._set_config_parameters(
        {
            "themes": {
                "custom_a": {**LIGHT_THEME, "name": "custom_a"},
                "custom_b": {**DARK_THEME, "name": "custom_b"},
            }
        }
    )

    themes["custom_a"].icon = "#123456"
    themes["custom_b"].icon = "#654321"

    assert recorded == ["custom_a", "custom_b"]


def test_setting_unknown_theme_raises_value_error():
    themes = Themes()

    with pytest.raises(ValueError, match="Unrecognized theme"):
        themes.theme = "missing-theme"


def test_get_overrides_returns_only_changed_values():
    themes = Themes()
    assert themes.get_overrides() == {}

    themes["dark"].primary = "#123456"
    themes["dark"].font_size = "20pt"
    assert themes.get_overrides() == {"dark": {"primary": "#123456"}}


def test_get_overrides_returns_custom_theme_in_full():
    themes = Themes()
    themes.add_theme("custom", Theme(**{**LIGHT_THEME, "name": "custom"}))

    overrides = themes.get_overrides()
    assert set(overrides) == {"custom"}
    assert overrides["custom"]["name"] == "custom"
    assert "font_size" not in overrides["custom"]


def test_apply_overrides_round_trip():
    source = Themes()
    source["light"].highlight = "#abcdef"
    source.add_theme("custom", Theme(**{**DARK_THEME, "name": "custom"}))

    target = Themes()
    target.apply_overrides(source.get_overrides())
    assert target["light"].highlight.as_hex() == "#abcdef"
    assert "custom" in target.themes
    assert target.get_overrides() == source.get_overrides()


def test_save_config_uses_save_handler(tmp_path, monkeypatch):
    themes = Themes()
    monkeypatch.setattr(themes, "CONFIG_DIR", tmp_path)
    received = []
    themes.save_handler = received.append

    themes.save_config()
    assert len(received) == 1
    assert received[0]["settings"]["theme"] == themes.theme
    assert not (tmp_path / themes.DEFAULT_CONFIG_NAME).exists()

    # an explicit path still writes a file
    themes.save_config(tmp_path / "explicit.json")
    assert (tmp_path / "explicit.json").exists()
    assert len(received) == 1


@pytest.mark.parametrize("path", sorted(STYLE_PATH.glob("*.qss")), ids=lambda path: path.stem)
def test_stylesheet_icons_are_bundled(path: Any) -> None:
    """Every icon in the stylesheets is shipped with qtextra, otherwise ticks and arrows are invisible."""
    names = re.findall(r"theme_{{ id }}:/{1,2}(\w+?)(?:_50)?\.svg", path.read_text())
    available = {icon.stem for icon in ICON_PATH.glob("*.svg")}
    assert set(names) <= available
