"""QtToleranceEdit: choose the tolerance for checking measured parts against their drawing.

The table shows the limits of each dimension and whether the measured part is within them. Change the number or switch
between % and mm: the switch converts the number at the middle of the listed dimensions, so the limits there stay the
same, while small dimensions get wider and large ones get narrower.
"""

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit, ToleranceUnit

# name: (length on the drawing, measured length) in mm
DIMENSIONS = {
    "Pin diameter": (6.0, 6.02),
    "Slot width": (12.5, 12.41),
    "Bore depth": (24.0, 24.19),
    "Flange width": (45.0, 45.31),
    "Shaft length": (80.0, 79.62),
    "Plate length": (120.0, 120.95),
}
nominal, measured = np.array(list(DIMENSIONS.values())).T

app = QApplication([])
window = QWidget()
window.setWindowTitle("Part inspection")

tolerance = QtToleranceEdit(
    window,
    value=0.5,
    units=("%", ToleranceUnit("mm", default=0.2)),
    reference=(nominal.min(), nominal.max()),
    quantity="length",
)

table = QTableWidget(len(DIMENSIONS), 6, window)
table.setHorizontalHeaderLabels(["Dimension", "Drawing", "Low", "High", "Measured", "Result"])
table.verticalHeader().hide()
table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)


def update_table() -> None:
    """Show the limits of each dimension and check the measured part."""
    low, high = tolerance.limits(nominal)
    passed = (low <= measured) & (measured <= high)
    for row, name in enumerate(DIMENSIONS):
        table.setItem(row, 0, QTableWidgetItem(name))
        for column, numbers in enumerate((nominal, low, high, measured), start=1):
            item = QTableWidgetItem(f"{numbers[row]:.2f}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, column, item)
        table.setItem(row, 5, QTableWidgetItem("Pass" if passed[row] else "Out of limits"))


tolerance.evt_value_changed.connect(update_table)
update_table()

hp.make_v_layout(
    hp.make_h_layout(
        hp.make_label(window, "Tolerance", bold=True, alignment=Qt.AlignmentFlag.AlignTop),
        tolerance,
        stretch_id=1,
        spacing=12,
    ),
    table,
    stretch_id=1,
    spacing=10,
    margin=12,
    parent=window,
)
THEMES.apply(window)
window.resize(680, 330)
window.show()
app.exec()
