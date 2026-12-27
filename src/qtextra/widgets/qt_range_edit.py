"""Edit a (low, high) pair with spin boxes, a two-handle slider and a histogram of the data."""

from __future__ import annotations

import math
import typing as ty

import numpy as np
from qtpy.QtCore import QEvent, QPointF, QRectF, QSize, Qt, QTimer, Signal
from qtpy.QtGui import QColor, QFocusEvent, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen, QWheelEvent
from qtpy.QtWidgets import QApplication, QDoubleSpinBox, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_spin_box import QtDoubleSpinBox

if ty.TYPE_CHECKING:
    import numpy.typing as npt

__all__ = ("QtRangeEdit",)

Handle = ty.Literal["low", "high"]


def _with_alpha(color: QColor, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(alpha)
    return out


class _SpinBox(QtDoubleSpinBox):
    """Number field for composite editors, shared with :class:`~qtextra.widgets.qt_tolerance_edit.QtToleranceEdit`.

    A typed number counts once it is finished, and the wheel only works when the field has the focus.
    """

    def __init__(self, parent: QWidget, name: str) -> None:
        super().__init__(parent)
        self.setAccessibleName(name)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setKeyboardTracking(False)
        self.setCorrectionMode(QDoubleSpinBox.CorrectionMode.CorrectToNearestValue)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def accept_typed(self) -> None:
        """Take over a number that is still being typed."""
        if self.lineEdit().isModified():
            self.interpretText()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Leave the wheel to a surrounding scroll area unless focused."""
        if self.hasFocus():
            super().wheelEvent(event)
        else:
            event.ignore()


class _RangeTrack(QWidget):
    """Slider with two handles. The histogram uses the same value-to-pixel mapping as the handles."""

    evt_dragged = Signal(float, float)
    evt_stepped = Signal(float, float)
    evt_released = Signal()
    evt_reset = Signal()

    RADIUS = 7
    MARGIN = RADIUS + 3
    HISTOGRAM_HEIGHT = 30

    def __init__(self, parent: QWidget, align_to: QWidget, log: bool) -> None:
        super().__init__(parent)
        self._align_to = align_to
        self._log = log
        self._minimum, self._maximum = 0.0, 1.0
        self._low, self._high = 0.0, 1.0
        self._step = self._resolution = 0.01
        self._edges: list[float] | None = None
        self._heights: list[float] = []
        self._active: Handle = "low"
        self._drag: ty.Literal["low", "high", "either", "window"] | None = None
        self._drag_moved = False
        self._press_x = self._grab_offset = 0.0
        self._press_range = (0.0, 1.0)
        self._hovered: Handle | None = None
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setToolTip(
            "Drag a handle to change one limit, or drag between the handles to move both.<br>"
            "Double-click to select the full range."
        )
        self._update_accessible()
        THEMES.evt_theme_changed.connect(self._on_theme_changed)

    # State -----------------------------------------------------------------------------------------------------------
    def set_bounds(self, minimum: float, maximum: float, step: float, resolution: float) -> None:
        """Set the ends of the track, the keyboard step and the smallest change that can be shown."""
        self._minimum, self._maximum, self._step, self._resolution = minimum, maximum, step, resolution
        self.update()

    def set_range(self, low: float, high: float) -> None:
        """Move both handles without emitting signals."""
        self._low, self._high = low, high
        self._update_accessible()
        self.update()

    def set_histogram(self, edges: npt.NDArray | None, counts: npt.NDArray | None) -> None:
        """Set the bars. ``None`` removes the histogram and the space reserved for it."""
        if edges is None or counts is None:
            self._edges, self._heights = None, []
        else:
            self._edges = [0.0, *(min(1.0, self._fraction(edge)) for edge in edges[1:-1]), 1.0]
            self._heights = (counts / max(1, counts.max(initial=0))).tolist()
        self.updateGeometry()
        self.update()

    # Geometry --------------------------------------------------------------------------------------------------------
    def sizeHint(self) -> QSize:
        """Size hint."""
        return QSize(200, 2 * self.MARGIN + (self.HISTOGRAM_HEIGHT if self._edges is not None else 0))

    def minimumSizeHint(self) -> QSize:
        """Minimum size hint."""
        return QSize(90, self.sizeHint().height())

    def _fraction(self, value: float) -> float:
        if self._maximum <= self._minimum:
            return 0.0
        if self._log:
            return math.log(value / self._minimum) / math.log(self._maximum / self._minimum)
        return (value - self._minimum) / (self._maximum - self._minimum)

    def _value(self, fraction: float) -> float:
        fraction = min(1.0, max(0.0, fraction))
        if self._log:
            return self._minimum * (self._maximum / self._minimum) ** fraction
        return self._minimum + fraction * (self._maximum - self._minimum)

    def _is_integer(self) -> bool:
        return self._resolution == 1 and not self._log and self._maximum > self._minimum

    def _to_x(self, fraction: float) -> float:
        return self.MARGIN + fraction * self._length()

    def _length(self) -> float:
        return max(1.0, self.width() - 2.0 * self.MARGIN)

    def _handle_x(self, handle: Handle) -> float:
        if self._maximum <= self._minimum:
            return self._to_x(0.0 if handle == "low" else 1.0)
        return self._to_x(self._fraction(self._low if handle == "low" else self._high))

    def _nearest(self, x: float) -> Handle:
        low, high = self._handle_x("low"), self._handle_x("high")
        if low == high:
            return "low" if x < low else "high"
        return "low" if abs(x - low) <= abs(x - high) else "high"

    def _handle_at(self, x: float) -> Handle | None:
        handle = self._nearest(x)
        return handle if abs(x - self._handle_x(handle)) <= self.RADIUS + 2 else None

    def _can_move_window(self, x: float) -> bool:
        is_full = self._low <= self._minimum and self._high >= self._maximum
        return not is_full and self._handle_x("low") < x < self._handle_x("high")

    # Changes ---------------------------------------------------------------------------------------------------------
    def _limited(self, handle: Handle, value: float) -> tuple[float, float]:
        """Return the range with one handle at ``value``, stopped by the other handle and by the bounds."""
        if handle == "low":
            return min(max(value, self._minimum), self._high), self._high
        return self._low, max(min(value, self._maximum), self._low)

    def _move_handle(self, handle: Handle, x: float) -> None:
        self._set_active(handle)
        self.evt_dragged.emit(*self._limited(handle, self._value((x - self.MARGIN) / self._length())))

    def _move_window(self, x: float) -> None:
        low, high = self._press_range
        start, end = self._fraction(low), self._fraction(high)
        shift = min(max((x - self._press_x) / self._length(), -start), 1.0 - end)
        if self._log:
            self.evt_dragged.emit(self._value(start + shift), self._value(end + shift))
            return
        # a whole number of resolution steps keeps the width of the window constant after rounding
        delta = round(shift * (self._maximum - self._minimum) / self._resolution) * self._resolution
        self.evt_dragged.emit(low + delta, high + delta)

    def _step_by(self, n_steps: int) -> None:
        value = self._low if self._active == "low" else self._high
        if self._log:
            new = self._value(self._fraction(value) + 0.01 * n_steps)
            if abs(new - value) < self._resolution:
                new = value + math.copysign(self._resolution, n_steps)
        else:
            new = value + n_steps * self._step
        self.evt_stepped.emit(*self._limited(self._active, new))

    def _set_active(self, handle: Handle) -> None:
        self._active = handle
        self._update_accessible()
        self.update()

    def _update_accessible(self) -> None:
        value = self._low if self._active == "low" else self._high
        self.setAccessibleName(f"{self._active.capitalize()} limit")
        self.setAccessibleDescription(f"{value:g}, between {self._minimum:g} and {self._maximum:g}")

    def _on_theme_changed(self) -> None:
        self.update()

    # Events ----------------------------------------------------------------------------------------------------------
    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Start dragging a handle or the whole window."""
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        x = event.position().x()
        self._press_x, self._press_range, self._drag_moved = x, (self._low, self._high), False
        handle = self._handle_at(x)
        self._grab_offset = 0.0
        if handle:
            self._grab_offset = x - self._handle_x(handle)
            self._drag = "either" if self._handle_x("low") == self._handle_x("high") else handle
            self._set_active(handle)
        elif self._can_move_window(x):
            self._drag = "window"
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        else:
            self._drag = self._nearest(x)
            self._move_handle(self._drag, x)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Continue a drag, or show what is below the pointer."""
        x = event.position().x()
        if self._drag is None:
            self._update_hover(x)
            return
        if self._drag == "either" and x != self._press_x:
            self._drag = "low" if x < self._press_x else "high"
        if self._drag == "window":
            self._drag_moved = self._drag_moved or abs(x - self._press_x) >= QApplication.startDragDistance()
            if self._drag_moved:
                self._move_window(x)
        elif self._drag in ("low", "high"):
            self._move_handle(self._drag, x - self._grab_offset)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Finish a drag. A click between the handles moves the nearest one."""
        if event.button() != Qt.MouseButton.LeftButton or self._drag is None:
            super().mouseReleaseEvent(event)
            return
        x = event.position().x()
        if self._drag == "window" and not self._drag_moved:
            self._move_handle(self._nearest(x), x)
        self._drag = None
        self._update_hover(x)
        self.evt_released.emit()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        """Reset to the full range."""
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = None
            self.evt_reset.emit()

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Move the focused handle, or let a surrounding scroll area scroll when not focused."""
        delta = event.angleDelta().y()
        if not self.hasFocus() or not delta:
            event.ignore()
            return
        self._step_by(1 if delta > 0 else -1)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Move the focused handle."""
        key = event.key()
        steps = {
            Qt.Key.Key_Left: -1,
            Qt.Key.Key_Down: -1,
            Qt.Key.Key_Right: 1,
            Qt.Key.Key_Up: 1,
            Qt.Key.Key_PageDown: -10,
            Qt.Key.Key_PageUp: 10,
        }
        if key in steps:
            self._step_by(steps[key])
        elif key == Qt.Key.Key_Home:
            self.evt_stepped.emit(*self._limited(self._active, self._minimum))
        elif key == Qt.Key.Key_End:
            self.evt_stepped.emit(*self._limited(self._active, self._maximum))
        else:
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.evt_released.emit()
            super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        """Start on the handle that comes first in the direction of the tab key."""
        if event.reason() == Qt.FocusReason.TabFocusReason:
            self._set_active("low")
        elif event.reason() == Qt.FocusReason.BacktabFocusReason:
            self._set_active("high")
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        """Finish keyboard changes."""
        self.evt_released.emit()
        super().focusOutEvent(event)

    def focusNextPrevChild(self, forward: bool) -> bool:
        """Tab through both handles before leaving the track."""
        if forward and self._active == "low":
            self._set_active("high")
            return True
        if not forward and self._active == "high":
            self._set_active("low")
            return True
        return super().focusNextPrevChild(forward)

    def leaveEvent(self, event: QEvent) -> None:
        """Clear the hover highlight."""
        self._hovered = None
        self.update()
        super().leaveEvent(event)

    def _update_hover(self, x: float) -> None:
        self._hovered = self._handle_at(x)
        if self._hovered:
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif self._can_move_window(x):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        else:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update()

    # Painting --------------------------------------------------------------------------------------------------------
    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the histogram, the groove and the handles."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self.isEnabled():
            painter.setOpacity(0.4)
        accent, text = THEMES.get_qt_color("info"), THEMES.get_qt_color("text")
        low_x, high_x = self._handle_x("low"), self._handle_x("high")
        center = QRectF(self._align_to.geometry()).center().y() - self.y()

        painter.setPen(Qt.PenStyle.NoPen)
        self._paint_bars(painter, center - 3, _with_alpha(text, 0.28))
        painter.save()
        # the bar of an integer is centred on it, so all of it belongs to the range
        extra = self._length() * 0.5 / (self._maximum - self._minimum) if self._is_integer() else 0.0
        painter.setClipRect(QRectF(low_x - extra, 0, high_x - low_x + 2 * extra, self.height()))
        self._paint_bars(painter, center - 3, accent)
        painter.restore()

        painter.setBrush(_with_alpha(text, 0.28))
        painter.drawRoundedRect(QRectF(self.MARGIN, center - 2, self._length(), 4), 2, 2)
        painter.setBrush(accent)
        painter.drawRect(QRectF(low_x, center - 2, high_x - low_x, 4))

        for handle, x in (("low", low_x), ("high", high_x)):
            if self.hasFocus() and self._active == handle:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_with_alpha(accent, 0.4))
                painter.drawEllipse(QPointF(x, center), self.RADIUS + 3, self.RADIUS + 3)
            painter.setPen(QPen(accent, 2))
            painter.setBrush(accent if handle in (self._hovered, self._drag) else THEMES.get_qt_color("background"))
            painter.drawEllipse(QPointF(x, center), self.RADIUS - 1, self.RADIUS - 1)

    def _paint_bars(self, painter: QPainter, bottom: float, color: QColor) -> None:
        if self._edges is None:
            return
        painter.setBrush(color)
        for left, right, height in zip(self._edges, self._edges[1:], self._heights):
            if height > 0:
                left_x, right_x = self._to_x(left), self._to_x(right)
                gap = 1.0 if right_x - left_x >= 3 else 0.0
                # rare values stay visible next to a very common one
                height_px = max(1.5, height * (bottom - 1))
                painter.drawRect(QRectF(left_x, bottom - height_px, right_x - left_x - gap, height_px))


