"""Tests for the playback bar."""

from __future__ import annotations

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QPoint, Qt

from qtextra.widgets.qt_playback_bar import QtPlaybackBar


class _Clock:
    def __init__(self) -> None:
        self.now = 100.0

    def __call__(self) -> float:
        return self.now


def _bar(qtbot: QtBot, n_frames: int = 10, fps: float = 10, **kwargs: object) -> tuple[QtPlaybackBar, _Clock]:
    bar = QtPlaybackBar(None, n_frames, fps=fps, **kwargs)  # type: ignore[arg-type]
    qtbot.addWidget(bar)
    clock = _Clock()
    bar._clock = clock
    return bar, clock


def _events(bar: QtPlaybackBar) -> dict[str, list]:
    events: dict[str, list] = {"frame": [], "playing": [], "range": []}
    bar.evt_frame_changed.connect(events["frame"].append)
    bar.evt_playing_changed.connect(events["playing"].append)
    bar.evt_range_changed.connect(events["range"].append)
    return events


def _tick(bar: QtPlaybackBar, clock: _Clock, seconds: float) -> None:
    clock.now += seconds
    bar._timer.stop()
    bar._on_timeout()


def test_values_and_ranges_emit_once_and_clamp(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot)
    events = _events(bar)

    bar.setValue(4)
    bar.setValue(4)
    bar.setRange(6, 2)
    bar.setRange(2, 6)
    bar.setValue(9)
    bar.setValue(-3)
    bar.setRange(4, 8)
    bar.resetRange()

    assert events["frame"] == [4, 6, 2, 4]
    assert events["range"] == [(2, 6), (4, 8), (0, 9)]


def test_set_frames_resets_range_keeps_frame_and_updates_labels(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot)
    bar.setValue(8)
    bar.setRange(5, 9)
    events = _events(bar)

    bar.setFrames(6, labels=lambda i: f"section {i}")

    assert bar.range() == (0, 5)
    assert bar.value() == 5
    assert events == {"frame": [5], "playing": [], "range": [(0, 5)]}
    assert bar._label.text() == "section 5"
    with pytest.raises(ValueError, match="Expected 3 labels"):
        bar.setFrames(3, labels=["a"])
    bar.setFrames(3, labels=["a", "b", "c"])
    assert bar._label.text() == "c"


@pytest.mark.parametrize("n_frames", [0, 1])
def test_too_few_frames_disable_the_controls(qtbot: QtBot, n_frames: int) -> None:
    bar, _ = _bar(qtbot, n_frames)

    assert not any(widget.isEnabled() for widget in bar._controls)
    bar.play()
    bar.step(1)
    assert not bar.isPlaying()
    assert bar.value() == 0

    bar.setFrames(5)
    assert all(widget.isEnabled() for widget in bar._controls)
    bar.play()
    bar.setFrames(n_frames)
    assert not bar.isPlaying()


def test_playback_keeps_speed_and_skips_late_frames(qtbot: QtBot) -> None:
    bar, clock = _bar(qtbot, 100)
    bar.play()
    events = _events(bar)
    assert bar._timer.interval() == 100

    _tick(bar, clock, 0.05)
    assert events["frame"] == []
    _tick(bar, clock, 0.05)
    _tick(bar, clock, 0.37)  # late: three frames are due, one emission
    assert events["frame"] == [1, 4]
    _tick(bar, clock, 0.03)  # the remainder of the late tick is not lost
    assert events["frame"] == [1, 4, 5]


def test_slow_slot_does_not_queue_frames(qtbot: QtBot) -> None:
    bar, clock = _bar(qtbot, 100)
    armed_during_slot = []

    def _slow(_frame: int) -> None:
        armed_during_slot.append(bar._timer.isActive())
        clock.now += 1.0

    bar.evt_frame_changed.connect(_slow)
    bar.play()
    _tick(bar, clock, 0.1)

    assert armed_during_slot == [False]
    assert bar._timer.isActive()
    assert bar._timer.interval() == 1


