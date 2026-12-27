"""Tests for stylesheet template helpers."""

import pytest

from qtextra.config import THEMES
from qtextra.utils.template import color_for_background, template


@pytest.mark.parametrize(
    ("background", "expected"),
    [
        ("rgb(0, 0, 0)", "#ffffff"),
        ("rgb(255, 255, 255)", "#000000"),
        ("rgb(255, 204, 102)", "#000000"),  # ayu yellow
        ("rgb(0, 185, 60)", "#000000"),  # matrix green - brightness cutoff used to pick white
        ("rgb(133, 153, 0)", "#000000"),  # solarized olive
        ("rgb(203, 75, 22)", "#ffffff"),  # solarized orange
        ("rgb(68, 71, 90)", "#ffffff"),  # dracula foreground
    ],
)
def test_color_for_background_picks_higher_contrast(background: str, expected: str) -> None:
    assert color_for_background(background) == expected


def test_template_replace() -> None:
    css = template("QWidget { color: {{ replace(secondary) }}; }", secondary="rgb(255, 204, 102)")
    assert css == "QWidget { color: #000000; }"


def test_template_replace_uses_adjusted_background() -> None:
    # dark-theme error is dark (white text), but lightened by 50% it needs black text
    css = template("QWidget { color: {{ replace_lighten(error, 50) }}; }", error="rgb(183, 52, 53)")
    assert css == "QWidget { color: #000000; }"
    # ayu success is light (black text), darkened by 15% it stays light
    css = template("QWidget { color: {{ replace_darken(success, 15) }}; }", success="rgb(186, 230, 126)")
    assert css == "QWidget { color: #000000; }"


@pytest.mark.parametrize(("theme", "expected"), [("light", "rgb(180, 180, 180)"), ("dark", "rgb(205, 205, 205)")])
def test_template_darken_or_lighten_for_theme(qapp, theme: str, expected: str) -> None:
    previous = THEMES.theme
    THEMES.theme = theme
    try:
        css = template("{{ darken_or_lighten_for_theme(foreground, 10) }}", foreground="rgb(200, 200, 200)")
    finally:
        THEMES.theme = previous
    assert css == expected
