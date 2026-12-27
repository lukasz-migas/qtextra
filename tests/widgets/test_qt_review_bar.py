"""Tests for QtReviewBar."""

from __future__ import annotations

import gc
import time
import weakref

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QCoreApplication, QEvent, Qt
from qtpy.QtGui import QShortcut
from qtpy.QtWidgets import QLineEdit, QSpinBox, QVBoxLayout, QWidget

from qtextra.config import THEMES
from qtextra.widgets.qt_review_bar import QtReviewBar, ReviewItem, ReviewLabel

GOOD, UNCLEAR, BAD = (
    ReviewLabel("good", "Good", "G"),
    ReviewLabel("unclear", "Unclear", "U"),
    ReviewLabel("bad", "Bad", "3", color="#ff00ff", icon="mdi6.close"),
)
LABELS = [GOOD, UNCLEAR, BAD]
KEY = Qt.Key


def _record(bar: QtReviewBar) -> list[tuple]:
    events: list[tuple] = []
    bar.evt_item_changed.connect(lambda item: events.append(("item", item)))
    bar.evt_labelled.connect(lambda item, label: events.append(("label", item, label)))
    bar.evt_finished.connect(lambda: events.append(("finished",)))
    return events


@pytest.fixture
def bar(qtbot: QtBot) -> QtReviewBar:
    items = [ReviewItem("a", "Item A", "good", "low noise"), "b", ReviewItem("c", suggestion="bad"), "d"]
    widget = QtReviewBar(None, LABELS, items)
    qtbot.addWidget(widget)
    return widget


def _show(qtbot: QtBot, widget: QWidget) -> None:
    widget.show()
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)


def test_shows_current_item_and_progress(bar):
    assert bar.currentItem() == "a"
    assert bar.item_label.full_text() == "Item A"
    assert bar.suggestion_label.full_text() == "Suggested: good - low noise"
    assert bar.progress_label.full_text() == "0 of 4 reviewed (good 0, unclear 0, bad 0)"
    assert [button.text() for button in bar.label_buttons.values()] == ["Good (G)", "Unclear (U)", "Bad (3)"]
    assert not bar.previous_btn.isEnabled()
    assert not bar.clear_btn.isEnabled()
    assert not bar.undo_btn.isEnabled()
    bar.nextItem()
    assert bar.item_label.full_text() == "b"
    assert not bar.accept_btn.isEnabled()
    bar.nextItem()
    assert bar.suggestion_label.full_text() == "Suggested: bad"


def test_label_and_advance(bar):
    events = _record(bar)
    bar.label_buttons["good"].click()
    assert events == [("label", "a", "good"), ("item", "b")]
    assert bar.labels() == {"a": "good"}
    assert bar.counts() == {"good": 1, "unclear": 0, "bad": 0}
    bar.previousItem()
    assert bar.label_buttons["good"].isChecked()

    # labelling again with the same label confirms it: nothing changes, but the bar moves on
    events.clear()
    bar.label_buttons["good"].click()
    assert events == [("item", "b")]
    bar.previousItem()
    bar.label_buttons["bad"].click()
    assert bar.counts() == {"good": 0, "unclear": 0, "bad": 1}


def test_without_auto_advance(bar):
    bar.auto_advance_check.setChecked(False)
    bar.setLabel("good")
    bar.setLabel("good")
    assert bar.currentItem() == "a"
    assert bar.label_buttons["good"].isChecked()
    bar.label_buttons["good"].click()  # a checked button stays checked
    assert bar.label_buttons["good"].isChecked()


def test_clear_does_not_advance(bar):
    events = _record(bar)
    bar.setLabel("good")
    bar.goTo("a")
    events.clear()
    bar.clear_btn.click()
    bar.setLabel(None)
    assert events == [("label", "a", None)]
    assert bar.labels() == {}
    assert bar.counts()["good"] == 0


