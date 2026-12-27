"""Tests for the run bar."""

from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QPushButton, QTextEdit, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets import qt_run_bar
from qtextra.widgets.qt_run_bar import QtRunBar, RunState


@pytest.fixture
def clock(monkeypatch):
    """Clock that is moved by the test."""

    class Clock:
        now = 100.0

    monkeypatch.setattr(qt_run_bar, "perf_counter", lambda: Clock.now)
    return Clock


@pytest.fixture
def bar(qtbot, clock):
    widget = QtRunBar()
    qtbot.addWidget(widget)
    return widget


def record(signal):
    seen = []
    signal.connect(lambda *args: seen.append(args[0] if args else None))
    return seen


def run(bar, settings=None):
    if settings is not None:
        bar.setSettings(settings)
    assert bar.start()
    assert bar.finish()


def test_initial(bar):
    assert bar.state() is RunState.IDLE
    assert bar.state() == "idle"
    assert bar.status() == "Not run yet"
    assert not bar.isStale()
    assert bar.cancel_btn.isHidden()
    assert bar.progress_bar.isHidden()
    assert bar.details_btn.isHidden()


def test_button_asks_but_does_not_start(bar):
    seen = record(bar.evt_run)
    bar.run_btn.click()
    assert len(seen) == 1
    assert bar.state() is RunState.IDLE


def test_successful_run(bar, clock):
    states = record(bar.evt_state_changed)
    assert bar.start(100)
    assert bar.status() == "Running... 0 of 100 (0 s)"
    assert not bar.run_btn.isEnabled()
    assert not bar.cancel_btn.isHidden()
    clock.now += 3.4
    assert bar.setProgress(40)
    assert bar.status() == "Running... 40 of 100 (3 s)"
    assert bar.progress_bar.value() == 0.4 * bar.progress_bar.maximum()
    clock.now += 8.6
    assert bar.finish()
    assert bar.status() == "Finished in 12 s"
    assert bar.run_btn.isEnabled()
    assert bar.cancel_btn.isHidden()
    assert states == [RunState.RUNNING, RunState.DONE]
    assert bar.start()
    assert bar.finish("Found 12 peaks")
    assert bar.status() == "Found 12 peaks (0.0 s)"


def test_progress_options(bar):
    bar.start()
    assert bar.progress_bar.maximum() == 0  # busy
    bar.setProgress(3)
    assert bar.status() == "Running... 3 (0 s)"
    bar.setProgress(5, 10**12, "Reading")
    assert bar.status() == "Reading 5 of 1,000,000,000,000 (0 s)"
    bar.setProgress(2 * 10**12)
    assert bar.progress_bar.value() == bar.progress_bar.maximum()
    bar.finish()
    assert bar.progress_bar.maximum() > 0  # no hidden busy animation


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(0.04, "0.0 s"), (3.21, "3.2 s"), (9.96, "10 s"), (59.7, "1 min 0 s"), (125, "2 min 5 s"), (3840, "1 h 4 min")],
)
def test_elapsed_text(bar, clock, seconds, text):
    bar.start()
    clock.now += seconds
    bar.finish()
    assert bar.status() == f"Finished in {text}"


def test_timer_updates_and_stops(bar, clock, qtbot):
    bar.start()
    clock.now += 2
    qtbot.waitUntil(lambda: bar.status() == "Running... (2 s)")
    assert bar._timer.interval() <= 1000
    bar.cancel()
    assert bar._timer.isActive()
    bar.cancelled()
    assert not bar._timer.isActive()
    clock.now += 50
    assert bar.status() == "Cancelled after 2.0 s"


def test_cancel(bar):
    requests, states = record(bar.evt_cancel), record(bar.evt_state_changed)
    bar.start(10)
    bar.cancel_btn.click()
    assert bar.state() is RunState.CANCELLING
    assert bar.status() == "Cancelling..."
    assert not bar.cancel_btn.isEnabled()
    assert not bar.cancel()
    bar.cancel_btn.click()
    assert len(requests) == 1
    # work that is still arriving does not bring the bar back to running
    assert bar.setProgress(5)
    assert bar.status() == "Cancelling..."
    assert bar.cancelled()
    assert states == [RunState.RUNNING, RunState.CANCELLING, RunState.CANCELLED]
    # the next run can be cancelled again
    bar.start()
    bar.cancel_btn.click()
    assert len(requests) == 2


@pytest.mark.parametrize(("end", "state"), [("finish", RunState.DONE), ("fail", RunState.FAILED)])
def test_run_may_end_while_cancelling(bar, end, state):
    bar.start()
    bar.cancel()
    assert getattr(bar, end)(*(["no"] if end == "fail" else []))
    assert bar.state() is state


