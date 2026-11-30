"""Embeddable form and standalone dialog for sending feedback to Sentry."""

from __future__ import annotations

import json
import os
from time import time
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen
from uuid import uuid4

from loguru import logger
from qtpy.QtCore import QSysInfo, Qt, Signal, Slot
from qtpy.QtWidgets import QVBoxLayout, QWidget
from superqt.utils import create_worker

import qtextra.helpers as hp
from qtextra.widgets.qt_dialog import QtDialog

_MAX_MESSAGE_LENGTH = 4096
_DSN_ENV = "QTEXTRA_TELEMETRY_SENTRY_DSN"


class FeedbackForm(QWidget):
    """Send feedback independently of crash reporting, with opt-in details when given an app version."""

    evt_submitted = Signal()

    def __init__(self, parent: QWidget | None = None, *, dsn: str | None = None, app_version: str = "") -> None:
        super().__init__(parent)
        self._dsn = os.getenv(_DSN_ENV, "") if dsn is None else dsn
        self._configured = is_feedback_configured(self._dsn)
        self._sending = False
        self._app_details = {"app_version": app_version, "app_os": QSysInfo.prettyProductName()} if app_version else {}
        self.name = hp.make_line_edit(self, placeholder="Your name")
        self.email = hp.make_line_edit(self, placeholder="Your email address")
        self.bug_hint = hp.make_label(
            self,
            "Include the steps to reproduce the bug and what you expected to happen.",
            wrap=True,
            hide=True,
            object_name="tip_label",
            alignment=Qt.AlignmentFlag.AlignCenter,
        )
        self.feedback_type = hp.make_combobox(
            self,
            data={"": "No type selected", "bug": "Bug", "feature_request": "Feature request", "other": "Other"},
            func_index=self._update_bug_hint,
        )
        self.message = hp.make_text_edit(
            self, placeholder="Tell us what happened, what you expected, or what could be improved."
        )
        self.message.setAcceptRichText(False)
        self.include_details = hp.make_checkbox(self, "", hide=not self._app_details)
        self.status = hp.make_label(self, wrap=True)
        self.send_btn = hp.make_btn(self, "Send", func=self.submit)
        self.send_btn.setEnabled(self._configured)
        self.button_layout = hp.make_h_layout(self.send_btn, stretch_before=True, margin=0)

        layout = hp.make_form_layout(parent=self, margin=0)
        layout.addRow(hp.make_label(self, "Your feedback will be sent to Sentry.", wrap=True))
        layout.addRow("Feedback type (optional)", self.feedback_type)
        layout.addRow("Name (optional)", self.name)
        layout.addRow("Email (optional)", self.email)
        layout.addRow("Message (required)", self.message)
        layout.addRow(self.bug_hint)
        if self._app_details:
            self.details_preview = hp.make_label(
                self,
                f"App version: {self._app_details['app_version']}; OS: {self._app_details['app_os']}",
                alignment=Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                object_name="tip_label",
            )
            layout.addRow(
                "Include app version and OS",
                hp.make_h_layout(self.include_details, self.details_preview, margin=0, spacing=2),
            )
        layout.addRow(self.status)
        layout.addRow(self.button_layout)
        if not self._configured:
            self.status.setText("Feedback is unavailable because Sentry is not configured.")

    def submit(self) -> None:
        """Validate the form and send its contents in a background worker."""
        if self._sending or not self._configured:
            return
        message = self.message.toPlainText().strip()
        if not message or len(message) > _MAX_MESSAGE_LENGTH:
            self.status.setText(
                "Enter a message before sending feedback."
                if not message
                else f"Shorten your message to {_MAX_MESSAGE_LENGTH} characters or fewer."
            )
            self.message.setFocus()
            return

        self.status.setText("Sending feedback...")
        self._set_sending(True)
        tags: dict[str, str] = {}
        if feedback_type := self.feedback_type.currentData():
            tags["feedback_type"] = feedback_type
        if self.include_details.isChecked():
            tags.update(self._app_details)
        create_worker(
            submit_feedback,
            message=message,
            name=self.name.text(),
            email=self.email.text(),
            dsn=self._dsn,
            tags=tags,
            _connect={"returned": self._on_result, "errored": self._on_error},
            _ignore_errors=True,
        )

    def _update_bug_hint(self, _index: int) -> None:
        self.bug_hint.setVisible(self.feedback_type.currentData() == "bug")

    def _set_sending(self, sending: bool) -> None:
        self._sending = sending
        self.send_btn.setEnabled(not sending)
        self.feedback_type.setEnabled(not sending)
        self.include_details.setEnabled(not sending)
        for field in (self.name, self.email, self.message):
            field.setReadOnly(sending)

    @Slot(object)
    def _on_result(self, event_id: str | None) -> None:
        self._set_sending(False)
        if not event_id:
            self.status.setText("Feedback submission failed. Please try again.")
            return
        self.name.clear()
        self.email.clear()
        self.message.clear()
        self.feedback_type.setCurrentIndex(0)
        self.include_details.setChecked(False)
        self.status.setText("Feedback sent. Thank you!")
        self.evt_submitted.emit()

    @Slot(object)
    def _on_error(self, error: Exception) -> None:
        logger.warning(f"Feedback worker failed: {type(error).__name__}.")
        self._on_result(None)


