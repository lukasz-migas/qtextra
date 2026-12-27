"""Tests for QtRangeEdit."""

from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import QPoint, QPointF, Qt
from qtpy.QtGui import QWheelEvent
from qtpy.QtWidgets import QApplication, QWidget

from qtextra.widgets.qt_range_edit import QtRangeEdit


@pytest.fixture
def make_edit(qtbot):
    """Return a factory of shown widgets that record their signals."""

    def _make(**kwargs) -> QtRangeEdit:
        widget = QtRangeEdit(None, **kwargs)
        widget.resize(600, 80)
        qtbot.addWidget(widget)
        with qtbot.waitExposed(widget):
            widget.show()
        widget.changed, widget.committed = [], []
        widget.evt_value_changed.connect(widget.changed.append)
        widget.evt_value_committed.connect(widget.committed.append)
        return widget

    return _make


def _point(widget: QtRangeEdit, value: float) -> QPoint:
    track = widget._track
    return QPoint(round(track._to_x(track._fraction(value))), track.height() - 12)


def _drag(qtbot, widget: QtRangeEdit, start: float, *stops: float, release: bool = True) -> None:
    track = widget._track
    qtbot.mousePress(track, Qt.MouseButton.LeftButton, pos=_point(widget, start))
    for stop in stops:
        qtbot.mouseMove(track, _point(widget, stop))
    if release:
        qtbot.mouseRelease(track, Qt.MouseButton.LeftButton, pos=_point(widget, stops[-1]))


def _type(qtbot, spin: QWidget, text: str) -> None:
    spin.setFocus()
    spin.selectAll()
    qtbot.keyClicks(spin, text)


def _wheel(widget: QWidget, delta: int = 120) -> QWheelEvent:
    center = QPointF(widget.rect().center())
    event = QWheelEvent(
        center,
        QPointF(widget.mapToGlobal(widget.rect().center())),
        QPoint(),
        QPoint(0, delta),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget, event)
    return event


# Values --------------------------------------------------------------------------------------------------------------
def test_defaults_to_full_range(make_edit):
    widget = make_edit()
    assert widget.value() == (0.0, 1.0)
    assert widget.bounds() == (0.0, 1.0)
    assert widget.isFullRange()


def test_initial_value(make_edit):
    widget = make_edit(minimum=0, maximum=100, value=(10, 20))
    assert widget.value() == (10, 20)
    assert not widget.isFullRange()
    assert (widget._low_spin.value(), widget._high_spin.value()) == (10, 20)


def test_integers(make_edit):
    widget = make_edit(maximum=10, decimals=0)
    widget.setValue(2.4, 7.6)
    assert widget.value() == (2, 8)
    assert all(type(value) is int for value in (*widget.value(), *widget.changed[0], *widget.bounds()))


def test_set_value_emits_changed_once_and_never_committed(make_edit):
    widget = make_edit(maximum=100)
    widget.setValue(20, 80)
    widget.setValue(20, 80)
    assert widget.changed == [(20.0, 80.0)]
    widget.reset()
    widget.reset()
    assert widget.changed == [(20.0, 80.0), (0.0, 100.0)]
    widget._commit()
    assert widget.committed == []


@pytest.mark.parametrize(
    ("low", "high", "expected"),
    [(80, 20, (20, 80)), (-5, 500, (0, 100)), (-np.inf, np.inf, (0, 100)), (1.234, 5.678, (1.23, 5.68))],
)
def test_set_value_orders_limits_and_rounds(make_edit, low, high, expected):
    widget = make_edit(maximum=100)
    widget.setValue(low, high)
    assert widget.value() == expected


def test_set_value_rejects_nan(make_edit):
    with pytest.raises(ValueError, match="NaN"):
        make_edit().setValue(np.nan, 1)


def test_set_value_from_handler_does_not_loop(make_edit):
    first, second = make_edit(maximum=100), make_edit(maximum=100)
    first.evt_value_changed.connect(lambda value: second.setValue(*value))
    second.evt_value_changed.connect(lambda value: first.setValue(*value))
    first.setValue(10, 20)
    assert first.changed == second.changed == [(10.0, 20.0)]


# Bounds --------------------------------------------------------------------------------------------------------------
def test_full_range_follows_bounds(make_edit):
    widget = make_edit()
    widget.setBounds(100, 200)
    assert widget.value() == (100, 200)
    assert widget.changed == [(100.0, 200.0)]


