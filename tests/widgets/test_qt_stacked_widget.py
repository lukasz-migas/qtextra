"""Tests for the animated stacked widgets."""

from qtpy.QtWidgets import QWidget


def test_pop_up_stacked_widget_changes_page(qtbot) -> None:
    """The module could not be imported because it used `pyqtSignal`, which qtpy does not provide."""
    from qtextra.widgets.qt_stacked_widget import PopUpAniStackedWidget

    widget = PopUpAniStackedWidget()
    qtbot.addWidget(widget)
    first, second = QWidget(), QWidget()
    widget.addWidget(first)
    widget.addWidget(second)
    widget.show()
    with qtbot.waitSignals([widget.aniStart, widget.aniFinished], timeout=2000):
        widget.setCurrentIndex(1, duration=20)
    assert widget.currentWidget() is second
