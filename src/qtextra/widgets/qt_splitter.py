"""Splitter whose handles can display a section title."""

from __future__ import annotations

from qtpy.QtCore import Property, QEvent, QSize, Qt
from qtpy.QtGui import QColor, QPainter, QPaintEvent, QPen
from qtpy.QtWidgets import QSplitter, QSplitterHandle, QWidget

TEXT_PADDING = 6  # extra space (px) around the text, across the handle
TEXT_GAP = 8  # space (px) between the text and the lines on either side


class QtTextSplitterHandle(QSplitterHandle):
    """Splitter handle that draws `--- text ---` and can be dragged like any other handle.

    Without text, the handle is drawn by the style exactly like a normal `QSplitter` handle.
    Line color and width can be set from QSS with `qproperty-lineColor` and `qproperty-lineWidth`,
    text color and font with `color` and `font-*`. The `bold` dynamic property can be used in QSS to
    style bold titles, e.g. `QtTextSplitterHandle[bold="true"]`.
    """

    def __init__(self, orientation: Qt.Orientation, parent: QSplitter):
        super().__init__(orientation, parent)
        self._text = ""
        self._line_color = QColor()
        self._line_width = 2

    def text(self) -> str:
        """Return the handle text."""
        return self._text

    def setText(self, text: str) -> None:
        """Set the handle text; an empty string turns it back into a plain handle."""
        self._text = text
        self.setToolTip(text)
        self.updateGeometry()
        self.update()

    def get_line_color(self) -> QColor:
        """Return color of the lines; falls back to the text color when not set."""
        if self._line_color.isValid():
            return self._line_color
        return self.palette().color(self.foregroundRole())

    def set_line_color(self, color: QColor) -> None:
        """Set color of the lines."""
        self._line_color = QColor(color)
        self.update()

    lineColor = Property(QColor, fget=get_line_color, fset=set_line_color)

    def get_line_width(self) -> int:
        """Return width of the lines."""
        return self._line_width

    def set_line_width(self, width: int) -> None:
        """Set width of the lines."""
        self._line_width = max(1, width)
        self.update()

    lineWidth = Property(int, fget=get_line_width, fset=set_line_width)

    def sizeHint(self) -> QSize:
        """Grow the handle so the text fits when text is set."""
        hint = super().sizeHint()
        if not self._text:
            return hint
        self.ensurePolished()  # make sure the font from QSS is applied before measuring
        extent = self.fontMetrics().height() + TEXT_PADDING
        if self.orientation() == Qt.Orientation.Vertical:  # panels stacked, handle is a horizontal bar
            hint.setHeight(max(hint.height(), extent))
        else:
            hint.setWidth(max(hint.width(), extent))
        return hint

    def changeEvent(self, event: QEvent) -> None:
        """Re-layout when the font changes (e.g. after the stylesheet is applied)."""
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self.updateGeometry()
        super().changeEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Draw the text with a line on either side."""
        if not self._text:
            super().paintEvent(event)
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        rect = self.rect()
        if self.orientation() == Qt.Orientation.Horizontal:  # panels side-by-side, rotate to read top-to-bottom
            painter.translate(rect.width(), 0)
            painter.rotate(90)
            rect = rect.transposed()

        metrics = self.fontMetrics()
        text = metrics.elidedText(self._text, Qt.TextElideMode.ElideRight, max(0, rect.width() - 2 * TEXT_GAP))
        text_width = metrics.horizontalAdvance(text)
        text_left = rect.center().x() - text_width // 2
        mid = rect.center().y()

        painter.setPen(QPen(self.get_line_color(), self._line_width))
        if text:
            painter.drawLine(rect.left(), mid, text_left - TEXT_GAP, mid)
            painter.drawLine(text_left + text_width + TEXT_GAP, mid, rect.right(), mid)
        else:
            painter.drawLine(rect.left(), mid, rect.right(), mid)

        painter.setPen(self.palette().color(self.foregroundRole()))
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)


class QtTextSplitter(QSplitter):
    """Splitter where each handle can show a section title, e.g. `--- Study statistics ---`.

    The title of handle `i` sits before (above/left of) the widget at index `i`. Qt never shows
    handle 0, so the first widget cannot have a title.
    """

    _bold_titles: bool = False

    def createHandle(self) -> QSplitterHandle:
        """Create handle that can display text."""
        handle = QtTextSplitterHandle(self.orientation(), self)
        handle.setProperty("bold", self._bold_titles)
        return handle

    def boldTitles(self) -> bool:
        """Return whether handle titles are drawn in bold."""
        return self._bold_titles

    def setBoldTitles(self, bold: bool) -> None:
        """Draw handle titles in bold (styled by the `QtTextSplitterHandle[bold="true"]` QSS rule)."""
        self._bold_titles = bold
        for index in range(self.count()):
            handle = self.handle(index)
            handle.setProperty("bold", bold)
            handle.style().unpolish(handle)
            handle.style().polish(handle)
            handle.updateGeometry()
            handle.update()

    def addWidget(self, widget: QWidget, title: str = "") -> None:
        """Add widget, optionally with a title on the handle before it."""
        super().addWidget(widget)
        if title:
            self.setHandleText(self.indexOf(widget), title)

    def insertWidget(self, index: int, widget: QWidget, title: str = "") -> None:
        """Insert widget at `index`, optionally with a title on the handle before it."""
        super().insertWidget(index, widget)
        if title:
            self.setHandleText(self.indexOf(widget), title)

    def setHandleText(self, index: int, text: str) -> None:
        """Set text of the handle before the widget at `index`."""
        handle = self.handle(index)
        if handle is None:
            raise IndexError(f"No splitter handle at index {index}")
        handle.setText(text)

    def handleText(self, index: int) -> str:
        """Return text of the handle before the widget at `index`."""
        handle = self.handle(index)
        return handle.text() if handle is not None else ""


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        import qtextra.helpers as hp
        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(400, 400)
        splitter = hp.make_text_splitter(
            frame,
            hp.make_label(frame, "Panel A"),
            ("Study statistics", hp.make_label(frame, "Panel B")),
            hp.make_label(frame, "Panel C (no title)"),
        )
        ha.addWidget(splitter)
        side = hp.make_text_splitter(
            frame,
            hp.make_label(frame, "Left"),
            ("Details", hp.make_label(frame, "Right")),
            orientation="horizontal",
        )
        ha.addWidget(side)
        frame.show()
        sys.exit(app.exec_())

    _main()