def test_illegal_calls_change_nothing(bar):
    def try_all():
        return [bar.setProgress(1), bar.finish(), bar.fail("no"), bar.cancel(), bar.cancelled()]

    run(bar)
    status = bar.status()
    states, requests = record(bar.evt_state_changed), record(bar.evt_cancel)
    assert try_all() == [False] * 5
    assert (bar.state(), bar.status()) == (RunState.DONE, status)
    assert states == requests == []

    bar.start(10)
    seen = record(bar.evt_state_changed)
    assert not bar.start(99)
    assert not bar.reset()
    assert bar.status() == "Running... 0 of 10 (0 s)"
    assert seen == []


def test_cancelled_in_slot_of_cancel(bar):
    bar.evt_cancel.connect(bar.cancelled)
    bar.start()
    bar.cancel_btn.click()
    assert bar.state() is RunState.CANCELLED


def test_stale_names_settings_and_reverts(bar):
    seen = record(bar.evt_stale_changed)
    bar.setSettings({"tolerance": 5, "method": "a"})
    bar.setSettings({"tolerance": 6, "method": "a"})
    assert not bar.isStale()  # nothing to be out of date yet
    run(bar)
    assert bar.run_btn.text() == "Run"
    bar.setSettings({"tolerance": 7, "method": "b"})
    assert bar.isStale()
    assert bar.status() == "Settings changed since the last run: tolerance, method"
    assert bar.run_btn.text() == "Run again"
    assert bar.run_btn.property("stale")
    bar.setSettings({"tolerance": 7, "method": "a"})
    assert bar.status() == "Settings changed since the last run: tolerance"
    bar.setSettings({"tolerance": 6, "method": "a"})
    assert not bar.isStale()
    assert bar.status() == "Finished in 0.0 s"
    assert bar.run_btn.text() == "Run"
    assert seen == [True, False]


def test_added_and_removed_settings(bar):
    run(bar, {"a": 1, "b": 2})
    bar.setSettings({"b": 2, "c": 3})
    assert bar.status() == "Settings changed since the last run: c, a"


def test_change_during_run_is_seen_at_the_end(bar):
    seen = record(bar.evt_stale_changed)
    bar.setSettings({"a": 1})
    bar.start()
    bar.setSettings({"a": 2})
    assert not bar.isStale()
    assert seen == []
    bar.finish()
    assert bar.isStale()
    assert seen == [True]


@pytest.mark.parametrize(
    ("before", "after", "same"),
    [
        (np.arange(3), np.arange(3), True),
        (np.arange(3), np.array([0, 1, 5]), False),
        (np.arange(3), np.arange(4), False),
        (np.array([1.0, np.nan]), np.array([1.0, np.nan]), True),
        (np.array(["a"]), np.array(["b"]), False),
        (np.arange(3), None, False),
        (0.3, 0.1 + 0.2, True),
        (0.3, 0.31, False),
        (float("nan"), float("nan"), True),
        (np.float32(1), 1, True),
        (1.0, "1.0", False),
        ([1, np.arange(2)], (1, np.arange(2)), True),
        ({"x": np.arange(2)}, {"x": np.arange(3)}, False),
        (None, None, True),
    ],
)
def test_comparison(bar, before, after, same):
    run(bar, {"value": before})
    bar.setSettings({"value": after})
    assert bar.isStale() is not same


def test_uncomparable_values_count_as_changed(bar):
    class Odd:
        def __eq__(self, other):
            raise RuntimeError("no")

        __hash__ = None

    run(bar, {"value": Odd()})
    bar.setSettings({"value": Odd()})
    assert bar.isStale()


def test_in_place_edits_are_noticed(bar):
    settings = {"array": np.zeros(3), "items": [1]}
    run(bar, settings)
    settings["array"][0] = 1
    settings["items"].append(2)
    assert not bar.isStale()
    bar.setSettings(settings)
    assert bar.status() == "Settings changed since the last run: array, items"


def test_failed_rerun_keeps_result_stale(bar):
    run(bar, {"a": 1})
    bar.setSettings({"a": 2})
    seen = record(bar.evt_stale_changed)
    bar.start()
    assert bar.run_btn.text() == "Run"
    bar.fail("Broken")
    assert bar.isStale()
    bar.start()
    bar.cancelled()
    assert bar.isStale()
    assert bar.status().endswith("The result shown is out of date.")
    assert seen == []
    run(bar)
    assert seen == [False]


