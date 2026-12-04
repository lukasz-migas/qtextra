"""Tests for the text splitter."""

from __future__ import annotations

import pytest
from qtpy.QtCore import Qt
from qtpy.QtGui import QColor
from qtpy.QtWidgets import QLabel, QWidget

import qtextra.helpers as hp
from qtextra.widgets.qt_splitter import QtTextSplitter, QtTextSplitterHandle


def _splitter(qtbot, orientation: Qt.Orientation = Qt.Orientation.Vertical) -> QtTextSplitter:
    splitter = QtTextSplitter(orientation)
    qtbot.addWidget(splitter)
    for name in ("A", "B", "C"):
        splitter.addWidget(QLabel(name))
    splitter.resize(300, 300)
    splitter.show()
    qtbot.waitExposed(splitter)
    return splitter


def test_handles_are_text_handles(qtbot):
    splitter = _splitter(qtbot)
    assert all(isinstance(splitter.handle(i), QtTextSplitterHandle) for i in range(splitter.count()))


def test_set_handle_text_grows_only_titled_handle(qtbot):
    splitter = _splitter(qtbot)
    plain_height = splitter.handle(2).sizeHint().height()

    splitter.setHandleText(1, "Study statistics")
    assert splitter.handleText(1) == "Study statistics"
    assert splitter.handle(1).toolTip() == "Study statistics"
    assert splitter.handle(1).sizeHint().height() > plain_height
    assert splitter.handle(1).sizeHint().height() >= splitter.handle(1).fontMetrics().height()
    assert splitter.handle(2).sizeHint().height() == plain_height

    splitter.setHandleText(1, "")
    assert splitter.handle(1).sizeHint().height() == plain_height


def test_horizontal_splitter_grows_width(qtbot):
    splitter = _splitter(qtbot, Qt.Orientation.Horizontal)
    plain_width = splitter.handle(2).sizeHint().width()
    splitter.setHandleText(1, "Details")
    assert splitter.handle(1).sizeHint().width() > plain_width
    splitter.repaint()  # rotated paint path should not raise


def test_add_and_insert_widget_with_title(qtbot):
    splitter = _splitter(qtbot)
    panel = QLabel("D")
    splitter.addWidget(panel, "Last")
    assert splitter.handleText(splitter.indexOf(panel)) == "Last"

    inserted = QLabel("E")
    splitter.insertWidget(1, inserted, "Inserted")
    assert splitter.handleText(1) == "Inserted"
    # the earlier title follows its widget, not the index
    assert splitter.handleText(splitter.indexOf(panel)) == "Last"


def test_set_handle_text_invalid_index(qtbot):
    splitter = _splitter(qtbot)
    with pytest.raises(IndexError):
        splitter.setHandleText(10, "Nope")
    assert splitter.handleText(10) == ""


def test_line_properties_from_stylesheet(qtbot):
    splitter = _splitter(qtbot)
    splitter.setHandleText(1, "Title")
    splitter.setStyleSheet("QtTextSplitterHandle { qproperty-lineColor: #ff0000; qproperty-lineWidth: 3; }")
    handle = splitter.handle(1)
    handle.ensurePolished()
    assert handle.lineColor == QColor("#ff0000")
    assert handle.lineWidth == 3


def test_paint_with_text(qtbot):
    splitter = _splitter(qtbot)
    splitter.setHandleText(1, "A very long title that will not fit into the available space at all " * 3)
    splitter.setHandleText(2, "Short")
    splitter.repaint()
    assert not splitter.grab().isNull()


def test_make_text_splitter(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    a, b, c = QLabel("A"), QLabel("B"), QLabel("C")
    splitter = hp.make_text_splitter(parent, a, ("Study statistics", b), c, collapsible=False)
    assert isinstance(splitter, QtTextSplitter)
    assert splitter.orientation() == Qt.Orientation.Vertical
    assert splitter.count() == 3
    assert not splitter.childrenCollapsible()
    assert splitter.handleText(1) == "Study statistics"
    assert splitter.handleText(2) == ""


def test_make_text_splitter_horizontal(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    splitter = hp.make_text_splitter(parent, QLabel("A"), ("Details", QLabel("B")), orientation="horizontal")
    assert splitter.orientation() == Qt.Orientation.Horizontal
    assert splitter.handleText(1) == "Details"


def test_make_text_splitter_first_title_raises(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    with pytest.raises(ValueError, match="first widget"):
        hp.make_text_splitter(parent, ("Title", QLabel("A")), QLabel("B"))


BOLD_QSS = 'QtTextSplitterHandle[bold="true"] { font-weight: bold; }'


def test_bold_titles_opt_in(qtbot):
    splitter = _splitter(qtbot)
    splitter.setStyleSheet(BOLD_QSS)
    splitter.setHandleText(1, "Title")
    handle = splitter.handle(1)
    handle.ensurePolished()
    assert not splitter.boldTitles()
    assert not handle.font().bold()

    splitter.setBoldTitles(True)
    assert splitter.boldTitles()
    assert handle.font().bold()
    # handles created later follow the splitter setting
    panel = QLabel("D")
    splitter.addWidget(panel, "Later")
    later = splitter.handle(splitter.indexOf(panel))
    later.ensurePolished()
    assert later.font().bold()

    splitter.setBoldTitles(False)
    assert not handle.font().bold()


def test_make_text_splitter_bold(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    assert not hp.make_text_splitter(parent, QLabel("A"), ("B", QLabel("B"))).boldTitles()
    assert hp.make_text_splitter(parent, QLabel("A"), ("B", QLabel("B")), bold=True).boldTitles()
