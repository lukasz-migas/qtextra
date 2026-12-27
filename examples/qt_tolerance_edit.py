"""QtToleranceEdit: choose the mass tolerance for extracting a list of target ions.

The table shows the m/z window that would be extracted for each ion. Change the number or switch between ppm and Da:
the switch converts the number at the middle of the target list, so the windows there stay the same.
"""

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QAbstractItemView, QApplication, QHeaderView, QTableWidget, QTableWidgetItem, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit

IONS = {
    "Choline [M]+": 104.1070,
    "Creatine [M+H]+": 132.0768,
    "Glutathione [M+H]+": 308.0911,
    "LPC 16:0 [M+H]+": 496.3398,
    "PC 34:1 [M+H]+": 760.5851,
    "TG 52:2 [M+NH4]+": 876.8015,
    "Cardiolipin 72:8 [M-H]-": 1447.9649,
}
names, mzs = list(IONS), np.array(list(IONS.values()))

app = QApplication([])
window = QWidget()
window.setWindowTitle("Extraction settings")

tolerance = QtToleranceEdit(window, value=5, unit="ppm", reference=(mzs.min(), mzs.max()))

table = QTableWidget(len(IONS), 4, window)
table.setHorizontalHeaderLabels(["Ion", "m/z", "Low", "High"])
table.verticalHeader().hide()
table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)


def update_table() -> None:
    """Show the extraction window of each ion."""
    low, high = tolerance.mzWindow(mzs)
    for row, (name, *numbers) in enumerate(zip(names, mzs, low, high)):
        table.setItem(row, 0, QTableWidgetItem(name))
        for column, number in enumerate(numbers, start=1):
            item = QTableWidgetItem(f"{number:.4f}")
            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, column, item)


tolerance.evt_value_changed.connect(update_table)
update_table()

hp.make_v_layout(
    hp.make_h_layout(
        hp.make_label(window, "Mass tolerance", bold=True, alignment=Qt.AlignmentFlag.AlignTop),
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
