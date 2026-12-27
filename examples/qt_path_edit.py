"""QtPathEdit: an export form that can only be submitted when every path is valid.

The dataset and the output folder are fine. The peaklist points to a file that was renamed, so Export stays disabled
until another one is chosen: use Browse, the recent button, or drop a file on the row.
"""

import tempfile
from pathlib import Path

from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.utils.recent import RecentPaths
from qtextra.widgets.qt_path_edit import QtPathEdit

storage = tempfile.TemporaryDirectory()
root = Path(storage.name)
for folder in ("raw", "peaklists", "exports"):
    (root / folder).mkdir()
for name in ("raw/slide_07_pos.imzML", "raw/slide_08_neg.imzML", "peaklists/lipids_v2.csv", "exports/liver.h5"):
    (root / name).touch()

peaklists = RecentPaths(root / "recent-peaklists.json")
peaklists.add(root / "peaklists" / "lipids_v2.csv")

app = QApplication([])
window = QWidget()
window.setWindowTitle("Export ion images")

dataset = QtPathEdit(window, file_filter="Dataset (*.imzML *.h5)", required=True, start_dir=root / "raw")
peaklist = QtPathEdit(window, file_filter="Peaklist (*.csv *.json)", required=True, recent=peaklists)
output = QtPathEdit(window, mode="directory", required=True, start_dir=root)
report = QtPathEdit(window, mode="save_file", file_filter="Report (*.pdf)", placeholder="Optional PDF report")
fields = (dataset, peaklist, output, report)

status = hp.make_label(window)


def update_export(*_args: object) -> None:
    """Enable the button once all paths can be used."""
    ready = all(field.is_valid() for field in fields)
    export_btn.setEnabled(ready)
    status.setText("Ready to export." if ready else "Fix the marked paths to export.")


def export() -> None:
    """Check the disk one last time, then pretend to export."""
    checks = [field.validate() for field in fields]  # check every field, not only up to the first problem
    if all(checks):
        status.setText(f"Exported {dataset.path.name} to {output.path.name}")


export_btn = hp.make_btn(window, "Export", func=export)
for field in fields:
    field.evt_valid_changed.connect(update_export)

dataset.set_path(root / "raw" / "slide_07_pos.imzML")
peaklist.set_path(root / "peaklists" / "lipids_v1.csv")
output.set_path(root / "exports")
update_export()

rows = []
for title, field in zip(("Dataset", "Peaklist", "Output folder", "Report"), fields):
    rows.append(hp.make_v_layout(hp.make_label(window, title, bold=True), field, spacing=2, margin=0))
hp.make_v_layout(
    hp.make_label(window, "Export ion images", object_name="header_label"),
    *rows,
    hp.make_h_layout(status, export_btn, stretch_id=0),
    spacing=10,
    margin=16,
    stretch_after=True,
    parent=window,
)
THEMES.apply(window)
window.resize(600, 440)
window.show()
app.exec()
