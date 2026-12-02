"""Tests for floating and redocking themed dock widgets."""

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import Qt
from qtpy.QtGui import QPalette
from qtpy.QtWidgets import QMainWindow

import qtextra.helpers as hp
from qtextra.widgets.qt_dock_widget import QtCustomTitleBar, QtDockedWidget


@pytest.mark.parametrize("area", ["bottom", "left"])
def test_dock_keeps_theme_when_floating(qtbot: QtBot, area: str) -> None:
    """Keep the themed title and controls through floating, hiding, and redocking."""
    window = QMainWindow()
    qtbot.addWidget(window)
    button = hp.make_btn(None, "Panel control")
    dock = QtDockedWidget(window, button, name="Panel", area=area)
    window.addDockWidget(dock.qt_area, dock)
    window.setStyleSheet("QPushButton { color: #314159; }")
    window.show()

    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert title.vertical == (area == "bottom")
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#314159"

    qtbot.mouseClick(title.float_button, Qt.MouseButton.LeftButton)
    assert dock.isFloating()
    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert not title.vertical
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#314159"

    dock.hide()
    dock.show()
    assert dock.titleBarWidget() is title
    window.setStyleSheet("QPushButton { color: #abcdef; }")
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#abcdef"

    qtbot.mouseClick(title.float_button, Qt.MouseButton.LeftButton)
    assert not dock.isFloating()
    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert title.vertical == (area == "bottom")
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#abcdef"
