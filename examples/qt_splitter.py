"""Splitter with titled handles."""

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES

app = QApplication([])

widget = QWidget()
THEMES.apply(widget)


def _panel(text: str) -> QWidget:
    """Simple panel with a centered label."""
    panel = QWidget()
    hp.make_v_layout(hp.make_label(panel, text, alignment=Qt.AlignmentFlag.AlignCenter), parent=panel)
    return panel


# panels stacked on top of each other - drag the titled handles to resize
vertical = hp.make_text_splitter(
    widget,
    _panel("Dataset overview"),
    ("Study statistics", _panel("Statistics panel")),
    ("Notes", _panel("Notes panel")),
    _panel("Panel with a plain handle above it"),
    bold=True,  # opt-in bold titles
)

# panels side-by-side - the title is rotated
horizontal = hp.make_text_splitter(
    widget,
    vertical,
    ("Details", _panel("Details panel")),
    orientation="horizontal",
    collapsible=False,
)

# titles can be changed later
toggle = hp.make_btn(widget, "Toggle 'Notes' title")
toggle.clicked.connect(
    lambda: vertical.setHandleText(2, "" if vertical.handleText(2) else "Notes"),
)

hp.make_v_layout(horizontal, toggle, parent=widget, stretch_id=(0,))
widget.resize(700, 500)
widget.show()

app.exec_()