def test_partial_range_is_limited_or_reset(make_edit):
    widget = make_edit(maximum=100, value=(20, 60))
    widget.setBounds(0, 40)
    assert widget.value() == (20, 40)
    widget.setBounds(500, 600)
    assert widget.value() == (500, 600)
    assert widget.changed == [(20.0, 40.0), (500.0, 600.0)]


def test_bounds_are_widened_to_decimals(make_edit):
    widget = make_edit(decimals=1)
    widget.setBounds(0.29, 9.91)
    assert widget.bounds() == (0.2, 10.0)
    widget.setBounds(0.3, 9.9)
    assert widget.bounds() == (0.3, 9.9)


@pytest.mark.parametrize("bounds", [(2, 1), (np.nan, 1), (0, np.inf)])
def test_invalid_bounds(make_edit, bounds):
    with pytest.raises(ValueError, match="bounds"):
        make_edit().setBounds(*bounds)


def test_equal_bounds(make_edit, qtbot):
    widget = make_edit()
    widget.setBounds(5, 5)
    widget.grab()
    qtbot.mouseClick(widget._track, Qt.MouseButton.LeftButton, pos=widget._track.rect().center())
    assert widget.value() == (5, 5)


# Data ----------------------------------------------------------------------------------------------------------------
def test_data_sets_bounds_histogram_and_readout(make_edit):
    widget = make_edit(decimals=0)
    values = np.arange(101)
    widget.setData(values)
    assert widget.bounds() == widget.value() == (0, 100)
    assert widget._readout.text() == "100% of values"
    widget.setValue(0, 49)
    assert widget._readout.text() == "50% of values"
    assert "50 of 101 values" in widget._readout.toolTip()
    np.testing.assert_array_equal(values, np.arange(101))


@pytest.mark.parametrize("dtype", [np.float32, np.float64, np.int64])
@pytest.mark.parametrize("log", [False, True])
def test_histogram_counts_every_value_once(make_edit, dtype, log):
    values = np.random.default_rng(0).lognormal(5, 1, 5_000).astype(dtype) + 1
    widget = make_edit(log=log, decimals=0 if dtype is np.int64 else 2)
    received = []
    widget._track.set_histogram = lambda edges, counts: received.append((edges, counts))
    widget.setData(values)
    edges, counts = received[-1]
    assert counts.sum() == 5_000
    assert len(edges) == len(counts) + 1
    assert widget._readout.text() == "100% of values"


def test_readout_matches_numpy(make_edit):
    values = np.random.default_rng(1).normal(500, 100, 2_000).astype(np.float32)
    widget = make_edit(decimals=1)
    widget.setData(values)
    widget.setValue(450, 520)
    low, high = widget.value()
    count = int(((values >= low) & (values <= high)).sum())
    assert f"{count:,} of 2,000 values" in widget._readout.toolTip()


def test_readout_does_not_round_to_none_or_all(make_edit):
    widget = make_edit(decimals=0)
    widget.setData(np.arange(10_001))
    widget.setValue(1, 10_000)
    assert widget._readout.text() == ">99% of values"
    widget.setValue(5, 5)
    assert widget._readout.text() == "<1% of values"


def test_data_ignores_nan_and_inf(make_edit):
    widget = make_edit()
    widget.setData([np.nan, 1, 2, np.inf, 3, -np.inf])
    assert widget.bounds() == (1, 3)
    assert "3 of 3 values" in widget._readout.toolTip()


@pytest.mark.parametrize("log", [False, True])
@pytest.mark.parametrize("values", [[], [np.nan, np.nan], np.empty((0, 3)), [5.0, 5.0], [0.0, 0.0], [-1.0]])
def test_empty_and_constant_data(make_edit, values, log):
    widget = make_edit(minimum=1, maximum=10, log=log)
    widget.setData(values)
    widget.grab()
    if not np.isfinite(values).any():
        assert widget.bounds() == (1, 10)
        assert widget._readout.text() == "No values"


def test_data_can_be_removed(make_edit):
    widget = make_edit()
    height = widget.sizeHint().height()
    widget.setData([1, 2, 3])
    assert widget.sizeHint().height() > height
    assert widget._readout.isVisible()
    widget.setData(None)
    assert widget.sizeHint().height() == height
    assert not widget._readout.isVisible()
    assert widget.bounds() == (1, 3)


def test_dragging_does_not_use_the_data_again(make_edit, qtbot):
    widget = make_edit()
    widget.setData(np.linspace(0, 100, 1_000))
    widget._update_histogram = lambda: pytest.fail("The histogram was computed again.")
    _drag(qtbot, widget, 0, 10, 20, 30)
    widget.grab()
    assert widget.value()[0] == pytest.approx(30, abs=0.5)


