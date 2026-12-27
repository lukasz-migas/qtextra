"""Four panels of an analysis window, each explaining why it has no content yet."""

from qtpy.QtCore import QPointF, QSortFilterProxyModel, Qt, QTimer
from qtpy.QtGui import QColor, QImage, QPainter, QPen, QPixmap, QPolygonF, QStandardItem, QStandardItemModel
from qtpy.QtWidgets import QAbstractItemView, QApplication, QGridLayout, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_empty_state import QtEmptyState


def later(msec: int, owner: QWidget, func: object) -> None:
    """Call ``func`` once, unless ``owner`` is deleted first."""
    timer = QTimer(owner)
    timer.setSingleShot(True)
    timer.timeout.connect(func)
    timer.start(msec)


def make_table(model: object) -> QWidget:
    """Make a read-only table view."""
    view = hp.Qw.QTableView()
    view.setModel(model)
    view.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
    view.horizontalHeader().setStretchLastSection(True)
    view.verticalHeader().hide()
    return view


def make_model(headers: list[str], rows: list[tuple[str, ...]]) -> QStandardItemModel:
    """Make a table model from text rows."""
    model = QStandardItemModel(0, len(headers))
    model.setHorizontalHeaderLabels(headers)
    for row in rows:
        model.appendRow([QStandardItem(text) for text in row])
    return model


def make_spectrum() -> QPixmap:
    """Draw a synthetic mass spectrum."""
    pixmap = QPixmap(400, 200)
    pixmap.fill(QColor(0, 0, 0, 0))
    painter = QPainter(pixmap)
    painter.setPen(QPen(THEMES.get_qt_color("highlight"), 1.5))
    peaks = {40: 60, 95: 150, 130: 40, 210: 180, 260: 75, 330: 110}
    points = [QPointF(x, 190 - peaks.get(x, 4 + (x * 7) % 9)) for x in range(0, 400, 5)]
    painter.drawPolyline(QPolygonF(points))
    painter.end()
    return pixmap


def make_ion_image() -> QPixmap:
    """Draw a synthetic ion image."""
    image = QImage(64, 40, QImage.Format.Format_RGB32)
    for x in range(64):
        for y in range(40):
            distance = ((x - 28) / 24) ** 2 + ((y - 20) / 15) ** 2
            value = max(0, int(255 * (1 - distance))) if distance < 1 else 0
            image.setPixelColor(x, y, QColor(value, value // 2 + (x * y) % 30, 90))
    return QPixmap.fromImage(image).scaled(384, 240, Qt.AspectRatioMode.KeepAspectRatio)


app = QApplication([])

window = QWidget()
window.setWindowTitle("Empty states")
window.resize(900, 640)
THEMES.apply(window)
grid = QGridLayout(window)


def add_panel(row: int, column: int, title: str, content: QWidget) -> None:
    """Add a titled panel to the grid."""
    layout = hp.make_v_layout(hp.make_label(window, title, bold=True), spacing=4, margin=0)
    layout.addWidget(content, stretch=1)
    grid.addLayout(layout, row, column)
    grid.setRowStretch(row, 1)
    grid.setColumnStretch(column, 1)


# 1. results table that follows its row count
results = make_model(["Feature", "Annotation", "Score"], [])
results_view = make_table(results)
add_panel(0, 0, "Annotation results", results_view)
results_state = QtEmptyState.attach(results_view, auto=True)


def run_annotation() -> None:
    """Pretend to annotate, then fill the table."""
    results_state.set_loading("Annotating 3 features", "This takes a few seconds.")

    def done() -> None:
        for row in (("m/z 760.585", "PC 34:1", "0.94"), ("m/z 798.541", "PC 34:1 + K", "0.88")):
            results.appendRow([QStandardItem(text) for text in row])
        results_state.clear()

    later(1500, results_state, done)


results_state.set_empty(
    "No results yet",
    "Run the annotation to match features against the database.",
    icon="mdi6.table-search",
    action=("Run annotation", run_annotation),
)

# 2. spectrum that is still loading
spectrum = hp.make_label(window, "", alignment=Qt.AlignmentFlag.AlignCenter)
spectrum.setPixmap(make_spectrum())
add_panel(0, 1, "Mean spectrum", spectrum)
spectrum_state = QtEmptyState.attach(spectrum)
spectrum_state.set_loading("Loading spectrum", "Reading 12 480 pixels.")
later(5000, spectrum_state, spectrum_state.clear)

# 3. filtered list
samples = make_model(
    ["Sample", "Group"],
    [("liver_01", "control"), ("liver_02", "control"), ("kidney_01", "treated")],
)
proxy = QSortFilterProxyModel()
proxy.setSourceModel(samples)
samples_view = make_table(proxy)
search = hp.make_line_edit(window, placeholder="Filter samples")
filtered = QWidget()
filtered_layout = hp.make_v_layout(search, spacing=4, margin=0, parent=filtered)
filtered_layout.addWidget(samples_view)
add_panel(1, 0, "Samples", filtered)
samples_state = QtEmptyState.attach(samples_view, auto=True)


def apply_filter(text: str) -> None:
    """Filter the samples and explain an empty result."""
    proxy.setFilterFixedString(text)
    if proxy.rowCount() == 0:
        samples_state.set_no_matches(
            hint=f'No sample contains "{text}".',
            action=("Clear filters", search.clear),
        )


search.textChanged.connect(apply_filter)
search.setText("brain")

# 4. image that failed to load
image = hp.make_label(window, "", alignment=Qt.AlignmentFlag.AlignCenter)
image.setPixmap(make_ion_image())
add_panel(1, 1, "Ion image", image)
image_state = QtEmptyState.attach(image)


def reload_image() -> None:
    """Pretend to read the image again, successfully this time."""
    image_state.set_loading("Loading image")
    later(1000, image_state, image_state.clear)


image_state.set_error(
    "Could not read the image",
    "The dataset file may be on a disconnected drive. Reconnect it and try again.",
    details="OSError: [Errno 5] Input/output error: '/data/liver_01.zarr/images/760.585'",
    action=("Try again", reload_image),
)

window.show()
app.exec()
