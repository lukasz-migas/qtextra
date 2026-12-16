"""Tests for the option picker dialogs."""

from __future__ import annotations

from qtpy.QtWidgets import QApplication

from qtextra.widgets.qt_select_one import QtScrollablePickOption

TEXT = "Select the reference image. All other unlocked images will be translated to overlap it."


def _show(qtbot, n_options: int) -> QtScrollablePickOption:
    dialog = QtScrollablePickOption(
        None, TEXT, {f"260407_S-2311-000737_3_AF_{i}": i for i in range(n_options)}, orientation="vertical"
    )
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.waitExposed(dialog)
    QApplication.processEvents()  # let the scroll area update its scrollbars
    return dialog


def test_scrollable_pick_option_fits_options_without_scrolling(qtbot):
    dialog = _show(qtbot, 4)

    scroll_area = dialog._scroll_area
    assert scroll_area.widget().height() <= scroll_area.viewport().height()
    assert not scroll_area.verticalScrollBar().isVisible()


def test_scrollable_pick_option_scrolls_when_too_tall_for_screen(qtbot):
    dialog = _show(qtbot, 100)

    available = QApplication.primaryScreen().availableGeometry()
    assert dialog.height() <= int(available.height() * 0.75)
    assert dialog._scroll_area.verticalScrollBar().isVisible()
