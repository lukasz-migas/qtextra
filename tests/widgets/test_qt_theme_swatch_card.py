"""Tests for the theme swatch card."""

from __future__ import annotations

import pytest
from qtpy.QtCore import QSize, Qt

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_theme_swatch_card import SWATCH_CARD_SIZES, SWATCH_CARD_STYLES, QtThemeSwatchCard


@pytest.mark.parametrize("style", SWATCH_CARD_STYLES)
@pytest.mark.parametrize("theme_name", ["dark", "light", "shades_of_purple"])
def test_swatch_card_paints_every_style(qtbot, style: str, theme_name: str) -> None:
    card = QtThemeSwatchCard(None, theme_name, style=style)
    qtbot.addWidget(card)
    assert card.sizeHint() == QSize(*SWATCH_CARD_SIZES[style])
    card.resize(card.sizeHint())
    image = card.grab().toImage()
    # the middle of the card is painted with theme colors, not left transparent
    assert image.pixelColor(image.width() // 2, image.height() // 2).alpha() == 255


def test_swatch_card_title_and_tooltip(qtbot) -> None:
    card = QtThemeSwatchCard(None, "solarized_light")
    qtbot.addWidget(card)
    assert card.currentTitle() == "Solarized Light"
    assert card.toolTip() == "Solarized Light"


def test_swatch_card_rejects_unknown_style(qtbot) -> None:
    with pytest.raises(ValueError, match="Unknown swatch card style"):
        QtThemeSwatchCard(None, "dark", style="bogus")  # type: ignore[arg-type]


def test_swatch_card_set_theme_and_selected(qtbot) -> None:
    card = QtThemeSwatchCard(None, "dark")
    qtbot.addWidget(card)
    card.set_theme("light")
    assert card.theme_name == "light"
    assert card._colors["background"].getRgb()[:3] == THEMES.themes["light"].background.as_rgb_tuple()[:3]
    assert not card.isSelected()
    card.set_selected(True)
    assert card.isSelected()


def test_swatch_card_click_emits_theme_name(qtbot) -> None:
    clicked: list[str] = []
    card = hp.make_theme_swatch_card(None, "dracula", style="pill", func=clicked.append)
    qtbot.addWidget(card)
    card.resize(card.sizeHint())
    card.show()
    qtbot.mouseClick(card, Qt.MouseButton.LeftButton)
    assert clicked == ["dracula"]
