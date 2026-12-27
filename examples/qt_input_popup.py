"""A layer list where each name, opacity and size is edited in place."""

from __future__ import annotations

from qtpy.QtCore import QRectF, Qt, QTimer
from qtpy.QtGui import QColor, QPainter, QPaintEvent
from qtpy.QtWidgets import QApplication, QGridLayout, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_input_popup import QtInputPopup


class Swatch(QWidget):
    """Dot painted with a layer's colour, opacity and size."""

    def __init__(self, color: str, opacity: float, size: int) -> None:
        super().__init__()
        self.color, self.opacity, self.size_px = color, opacity, size
        self.setFixedSize(40, 40)
        self.setAccessibleName("Layer preview")

    def set_opacity(self, opacity: float) -> None:
        """Set the opacity."""
        self.opacity = opacity
        self.update()

    def set_size_px(self, size: int) -> None:
        """Set the dot diameter."""
        self.size_px = size
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the dot."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        color = QColor(self.color)
        color.setAlphaF(self.opacity)
        painter.setBrush(color)
        painter.setPen(Qt.PenStyle.NoPen)
        rect = QRectF(0, 0, self.size_px, self.size_px)
        rect.moveCenter(QRectF(self.rect()).center())
        painter.drawEllipse(rect)


app = QApplication([])

window = QWidget()
window.setWindowTitle("Layers")
window.resize(460, 280)
THEMES.apply(window)

layout = hp.make_v_layout(spacing=10, margin=16, parent=window)
layout.addWidget(hp.make_label(window, "Regions of interest", bold=True))
grid = QGridLayout()
grid.setHorizontalSpacing(10)
grid.setVerticalSpacing(8)
layout.addLayout(grid)
status = hp.make_label(window, "Click a name, opacity or size to change it.", object_name="tip_label")
layout.addStretch(1)
layout.addWidget(status)

names: list[hp.Qw.QPushButton] = []


def add_layer(row: int, name: str, color: str, opacity: float, size: int) -> None:
    """Add one row with a swatch and three editable chips."""
    swatch = Swatch(color, opacity, size)
    name_chip = hp.make_btn(window, name)
    opacity_chip = hp.make_btn(window, f"{opacity:.0%}", tooltip="Change opacity")
    size_chip = hp.make_btn(window, f"{size} px", tooltip="Change size")
    names.append(name_chip)

    def rename() -> None:
        taken = {chip.text().casefold() for chip in names if chip is not name_chip}

        def validate(value: str) -> str | None:
            if not value.strip():
                return "Enter a name."
            return "That name is already used." if value.strip().casefold() in taken else None

        popup = QtInputPopup.text(window, "Region name", value=name_chip.text(), validator=validate)
        popup.evt_accepted.connect(lambda value: name_chip.setText(value.strip()))
        popup.show_near(name_chip)

    def change_opacity() -> None:
        popup = QtInputPopup.floating(window, "Opacity", value=swatch.opacity, minimum=0, maximum=1, step_size=0.05)
        popup.evt_preview.connect(swatch.set_opacity)
        popup.evt_accepted.connect(swatch.set_opacity)
        popup.evt_accepted.connect(lambda value: opacity_chip.setText(f"{value:.0%}"))
        popup.show_near(opacity_chip)

    def change_size() -> None:
        popup = QtInputPopup.integer(window, "Size in pixels", value=swatch.size_px, minimum=4, maximum=36)
        popup.evt_preview.connect(swatch.set_size_px)
        popup.evt_accepted.connect(swatch.set_size_px)
        popup.evt_accepted.connect(lambda value: size_chip.setText(f"{value} px"))
        popup.show_near(size_chip)

    name_chip.clicked.connect(rename)
    opacity_chip.clicked.connect(change_opacity)
    size_chip.clicked.connect(change_size)
    for column, widget in enumerate((swatch, name_chip, opacity_chip, size_chip)):
        grid.addWidget(widget, row, column)
    grid.setColumnStretch(1, 1)


add_layer(0, "Tumour core", "#E15759", 0.9, 28)
add_layer(1, "Necrosis", "#F28E2B", 0.7, 20)
add_layer(2, "Healthy tissue", "#4E79A7", 0.5, 24)

window.show()

# open one popup on start so that the duplicate-name check is visible
opening = QTimer(window)
opening.setSingleShot(True)


def open_first_popup() -> None:
    """Rename the second region to a name that is taken."""
    names[1].click()
    popup = window.findChild(QtInputPopup)
    popup.editor.setText("Tumour core")


opening.timeout.connect(open_first_popup)
opening.start(0)

app.exec()