# Logarithmic ---------------------------------------------------------------------------------------------------------
def test_log_positions(make_edit):
    widget = make_edit(minimum=1, maximum=10_000, log=True)
    assert widget._track._fraction(100) == pytest.approx(0.5)
    assert widget._track._value(0.25) == pytest.approx(10)


def test_log_replaces_non_positive_minimum(make_edit):
    assert make_edit(minimum=0, maximum=100, log=True, decimals=1).bounds() == (0.1, 100)
    with pytest.raises(ValueError, match="positive maximum"):
        make_edit(minimum=-2, maximum=0, log=True)


def test_log_data_counts_non_positive_values_as_outside(make_edit):
    widget = make_edit(log=True, decimals=0)
    widget.setData([0, -5, 10, 100, 1000, 10_000])
    assert widget.bounds() == (10, 10_000)
    assert widget._readout.text() == "67% of values"
    assert "2 at or below zero" in widget._readout.toolTip()


def test_log_window_keeps_ratio(make_edit, qtbot):
    widget = make_edit(minimum=1, maximum=1_000_000, value=(100, 1_000), log=True)
    _drag(qtbot, widget, 300, 3_000)
    low, high = widget.value()
    assert low == pytest.approx(1_000, rel=0.1)
    assert high / low == pytest.approx(10, rel=1e-3)


# Spin boxes ----------------------------------------------------------------------------------------------------------
def test_typed_low_above_high_pushes_high(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(10, 20))
    _type(qtbot, widget._low_spin, "50")
    assert widget.changed == []
    qtbot.keyClick(widget._low_spin, Qt.Key.Key_Return)
    assert widget.value() == (50, 50)
    _type(qtbot, widget._high_spin, "70")
    qtbot.keyClick(widget._high_spin, Qt.Key.Key_Return)
    assert widget.changed == widget.committed == [(50.0, 50.0), (50.0, 70.0)]


def test_typed_high_below_low_pushes_low(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(50, 60))
    _type(qtbot, widget._high_spin, "5")
    qtbot.keyClick(widget._high_spin, Qt.Key.Key_Return)
    assert widget.value() == (5, 5)
    assert widget.changed == widget.committed == [(5.0, 5.0)]


def test_value_accepts_unfinished_typing(make_edit, qtbot):
    widget = make_edit(maximum=100)
    _type(qtbot, widget._low_spin, "12")
    assert widget.value() == (12, 100)
    assert widget.changed == [(12.0, 100.0)]


def test_spin_steps_commit_once_after_a_pause(make_edit, qtbot):
    widget = make_edit(maximum=100)
    for _ in range(3):
        widget._low_spin.stepUp()
    assert widget.changed == [(1.0, 100.0), (2.0, 100.0), (3.0, 100.0)]
    assert widget.committed == []
    qtbot.waitUntil(lambda: bool(widget.committed), timeout=2_000)
    assert widget.committed == [(3.0, 100.0)]


def test_without_slider(make_edit, qtbot):
    widget = make_edit(show_slider=False)
    widget.setData([0, 5, 10])
    _type(qtbot, widget._low_spin, "2")
    qtbot.keyClick(widget._low_spin, Qt.Key.Key_Return)
    assert widget.committed == [(2.0, 10.0)]
    assert widget._readout.text() == "67% of values"


@pytest.mark.parametrize("size", [1, 1_000_000])
def test_numbers_are_not_clipped(make_edit, size):
    from qtextra.config import THEMES

    widget = make_edit(maximum=size, decimals=4, suffix=" Da")
    THEMES.apply(widget)
    widget.resize(widget.minimumSizeHint())
    QApplication.processEvents()
    line_edit = widget._high_spin.lineEdit()
    assert line_edit.fontMetrics().horizontalAdvance(line_edit.text()) < line_edit.width()


# Mouse ---------------------------------------------------------------------------------------------------------------
def test_drag_emits_changes_and_one_commit(make_edit, qtbot):
    widget = make_edit(maximum=100)
    _drag(qtbot, widget, 0, 10, 20, release=False)
    assert len(widget.changed) == 2
    assert widget.committed == []
    qtbot.mouseRelease(widget._track, Qt.MouseButton.LeftButton, pos=_point(widget, 20))
    assert widget.committed == [widget.value()]
    assert widget.value()[0] == pytest.approx(20, abs=0.5)
    assert widget.value()[1] == 100


def test_dragged_handle_stops_at_the_other(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(20, 60))
    _drag(qtbot, widget, 20, 90)
    assert widget.value() == (60, 60)
    # both handles are now at the same place: the direction of the drag picks one
    _drag(qtbot, widget, 60, 80)
    assert widget.value()[0] == 60
    assert widget.value()[1] == pytest.approx(80, abs=0.5)