def test_once_stops_at_the_end_and_restarts_from_the_range_start(qtbot: QtBot) -> None:
    bar, clock = _bar(qtbot)
    bar.setLoopMode("once")
    bar.setRange(2, 5)
    events = _events(bar)

    bar.play()
    _tick(bar, clock, 1.0)

    assert bar.value() == 5
    assert not bar.isPlaying()
    assert not bar._timer.isActive()
    assert events["playing"] == [True, False]

    bar.play()
    assert bar.value() == 2
    assert bar.isPlaying()
    assert events["frame"] == [5, 2]


@pytest.mark.parametrize(
    ("mode", "expected"),
    [("loop", [3, 4, 2, 3, 4, 2]), ("bounce", [3, 4, 3, 2, 3, 4])],
)
def test_loop_and_bounce_stay_in_the_range(qtbot: QtBot, mode: str, expected: list[int]) -> None:
    bar, clock = _bar(qtbot)
    bar.setRange(2, 4)
    bar.setLoopMode(mode)  # type: ignore[arg-type]
    bar.play()
    events = _events(bar)

    for _ in expected:
        _tick(bar, clock, 0.1)

    assert events["frame"] == expected


def test_bounce_after_skipped_frames(qtbot: QtBot) -> None:
    bar, clock = _bar(qtbot, 5)
    bar.setLoopMode("bounce")
    bar.play()

    _tick(bar, clock, 0.6)  # 0 1 2 3 4 3 [2]
    assert bar.value() == 2
    _tick(bar, clock, 0.1)
    assert bar.value() == 1


def test_single_frame_range_does_not_play(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot)
    bar.play()
    bar.setRange(3, 3)

    assert not bar.isPlaying()
    assert not bar._play_btn.isEnabled()
    bar.play()
    assert not bar.isPlaying()


def test_real_timer_advances(qtbot: QtBot) -> None:
    bar = QtPlaybackBar(None, 50, fps=30)
    qtbot.addWidget(bar)
    with qtbot.waitSignal(bar.evt_frame_changed, timeout=2000):
        bar.play()
    bar.pause()


@pytest.mark.parametrize("method", ["hide", "close"])
def test_hiding_or_closing_pauses(qtbot: QtBot, method: str) -> None:
    bar, _ = _bar(qtbot)
    bar.show()
    bar.play()

    getattr(bar, method)()

    assert not bar.isPlaying()
    assert not bar._timer.isActive()


def test_buttons(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot)
    bar.setRange(2, 7)
    left = Qt.MouseButton.LeftButton

    qtbot.mouseClick(bar._end_btn, left)
    assert bar.value() == 7
    qtbot.mouseClick(bar._back_btn, left)
    assert bar.value() == 6
    qtbot.mouseClick(bar._forward_btn, left)
    qtbot.mouseClick(bar._forward_btn, left)
    assert bar.value() == 7
    qtbot.mouseClick(bar._start_btn, left)
    assert bar.value() == 2
    qtbot.mouseClick(bar._play_btn, left)
    assert bar.isPlaying()
    assert bar._play_btn.toolTip() == "Pause (Space)"
    qtbot.mouseClick(bar._play_btn, left)
    assert not bar.isPlaying()

    modes = []
    for _ in range(3):
        qtbot.mouseClick(bar._loop_btn, left)
        modes.append(bar.loopMode())
    assert modes == ["bounce", "once", "loop"]


def test_speed(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot, fps=10)
    assert bar._fps_combo.currentText() == "10 fps"
    bar.play()

    bar._fps_combo.setCurrentIndex(bar._fps_combo.findText("2 fps"))
    assert bar.fps() == 2
    assert bar._timer.interval() == 500
    bar.setFps(15)
    assert bar._fps_combo.currentText() == "15 fps"
    assert [bar._fps_combo.itemData(i) for i in range(bar._fps_combo.count())] == [1, 2, 5, 10, 15, 20, 30]
    with pytest.raises(ValueError, match="positive"):
        bar.setFps(0)
    with pytest.raises(ValueError, match="Unknown loop mode"):
        bar.setLoopMode("forever")  # type: ignore[arg-type]