def test_undo_restores_label_and_item(bar):
    bar.setLabel("good")
    bar.goTo("a")
    bar.setLabel("bad")
    bar.goTo("d")
    events = _record(bar)
    bar.undo_btn.click()
    assert events == [("item", "a"), ("label", "a", "good")]
    assert bar.label_buttons["good"].isChecked()
    bar.undo()
    assert bar.labels() == {}
    assert not bar.undo_btn.isEnabled()
    events.clear()
    bar.undo()
    assert events == []


def test_finish_does_not_wrap(bar):
    events = _record(bar)
    for _ in range(4):
        bar.setLabel("good")
    assert bar.currentItem() == "d"
    assert events[-2:] == [("label", "d", "good"), ("finished",)]
    assert bar.progress_label.full_text() == "All 4 reviewed (good 4, unclear 0, bad 0)"
    assert not bar.next_btn.isEnabled()
    bar.nextItem()
    assert bar.currentItem() == "d"
    # changing a label later does not finish again
    bar.setLabel("bad")
    assert events.count(("finished",)) == 1


def test_finish_in_the_middle_stays_on_the_item(bar):
    bar.setLabels({"a": "good", "c": "good", "d": "good"})
    bar.goToUnreviewed()
    events = _record(bar)
    bar.setLabel("bad")
    assert events == [("label", "b", "bad"), ("finished",)]
    assert bar.currentItem() == "b"


def test_end_of_list_with_items_left(bar):
    bar.goTo("d")
    assert not bar.unreviewed_btn.isHidden()
    assert "(3)" in bar.unreviewed_btn.text()
    bar.setLabel("good")
    assert bar.currentItem() == "d"
    bar.unreviewed_btn.click()
    assert bar.currentItem() == "a"
    assert bar.unreviewed_btn.isHidden()


def test_skip_reviewed(bar):
    bar.setLabels({"b": "good", "c": "bad"})
    bar.skip_reviewed_check.setChecked(True)
    bar.nextItem()
    assert bar.currentItem() == "d"
    assert not bar.next_btn.isEnabled()
    bar.previousItem()
    assert bar.currentItem() == "a"
    assert not bar.previous_btn.isEnabled()
    # with nothing left to skip to, every item can be reached again
    bar.setLabels(dict.fromkeys("abcd", "good"))
    assert not bar.goToUnreviewed()
    bar.nextItem()
    assert bar.currentItem() == "b"


def test_accept_suggestion(bar):
    bar.accept_btn.click()
    assert bar.labels() == {"a": "good"}
    bar.acceptSuggestion()  # "b" has no suggestion
    assert bar.currentItem() == "b"
    assert bar.labels() == {"a": "good"}


def test_set_labels_is_silent_and_ignores_unknown_items(bar):
    events = _record(bar)
    bar.setLabel("good")
    events.clear()
    bar.setLabels({"d": "bad", "a": "unclear", "other": "good"})
    assert events == []
    assert list(bar.labels().items()) == [("a", "unclear"), ("d", "bad")]
    assert bar.counts() == {"good": 0, "unclear": 1, "bad": 1}
    assert not bar.undo_btn.isEnabled()
    with pytest.raises(ValueError, match="great"):
        bar.setLabels({"a": "great"})


def test_set_items(bar):
    bar.setLabel("good")
    events = _record(bar)
    bar.setItems([1, 2])
    assert (bar.currentItem(), bar.labels()) == (1, {})
    bar.setItems([1, 2, 3])
    bar.setItems([])
    assert bar.currentItem() is None
    assert events == [("item", 1), ("item", None)]
    assert bar.item_label.full_text() == "No items to review."
    # nothing to act on
    for action in (bar.nextItem, bar.previousItem, bar.acceptSuggestion, bar.undo, lambda: bar.setLabel("good")):
        action()
    assert not bar.goToUnreviewed()
    assert len(events) == 2
    with pytest.raises(ValueError, match="different identifiers"):
        bar.setItems([1, 1])
    with pytest.raises(ValueError, match="great"):
        bar.setItems([ReviewItem(1, suggestion="great")])
    with pytest.raises(KeyError):
        bar.goTo("a")


