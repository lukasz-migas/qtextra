"""Tests for QtInputPopup."""

import pytest
from qtpy.QtCore import QPoint, Qt
from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import QWidget

from qtextra.widgets.qt_input_popup import QtInputPopup


@pytest.fixture
def parent(qtbot):
    """Return a shown parent widget."""
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.show()
    return widget


def _record(popup: QtInputPopup) -> list[tuple]:
    events: list[tuple] = []
    popup.evt_preview.connect(lambda value: events.append(("preview", value)))
    popup.evt_accepted.connect(lambda value: events.append(("accepted", value)))
    popup.evt_cancelled.connect(lambda: events.append(("cancelled",)))
    return events


def test_text_is_selected_and_empty_string_accepted_with_enter(parent, qtbot):
    popup = QtInputPopup.text(parent, "Label", value="Initial")
    events = _record(popup)
    popup.show()
    assert popup.editor.selectedText() == "Initial"
    qtbot.keyClick(popup.editor, Qt.Key.Key_Backspace)
    qtbot.keyClick(popup.editor, Qt.Key.Key_Return)
    assert events == [("accepted", "")]
    assert popup.value() == ""


def test_escape_cancels_and_restores(parent, qtbot):
    popup = QtInputPopup.integer(parent, "Size", value=5, minimum=0, maximum=100)
    events = _record(popup)
    popup.show()
    popup.editor.setValue(9)
    assert popup.value() == 9
    qtbot.keyClick(popup.editor, Qt.Key.Key_Escape)
    assert events == [("cancelled",)]
    assert popup.value() == 5


def test_preview_is_debounced_and_restored_on_cancel(parent, qtbot):
    popup = QtInputPopup.floating(parent, "Opacity", value=0.5, minimum=0, maximum=1)
    events = _record(popup)
    popup.show()
    with qtbot.waitSignal(popup.evt_preview):
        popup.editor.setValue(0.2)
        popup.editor.setValue(0.3)
    assert events == [("preview", 0.3)]
    popup.reject()
    popup.reject()
    assert events == [("preview", 0.3), ("preview", 0.5), ("cancelled",)]


def test_pending_preview_is_dropped_on_accept(parent, qtbot):
    popup = QtInputPopup.integer(parent, "Size", value=5, minimum=0, maximum=100)
    events = _record(popup)
    popup.show()
    popup.editor.setValue(7)
    popup.accept()
    qtbot.wait(popup.PREVIEW_DELAY + 20)
    assert events == [("accepted", 7)]


def test_typed_value_is_accepted(parent, qtbot):
    popup = QtInputPopup.integer(parent, "Size", value=5, minimum=0, maximum=100)
    events = _record(popup)
    popup.show()
    qtbot.keyClicks(popup.editor, "42")
    qtbot.keyClick(popup.editor, Qt.Key.Key_Return)
    assert events == [("accepted", 42)]


def test_validator_blocks_accept_and_suppresses_preview(parent, qtbot):
    popup = QtInputPopup.text(
        parent, "Name", value="a", validator=lambda value: "Name is taken." if value == "b" else None
    )
    events = _record(popup)
    popup.show()
    height = popup.height()

    popup.editor.setText("b")
    assert popup.error_label.text() == "Name is taken."
    assert not popup.accept_button.isEnabled()
    assert popup.height() == height
    qtbot.keyClick(popup.editor, Qt.Key.Key_Return)
    popup.accept()
    qtbot.wait(popup.PREVIEW_DELAY + 20)
    assert popup.isVisible()
    assert events == []

    popup.editor.setText("c")
    assert popup.error_label.text() == ""
    assert popup.accept_button.isEnabled()
    assert popup.height() == height


def test_long_error_grows_once_and_does_not_shrink(parent):
    popup = QtInputPopup.text(parent, "Name", validator=lambda value: "Too long for one line. " * 4 if value else None)
    popup.show()
    height = popup.height()
    popup.editor.setText("x")
    grown = popup.height()
    assert grown > height
    popup.editor.setText("")
    assert popup.height() == grown


def test_height_fits_wrapped_errors_of_any_length(parent):
    popup = QtInputPopup.text(parent, "Name", validator=lambda value: "word " * int(value or 0))
    popup.show()
    for words in range(1, 60):
        popup.editor.setText(str(words))
        grown = popup.height()
        popup.editor.setText("")
        assert popup.height() == grown, words


def test_hide_cancels(parent):
    popup = QtInputPopup.text(parent, "Name")
    events = _record(popup)
    popup.show()
    popup.hide()
    assert events == [("cancelled",)]


def test_choice(parent, qtbot):
    popup = QtInputPopup.choice(parent, "Palette", items=["Light", "Dark"], value="Dark")
    events = _record(popup)
    popup.show()
    popup.editor.showPopup()
    view = popup.editor.view()
    first_item = view.model().index(0, 0)
    qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=view.visualRect(first_item).center())
    assert popup.isVisible()
    popup.accept_button.click()
    assert events[-1] == ("accepted", "Light")


def test_click_outside_open_dropdown_cancels(parent, qtbot):
    popup = QtInputPopup.choice(parent, "Palette", items=["Light", "Dark"])
    popup.show()
    popup.editor.showPopup()
    dropdown = popup.editor.view().window()
    outside = popup.mapToGlobal(QPoint(-25, -25))
    with qtbot.waitSignal(popup.evt_cancelled):
        qtbot.mouseClick(dropdown, Qt.MouseButton.LeftButton, pos=dropdown.mapFromGlobal(outside))
    assert not popup.isVisible()


def test_empty_choice_cannot_be_accepted(parent):
    popup = QtInputPopup.choice(parent, "Palette", items=[])
    assert not popup.accept_button.isEnabled()


@pytest.mark.parametrize("position", ["below", "above", "right", "left"])
def test_show_near_stays_on_screen(parent, position):
    screen = QGuiApplication.primaryScreen().availableGeometry()
    parent.resize(40, 20)
    parent.move(screen.right() - 40, screen.bottom() - 20)
    popup = QtInputPopup.text(parent, "Name")
    popup.showNear(parent, position)
    assert popup.isVisible()
    assert screen.contains(popup.geometry())


def test_popup_is_deleted_after_closing(parent, qtbot):
    popup = QtInputPopup.text(parent, "Name")
    popup.show()
    with qtbot.waitSignal(popup.destroyed):
        popup.accept()
