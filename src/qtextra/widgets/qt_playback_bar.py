"""Transport controls for stepping through a sequence of frames."""

from __future__ import annotations

import time
import typing as ty
from collections.abc import Callable, Sequence

from qtpy.QtCore import QEvent, QObject, QPointF, QRectF, QSize, Qt, QTimer, Signal
from qtpy.QtGui import (  # type: ignore[attr-defined]
    QCloseEvent,
    QColor,
    QFontMetrics,
    QHideEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPolygonF,
    QShowEvent,
)
from qtpy.QtWidgets import QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES

__all__ = ("QtPlaybackBar",)

LoopMode = ty.Literal["once", "loop", "bounce"]
Labels = ty.Union[Sequence[str], Callable[[int], str], None]

_FPS_OPTIONS = (1, 2, 5, 10, 20, 30)
_LOOP_MODES: dict[str, tuple[str, str]] = {
    "once": ("mdi6.arrow-collapse-right", "Play once and stop at the end."),
    "loop": ("mdi6.repeat", "Loop: start again after the end."),
    "bounce": ("mdi6.swap-horizontal", "Bounce: play forwards, then backwards."),
}
_BUTTON_SIZE = 24
_MAX_LABEL_WIDTH = 140
_LABEL_SAMPLES = 200