def test_slot_may_replace_the_items(bar):
    bar.evt_labelled.connect(lambda *_args: bar.setItems([10, 11]))
    bar.setLabel("good")
    assert bar.currentItem() == 10
    assert bar.labels() == {}


@pytest.mark.parametrize(
    ("labels", "message"),
    [
        ([], "At least one"),
        ([GOOD, GOOD._replace(key="X")], "different values"),
        ([GOOD._replace(value=None)], "None is reserved"),
        ([GOOD, UNCLEAR._replace(key="g")], "Key 'G' of label 'Unclear' is already used by 'Good'"),
        ([GOOD._replace(key="a")], "already used by 'Accept'"),
        ([GOOD._replace(key="Backspace")], "already used by 'Clear'"),
        ([GOOD._replace(key="")], "no valid key"),
        ([GOOD._replace(color="nocolor")], "unknown color"),
    ],
)
def test_invalid_labels(qtbot, labels, message):
    with pytest.raises(ValueError, match=message):
        QtReviewBar(None, labels)


@pytest.mark.usefixtures("simulated_shortcuts")
def test_keys(qtbot, bar):
    _show(qtbot, bar)
    bar.setFocus()
    for key, item, labels in (
        (KEY.Key_Return, "b", {"a": "good"}),
        (KEY.Key_U, "c", {"a": "good", "b": "unclear"}),
        (KEY.Key_A, "d", {"a": "good", "b": "unclear", "c": "bad"}),
        (KEY.Key_K, "c", None),
        (KEY.Key_Left, "b", None),
        (KEY.Key_J, "c", None),
        (KEY.Key_Backspace, "c", {"a": "good", "b": "unclear"}),
        (KEY.Key_Right, "d", None),
        (KEY.Key_3, "d", {"a": "good", "b": "unclear", "d": "bad"}),
    ):
        qtbot.keyClick(bar, key)
        assert bar.currentItem() == item
        if labels is not None:
            assert bar.labels() == labels
    qtbot.keyClick(bar, KEY.Key_Z, Qt.KeyboardModifier.ControlModifier)
    qtbot.keyClick(bar, KEY.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert bar.currentItem() == "c"
    assert bar.labels() == {"a": "good", "b": "unclear", "c": "bad"}


@pytest.mark.usefixtures("simulated_shortcuts")
def test_keys_keep_working_when_the_focused_button_is_disabled(qtbot, bar):
    _show(qtbot, bar)
    bar.next_btn.setFocus()
    for _ in range(3):
        qtbot.keyClick(bar.next_btn, KEY.Key_Space)
    assert bar.currentItem() == "d"
    assert bar.hasFocus()
    qtbot.keyClick(bar, KEY.Key_Left)
    assert bar.currentItem() == "c"


def _window(qtbot: QtBot) -> tuple[QWidget, QtReviewBar, QLineEdit, QSpinBox, QWidget]:
    window = QWidget()
    qtbot.addWidget(window)
    bar, edit, spin, view = QtReviewBar(window, LABELS, range(5)), QLineEdit(window), QSpinBox(window), QWidget(window)
    view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    layout = QVBoxLayout(window)
    for widget in (bar, edit, spin, view):
        layout.addWidget(widget)
    _show(qtbot, window)
    return window, bar, edit, spin, view


@pytest.mark.usefixtures("simulated_shortcuts")
def test_shortcut_scope(qtbot):
    window, bar, _edit, _spin, view = _window(qtbot)
    view.setFocus()
    qtbot.keyClick(view, KEY.Key_G)
    assert bar.labels() == {}
    bar.setShortcutScope(window)
    bar.setShortcutScope(window)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    qtbot.keyClick(view, KEY.Key_G)
    assert bar.labels() == {0: "good"}
    bar.setShortcutScope(bar)
    qtbot.keyClick(view, KEY.Key_G)
    assert bar.labels() == {0: "good"}


@pytest.mark.usefixtures("simulated_shortcuts")
def test_keys_are_off_while_typing(qtbot):
    window, bar, edit, spin, view = _window(qtbot)
    bar.setItems([ReviewItem(i, suggestion="good") for i in range(5)])
    bar.setShortcutScope(window)
    entered = []
    edit.returnPressed.connect(lambda: entered.append(edit.text()))
    edit.setFocus()
    qtbot.keyClicks(edit, "gajk3")
    qtbot.keyClick(edit, KEY.Key_Backspace)
    qtbot.keyClick(edit, KEY.Key_Left)
    qtbot.keyClick(edit, KEY.Key_Return)
    assert entered == ["gajk"]
    spin.setFocus()
    spin.selectAll()
    qtbot.keyClicks(spin, "3")
    assert spin.value() == 3
    assert (bar.currentItem(), bar.labels()) == (0, {})
    view.setFocus()
    qtbot.keyClick(view, KEY.Key_Return)
    assert bar.labels() == {0: "good"}
    edit.setReadOnly(True)
    edit.setFocus()
    qtbot.keyClick(edit, KEY.Key_G)
    assert bar.labels() == {0: "good", 1: "good"}


def test_deleted_bar_removes_its_shortcuts_from_the_scope(qtbot):
    window, bar, *_ = _window(qtbot)
    bar.setShortcutScope(window)
    ref = weakref.ref(bar)
    bar.deleteLater()
    del bar
    for _ in range(2):
        QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    assert window.findChildren(QShortcut) == []
    assert ref() is None


def test_scope_can_be_deleted_before_the_bar(qtbot):
    scope, bar = QWidget(), QtReviewBar(None, LABELS, [1, 2])
    qtbot.addWidget(bar)
    bar.setShortcutScope(scope)
    scope.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    bar._on_focus_changed(None, None)
    bar.setShortcutScope(bar)
    assert bar.findChildren(QShortcut)


def test_compact_bar_wraps(qtbot):
    wide = QtReviewBar(None, LABELS, range(3))
    narrow = QtReviewBar(None, LABELS, range(3), compact=True)
    for widget in (wide, narrow):
        qtbot.addWidget(widget)
        widget.show()
    assert narrow.minimumSizeHint().width() < 0.6 * wide.minimumSizeHint().width()
    narrow.resize(narrow.minimumSizeHint().width(), 400)
    assert narrow.heightForWidth(200) > narrow.heightForWidth(800)


def test_colors_follow_the_theme(qtbot, bar):
    bar.setLabels({"a": "good", "b": "bad"})
    bar.show()
    theme = THEMES.theme
    try:
        for name in ("dark", "light"):
            THEMES.theme = name
            colors = [color for color, _count in bar.progress._segments]
            assert colors[0] == THEMES.get_hex_color("success")
            assert colors[2] == "#ff00ff"
            assert not bar.grab().isNull()
    finally:
        THEMES.theme = theme


def test_many_items_are_quick(qtbot):
    bar = QtReviewBar(None, LABELS, range(50_000), skip_reviewed=True)
    qtbot.addWidget(bar)
    bar.show()
    bar.setLabels(dict.fromkeys(range(49_000), "good"))
    bar.goToUnreviewed()
    start = time.perf_counter()
    for _ in range(100):
        bar.setLabel("bad")
    # about 1.4 s on a laptop; the limit only catches work that grows with every item, such as repainting them all
    assert time.perf_counter() - start < 10
    assert bar.counts() == {"good": 49_000, "unclear": 0, "bad": 100}
    assert bar.currentItem() == 49_100