class QtRangeEdit(QWidget):
    """Edit a (low, high) pair with two spin boxes, a two-handle slider and an optional histogram.

    The low value never passes the high one. A dragged handle stops at the other handle. A number typed or stepped
    past the other limit is kept and pushes that limit along, so a new range can be typed in any order.

    ``evt_value_changed`` follows every change. ``evt_value_committed`` is emitted when the user has finished: on
    mouse release, on Enter, when a spin box loses focus, and shortly after the last key press, wheel turn or
    spin box click. Values set from code emit ``evt_value_changed`` only.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    minimum, maximum : float
        Bounds of the range. They are widened to the nearest number that can be shown with ``decimals``.
    value : tuple[float, float] | None
        Initial range. ``None`` selects the full range.
    decimals : int
        Number of decimals. Values are rounded to it. With ``0`` the value is a pair of ``int``.
    step : float | None
        Step of the spin boxes and arrow keys. ``None`` picks about 1% of the bounds. Not used when ``log`` is set.
    suffix : str
        Text shown after the numbers, such as ``" Da"``.
    log : bool
        Use a logarithmic track. The lower bound must then be positive: if it is not, it becomes the smallest
        number that can be shown with ``decimals``.
    show_slider : bool
        Show the slider and histogram between the spin boxes.
    """

    evt_value_changed = Signal(tuple)
    evt_value_committed = Signal(tuple)

    N_BINS = 40
    COMMIT_DELAY_MS = 300

    def __init__(
        self,
        parent: QWidget | None = None,
        minimum: float = 0.0,
        maximum: float = 1.0,
        value: tuple[float, float] | None = None,
        decimals: int = 2,
        step: float | None = None,
        suffix: str = "",
        log: bool = False,
        show_slider: bool = True,
    ) -> None:
        super().__init__(parent)
        self._decimals = decimals
        self._resolution = 10.0**-decimals
        self._step = step
        self._log = log
        self._sorted: npt.NDArray | None = None
        self._minimum = self._maximum = 0.0
        self._low = self._high = 0.0
        self._committed = (0.0, 0.0)

        self._low_spin = self._make_spin_box("Low limit", suffix)
        self._high_spin = self._make_spin_box("High limit", suffix)
        self._low_spin.valueChanged.connect(self._on_low_typed)
        self._high_spin.valueChanged.connect(self._on_high_typed)
        self._readout = hp.make_label(self, "", object_name="tip_label", hide=True)
        self._track: _RangeTrack | None = None
        if show_slider:
            self._track = _RangeTrack(self, self._low_spin, log)
            self._track.evt_dragged.connect(self._on_track_dragged)
            self._track.evt_stepped.connect(self._on_track_stepped)
            self._track.evt_released.connect(self._commit)
            self._track.evt_reset.connect(self._on_track_reset)

        self._commit_timer = QTimer(self)
        self._commit_timer.setSingleShot(True)
        self._commit_timer.setInterval(self.COMMIT_DELAY_MS)
        self._commit_timer.timeout.connect(self._commit)

        layout = hp.make_grid_layout(spacing=0, margin=0, parent=self)
        layout.setHorizontalSpacing(4)
        layout.addWidget(self._low_spin, 0, 0, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._track or hp.make_label(self, "to"), 0, 1)
        layout.addWidget(self._high_spin, 0, 2, Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self._readout, 1, 0, 1, 3, Qt.AlignmentFlag.AlignHCenter)
        layout.setColumnStretch(1 if show_slider else 3, 1)
        layout.setRowStretch(2, 1)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusProxy(self._low_spin)
        # left to right, not in the order of creation
        for first, second in zip((self._low_spin, self._track), (self._track, self._high_spin)):
            if first and second:
                QWidget.setTabOrder(first, second)

        self.set_bounds(minimum, maximum)
        if value is not None:
            self.set_value(*value)

    def _make_spin_box(self, name: str, suffix: str) -> _SpinBox:
        spin = _SpinBox(self, name)
        spin.setToolTip(name)
        spin.setDecimals(self._decimals)
        spin.setSuffix(suffix)
        if self._log:
            spin.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
        spin.editingFinished.connect(self._commit)
        return spin

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def value(self) -> tuple[float, float]:
        """Selected (low, high) range. Accepts a number that is still being typed."""
        self._low_spin.accept_typed()
        self._high_spin.accept_typed()
        return self._as_value(self._low, self._high)

    def set_value(self, low: float, high: float) -> None:
        """Select a range. Values are ordered, limited to the bounds and rounded to the number of decimals."""
        if math.isnan(low) or math.isnan(high):
            raise ValueError("The range limits must be numbers, not NaN.")
        low, high = sorted((low, high))
        self._change(low, high, by_user=False)

    @property
    def bounds(self) -> tuple[float, float]:
        """Lowest and highest value that can be selected."""
        return self._as_value(self._minimum, self._maximum)

    def set_bounds(self, minimum: float, maximum: float) -> None:
        """Set the lowest and highest value that can be selected.

        A full range stays full. Any other range is limited to the new bounds, or reset when nothing of it is left.
        """
        if not (math.isfinite(minimum) and math.isfinite(maximum)) or minimum > maximum:
            raise ValueError(f"The bounds must be finite and in order, got {minimum} and {maximum}.")
        minimum, maximum = self._round_down(minimum), self._round_up(maximum)
        if self._log:
            if maximum <= 0:
                raise ValueError(f"A logarithmic range needs a positive maximum, got {maximum}.")
            minimum = minimum if minimum > 0 else min(self._resolution, maximum)

        low, high = self._low, self._high
        if self.is_full_range or low > maximum or high < minimum:
            low, high = minimum, maximum
        self._minimum, self._maximum = minimum, maximum

        step = self._step or max(self._resolution, 10.0 ** math.floor(math.log10((maximum - minimum) / 100 or 1)))
        for spin in (self._low_spin, self._high_spin):
            with hp.qt_signals_blocked(spin):
                spin.setRange(minimum, maximum)
                spin.setSingleStep(step)
        if self._track:
            self._track.set_bounds(minimum, maximum, step, self._resolution)
        self._update_histogram()
        if not self._change(low, high, by_user=False):
            self._sync()

    def set_data(self, values: npt.ArrayLike | None) -> None:
        """Take the bounds and the histogram from data. ``None`` removes the histogram.

        NaN and infinite values are ignored. With ``log=True``, values at or below zero have no place on the track:
        they get no bar, and the readout counts them as outside the range. The current range is kept as described in
        :meth:`set_bounds`. Bounds do not change when there is nothing to show.

        The values are copied and sorted once, so moving the handles never goes through the data again.
        """
        if values is None:
            self._sorted = None
        else:
            array = np.asarray(values).ravel()
            if array.dtype != np.float32:
                array = array.astype(np.float64)
            self._sorted = array[np.isfinite(array)]
            self._sorted.sort()
            shown = self._sorted
            if self._log:
                shown = shown[np.searchsorted(shown, 0, side="right") :]
            if shown.size:
                self.set_bounds(float(shown[0]), float(shown[-1]))
                return
        self._update_histogram()
        self._update_readout()

    def reset(self) -> None:
        """Select the full range."""
        self._change(self._minimum, self._maximum, by_user=False)

    @property
    def is_full_range(self) -> bool:
        """Whether nothing is cut off."""
        return self._low <= self._minimum and self._high >= self._maximum

    # Internals -------------------------------------------------------------------------------------------------------
    def _as_value(self, low: float, high: float) -> tuple[float, float]:
        return (int(low), int(high)) if self._decimals == 0 else (float(low), float(high))

    def _round_down(self, value: float) -> float:
        rounded = round(value, self._decimals)
        return rounded if rounded <= value else round(rounded - self._resolution, self._decimals)

    def _round_up(self, value: float) -> float:
        return -self._round_down(-value)

    def _limit(self, value: float) -> float:
        return round(min(max(value, self._minimum), self._maximum), self._decimals)

    def _change(self, low: float, high: float, by_user: bool) -> bool:
        """Apply a range and return whether it is different from the previous one."""
        low, high = self._limit(low), self._limit(high)
        if (low, high) == (self._low, self._high):
            return False
        self._low, self._high = low, high
        if not by_user:
            self._commit_timer.stop()
            self._committed = (low, high)
        self._sync()
        self.evt_value_changed.emit(self._as_value(low, high))
        return True

    def _sync(self) -> None:
        with hp.qt_signals_blocked(self._low_spin, self._high_spin):
            self._low_spin.setValue(self._low)
            self._high_spin.setValue(self._high)
        if self._track:
            self._track.set_range(self._low, self._high)
        self._update_readout()

    def _commit(self) -> None:
        self._commit_timer.stop()
        if self._committed != (self._low, self._high):
            self._committed = (self._low, self._high)
            self.evt_value_committed.emit(self._as_value(self._low, self._high))

    def _count_up_to(self, value: float | npt.NDArray, inclusive: bool) -> ty.Any:
        """Count the values below ``value``, or up to and including it."""
        side: ty.Literal["left", "right"] = "right" if inclusive else "left"
        return np.searchsorted(self._sorted, np.asarray(value, dtype=self._sorted.dtype), side=side)

    def _update_histogram(self) -> None:
        if not self._track:
            return
        if self._sorted is None:
            self._track.set_histogram(None, None)
            return
        low, high = self._minimum, self._maximum
        if low == high:
            edges = np.asarray([low, high])
        elif self._log:
            edges = np.geomspace(low, high, self.N_BINS + 1)
        elif self._decimals == 0:
            # each bin is centred on an equal number of integers, to avoid a comb pattern
            edges = np.append(np.arange(low, high + 1, math.ceil((high - low) / self.N_BINS)), high + 1) - 0.5
        else:
            edges = np.linspace(low, high, self.N_BINS + 1)
        positions = self._count_up_to(edges, inclusive=False)
        positions[-1] = self._count_up_to(high, inclusive=True)
        self._track.set_histogram(edges, np.diff(positions))

    def _update_readout(self) -> None:
        self._readout.setVisible(self._sorted is not None)
        if self._sorted is None:
            return
        total = self._sorted.size
        if not total:
            self._readout.setText("No values")
            self._readout.setToolTip("The data has no finite values.")
            return
        count = int(self._count_up_to(self._high, inclusive=True) - self._count_up_to(self._low, inclusive=False))
        percent = f"{100 * count / total:.0f}%"
        if percent == "0%" and count:
            percent = "<1%"
        elif percent == "100%" and count < total:
            percent = ">99%"
        tooltip = f"{count:,} of {total:,} values are in this range."
        n_hidden = int(self._count_up_to(0, inclusive=True)) if self._log else 0
        if n_hidden:
            tooltip += f" {n_hidden:,} at or below zero cannot be shown on a logarithmic scale and count as outside."
        self._readout.setText(f"{percent} of values")
        self._readout.setToolTip(tooltip)

    def _on_low_typed(self, value: float) -> None:
        self._change(value, max(value, self._high), by_user=True)
        self._commit_timer.start()

    def _on_high_typed(self, value: float) -> None:
        self._change(min(value, self._low), value, by_user=True)
        self._commit_timer.start()

    def _on_track_dragged(self, low: float, high: float) -> None:
        self._change(low, high, by_user=True)

    def _on_track_stepped(self, low: float, high: float) -> None:
        self._change(low, high, by_user=True)
        self._commit_timer.start()

    def _on_track_reset(self) -> None:
        self._change(self._minimum, self._maximum, by_user=True)
        self._commit()


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        widget = QtRangeEdit(frame, suffix=" Da")
        widget.set_data(np.random.default_rng(0).normal(500, 100, 10_000))
        widget.evt_value_changed.connect(print)
        ha.addWidget(widget)
        frame.show()
        sys.exit(app.exec_())

    _main()
