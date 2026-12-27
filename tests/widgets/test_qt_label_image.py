"""Tests for image labels and the image viewer."""

from __future__ import annotations

from qtpy.QtCore import QSize
from qtpy.QtGui import QPixmap
from qtpy.QtWidgets import QGraphicsPixmapItem, QGraphicsView

from qtextra.widgets.qt_label_image import ImageViewer, PixmapLabel


def _pixmap(width: int, height: int) -> QPixmap:
    pixmap = QPixmap(width, height)
    pixmap.fill()
    return pixmap


def test_pixmap_label_set_pixmap(qtbot) -> None:
    """`setPixmap` used to raise unless `set_pixmap` was called first."""
    label = PixmapLabel()
    qtbot.addWidget(label)
    label.resize(100, 100)
    label.setPixmap(_pixmap(400, 200))
    assert label.pixmap().size() == QSize(100, 50)
    label.set_pixmap(_pixmap(200, 400))
    assert label.pixmap().size() == QSize(50, 100)


def test_pixmap_label_keeps_original_when_resized(qtbot) -> None:
    label = PixmapLabel()
    qtbot.addWidget(label)
    label.setPixmap(_pixmap(400, 200))
    label.show()
    label.resize(40, 40)
    label.resize(100, 100)
    assert label._pixmap.size() == QSize(400, 200)
    assert label.pixmap().size() == QSize(100, 50)


def test_image_viewer_scene_is_callable(qtbot) -> None:
    """`scene()` used to raise because the scene attribute replaced the Qt method."""
    viewer = ImageViewer()
    qtbot.addWidget(viewer)
    assert viewer.scene() is viewer.scene
    assert QGraphicsView.scene(viewer) is viewer.scene
    item = QGraphicsPixmapItem()
    viewer.scene.addItem(item)
    assert item in viewer.scene().items()
