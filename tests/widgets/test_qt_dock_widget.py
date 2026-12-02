"""Tests for floating and redocking themed dock widgets."""

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QEvent, QPoint, QPointF, QSize, Qt
from qtpy.QtGui import QMouseEvent, QPalette
from qtpy.QtWidgets import QApplication, QMainWindow

import qtextra.helpers as hp
from qtextra.widgets.qt_dock_widget import QtCustomTitleBar, QtDockedWidget


@pytest.mark.parametrize(("area", "tabified"), [("bottom", False), ("left", False), ("bottom", True)])
def test_dock_keeps_theme_when_floating(qtbot: QtBot, area: str, tabified: bool) -> None:
    """Keep the themed title and controls through floating, hiding, and redocking."""
    window = QMainWindow()
    qtbot.addWidget(window)
    button = hp.make_btn(None, "Panel control")
    dock = QtDockedWidget(window, button, name="Panel", area=area)
    window.addDockWidget(dock.qt_area, dock)
    if tabified:
        other = QtDockedWidget(window, hp.make_label(None, "Other control"), name="Other", area=area)
        window.addDockWidget(other.qt_area, other)
        window.tabifyDockWidget(dock, other)
    window.setStyleSheet("QPushButton { color: #314159; }")
    window.show()
    qtbot.waitUntil(lambda: not window.layout().geometry().isEmpty())
    dock.raise_()

    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert not title.vertical
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#314159"
    for control in (title.float_button, title.close_button):
        assert control.size() == QSize(24, 24)
        assert control.iconSize() == QSize(14, 14)
        assert control.focusPolicy() == Qt.FocusPolicy.StrongFocus
    assert title.float_button.accessibleName() == "Float this panel"
    assert title.close_button.accessibleName() == "Hide this panel"
    float_icon = title.float_button.icon().pixmap(14).toImage()

    qtbot.mouseClick(title.float_button, Qt.MouseButton.LeftButton)
    assert dock.isFloating()
    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert not title.vertical
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#314159"
    assert title.float_button.accessibleName() == "Dock this panel"
    assert title.float_button.icon().pixmap(14).toImage() != float_icon

    dock.hide()
    dock.show()
    assert dock.titleBarWidget() is title
    window.setStyleSheet("QPushButton { color: #abcdef; }")
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#abcdef"

    qtbot.mouseClick(title.float_button, Qt.MouseButton.LeftButton)
    assert not dock.isFloating()
    title = dock.titleBarWidget()
    assert isinstance(title, QtCustomTitleBar)
    assert not title.vertical
    assert window.dockWidgetArea(dock) == dock.qt_area
    assert title.title.text() == "Panel"
    assert title.title.isVisible()
    qtbot.waitUntil(lambda: not title.title.visibleRegion().isEmpty())
    assert title.rect().contains(title.title.geometry())
    assert title.float_button.accessibleName() == "Float this panel"
    assert title.float_button.icon().pixmap(14).toImage() == float_icon
    assert button.palette().color(QPalette.ColorRole.ButtonText).name() == "#abcdef"


def test_drag_out_and_redock_keeps_other_docks_in_layout(qtbot: QtBot) -> None:
    """Redock after a drag and open another panel below the main view."""
    window = QMainWindow()
    qtbot.addWidget(window)
    central = hp.make_label(window, "Main view")
    window.setCentralWidget(central)
    dock = QtDockedWidget(window, hp.make_label(None, "Log entries"), name="Log")
    window.addDockWidget(dock.qt_area, dock)
    other = QtDockedWidget(window, hp.make_label(None, "Console input"), name="Console")
    window.addDockWidget(other.qt_area, other)
    other.hide()
    window.resize(640, 480)
    window.show()
    QApplication.processEvents()

    title = dock.title
    start = title.mapToGlobal(title.rect().center())
    end = window.mapToGlobal(window.rect().bottomRight() + QPoint(60, 60))
    left = Qt.MouseButton.LeftButton
    no_button = Qt.MouseButton.NoButton
    for kind, position, button, buttons in (
        (QEvent.Type.MouseButtonPress, start, left, left),
        (QEvent.Type.MouseMove, start + QPoint(40, 40), no_button, left),
        (QEvent.Type.MouseMove, end, no_button, left),
        (QEvent.Type.MouseButtonRelease, end, left, no_button),
    ):
        target = dock.mouseGrabber() or title
        event = QMouseEvent(
            kind,
            QPointF(target.mapFromGlobal(position)),
            QPointF(position),
            button,
            buttons,
            Qt.KeyboardModifier.NoModifier,
        )
        QApplication.sendEvent(target, event)
        QApplication.processEvents()

    assert dock.isFloating()
    qtbot.mouseClick(dock.title.float_button, left)
    assert not dock.isFloating()
    other.show()
    QApplication.processEvents()

    for panel in (dock, other):
        assert window.dockWidgetArea(panel) == Qt.DockWidgetArea.BottomDockWidgetArea
        assert window.rect().contains(panel.geometry())
        assert central.geometry().bottom() < panel.geometry().top()
    assert not dock.geometry().intersects(other.geometry())
