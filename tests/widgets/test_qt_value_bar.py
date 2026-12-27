"""Tests for QtValueBar and QtValueBarGroup."""

from __future__ import annotations

from qtpy.QtCore import QPoint, Qt

from qtextra.widgets.qt_value_bar import QtValueBar, QtValueBarGroup, ValueBarItem


def test_value_bar_click_emits_value(qtbot):
    bar = QtValueBar(value="control", label="control", color="#4E79A7", count=3, total=10)
    qtbot.addWidget(bar)
    bar.resize(240, bar.height())
    bar.show()
    with qtbot.waitSignal(bar.evt_clicked) as blocker:
        qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(150, bar.height() // 2))
    assert blocker.args == ["control"]


def test_value_bar_not_clickable(qtbot):
    bar = QtValueBar(value=1, label="one", clickable=False)
    qtbot.addWidget(bar)
    bar.resize(240, bar.height())
    bar.show()
    with qtbot.assertNotEmitted(bar.evt_clicked):
        qtbot.mouseClick(bar, Qt.MouseButton.LeftButton, pos=QPoint(150, bar.height() // 2))


def test_value_bar_setters(qtbot):
    bar = QtValueBar(label="a", color="red")
    qtbot.addWidget(bar)
    assert bar.currentColor() == "#ff0000"
    bar.set_color("#00ff00")
    bar.set_count(4, total=8)
    bar.set_label("b")
    assert (bar.currentColor(), bar.currentCount(), bar.currentLabel()) == ("#00ff00", 4, "b")
    assert "50%" in bar.toolTip()


def test_value_bar_group(qtbot):
    group = QtValueBarGroup()
    qtbot.addWidget(group)
    group.set_items([("a", "A", "#111111", 2), ValueBarItem("b", "B", "#222222", 6)])
    assert len(group) == 2
    assert group.items()[1] == ValueBarItem("b", "B", "#222222", 6)
    assert group.bar("a").currentLabel() == "A"
    assert group.bar("missing") is None

    clicked = []
    colors = []
    group.evt_clicked.connect(clicked.append)
    group.evt_color_changed.connect(lambda value, color: colors.append((value, color)))
    group.bar("b").evt_clicked.emit("b")
    group.bar("a").evt_color_changed.emit("a", "#ffffff")
    assert clicked == ["b"]
    assert colors == [("a", "#ffffff")]

    group.set_items([("c", "C", "#333333", 1)])
    assert [item.value for item in group.items()] == ["c"]
    group.clear()
    assert len(group) == 0
