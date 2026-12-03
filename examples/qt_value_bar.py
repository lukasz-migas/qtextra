"""QtValueBar and QtValueBarGroup: clickable legends with counts and share bars.

Left: three groups summarising a fake study (click a row to "select" it, click a swatch to recolour it).
Right: a single bar updated live, a read-only legend, and a group without share bars.
"""

import random

from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QApplication, QFrame, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_value_bar import QtValueBar, QtValueBarGroup, ValueBarItem

STUDY = {
    "group": [("control", "#4E79A7", 9), ("treated", "#E15759", 14), ("sham", "#76B7B2", 5)],
    "tissue": [("brain", "#F28E2B", 8), ("kidney", "#59A14F", 13), ("liver", "#B07AA1", 7)],
    "batch": [("B1", "#EDC948", 10), ("B2", "#9C755F", 10), ("B3", "#FF9DA7", 8)],
}


def card(parent: QWidget, title: str, *widgets: QWidget) -> QFrame:
    """Titled frame."""
    frame = QFrame(parent)
    frame.setFrameShape(QFrame.Shape.StyledPanel)
    hp.make_v_layout(hp.make_label(frame, title, bold=True), *widgets, spacing=4, margin=10, parent=frame)
    return frame


app = QApplication([])
window = QWidget()
window.setWindowTitle("QtValueBar")
status = hp.make_label(window, "Click a value or a swatch.")

# left: one group per attribute; each row emits its value on click and its new colour after recolouring
groups: dict[str, QtValueBarGroup] = {}
left = []
for attribute, values in STUDY.items():
    group = QtValueBarGroup(window)
    group.set_items([ValueBarItem(value, value, color, count) for value, color, count in values])
    group.evt_clicked.connect(lambda value, a=attribute: status.setText(f"Clicked {a} = {value}"))
    group.evt_color_changed.connect(lambda value, color: status.setText(f"'{value}' is now {color}"))
    groups[attribute] = group
    left.append(card(window, attribute, group))

# right, top: a single bar whose count changes over time
progress = QtValueBar(window, value="done", label="Processed datasets", color="#59A14F", count=0, total=28)
progress.color_editable = False
timer = QTimer(window)
timer.timeout.connect(lambda: progress.set_count((progress.count + 1) % 29))
timer.start(250)

# right, middle: read-only legend (not clickable, colours fixed)
legend = QtValueBarGroup(window, clickable=False, color_editable=False)
legend.set_items([("pos", "positive mode", "#E15759", 19), ("neg", "negative mode", "#4E79A7", 9)])

# right, bottom: compact list without share bars, with a button to shuffle counts
compact = QtValueBarGroup(window, show_bar=False)
compact.set_items([("a", "outlier", "#F28E2B", 3), ("b", "qc_fail", "#B07AA1", 2), ("c", "re-run", "#76B7B2", 4)])
compact.evt_clicked.connect(lambda value: status.setText(f"Clicked tag {value}"))


def shuffle() -> None:
    """Randomise the counts of the study groups."""
    for group in groups.values():
        items = [item._replace(count=random.randint(1, 15)) for item in group.items()]
        group.set_items(items)
    status.setText("Shuffled counts")


right = [
    card(window, "Single bar (live)", progress),
    card(window, "Read-only legend", legend),
    card(window, "Without share bars", compact),
    hp.make_btn(window, "Shuffle study counts", func=shuffle),
]

hp.make_v_layout(
    hp.make_h_layout(
        hp.make_v_layout(*left, stretch_after=True, spacing=8),
        hp.make_v_layout(*right, stretch_after=True, spacing=8),
        spacing=12,
    ),
    status,
    margin=12,
    parent=window,
)
THEMES.apply(window)
window.resize(760, 560)
window.show()
app.exec_()
