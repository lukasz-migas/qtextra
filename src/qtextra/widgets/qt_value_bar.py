"""Clickable legend rows: colour swatch, label, count and a proportion bar."""

from __future__ import annotations

import typing as ty
from collections.abc import Sequence
from typing import NamedTuple

from qtpy.QtCore import QRectF, QSize, Qt, Signal
from qtpy.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPaintEvent, QPen
from qtpy.QtWidgets import QColorDialog, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config import THEMES

__all__ = ("QtValueBar", "QtValueBarGroup", "ValueBarItem")


class ValueBarItem(NamedTuple):
    """One entry of a :class:`QtValueBarGroup`."""

    value: ty.Any
    label: str
    color: str
    count: int


def _with_alpha(color: QColor | str, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(alpha)
    return out


def _muted_text() -> QColor:
    text, background = THEMES.get_qt_color("text"), THEMES.get_qt_color("background")
    return QColor(
        (text.red() + background.red()) // 2,
        (text.green() + background.green()) // 2,
        (text.blue() + background.blue()) // 2,
    )


class QtValueBar(QWidget, QtNamesMixin):
    """A clickable row showing a colour swatch, a label, a count and the count's share of a total.

    Clicking the row emits ``evt_clicked(value)``. Clicking the swatch opens a colour picker (when
    ``color_editable``) and emits ``evt_color_changed(value, hex_color)``.
    """

    evt_clicked = Signal(object)
    evt_color_changed = Signal(object, str)

    SWATCH_SIZE = 14
    ROW_HEIGHT = 36

    def __init__(
        self,
        parent: QWidget | None = None,
        value: ty.Any = None,
        label: str = "",
        color: str = "#808080",
        count: int = 0,
        total: int = 0,
        show_bar: bool = True,
        color_editable: bool = True,
        clickable: bool = True,
    ) -> None:
        super().__init__(parent)
        self.value = value
        self._label = label
        self._color = QColor(color).name()
        self._count = count
        self._total = total
        self._show_bar = show_bar
        self._hovered = False
        self.color_editable = color_editable
        self.clickable = clickable
        self.setMouseTracking(True)
        self.setFixedHeight(self.ROW_HEIGHT if show_bar else self.ROW_HEIGHT - 8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        if clickable:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._update_tooltip()

    # Public API ------------------------------------------------------------------------------------------------------
    def currentLabel(self) -> str:
        """Displayed label."""
        return self._label

    label = renamed_property(currentLabel)

    def currentColor(self) -> str:
        """Swatch colour as a hex string."""
        return self._color

    color = renamed_property(currentColor)

    def currentCount(self) -> int:
        """Displayed count."""
        return self._count

    count = renamed_property(currentCount)

    def set_label(self, label: str) -> None:
        """Set the displayed label."""
        self._label = label
        self._update_tooltip()
        self.update()

    def set_color(self, color: str) -> None:
        """Set the swatch colour."""
        self._color = QColor(color).name()
        self.update()

    def set_count(self, count: int, total: int | None = None) -> None:
        """Set the count, and optionally the total the share bar is relative to."""
        self._count = count
        if total is not None:
            self._total = total
        self._update_tooltip()
        self.update()

    def pick_color(self) -> None:
        """Open a colour picker for the swatch."""
        color = QColorDialog.getColor(QColor(self._color), self, f"Colour for '{self._label}'")
        if color.isValid() and color.name() != self._color:
            self.set_color(color.name())
            self.evt_color_changed.emit(self.value, self._color)

    def sizeHint(self) -> QSize:
        """Size hint."""
        fm = QFontMetrics(self.font())
        return QSize(fm.horizontalAdvance(self._label) + 90, self.height())

    # Internals -------------------------------------------------------------------------------------------------------
    def _update_tooltip(self) -> None:
        share = f" ({100 * self._count / self._total:.0f}%)" if self._total else ""
        tips = [f"<b>{self._label}</b>: {self._count}{share}"]
        if self.clickable:
            tips.append("Click to apply.")
        if self.color_editable:
            tips.append("Click the swatch to change its colour.")
        self.setToolTip("<br>".join(tips))

    def _swatch_rect(self) -> QRectF:
        top = (self.height() - (8 if self._show_bar else 0)) / 2 - self.SWATCH_SIZE / 2 + (2 if self._show_bar else 0)
        return QRectF(10, top, self.SWATCH_SIZE, self.SWATCH_SIZE)

    def enterEvent(self, event: ty.Any) -> None:
        """Track hover."""
        self._hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: ty.Any) -> None:
        """Track hover."""
        self._hovered = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Emit click, or open the colour picker when the swatch was clicked."""
        if event.button() != Qt.MouseButton.LeftButton or not self.rect().contains(event.position().toPoint()):
            super().mouseReleaseEvent(event)
            return
        if self.color_editable and self._swatch_rect().adjusted(-4, -4, 4, 4).contains(event.position()):
            self.pick_color()
        elif self.clickable and self.isEnabled():
            self.evt_clicked.emit(self.value)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the row."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        text_color = THEMES.get_qt_color("text")
        rect = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self._hovered and self.clickable and self.isEnabled():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_with_alpha(THEMES.get_qt_color("highlight"), 0.18))
            painter.drawRoundedRect(rect, 8, 8)
        if not self.isEnabled():
            painter.setOpacity(0.5)

        swatch = self._swatch_rect()
        painter.setPen(QPen(_with_alpha(text_color, 0.25), 1))
        painter.setBrush(QColor(self._color))
        painter.drawEllipse(swatch)

        text_rect = QRectF(
            swatch.right() + 10, swatch.top() - 4, rect.width() - swatch.right() - 60, swatch.height() + 8
        )
        count_rect = QRectF(rect.right() - 56, text_rect.top(), 48, text_rect.height())
        font = QFont(self.font())
        painter.setFont(font)
        painter.setPen(text_color)
        elided = QFontMetrics(font).elidedText(self._label, Qt.TextElideMode.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, elided)
        painter.setPen(_muted_text())
        painter.drawText(count_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, str(self._count))

        if self._show_bar:
            track = QRectF(text_rect.left(), rect.bottom() - 9, rect.right() - 8 - text_rect.left(), 3)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_with_alpha(text_color, 0.08))
            painter.drawRoundedRect(track, 1.5, 1.5)
            share = min(1.0, self._count / self._total) if self._total else 0.0
            if share > 0:
                painter.setBrush(_with_alpha(self._color, 0.9))
                painter.drawRoundedRect(QRectF(track.left(), track.top(), max(3.0, track.width() * share), 3), 1.5, 1.5)


class QtValueBarGroup(QWidget):
    """Vertical list of :class:`QtValueBar` rows.

    Signals from the rows are forwarded: ``evt_clicked(value)`` and ``evt_color_changed(value, hex_color)``.
    """

    evt_clicked = Signal(object)
    evt_color_changed = Signal(object, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        show_bar: bool = True,
        color_editable: bool = True,
        clickable: bool = True,
    ) -> None:
        super().__init__(parent)
        self.show_bar = show_bar
        self.color_editable = color_editable
        self.clickable = clickable
        self._bars: list[QtValueBar] = []
        self._layout = hp.make_v_layout(spacing=0, margin=0, parent=self)
        self._layout.addStretch(1)

    def set_items(self, items: Sequence[ValueBarItem | tuple[ty.Any, str, str, int]], total: int | None = None) -> None:
        """Replace all rows. ``total`` defaults to the sum of counts."""
        self.clear()
        items = [ValueBarItem(*item) for item in items]
        total = sum(item.count for item in items) if total is None else total
        for item in items:
            bar = QtValueBar(
                self,
                value=item.value,
                label=item.label,
                color=item.color,
                count=item.count,
                total=total,
                show_bar=self.show_bar,
                color_editable=self.color_editable,
                clickable=self.clickable,
            )
            bar.evt_clicked.connect(self.evt_clicked.emit)
            bar.evt_color_changed.connect(self.evt_color_changed.emit)
            self._layout.insertWidget(self._layout.count() - 1, bar)
            self._bars.append(bar)

    def items(self) -> list[ValueBarItem]:
        """Return the current rows."""
        return [
            ValueBarItem(bar.value, bar.currentLabel(), bar.currentColor(), bar.currentCount()) for bar in self._bars
        ]

    def bars(self) -> list[QtValueBar]:
        """Return the row widgets."""
        return list(self._bars)

    def bar(self, value: ty.Any) -> QtValueBar | None:
        """Return the row for ``value``."""
        return next((bar for bar in self._bars if type(bar.value) is type(value) and bar.value == value), None)

    def clear(self) -> None:
        """Remove all rows."""
        for bar in self._bars:
            bar.hide()
            self._layout.removeWidget(bar)
            bar.deleteLater()
        self._bars.clear()

    def __len__(self) -> int:
        return len(self._bars)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(320, 200)
        group = QtValueBarGroup(frame)
        group.set_items(
            [
                ("control", "control", "#4E79A7", 9),
                ("treated", "treated", "#E15759", 12),
                ("sham", "sham", "#76B7B2", 5),
            ]
        )
        group.evt_clicked.connect(print)
        group.evt_color_changed.connect(print)
        ha.addWidget(group)
        frame.show()
        sys.exit(app.exec_())

    _main()