def test_pressing_a_handle_does_not_change_it(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(20, 60))
    pos = _point(widget, 20) + QPoint(4, 0)
    qtbot.mouseClick(widget._track, Qt.MouseButton.LeftButton, pos=pos)
    assert widget.changed == widget.committed == []


def test_drag_between_handles_moves_window(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(20.13, 40.13))
    _drag(qtbot, widget, 30, 41, 53)
    low, high = widget.value()
    assert low == pytest.approx(43, abs=1)
    assert high - low == pytest.approx(20)
    assert len(widget.changed) == 2
    _drag(qtbot, widget, 50, 100)
    assert widget.value() == (80, 100)
    assert len(widget.committed) == 2


@pytest.mark.parametrize(("click", "index"), [(5, 0), (30, 0), (50, 1), (90, 1)])
def test_click_moves_nearest_handle(make_edit, qtbot, click, index):
    widget = make_edit(maximum=100, value=(20, 60))
    qtbot.mouseClick(widget._track, Qt.MouseButton.LeftButton, pos=_point(widget, click))
    expected = [20, 60]
    expected[index] = pytest.approx(click, abs=0.5)
    assert list(widget.value()) == expected
    assert widget.changed == widget.committed == [widget.value()]


def test_double_click_resets(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(20, 60))
    qtbot.mouseDClick(widget._track, Qt.MouseButton.LeftButton, pos=_point(widget, 40))
    assert widget.isFullRange()
    assert widget.changed == widget.committed == [(0.0, 100.0)]


# Wheel ---------------------------------------------------------------------------------------------------------------
def test_wheel_is_left_to_the_parent_unless_focused(make_edit, qtbot):
    widget = make_edit(maximum=100, value=(20, 60))
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)
    track, spin = widget._track, widget._low_spin
    for child, other in ((track, spin), (spin, track)):
        other.setFocus()
        # an ignored wheel event goes on to the parent, such as a scroll area
        assert not _wheel(child).isAccepted()
    assert widget.changed == []

    track.setFocus()
    assert _wheel(track).isAccepted()
    assert widget.value() == (21, 60)
    spin.setFocus()
    assert _wheel(spin).isAccepted()
    assert widget.value() == (22, 60)


# Keyboard ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("key", "expected"),
    [
        (Qt.Key.Key_Right, (21, 60)),
        (Qt.Key.Key_Up, (21, 60)),
        (Qt.Key.Key_Left, (19, 60)),
        (Qt.Key.Key_Down, (19, 60)),
        (Qt.Key.Key_PageUp, (30, 60)),
        (Qt.Key.Key_PageDown, (10, 60)),
        (Qt.Key.Key_Home, (0, 60)),
        (Qt.Key.Key_End, (60, 60)),
    ],
)
def test_keys_move_focused_handle(make_edit, qtbot, key, expected):
    widget = make_edit(maximum=100, value=(20, 60))
    widget._track.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.keyClick(widget._track, key)
    assert widget.value() == expected
    assert len(widget.changed) == 1
    qtbot.keyClick(widget._track, Qt.Key.Key_Return)
    assert widget.committed == [expected]


def test_log_keys_always_change_the_value(make_edit, qtbot):
    widget = make_edit(minimum=1, maximum=100, decimals=0, log=True)
    widget._track.setFocus(Qt.FocusReason.TabFocusReason)
    qtbot.keyClick(widget._track, Qt.Key.Key_Right)
    assert widget.value() == (2, 100)
    qtbot.keyClick(widget._track, Qt.Key.Key_Left)
    assert widget.value() == (1, 100)


def test_tab_reaches_every_part(make_edit, qtbot):
    widget = make_edit(maximum=100)
    with qtbot.waitActive(widget):
        widget.activateWindow()
    widget._low_spin.setFocus()
    track = widget._track

    names = []
    for _ in range(3):
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Tab)
        names.append(QApplication.focusWidget().accessibleName())
    assert names == ["Low limit", "High limit", "High limit"]
    assert widget._high_spin.hasFocus()

    qtbot.keyClick(widget._high_spin, Qt.Key.Key_Backtab)
    assert track.hasFocus()
    assert track.accessibleName() == "High limit"
    qtbot.keyClick(track, Qt.Key.Key_Backtab)
    assert track.accessibleName() == "Low limit"
    qtbot.keyClick(track, Qt.Key.Key_Backtab)
    assert widget._low_spin.hasFocus()