def test_mark_stale(bar):
    bar.markStale("new dataset")
    assert not bar.isStale()
    run(bar, {"a": 1})
    assert not bar.isStale()
    bar.markStale("new dataset")
    bar.markStale("new dataset")
    assert bar.status() == "Out of date since the last run: new dataset"
    bar.setSettings({"a": 2})
    assert bar.status() == "Out of date since the last run: new dataset, a"
    bar.setSettings({"a": 1})
    assert bar.isStale()  # reverting the settings does not bring the dataset back
    run(bar)
    assert not bar.isStale()
    bar.markStale()
    assert bar.status() == "Out of date since the last run"


def test_mark_stale_during_run(bar):
    run(bar)
    bar.markStale("before")
    bar.start()
    bar.markStale("during")
    bar.finish()
    assert bar.status() == "Out of date since the last run: during"


def read_file():
    raise ValueError("Bad file\nsecond line")


def test_failure_details(bar, qtbot):
    bar.show()
    assert bar.showDetails() is None
    with pytest.raises(ValueError, match="Bad file") as info:
        read_file()
    bar.start()
    bar.fail(info.value)
    assert bar.status() == "Failed: Bad file"
    assert not bar.details_btn.isHidden()
    dialog = bar.showDetails()
    text = dialog.findChild(QTextEdit).toPlainText()
    assert "Traceback" in text
    assert "second line" in text
    buttons = {button.text(): button for button in dialog.findChildren(QPushButton)}
    buttons["Copy"].click()
    assert QApplication.clipboard().text() == text
    with qtbot.waitSignal(dialog.destroyed):
        buttons["Close"].click()
    bar.start()
    assert bar.details_btn.isHidden()


@pytest.mark.parametrize(
    ("error", "status"),
    [
        ("\n  Text only\nmore", "Failed: Text only"),
        ("", "Failed: unknown error"),
        (KeyError(), "Failed: KeyError"),
        ("<b>bold</b>", "Failed: <b>bold</b>"),
    ],
)
def test_failure_text(bar, error, status):
    bar.start()
    bar.fail(error)
    assert bar.status() == status


def test_reset(bar):
    run(bar, {"a": 1})
    bar.setSettings({"a": 2})
    stale, states = record(bar.evt_stale_changed), record(bar.evt_state_changed)
    assert bar.reset()
    assert bar.status() == "Not run yet"
    assert stale == [False]
    assert states == [RunState.IDLE]
    assert bar.reset()
    assert states == [RunState.IDLE]


@pytest.mark.usefixtures("simulated_shortcuts")
def test_shortcut(qtbot):
    window = QWidget()
    qtbot.addWidget(window)
    bar = QtRunBar(window, text="Go", shortcut="Ctrl+Return")
    other = hp.make_line_edit(window)
    hp.make_v_layout(bar, other, parent=window)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    other.setFocus()
    seen = record(bar.evt_run)
    qtbot.keyClick(other, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert len(seen) == 1
    assert bar.run_btn.toolTip().startswith("Go (")
    bar.start()
    qtbot.keyClick(other, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)
    assert len(seen) == 1


def test_focus_stays_in_bar(qtbot):
    window = QWidget()
    qtbot.addWidget(window)
    bar = QtRunBar(window)
    other = hp.make_line_edit(window)
    hp.make_v_layout(other, bar, parent=window)
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    bar.run_btn.setFocus()
    bar.start()
    assert bar.cancel_btn.hasFocus()
    bar.cancel()
    bar.cancelled()
    assert bar.run_btn.hasFocus()
    # focus elsewhere is not stolen
    other.setFocus()
    bar.start()
    bar.finish()
    assert other.hasFocus()


def test_height_is_the_same_in_all_states(bar, qtbot):
    THEMES.apply(bar)
    bar.show()
    heights = []

    def measure():
        qtbot.wait(1)
        heights.append((bar.sizeHint().height(), bar.status_label.y()))

    measure()
    bar.setSettings({"a": 1})
    bar.start(10)
    measure()
    bar.cancel()
    measure()
    bar.cancelled()
    measure()
    bar.start()
    bar.fail("no")
    measure()
    run(bar)
    measure()
    bar.setSettings({"a": 2})
    measure()
    assert len(set(heights)) == 1, heights


def test_theme_change(bar):
    before, colors = THEMES.theme, []
    run(bar)
    try:
        for theme in ("light", "dark"):
            THEMES.theme = theme
            colors.append(bar.status_icon._icon_color)
    finally:
        THEMES.theme = before
    assert colors[0] != colors[1]


def test_theme_change_after_deletion(qtbot):
    bar = QtRunBar()
    with qtbot.waitSignal(bar.destroyed):
        bar.deleteLater()
    THEMES.evt_theme_changed.emit()
