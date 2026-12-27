"""QtRangeEdit: filter a list of detected ions by m/z, intensity and mobility.

The histograms show what each limit cuts off. The label below follows every drag. The slow step (here only a message)
runs when the user lets go.
"""

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_range_edit import QtRangeEdit

N_IONS = 5_000
rng = np.random.default_rng(42)
mz = np.concatenate([rng.normal(400, 90, N_IONS // 2), rng.normal(850, 130, N_IONS - N_IONS // 2)]).clip(150, 1400)
intensity = rng.lognormal(9, 1.6, N_IONS)
mobility = (0.6 + mz / 1400 + rng.normal(0, 0.05, N_IONS)).clip(0.6, 1.7)

app = QApplication([])
window = QWidget()
window.setWindowTitle("Ion filter")

mz_edit = QtRangeEdit(window, decimals=3)
mz_edit.set_data(mz)
mz_edit.set_value(300, 900)

intensity_edit = QtRangeEdit(window, decimals=0, log=True)
intensity_edit.set_data(intensity)
intensity_edit.set_value(2_500, intensity_edit.bounds[1])

mobility_edit = QtRangeEdit(window, minimum=0.6, maximum=1.7, decimals=3)

kept_label = hp.make_label(window, "", bold=True)
status_label = hp.make_label(window, "Release a handle to apply the filter.", object_name="hint_label")


def count_kept() -> int:
    """Return the number of ions inside all three ranges."""
    keep = np.ones(N_IONS, dtype=bool)
    for values, edit in ((mz, mz_edit), (intensity, intensity_edit), (mobility, mobility_edit)):
        if not edit.is_full_range:
            low, high = edit.value
            keep &= (values >= low) & (values <= high)
    return int(keep.sum())


def update_label() -> None:
    """Show how many ions pass the filter."""
    kept_label.setText(f"{count_kept():,} of {N_IONS:,} ions kept")


def reset() -> None:
    """Remove all limits."""
    for edit in (mz_edit, intensity_edit, mobility_edit):
        edit.reset()


form = hp.make_grid_layout(spacing=10)
for row, (label, edit) in enumerate(
    (("m/z", mz_edit), ("Intensity (log)", intensity_edit), ("Mobility (1/K0)", mobility_edit))
):
    form.addWidget(hp.make_label(window, label), row, 0, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    form.addWidget(edit, row, 1)
    edit.evt_value_changed.connect(update_label)
    edit.evt_value_committed.connect(lambda _: status_label.setText(f"Filter applied: {count_kept():,} ions."))
form.setColumnStretch(1, 1)

hp.make_v_layout(
    form,
    hp.make_h_layout(kept_label, status_label, hp.make_btn(window, "Reset all", func=reset), stretch_id=1, spacing=12),
    stretch_after=True,
    spacing=12,
    margin=12,
    parent=window,
)
update_label()
THEMES.apply(window)
window.resize(720, 260)
window.show()
app.exec()
