"""QtRecentList: start screen of an analysis application.

The recent files live in a JSON file in a temporary directory. Two entries are pinned and one has been deleted from
disk since it was last used.
"""

import tempfile
import time
from pathlib import Path

from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.utils.recent import RecentPaths
from qtextra.widgets.qt_recent_list import QtRecentList

MINUTE, HOUR, DAY = 60, 3600, 86400
# path, label, age in seconds
ENTRIES = [
    ("projects/liver-atlas", "Liver atlas 2024", 2 * DAY),
    ("reference/lipid-peaklist.csv", None, 12 * DAY),
    ("projects/kidney-timecourse", "Kidney time course", 25 * MINUTE),
    ("raw/2024-11-05/slide_07_pos.imzML", None, 2 * HOUR),
    ("raw/2024-11-05/slide_08_neg.imzML", None, 5 * HOUR),
    ("raw/2024-10-28/brain_section_12_replicate_b.imzML", None, 1 * DAY),
    ("exports/matrix-comparison/dhb-vs-9aa.csv", "DHB vs 9-AA", 6 * DAY),
    ("projects/method-development", None, 40 * DAY),
]
PINNED = ("projects/liver-atlas", "reference/lipid-peaklist.csv")
DELETED = "raw/2024-11-05/slide_08_neg.imzML"

storage = tempfile.TemporaryDirectory()
root = Path(storage.name)
store = RecentPaths(root / "recent.json")
for name, label, age in ENTRIES:
    path = root / name
    if name != DELETED:
        (path.parent if path.suffix else path).mkdir(parents=True, exist_ok=True)
        if path.suffix:
            path.touch()
    store.add(path, label=label, last_opened=time.time() - age)
for name in PINNED:
    store.pin(root / name)

app = QApplication([])
window = QWidget()
window.setWindowTitle("Start")
status = hp.make_label(window, "Choose a project or a file to continue.")


def open_path(path: Path) -> None:
    """Pretend to open the path, then record that it was used."""
    status.setText(f"Opened {path.name}")
    store.add(path)
    recent.refresh()


recent = QtRecentList(window, store)
recent.evt_open.connect(open_path)

hp.make_v_layout(
    hp.make_label(window, "Open recent", object_name="header_label"),
    status,
    recent,
    spacing=8,
    margin=16,
    stretch_id=2,
    parent=window,
)
THEMES.apply(window)
window.resize(640, 700)
window.show()
app.exec()