class _PlaybackTrack(QWidget):
    """Painted slider with a current frame handle and two draggable range markers.

    The upper part scrubs the current frame, the markers below the line set the range.
    """

    HEIGHT = 26
    PAD = 8
    LINE_Y = 10
    HANDLE_RADIUS = 6

    def __init__(self, bar: QtPlaybackBar) -> None:
        super().__init__(bar)
        self._bar = bar
        self._drag: str | None = None
        self.setFixedHeight(self.HEIGHT)
        self.setMinimumWidth(48)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName("Frame slider")
        self.setToolTip(
            "Drag to move through the frames. Drag the triangles below the line to play only a part."
            "\nDouble click to use all frames again."
        )

    def sizeHint(self) -> QSize:
        """Size hint."""
        return QSize(160, self.HEIGHT)

    def x_at(self, frame: int) -> float:
        """Horizontal position of a frame."""
        span = max(1, self._bar.n_frames - 1)
        return self.PAD + frame / span * (self.width() - 2 * self.PAD)

    def frame_at(self, x: float) -> int:
        """Frame closest to a horizontal position."""
        span = max(1, self._bar.n_frames - 1)
        fraction = (x - self.PAD) / max(1, self.width() - 2 * self.PAD)
        return max(0, min(span, round(fraction * span)))

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Grab a range marker or the current frame handle."""
        if event.button() != Qt.MouseButton.LeftButton or self._bar.n_frames < 2:
            return
        position = event.position()
        start, end = self._bar.range
        to_start, to_end = abs(position.x() - self.x_at(start)), abs(position.x() - self.x_at(end))
        if position.y() > self.LINE_Y + self.HANDLE_RADIUS and min(to_start, to_end) <= self.PAD:
            if start == end:
                self._drag = "either"  # decided by the direction of the first move
            elif to_start == to_end:
                self._drag = "start" if position.x() < self.x_at(start) else "end"
            else:
                self._drag = "start" if to_start < to_end else "end"
        else:
            self._drag = "value"
            self._bar.set_value(self.frame_at(position.x()))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Move whatever was grabbed."""
        if self._drag is None:
            return
        frame = self.frame_at(event.position().x())
        start, end = self._bar.range
        if self._drag == "either" and frame != start:
            self._drag = "start" if frame < start else "end"
        if self._drag == "value":
            self._bar.set_value(frame)
        elif self._drag == "start":
            self._bar.set_range(min(frame, end), end)
        elif self._drag == "end":
            self._bar.set_range(start, max(frame, start))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Let go."""
        self._drag = None

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Use all frames again."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self._bar.reset_range()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the line, the range, its markers and the current frame."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        muted = QColor(THEMES.get_qt_color("text"))
        muted.setAlphaF(0.2)
        accent = THEMES.get_qt_color("info")
        y = self.LINE_Y
        left, right = self.PAD, self.width() - self.PAD

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(muted)
        painter.drawRoundedRect(QRectF(left, y - 2, right - left, 4), 2, 2)
        if self._bar.n_frames < 2:
            return

        start, end = self._bar.range
        x_start, x_end = self.x_at(start), self.x_at(end)
        painter.setBrush(accent)
        painter.drawRoundedRect(QRectF(x_start, y - 2, x_end - x_start, 4), 2, 2)

        painter.setBrush(THEMES.get_qt_color("icon"))
        for x in (x_start, x_end):
            painter.drawRect(QRectF(x - 1, y - 6, 2, 16))
            painter.drawPolygon(QPolygonF([QPointF(x, y + 8), QPointF(x - 5, y + 15), QPointF(x + 5, y + 15)]))

        centre = QPointF(self.x_at(self._bar.value), y)
        painter.setPen(QPen(THEMES.get_qt_color("background"), 1.5))
        painter.setBrush(accent)
        painter.drawEllipse(centre, self.HANDLE_RADIUS, self.HANDLE_RADIUS)
        if self.hasFocus():
            painter.setPen(QPen(THEMES.get_qt_color("text"), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(centre, self.HANDLE_RADIUS + 1.5, self.HANDLE_RADIUS + 1.5)


class QtPlaybackBar(QWidget):
    """Play, pause and step through frames, optionally within a sub-range.

    The current frame always lies inside the range. Playback is paced by elapsed time: when the application
    cannot keep up, frames are skipped and ``evt_frame_changed`` is never queued.

    Keys: Space play or pause, Left/Right step (with Shift 10 frames), Home/End go to the ends of the range,
    ``[`` and ``]`` set the start and end of the range at the current frame, backslash uses all frames again.

    Parameters
    ----------
    parent : QWidget, optional
        Parent widget.
    n_frames : int, optional
        Number of frames. Fewer than two disables the controls.
    fps : float, optional
        Frames per second during playback.
    labels : sequence of str or callable, optional
        Text for each frame, either one string per frame or a function of the frame index.
    """

    evt_frame_changed = Signal(int)
    evt_playing_changed = Signal(bool)
    evt_range_changed = Signal(tuple)

    def __init__(
        self,
        parent: QWidget | None = None,
        n_frames: int = 0,
        fps: float = 10,
        labels: Labels = None,
    ) -> None:
        super().__init__(parent)
        self._n_frames = 0
        self._value = 0
        self._range = (0, 0)
        self._labels: Labels = None
        self._loop_mode: LoopMode = "loop"
        self._direction = 1
        self._playing = False
        self._fps = 10.0
        self._anchor = 0.0  # time at which the current frame was due
        self._clock: Callable[[], float] = time.monotonic

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._on_timeout)

        def _button(icon: str, tooltip: str, func: Callable[[], None]) -> QWidget:
            button = hp.make_qta_btn(self, icon, tooltip=tooltip, size=(_BUTTON_SIZE, _BUTTON_SIZE))
            button.clicked.connect(lambda _checked=False: func())
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
            button.setAccessibleName(tooltip.split(" (")[0].rstrip("."))
            button.installEventFilter(self)
            return button

        self._start_btn = _button("mdi6.skip-previous", "Go to start (Home)", self._go_to_start)
        self._back_btn = _button("mdi6.step-backward", "Step back (Left)", lambda: self.step(-1))
        self._play_btn = _button("mdi6.play", "Play (Space)", self.toggle)
        self._forward_btn = _button("mdi6.step-forward", "Step forward (Right)", lambda: self.step(1))
        self._end_btn = _button("mdi6.skip-next", "Go to end (End)", self._go_to_end)
        self._track = _PlaybackTrack(self)
        self._label = hp.make_label(
            self, "", alignment=Qt.AlignmentFlag.AlignCenter, text_format=Qt.TextFormat.PlainText
        )
        self._fps_combo = hp.make_combobox(self, tooltip="Playback speed in frames per second.", expand=False)
        self._fps_combo.setAccessibleName("Playback speed")
        for option in _FPS_OPTIONS:
            self._fps_combo.addItem(f"{option} fps", float(option))
        self._fps_combo.currentIndexChanged.connect(self._on_fps_chosen)
        self._loop_btn = _button(*_LOOP_MODES["loop"], self._next_loop_mode)

        transport = (self._start_btn, self._back_btn, self._play_btn, self._forward_btn, self._end_btn)
        layout = hp.make_h_layout(margin=(2, 2, 2, 2), spacing=4, parent=self)
        buttons = hp.make_h_layout(*transport, margin=0, spacing=0)
        layout.addLayout(buttons)
        layout.addWidget(self._track, 1)
        layout.addWidget(self._label)
        layout.addWidget(self._fps_combo)
        layout.addWidget(self._loop_btn)
        self._controls = (*transport, self._track, self._fps_combo, self._loop_btn)

        self.setFocusProxy(self._track)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        THEMES.evt_theme_changed.connect(self._track.update)

        self.set_fps(fps)
        self.set_frames(n_frames, labels)

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def n_frames(self) -> int:
        """Number of frames."""
        return self._n_frames

    @property
    def value(self) -> int:
        """Index of the current frame."""
        return self._value

    @property
    def range(self) -> tuple[int, int]:
        """First and last frame that are played, both included."""
        return self._range

    @property
    def fps(self) -> float:
        """Frames per second during playback."""
        return self._fps

    @property
    def loop_mode(self) -> LoopMode:
        """One of "once", "loop" or "bounce"."""
        return self._loop_mode

    @property
    def is_playing(self) -> bool:
        """Whether playback is running."""
        return self._playing

    def set_frames(self, n: int, labels: Labels = None) -> None:
        """Replace the frames. The range is reset to all of them and the current frame is kept if it exists."""
        n = max(0, int(n))
        if labels is not None and not callable(labels) and len(labels) != n:
            raise ValueError(f"Expected {n} labels, got {len(labels)}.")
        old_range, old_value = self._range, self._value
        self._n_frames = n
        self._labels = labels
        self._range = (0, max(0, n - 1))
        self._value = min(old_value, self._range[1])
        self._direction = 1
        if n < 2:
            self.pause()
        self._update_label_width()
        self._refresh()
        if self._range != old_range:
            self.evt_range_changed.emit(self._range)
        if self._value != old_value:
            self.evt_frame_changed.emit(self._value)

    def set_value(self, value: int) -> None:
        """Show a frame. Values outside the range are clamped to it."""
        start, end = self._range
        value = max(start, min(end, int(value)))
        if value == self._value:
            return
        self._value = value
        self._refresh()
        self.evt_frame_changed.emit(value)

    def set_range(self, start: int, end: int) -> None:
        """Play only the frames from `start` to `end` (both included)."""
        last = max(0, self._n_frames - 1)
        start, end = sorted(max(0, min(last, int(x))) for x in (start, end))
        if (start, end) == self._range:
            return
        old_value = self._value
        self._range = (start, end)
        self._value = max(start, min(end, old_value))
        if start == end:
            self.pause()
        self._refresh()
        self.evt_range_changed.emit(self._range)
        if self._value != old_value:
            self.evt_frame_changed.emit(self._value)

    def reset_range(self) -> None:
        """Play all frames."""
        self.set_range(0, self._n_frames - 1)

    def set_fps(self, fps: float) -> None:
        """Set the playback speed in frames per second."""
        if not fps > 0:
            raise ValueError(f"fps must be positive, got {fps}.")
        self._fps = float(fps)
        with hp.qt_signals_blocked(self._fps_combo):
            index = self._fps_combo.findData(self._fps)
            if index == -1:
                index = sum(self._fps_combo.itemData(i) < self._fps for i in range(self._fps_combo.count()))
                self._fps_combo.insertItem(index, f"{self._fps:g} fps", self._fps)
            self._fps_combo.setCurrentIndex(index)
        if self._timer.isActive():
            self._anchor = self._clock()
            self._arm()

    def set_loop_mode(self, mode: LoopMode) -> None:
        """Set what happens at the end of the range: "once", "loop" or "bounce"."""
        if mode not in _LOOP_MODES:
            raise ValueError(f"Unknown loop mode '{mode}'. Use one of: {', '.join(_LOOP_MODES)}.")
        self._loop_mode = mode
        self._direction = 1
        icon, tooltip = _LOOP_MODES[mode]
        self._loop_btn.set_qta(icon)
        self._loop_btn.setToolTip(tooltip)
        self._loop_btn.setAccessibleName(tooltip)

    def play(self) -> None:
        """Start playback. In "once" mode a finished sequence starts again from the start of the range."""
        start, end = self._range
        if self._playing or start == end:
            return
        if self._loop_mode == "once" and self._value == end:
            self.set_value(start)
        if self._value in (start, end):
            self._direction = 1 if self._value == start else -1
        self._playing = True
        self._anchor = self._clock()
        self._arm()
        self._update_play_button()
        self.evt_playing_changed.emit(True)

    def pause(self) -> None:
        """Stop playback at the current frame."""
        if not self._playing:
            return
        self._playing = False
        self._timer.stop()
        self._update_play_button()
        self.evt_playing_changed.emit(False)

    def toggle(self) -> None:
        """Pause when playing, play otherwise."""
        if self._playing:
            self.pause()
        else:
            self.play()

    def step(self, n: int = 1) -> None:
        """Move `n` frames forwards (negative: backwards), stopping at the ends of the range."""
        self.set_value(self._value + n)

    # Playback --------------------------------------------------------------------------------------------------------
    def _arm(self) -> None:
        remaining = self._anchor + 1 / self._fps - self._clock()
        self._timer.start(max(1, round(remaining * 1000)))

    def _on_timeout(self) -> None:
        if not self._playing:
            return
        # 1 ms tolerance for timers that fire a little early
        steps = int((self._clock() - self._anchor + 0.001) * self._fps)
        if steps >= 1:
            self._anchor += steps / self._fps
            value, finished = self._advance(steps)
            self.set_value(value)
            if finished:
                self.pause()
        # armed only now, so a slow slot delays the next frame instead of queueing more
        if self._playing:
            self._arm()

    def _advance(self, steps: int) -> tuple[int, bool]:
        start, end = self._range
        if self._loop_mode == "once":
            value = min(end, self._value + steps)
            return value, value == end
        if self._loop_mode == "loop":
            return start + (self._value - start + steps) % (end - start + 1), False
        last = end - start
        period = 2 * last
        offset = self._value - start
        phase = ((offset if self._direction > 0 else period - offset) + steps) % period
        self._direction = 1 if phase < last else -1
        return start + (phase if phase <= last else period - phase), False

    # Internals -------------------------------------------------------------------------------------------------------
    def _go_to_start(self) -> None:
        self.set_value(self._range[0])

    def _go_to_end(self) -> None:
        self.set_value(self._range[1])

    def _next_loop_mode(self) -> None:
        modes = list(_LOOP_MODES)
        self.set_loop_mode(ty.cast(LoopMode, modes[(modes.index(self._loop_mode) + 1) % len(modes)]))

    def _on_fps_chosen(self, index: int) -> None:
        self.set_fps(self._fps_combo.itemData(index))

    def _text_for(self, frame: int) -> str:
        if self._n_frames == 0:
            return "No frames"
        if self._labels is None:
            return f"{frame + 1} / {self._n_frames}"
        return self._labels(frame) if callable(self._labels) else self._labels[frame]

    def _update_label_width(self) -> None:
        """Fix the label width to the widest label, so that the slider does not move during playback."""
        self._label.ensurePolished()
        n = self._n_frames
        if self._labels is None:
            samples = [f"{n} / {n}" if n else "No frames"]
        else:
            stride = max(1, n // _LABEL_SAMPLES)
            samples = [self._text_for(i) for i in (*range(0, n, stride), n - 1) if n]
        metrics = QFontMetrics(self._label.font())
        width = max((metrics.horizontalAdvance(text) for text in samples), default=0) + 6
        self._label.setFixedWidth(min(_MAX_LABEL_WIDTH, width))

    def _refresh(self) -> None:
        text = self._text_for(self._value)
        metrics = QFontMetrics(self._label.font())
        elided = metrics.elidedText(text, Qt.TextElideMode.ElideRight, self._label.width() - 2)
        self._label.setText(elided)
        self._label.setToolTip(text if elided != text else "")
        self._track.setAccessibleDescription(text)
        enabled = self._n_frames > 1
        for widget in self._controls:
            widget.setEnabled(enabled)
        self._play_btn.setEnabled(enabled and self._range[0] != self._range[1])
        self._track.update()

    def _update_play_button(self) -> None:
        self._play_btn.set_qta("mdi6.pause" if self._playing else "mdi6.play")
        self._play_btn.setToolTip("Pause (Space)" if self._playing else "Play (Space)")
        self._play_btn.setAccessibleName("Pause" if self._playing else "Play")

    def _handle_key(self, event: QKeyEvent) -> bool:
        key = event.key()
        stride = 10 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1
        actions: dict[int, Callable[[], None]] = {
            Qt.Key.Key_Left: lambda: self.step(-stride),
            Qt.Key.Key_Right: lambda: self.step(stride),
            Qt.Key.Key_Home: self._go_to_start,
            Qt.Key.Key_End: self._go_to_end,
            Qt.Key.Key_BracketLeft: lambda: self.set_range(self._value, self._range[1]),
            Qt.Key.Key_BracketRight: lambda: self.set_range(self._range[0], self._value),
            Qt.Key.Key_Backslash: self.reset_range,
            Qt.Key.Key_Space: self.toggle,
        }
        action = actions.get(key)
        if action is None or self._n_frames < 2:
            return False
        action()
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle the playback keys."""
        if not self._handle_key(event):
            super().keyPressEvent(event)

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        """Give the arrow keys the same meaning when a button has focus; Space still presses the button."""
        if (
            isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() != Qt.Key.Key_Space
            and self._handle_key(event)
        ):
            return True
        return super().eventFilter(watched, event)

    def showEvent(self, event: QShowEvent) -> None:
        """Measure the labels again with the styled font."""
        super().showEvent(event)
        self._update_label_width()
        self._refresh()

    def hideEvent(self, event: QHideEvent) -> None:
        """Pause when the bar is no longer visible."""
        self.pause()
        super().hideEvent(event)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Pause when closed."""
        self.pause()
        super().closeEvent(event)