def test_keyboard(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot, 40)
    bar.show()
    bar.activateWindow()
    bar.setFocus()
    track = bar._track
    qtbot.waitUntil(track.hasFocus)
    shift = Qt.KeyboardModifier.ShiftModifier

    qtbot.keyClick(track, Qt.Key.Key_Right)
    qtbot.keyClick(track, Qt.Key.Key_Right, shift)
    assert bar.value() == 11
    qtbot.keyClick(track, Qt.Key.Key_BracketLeft)
    qtbot.keyClick(track, Qt.Key.Key_Right, shift)
    qtbot.keyClick(track, Qt.Key.Key_BracketRight)
    assert bar.range() == (11, 21)
    qtbot.keyClick(track, Qt.Key.Key_Home)
    assert bar.value() == 11
    qtbot.keyClick(track, Qt.Key.Key_Left)
    assert bar.value() == 11
    qtbot.keyClick(track, Qt.Key.Key_End)
    assert bar.value() == 21
    qtbot.keyClick(track, Qt.Key.Key_Backslash)
    assert bar.range() == (0, 39)
    qtbot.keyClick(track, Qt.Key.Key_Space)
    assert bar.isPlaying()
    qtbot.keyClick(track, Qt.Key.Key_Space)
    assert not bar.isPlaying()

    # arrows step from a focused button as well, Space presses it
    qtbot.keyClick(bar._end_btn, Qt.Key.Key_Left)
    assert bar.value() == 20
    qtbot.keyClick(bar._end_btn, Qt.Key.Key_Space)
    assert bar.value() == 39
    assert not bar.isPlaying()


def test_mouse_scrubs_and_drags_the_range(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot, 11)
    bar.resize(700, bar.sizeHint().height())
    bar.show()
    track = bar._track
    left = Qt.MouseButton.LeftButton

    def _at(frame: int, y: int = track.LINE_Y) -> QPoint:
        return QPoint(round(track.x_at(frame)), y)

    def _drag(start: QPoint, end: QPoint) -> None:
        qtbot.mousePress(track, left, pos=start)
        qtbot.mouseMove(track, end)
        qtbot.mouseRelease(track, left, pos=end)

    grip = track.HEIGHT - 4
    _drag(_at(0, grip), _at(3, grip))
    assert bar.range() == (3, 10)
    assert bar.value() == 3
    _drag(_at(10, grip), _at(7, grip))
    assert bar.range() == (3, 7)

    _drag(_at(4), _at(9))  # scrubbing past the range is clamped to it
    assert bar.value() == 7
    _drag(_at(5), _at(0))
    assert bar.value() == 3
    assert bar.range() == (3, 7)

    qtbot.mouseDClick(track, left, pos=_at(5))
    assert bar.range() == (0, 10)


def test_coincident_markers_follow_the_drag_direction(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot, 11)
    bar.resize(700, bar.sizeHint().height())
    bar.show()
    bar.setRange(10, 10)
    track = bar._track
    grip = QPoint(round(track.x_at(10)), track.HEIGHT - 4)

    qtbot.mousePress(track, Qt.MouseButton.LeftButton, pos=grip)
    qtbot.mouseMove(track, QPoint(round(track.x_at(6)), grip.y()))
    qtbot.mouseRelease(track, Qt.MouseButton.LeftButton)

    assert bar.range() == (6, 10)


def test_fits_a_narrow_panel(qtbot: QtBot) -> None:
    bar, _ = _bar(qtbot, 60, labels=lambda i: f"section {i}")
    bar.show()

    assert bar.minimumSizeHint().width() <= 420
