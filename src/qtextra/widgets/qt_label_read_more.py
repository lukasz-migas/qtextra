# ruff: noqa: D102
from qtpy.QtCore import Qt
from qtpy.QtGui import QMouseEvent
from qtpy.QtWidgets import QHBoxLayout, QLabel, QWidget

from qtextra.widgets.qt_separator import QtHorzLine


class QReadMoreLessLabel(QWidget):
    """Read more/less label."""

    def __init__(self, parent, text: str):
        QWidget.__init__(self, parent)

        self.text = text
        self.readmore = False
        self.readmore_text = None
        self.readmore_left = ""
        self.readmore_right = ""
        self.readless_text = ""

        # Explanation text
        # labels are top-aligned themselves - aligning the layout would pin word-wrapped labels to their
        # default size hint and clip the text
        self.explanation_layout = QHBoxLayout()
        self.mousePressEvent = self.state_toggle

        if "<moreless>" in text:
            self.readless_text, self.readmore_text = text.split("<moreless>")
            self.readmore_left, self.readmore_right = self.readmore_text.split("<split>")
            text_left = self.readless_text + ("" if self.readmore_right.strip() == "" else "<b>Read more...</b>")
            text_right = ""
        else:
            text_left, text_right = text.split("<split>")

        self.explanation_text_left = QLabel(text_left, self)
        self.explanation_text_left.setWordWrap(True)
        self.explanation_text_left.setTextFormat(Qt.TextFormat.RichText)
        self.explanation_text_left.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.explanation_layout.addWidget(self.explanation_text_left, 50)

        # Vertical Line Break
        self.vertical_break = QtHorzLine(self)
        self.explanation_layout.addWidget(self.vertical_break)

        self.explanation_text_right = QLabel(text_right, self)
        self.explanation_text_right.setWordWrap(True)
        self.explanation_text_right.setTextFormat(Qt.TextFormat.RichText)
        self.explanation_text_right.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.explanation_layout.addWidget(self.explanation_text_right, 50)

        self._set_right_visible(bool(text_right))

        self.setLayout(self.explanation_layout)

    def state_toggle(self, a0: QMouseEvent) -> None:
        if self.readmore_text is not None and self.readmore_right.strip() != "":
            self.readmore = not self.readmore
            if self.readmore:
                self.explanation_text_left.setText(self.readmore_left)
                self.explanation_text_right.setText(self.readmore_right + "<b>Read less...</b>")
            else:
                self.explanation_text_left.setText(self.readless_text + "<b>Read more...</b>")
                self.explanation_text_right.setText("")
            self._set_right_visible(self.readmore)

    def _set_right_visible(self, visible: bool) -> None:
        """Show the right column only when it has text, so the left column can use the full width."""
        self.vertical_break.setVisible(visible)
        self.explanation_text_right.setVisible(visible)


if __name__ == "__main__":  # pragma: no cover

    def _make_text():
        return """
    You can use this widget to create a label that can be expanded or collapsed.
    <br><br>
    Some info which can take a little bit of space
    <moreless>
    Some more text that will be hidden
    <split>
    Even some more text and even more text
    """

    def _main():  # type: ignore[no-untyped-def]
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(600, 600)

        wdg = QReadMoreLessLabel(parent=frame, text=_make_text())
        ha.addWidget(wdg)

        frame.show()
        sys.exit(app.exec_())

    _main()
