"""Tests for the progress report widget."""

from __future__ import annotations

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QCoreApplication, QEvent
from qtpy.QtGui import QColor
from qtpy.QtWidgets import QLabel

from qtextra.config import THEMES
from qtextra.widgets.qt_progress_report import ProgressReportStep, ProgressStepStatus, QtProgressReport


def test_progress_report_step_defaults():
    step = ProgressReportStep(title="Validate")

    assert step.subtitle == ""
    assert step.status == ProgressStepStatus.PENDING
    assert step.active is False


def test_progress_report_step_rejects_unknown_status():
    with pytest.raises(ValueError):
        ProgressReportStep(title="Validate", status="unknown")


def test_progress_report_accepts_dict_steps(qtbot):
    widget = QtProgressReport(
        steps=[
            {"title": "Create account", "status": "complete"},
            {"title": "Profile", "subtitle": "Current step", "status": "in_progress", "active": True},
            ProgressReportStep(title="Preview", status=ProgressStepStatus.PENDING),
        ]
    )
    qtbot.addWidget(widget)

    steps = widget.get_steps()

    assert [step.title for step in steps] == ["Create account", "Profile", "Preview"]
    assert steps[0].status == ProgressStepStatus.COMPLETE
    assert steps[1].active is True
    assert steps[2].status == ProgressStepStatus.PENDING


def test_progress_report_updates_active_step(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title="Create account", status=ProgressStepStatus.COMPLETE),
            ProgressReportStep(title="Profile", subtitle="Current step"),
            ProgressReportStep(title="Preview"),
        ]
    )
    qtbot.addWidget(widget)

    widget.set_active_step(1)

    steps = widget.get_steps()

    assert widget.current_step_index() == 1
    assert steps[1].active is True
    assert steps[1].status == ProgressStepStatus.IN_PROGRESS
    assert steps[0].active is False


def test_progress_report_uses_styled_text_labels(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title="Create account", status=ProgressStepStatus.COMPLETE),
            ProgressReportStep(
                title="Profile",
                subtitle="Current step",
                status=ProgressStepStatus.IN_PROGRESS,
                active=True,
            ),
        ]
    )
    qtbot.addWidget(widget)

    title_labels = widget.findChildren(QLabel, "progressReportTitle")
    subtitle_labels = widget.findChildren(QLabel, "progressReportSubtitle")

    assert len(title_labels) == 2
    assert len(subtitle_labels) == 2
    assert title_labels[1].property("active") is True
    assert title_labels[1].property("status") == ProgressStepStatus.IN_PROGRESS.value
    assert subtitle_labels[1].text() == "Current step"


def test_progress_report_size_hint_grows_with_content(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(
                title="Long title for the currently active setup step",
                subtitle="A subtitle that should contribute to the height calculation.",
                status=ProgressStepStatus.IN_PROGRESS,
                active=True,
            ),
            ProgressReportStep(title="Done", status=ProgressStepStatus.COMPLETE),
        ]
    )
    qtbot.addWidget(widget)

    hint = widget.sizeHint()

    assert hint.width() >= 320
    assert hint.height() >= 120
    assert widget.minimumSizeHint().width() >= 260


def test_progress_report_renders_without_errors(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title="Complete", status=ProgressStepStatus.COMPLETE),
            ProgressReportStep(title="Failed", status=ProgressStepStatus.FAILED),
            ProgressReportStep(title="In progress", status=ProgressStepStatus.IN_PROGRESS, active=True),
            ProgressReportStep(title="Pending"),
        ]
    )
    widget.resize(420, 320)
    qtbot.addWidget(widget)

    widget.show()
    qtbot.waitExposed(widget)

    assert widget.grab().isNull() is False


def test_progress_report_can_be_deleted_before_layout_refresh(qtbot: QtBot) -> None:
    """A widget deleted immediately after showing has no pending layout work."""
    widget = QtProgressReport(steps=[{"title": "Validate"}])
    qtbot.addWidget(widget)
    widget.show()
    widget.deleteLater()

    QCoreApplication.sendPostedEvents(widget, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()


def test_progress_report_in_progress_marker_and_connector_use_different_colors(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title="Current", status=ProgressStepStatus.IN_PROGRESS, active=True),
            ProgressReportStep(title="Next"),
        ]
    )
    qtbot.addWidget(widget)

    border_color, fill_color = widget._circle_colors(widget.get_steps()[0])
    connector_color = widget._connector_color(widget.get_steps()[0])

    assert border_color == QColor(THEMES.get_qt_color("secondary"))
    assert fill_color == QColor(THEMES.get_qt_color("canvas"))
    assert connector_color == QColor(THEMES.get_qt_color("text"))


def test_progress_report_is_not_squeezed_and_grows_when_wrapped(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title=f"Step {i}", subtitle="A long subtitle that wraps onto several lines " * 3)
            for i in range(5)
        ]
    )
    qtbot.addWidget(widget)

    # the steps cannot be squeezed without clipping them, so a scroll area must scroll instead
    assert widget.minimumSizeHint().height() == widget.sizeHint().height()
    assert widget.hasHeightForWidth()
    assert widget.heightForWidth(250) > widget.heightForWidth(2000)


def test_progress_report_active_labels_have_no_border(qtbot):
    widget = QtProgressReport(
        steps=[
            ProgressReportStep(title="Done", subtitle="Complete", status=ProgressStepStatus.COMPLETE),
            ProgressReportStep(title="Running", subtitle="Working", status=ProgressStepStatus.IN_PROGRESS, active=True),
        ]
    )
    qtbot.addWidget(widget)
    widget.setStyleSheet(THEMES.get_theme_stylesheet())
    widget.show()
    qtbot.waitExposed(widget)

    # labels are QFrames, so the generic `QFrame[active=true]` border must not apply to them
    def inset(label: QLabel) -> int:
        return label.contentsRect().left() - label.rect().left()

    inactive, active = widget._text_widgets
    assert inset(active.title_label) == inset(inactive.title_label)
    assert inset(active.subtitle_label) == inset(inactive.subtitle_label)
