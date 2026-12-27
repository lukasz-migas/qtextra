"""Tests for the theme gallery button."""

from __future__ import annotations

import pytest
from qtpy.QtCore import Qt

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_button_icon import QtThemeGalleryButton
from qtextra.widgets.qt_theme_swatch_card import SWATCH_CARD_SIZES


@pytest.fixture(autouse=True)
def _restore_theme():
    previous_theme = THEMES.theme
    THEMES.theme = "light"
    yield
    THEMES.theme = previous_theme


def test_gallery_button_popup_shows_all_themes(qtbot) -> None:
    button = hp.make_theme_gallery_button(None, style="chips", columns=4)
    qtbot.addWidget(button)
    assert isinstance(button, QtThemeGalleryButton)
    assert button.currentState() == "light"

    button.set_and_show_menu()
    gallery = button.gallery
    assert gallery is not None
    assert button._menu.isVisible()
    assert list(gallery.cards) == list(THEMES.available_themes())
    assert all(card.cardStyle() == "chips" for card in gallery.cards.values())
    assert [name for name, card in gallery.cards.items() if card.isSelected()] == ["light"]

    # popup is sized as a 4-column grid
    width, height = SWATCH_CARD_SIZES["chips"]
    rows = -(-len(gallery.cards) // 4)
    assert gallery.width() == 4 * width + 3 * button.POPUP_SPACING
    assert gallery.height() == rows * height + (rows - 1) * button.POPUP_SPACING
    button._menu.close()


def test_gallery_button_click_card_activates_theme(qtbot) -> None:
    selected: list[str] = []
    button = hp.make_theme_gallery_button(None, func=selected.append)
    qtbot.addWidget(button)

    button.set_and_show_menu()
    menu = button._menu
    qtbot.mouseClick(button.gallery.cards["dracula"], Qt.MouseButton.LeftButton)

    assert selected == ["dracula"]
    assert button.currentState() == "dracula"
    assert THEMES.theme == "dracula"
    assert not menu.isVisible()


def test_gallery_button_without_auto_connect_only_emits(qtbot) -> None:
    button = QtThemeGalleryButton(auto_connect=False)
    qtbot.addWidget(button)

    button.set_and_show_menu()
    with qtbot.waitSignal(button.evt_changed) as blocker:
        button.gallery.cards["monokai"].evt_clicked.emit("monokai")

    assert blocker.args == ["monokai"]
    assert button.currentState() == "monokai"
    assert THEMES.theme == "light"

    # reopening marks the button state as selected, not the active theme
    button.set_and_show_menu()
    assert [name for name, card in button.gallery.cards.items() if card.isSelected()] == ["monokai"]
    button._menu.close()


def test_gallery_button_opens_on_click_by_default(qtbot) -> None:
    button = QtThemeGalleryButton()
    qtbot.addWidget(button)
    assert button._auto_show_menu_on_hover is False


def test_gallery_button_rejects_unknown_style(qtbot) -> None:
    with pytest.raises(ValueError, match="Unknown swatch card style"):
        QtThemeGalleryButton(style="bogus")


def test_gallery_button_popup_is_not_clipped(qtbot) -> None:
    button = QtThemeGalleryButton(columns=3)
    qtbot.addWidget(button)
    button.set_and_show_menu()
    menu = button._menu
    container = button.gallery.parentWidget()
    # show() alone would cap the menu at 2/3 of the screen width and cut off the last column
    assert menu.width() >= container.sizeHint().width()
    menu.close()


def test_gallery_button_opens_on_release_not_press(qtbot) -> None:
    button = QtThemeGalleryButton()
    qtbot.addWidget(button)
    button.show()
    qtbot.waitExposed(button)

    qtbot.mousePress(button, Qt.MouseButton.LeftButton)
    assert button._menu is None  # nothing on press - the release would land on the popup and close it

    qtbot.mouseRelease(button, Qt.MouseButton.LeftButton)
    assert button._menu is not None
    assert button._menu.isVisible()
    button._menu.close()


def test_gallery_button_click_that_closes_popup_does_not_reopen(qtbot) -> None:
    button = QtThemeGalleryButton()
    qtbot.addWidget(button)
    button.set_and_show_menu()
    first_menu = button._menu
    first_menu.close()  # e.g. closed by pressing on the button while open

    button._on_released()  # the release of that same click
    assert button._menu is None  # released with the close, and not reopened

    button._menu_closed_at = 0.0  # later click
    button._on_released()
    assert button._menu not in (None, first_menu)
    button._menu.close()
