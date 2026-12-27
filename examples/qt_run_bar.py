"""Peak picking panel that shows whether the peaks on screen match the current parameters.

Change a parameter and the bar says that the result is out of date; set it back and the result is valid again.
"""

from qtpy.QtCore import QTimer
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_run_bar import QtRunBar

N_SPECTRA = 100

app = QApplication([])
window = QWidget()
window.setWindowTitle("Peak picking")
timer = QTimer(window)
timer.setInterval(40)
progress = 0


def get_settings() -> dict:
    """Return the parameters, named the way the user knows them."""
    return {
        "method": method.currentText(),
        "tolerance": tolerance.value(),
        "smoothing": smooth.isChecked(),
    }


def show_result(settings: dict) -> None:
    """Show the (synthetic) outcome of a run."""
    n_peaks = int(9000 / settings["tolerance"]) // (3 if settings["smoothing"] else 1)
    result.setText(f"{n_peaks:,} peaks found with {settings['method']}, {settings['tolerance']:.1f} ppm")


def on_run() -> None:
    """Start the simulated work."""
    global progress, running_settings
    progress, running_settings = 0, get_settings()
    bar.start(N_SPECTRA)
    timer.start()


def on_step() -> None:
    """Process one spectrum."""
    global progress
    progress += 1
    bar.set_progress(progress)
    if progress == N_SPECTRA // 2 and fail_next.isChecked():
        timer.stop()
        bar.fail(ValueError(f"Spectrum {progress} has no data points\nCheck that the file was converted fully."))
    elif progress == N_SPECTRA:
        timer.stop()
        bar.finish()
        show_result(running_settings)


def on_cancel() -> None:
    """Stop the work, then confirm that it stopped."""
    timer.stop()
    bar.cancelled()


def on_settings_changed() -> None:
    """Let the bar compare the parameters with those of the last run."""
    bar.set_settings(get_settings())


method = hp.make_combobox(window, ["Centroid", "Local maxima", "Wavelet"], func=on_settings_changed)
tolerance = hp.make_double_spin_box(window, 1, 50, 0.5, value=5, suffix=" ppm", func=on_settings_changed)
smooth = hp.make_checkbox(window, "Smooth spectra first", value=True, func=on_settings_changed)
fail_next = hp.make_checkbox(window, "Simulate an error", tooltip="The next run stops halfway with an error")
result = hp.make_label(window, "", bold=True)

bar = QtRunBar(window, text="Find peaks", rerun_text="Find peaks again", shortcut="Ctrl+Return")
bar.evt_run.connect(on_run)
bar.evt_cancel.connect(on_cancel)
timer.timeout.connect(on_step)

form = hp.make_form_layout(spacing=8, margin=0)
form.addRow("Method", method)
form.addRow("Tolerance", tolerance)
form.addRow("", smooth)
form.addRow("", fail_next)
hp.make_v_layout(form, bar, hp.make_h_line(window), result, spacing=12, margin=14, stretch_after=True, parent=window)

# the panel was used before: a run has finished, then the user changed two parameters
bar.set_settings(get_settings())
bar.start(N_SPECTRA)
bar.finish()
show_result(get_settings())
method.setCurrentText("Wavelet")
tolerance.setValue(7.5)

THEMES.apply(window)
window.resize(520, 300)
window.show()
app.exec()