class FeedbackDialog(QtDialog):
    """Open the feedback form in a standalone dialog."""

    def __init__(self, parent: QWidget | None = None, *, dsn: str | None = None, app_version: str = "") -> None:
        self._dsn = dsn
        self._app_version = app_version
        super().__init__(parent=parent, title="Send feedback")
        self.setMinimumSize(600, 400)

    def accept(self) -> None:
        """Send feedback and close the dialog if Sentry accepts it."""
        self.form.submit()

    def make_panel(self) -> QVBoxLayout:
        """Build the dialog around the shared feedback form."""
        self.form = FeedbackForm(self, dsn=self._dsn, app_version=self._app_version)
        self.form.evt_submitted.connect(self._on_submitted)
        self.form.button_layout.addWidget(hp.make_btn(self.form, "Close", func=self.reject))
        return hp.make_v_layout(self.form)

    @Slot()
    def _on_submitted(self) -> None:
        hp.toast(self.parentWidget(), title="Feedback sent", message="Thank you for your feedback!", icon="success")
        super().accept()


def get_feedback_url(dsn: str | None = None) -> str:
    """Return the envelope endpoint for a configured HTTPS Sentry DSN."""
    try:
        parsed = urlsplit(os.getenv(_DSN_ENV, "") if dsn is None else dsn)
    except ValueError:
        return ""
    path, _, project_id = parsed.path.rstrip("/").rpartition("/")
    if parsed.scheme != "https" or not parsed.hostname or not parsed.username or not project_id.isdecimal():
        return ""
    return urlunsplit((parsed.scheme, parsed.netloc.rsplit("@", 1)[-1], f"{path}/api/{project_id}/envelope/", "", ""))


def is_feedback_configured(dsn: str | None = None) -> bool:
    """Return whether feedback has a Sentry ingestion endpoint."""
    return bool(get_feedback_url(dsn))


def submit_feedback(
    title: str = "",
    message: str = "",
    name: str = "",
    email: str = "",
    *,
    dsn: str | None = None,
    tags: dict[str, str] | None = None,
) -> str | None:
    """Send a feedback envelope and return its ID if the intake request succeeds.

    Use ``message`` for new submissions. An existing caller's ``title`` is included in the message.
    Optional ``tags`` add searchable metadata to the Sentry feedback event.
    """
    dsn = os.getenv(_DSN_ENV, "") if dsn is None else dsn
    url = get_feedback_url(dsn)
    message = message.strip()
    if not url or not message:
        return None
    if title := title.strip():
        message = f"{title}\n\n{message}"
    if len(message) > _MAX_MESSAGE_LENGTH:
        return None

    feedback = {"message": message}
    if name := name.strip():
        feedback["name"] = name
    if email := email.strip():
        feedback["contact_email"] = email
    event_id = uuid4().hex
    event = {
        "event_id": event_id,
        "type": "feedback",
        "timestamp": time(),
        "platform": "python",
        "contexts": {"feedback": feedback},
    }
    if tags:
        event["tags"] = tags
    envelope = ({"event_id": event_id, "dsn": dsn}, {"type": "feedback"}, event)
    request = Request(  # noqa: S310
        url,
        data="\n".join(json.dumps(part) for part in envelope).encode("utf-8"),
        headers={"Content-Type": "application/x-sentry-envelope"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=5) as response:  # noqa: S310
            if 200 <= response.status < 300:
                return event_id
    except HTTPError as exc:
        logger.warning(f"Feedback submission failed with HTTP {exc.code}.")
    except OSError as exc:
        logger.warning(f"Feedback submission failed: {type(exc).__name__}.")
    return None


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.utils.dev import apply_style, qapplication

    app = qapplication(1)
    dlg = FeedbackDialog()
    apply_style(dlg)
    dlg.show()
    sys.exit(app.exec())
