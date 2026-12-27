"""QtPresetBar on the settings of a peak-picking step.

The form starts from the user preset "Low-abundance lipids", with two values changed since: the preset is marked as
modified and its tooltip lists the changes. The Basic/Advanced switch shows or hides the less common settings.
"""

import tempfile
from pathlib import Path

from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.utils.presets import Preset, PresetStore
from qtextra.widgets.qt_preset_bar import QtPresetBar

BUILTINS = [
    Preset(
        "fast",
        "Fast",
        "Quick look at strong peaks. Misses weak ones.",
        {"method": "Local maxima", "tolerance": 10.0, "snr": 10.0, "smooth": False, "iterations": 1, "min_width": 3},
    ),
    Preset(
        "balanced",
        "Balanced",
        "Good starting point for most tissue sections.",
        {"method": "Wavelet", "tolerance": 5.0, "snr": 5.0, "smooth": True, "iterations": 3, "min_width": 3},
    ),
    Preset(
        "sensitive",
        "Sensitive",
        "Finds weak peaks. Slower, and needs a noise check afterwards.",
        {"method": "Wavelet", "tolerance": 3.0, "snr": 2.0, "smooth": True, "iterations": 8, "min_width": 2},
    ),
]

app = QApplication([])
window = QWidget()
window.setWindowTitle("Peak picking")

# an application would pass a file in its own settings folder
store = PresetStore(BUILTINS, Path(tempfile.mkdtemp()) / "peak-picking.json")
lipids = store.add(
    "Low-abundance lipids",
    {"method": "Wavelet", "tolerance": 5.0, "snr": 3.0, "smooth": True, "iterations": 5, "min_width": 2},
    "For negative mode data between m/z 600 and 900.",
)

basic = {
    "method": hp.make_combobox(window, ["Local maxima", "Wavelet", "Centroid"]),
    "tolerance": hp.make_double_spin_box(window, 0.5, 100, 0.5, n_decimals=1, suffix=" ppm"),
    "snr": hp.make_double_spin_box(window, 1, 100, 0.5, n_decimals=1),
}
advanced = {
    "smooth": hp.make_checkbox(window, "Smooth the spectrum first"),
    "iterations": hp.make_int_spin_box(window, 1, 20),
    "min_width": hp.make_int_spin_box(window, 1, 50, suffix=" points"),
}
titles = {
    "method": "Method",
    "tolerance": "Tolerance",
    "snr": "Signal to noise",
    "smooth": "Smoothing",
    "iterations": "Iterations",
    "min_width": "Minimum width",
}
form = hp.make_form_layout(
    *((titles[name], widget) for name, widget in {**basic, **advanced}.items()), margin=0, spacing=8
)

bar = QtPresetBar(window, store, mode="advanced", show_mode=True)
status = hp.make_label(window, "", object_name="hint_label", wrap=True)


def show_mode(mode: str) -> None:
    """Show the advanced rows only in the advanced mode."""
    for widget in advanced.values():
        form.setRowVisible(widget, mode == "advanced")


def show_status() -> None:
    """Describe the changes below the form."""
    changes = [f"{titles[name].lower()} from {old} to {new}" for name, (old, new) in bar.changes().items()]
    status.setText(f"Changed {' and '.join(changes)}." if changes else "The settings match the preset.")


bar.evt_mode_changed.connect(show_mode)
bar.evt_preset_applied.connect(lambda _preset: show_status())
bar.bind({**basic, **advanced})
for widget in (basic["tolerance"], basic["snr"], advanced["iterations"], advanced["min_width"]):
    widget.valueChanged.connect(show_status)

bar.set_preset(lipids.key)
basic["tolerance"].setValue(8.0)
advanced["iterations"].setValue(10)

hp.make_v_layout(bar, hp.make_h_line(window), form, status, stretch_after=True, spacing=10, margin=14, parent=window)
THEMES.apply(window)
window.resize(620, 370)
window.show()
app.exec()
