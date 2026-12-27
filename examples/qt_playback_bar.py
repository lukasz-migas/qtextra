"""Step through the mobility frames of an ion image."""

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtGui import QImage, QPixmap
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_playback_bar import QtPlaybackBar

N_FRAMES, HEIGHT, WIDTH = 60, 90, 160


def make_stack() -> np.ndarray:
    """Two ions in a tissue section that elute at different mobilities."""
    rng = np.random.default_rng(0)
    y, x = np.mgrid[0:HEIGHT, 0:WIDTH]
    tissue = ((x - 80) / 68) ** 2 + ((y - 45) / 38) ** 2 < 1
    blobs = [
        (np.exp(-(((x - 58) / 22) ** 2 + ((y - 40) / 16) ** 2)), 24, 7.0),
        (np.exp(-(((x - 108) / 14) ** 2 + ((y - 54) / 12) ** 2)), 38, 6.0),
    ]
    stack = rng.gamma(2.0, 0.03, (N_FRAMES, HEIGHT, WIDTH)) * tissue
    for frame in range(N_FRAMES):
        for blob, apex, spread in blobs:
            stack[frame] += blob * tissue * np.exp(-(((frame - apex) / spread) ** 2))
    return np.clip(stack, 0, 1)


def to_pixmap(frame: np.ndarray) -> QPixmap:
    """Colour a frame black - red - yellow - white."""
    rgb = (np.clip(np.stack([3 * frame, 3 * frame - 1, 3 * frame - 2], axis=-1), 0, 1) * 255).astype(np.uint8)
    image = QImage(rgb.tobytes(), WIDTH, HEIGHT, 3 * WIDTH, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(image.copy())


app = QApplication([])
stack = make_stack()

window = QWidget()
window.setWindowTitle("Mobility frames")
image = hp.make_label(window, alignment=Qt.AlignmentFlag.AlignCenter)
bar = QtPlaybackBar(window, n_frames=N_FRAMES, fps=10, labels=lambda i: f"1/K0 {0.70 + i * 0.006:.3f}")


def show_frame(index: int) -> None:
    """Show one frame scaled up."""
    image.setPixmap(to_pixmap(stack[index]).scaled(640, 360, Qt.AspectRatioMode.KeepAspectRatio))


bar.evt_frame_changed.connect(show_frame)
hp.make_v_layout(image, bar, margin=8, spacing=6, parent=window)
bar.set_range(14, 48)
bar.set_value(27)
show_frame(bar.value)

THEMES.apply(window)
window.resize(680, 410)
window.show()
app.exec()
