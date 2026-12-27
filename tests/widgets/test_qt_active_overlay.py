"""Tests for QtActiveOverlay."""

from qtextra.widgets.qt_active_overlay import QtActiveOverlay


def test_minimum_height_is_a_number(qtbot) -> None:
    """`minimumHeight` used to return a QSize."""
    widget = QtActiveOverlay()
    qtbot.addWidget(widget)
    assert widget.minimumHeight() == widget.sizeHint().height() == 120
