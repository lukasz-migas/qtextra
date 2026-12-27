"""QtReviewBar on ion images: is the signal real, unclear or only noise?

The bar asks for one item after the other and the window draws its image. Try G, U and B to label, Enter to accept the
suggestion, the arrow keys to move and Ctrl+Z to undo. The keys work at once because they cover the whole window.
"""

import numpy as np
from qtpy.QtCore import Qt
from qtpy.QtGui import QImage, QPixmap
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_review_bar import QtReviewBar, ReviewItem, ReviewLabel

SHAPE = (90, 130)
SIZE = 420
LABELS = [
    ReviewLabel("good", "Good", "G"),
    ReviewLabel("unclear", "Unclear", "U"),
    ReviewLabel("bad", "Bad", "B"),
]


def make_ion_image(rng: np.random.Generator, contrast: float) -> np.ndarray:
    """Return a tissue-shaped image: smooth regions scaled by ``contrast`` on top of noise."""
    y, x = np.mgrid[-1 : 1 : SHAPE[0] * 1j, -1 : 1 : SHAPE[1] * 1j]
    tissue = (x / 0.9) ** 2 + (y / 0.8) ** 2 + 0.12 * np.sin(5 * np.arctan2(y, x)) < 0.9
    image = np.zeros(SHAPE)
    for _ in range(3):
        cx, cy, width = rng.uniform(-0.5, 0.5), rng.uniform(-0.4, 0.4), rng.uniform(0.15, 0.4)
        image += np.exp(-((x - cx) ** 2 + (y - cy) ** 2) / width**2)
    image = contrast * image + 0.25 + rng.normal(0, 0.18, SHAPE)
    return np.clip(image, 0, None) * tissue


def to_pixmap(image: np.ndarray) -> QPixmap:
    """Colour an image from black over red to yellow."""
    scaled = np.clip(image / np.percentile(image, 99.5), 0, 1)
    rgb = np.stack([np.clip(2 * scaled, 0, 1), np.clip(2 * scaled - 0.8, 0, 1), 0.35 * scaled], axis=-1)
    data = (255 * rgb).astype(np.uint8)
    qimage = QImage(data.tobytes(), SHAPE[1], SHAPE[0], 3 * SHAPE[1], QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qimage).scaledToWidth(SIZE, Qt.TransformationMode.SmoothTransformation)


rng = np.random.default_rng(3)
images: dict[int, np.ndarray] = {}
items: list[ReviewItem] = []
for ion, mz in enumerate(np.sort(rng.uniform(600, 900, 24))):
    contrast = rng.choice([0.0, 0.15, 0.9])
    images[ion] = make_ion_image(rng, contrast)
    if contrast > 0.5:
        suggestion = ("good", "clear regions, low noise")
    elif contrast > 0:
        suggestion = (None, "")
    else:
        suggestion = ("bad", "no structure above the noise")
    items.append(ReviewItem(ion, f"m/z {mz:.4f}", *suggestion))

app = QApplication([])
window = QWidget()
window.setWindowTitle("Review ion images")
image_label = hp.make_label(window, alignment=Qt.AlignmentFlag.AlignCenter)

bar = QtReviewBar(window, LABELS, items)
bar.evt_item_changed.connect(lambda ion: image_label.setPixmap(to_pixmap(images[ion])))
bar.set_shortcut_scope(window)

# labels from an earlier session
bar.set_labels({item.item: item.suggestion or "unclear" for item in items[:11]})
bar.go_to_unreviewed()

hp.make_v_layout(image_label, bar, stretch_id=0, spacing=8, margin=10, parent=window)
THEMES.apply(window)
window.resize(600, 500)
window.show()
bar.setFocus()
app.exec()
