"""Tests for the theme combobox and theme gallery."""

from __future__ import annotations

import pytest
from qtpy.QtCore import Qt

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_combobox_theme import QtThemeComboBox
from qtextra.widgets.qt_theme_gallery import QtThemeGallery


@pytest.fixture(autouse=True)
def _restore_theme():
    original = THEMES.theme
    yield
    THEMES.theme = original


def _other_theme() -> str:
    return next(name for name in THEMES.available_themes() if name != THEMES.theme)


def test_theme_combobox_lists_all_themes(qtbot) -> None:
    combo = hp.make_theme_combobox(None)
    qtbot.addWidget(combo)
    assert isinstance(combo, QtThemeComboBox)
    assert combo.count() == len(THEMES.available_themes())
    assert combo.themeName() == THEMES.theme


def test_theme_combobox_activates_theme(qtbot) -> None:
    selected: list[str] = []
    combo = hp.make_theme_combobox(None, func=selected.append)
    qtbot.addWidget(combo)
    target = _other_theme()
    combo.setCurrentIndex(combo.findData(target, Qt.ItemDataRole.UserRole))
    assert selected == [target]
    assert THEMES.theme == target


def test_theme_combobox_without_auto_connect_only_emits(qtbot) -> None:
    combo = QtThemeComboBox(None, auto_connect=False)
    qtbot.addWidget(combo)
    original = THEMES.theme
    target = _other_theme()
    with qtbot.waitSignal(combo.evt_theme_selected) as blocker:
        combo.setCurrentIndex(combo.findData(target, Qt.ItemDataRole.UserRole))
    assert blocker.args == [target]
    assert THEMES.theme == original


def test_theme_combobox_follows_external_change(qtbot) -> None:
    combo = QtThemeComboBox(None)
    qtbot.addWidget(combo)
    target = _other_theme()
    with qtbot.assertNotEmitted(combo.evt_theme_selected):
        THEMES.theme = target
    assert combo.themeName() == target


def test_theme_combobox_paints(qtbot) -> None:
    combo = QtThemeComboBox(None)
    qtbot.addWidget(combo)
    combo.resize(combo.sizeHint())
    assert not combo.grab().isNull()


def test_theme_gallery_shows_all_themes_and_selection(qtbot) -> None:
    gallery = hp.make_theme_gallery(None, style="chips")
    qtbot.addWidget(gallery)
    assert isinstance(gallery, QtThemeGallery)
    assert list(gallery.cards) == list(THEMES.available_themes())
    assert all(card.cardStyle() == "chips" for card in gallery.cards.values())
    assert [name for name, card in gallery.cards.items() if card.isSelected()] == [THEMES.theme]


def test_theme_gallery_click_activates_theme(qtbot) -> None:
    selected: list[str] = []
    gallery = hp.make_theme_gallery(None, func=selected.append)
    qtbot.addWidget(gallery)
    gallery.resize(800, 600)
    gallery.show()
    qtbot.waitExposed(gallery)
    target = _other_theme()
    qtbot.mouseClick(gallery.cards[target], Qt.MouseButton.LeftButton)
    assert selected == [target]
    assert THEMES.theme == target
    assert gallery.cards[target].isSelected()
    assert sum(card.isSelected() for card in gallery.cards.values()) == 1


def test_theme_gallery_without_auto_connect_only_emits(qtbot) -> None:
    gallery = QtThemeGallery(None, auto_connect=False)
    qtbot.addWidget(gallery)
    original = THEMES.theme
    gallery.cards[_other_theme()].evt_clicked.emit(_other_theme())
    assert THEMES.theme == original


def test_theme_gallery_set_card_style(qtbot) -> None:
    gallery = QtThemeGallery(None)
    qtbot.addWidget(gallery)
    gallery.set_card_style("pill")
    assert gallery.cardStyle() == "pill"
    assert all(card.cardStyle() == "pill" for card in gallery.cards.values())
    with pytest.raises(ValueError, match="Unknown swatch card style"):
        gallery.set_card_style("bogus")  # type: ignore[arg-type]


def test_theme_gallery_adds_new_theme(qtbot) -> None:
    gallery = QtThemeGallery(None)
    qtbot.addWidget(gallery)
    combo = QtThemeComboBox(None)
    qtbot.addWidget(combo)
    data = THEMES.get_theme().to_dict()
    data["name"] = "test_gallery_theme"
    THEMES.add_theme("test_gallery_theme", data)
    try:
        assert "test_gallery_theme" in gallery.cards
        assert combo.findData("test_gallery_theme", Qt.ItemDataRole.UserRole) >= 0
    finally:
        THEMES.themes.pop("test_gallery_theme", None)


def test_theme_gallery_flow_layout_uses_given_spacing(qtbot) -> None:
    gallery = QtThemeGallery(None, spacing=5)
    qtbot.addWidget(gallery)
    # QFlowLayout ignores setSpacing() and would otherwise use the platform style spacing
    assert gallery._layout.horizontalSpacing() == 5
    assert gallery._layout.verticalSpacing() == 5


def test_theme_gallery_fixed_columns_grid(qtbot) -> None:
    from qtpy.QtWidgets import QGridLayout

    gallery = QtThemeGallery(None, columns=3, spacing=4)
    qtbot.addWidget(gallery)
    layout = gallery._layout
    assert isinstance(layout, QGridLayout)
    n_themes = len(THEMES.available_themes())
    assert layout.columnCount() == min(3, n_themes)
    assert layout.rowCount() == -(-n_themes // 3)
    names = list(gallery.cards)
    assert layout.itemAtPosition(1, 0).widget() is gallery.cards[names[3]]
