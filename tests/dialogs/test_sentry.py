from __future__ import annotations

import importlib
import json
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from threading import get_ident
from types import ModuleType, SimpleNamespace
from urllib.error import URLError
from urllib.request import Request
from uuid import UUID

import pytest
from pytestqt.qtbot import QtBot


def _install_fake_sentry(monkeypatch, version="2.0.0"):
    state = SimpleNamespace(
        init_kwargs=None,
        tags=[],
        user=None,
    )

    class FakeScope:
        def __init__(self, client=None):
            self.client = client
            self.tags = {}
            self.extras = {}

        def set_tag(self, key, value):
            self.tags[key] = value

        def set_extra(self, key, value):
            self.extras[key] = value

        def set_client(self, client):
            self.client = client

        def capture_exception(self, exc):
            payload = {
                "exception": {"values": [{"type": type(exc).__name__}]},
                "tags": self.tags.copy(),
                "extra": self.extras.copy(),
            }
            transport = self.client.kwargs.get("transport")
            if transport is not None:
                transport.capture_envelope(SimpleNamespace(get_event=lambda: payload))
            return "event-456"

    @contextmanager
    def new_scope():
        yield FakeScope()

    class FakeClient:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def close(self):
            return None

    class FakeLoguruIntegration:
        def __init__(self, *args, **kwargs):
            self.args = args
            self.kwargs = kwargs

    class FakeCriticalLevel:
        value = 50

    fake_sentry = ModuleType("sentry_sdk")
    fake_sentry.VERSION = version
    fake_sentry.capture_exception = lambda *args, **kwargs: None
    fake_sentry.init = lambda **kwargs: setattr(state, "init_kwargs", kwargs)
    fake_sentry.set_tag = lambda key, value: state.tags.append((key, value))
    fake_sentry.set_user = lambda value: setattr(state, "user", value)
    fake_sentry.new_scope = new_scope
    fake_sentry.Client = FakeClient
    fake_sentry.Scope = FakeScope

    fake_integrations = ModuleType("sentry_sdk.integrations")
    fake_loguru = ModuleType("sentry_sdk.integrations.loguru")
    fake_loguru.LoggingLevels = SimpleNamespace(CRITICAL=FakeCriticalLevel())
    fake_loguru.LoguruIntegration = FakeLoguruIntegration
    fake_transport = ModuleType("sentry_sdk.transport")
    fake_transport.Transport = type("Transport", (), {})

    monkeypatch.setitem(sys.modules, "sentry_sdk", fake_sentry)
    monkeypatch.setitem(sys.modules, "sentry_sdk.integrations", fake_integrations)
    monkeypatch.setitem(sys.modules, "sentry_sdk.integrations.loguru", fake_loguru)
    monkeypatch.setitem(sys.modules, "sentry_sdk.transport", fake_transport)
    return state


def _reload_sentry_modules():
    for name in [
        "qtextra.dialogs.sentry",
        "qtextra.dialogs.sentry.feedback",
        "qtextra.dialogs.sentry.telemetry",
        "qtextra.dialogs.sentry.utilities",
    ]:
        sys.modules.pop(name, None)

    utilities = importlib.import_module("qtextra.dialogs.sentry.utilities")
    telemetry = importlib.import_module("qtextra.dialogs.sentry.telemetry")
    feedback = importlib.import_module("qtextra.dialogs.sentry.feedback")
    sentry_dialogs = importlib.import_module("qtextra.dialogs.sentry")
    return utilities, telemetry, feedback, sentry_dialogs


def test_get_sentry_settings_reads_environment(monkeypatch):
    _install_fake_sentry(monkeypatch)
    monkeypatch.setenv("QTEXTRA_TELEMETRY_SENTRY_DSN", "https://dsn.example")
    monkeypatch.setenv("QTEXTRA_TELEMETRY_SHOW_HOSTNAME", "1")
    monkeypatch.setenv("QTEXTRA_TELEMETRY_SHOW_LOCALS", "0")
    monkeypatch.setenv("QTEXTRA_TELEMETRY_TRACES_SAMPLE_RATE", "0.25")
    monkeypatch.setenv("QTEXTRA_TELEMETRY_PROFILES_SAMPLE_RATE", "0.5")

    utilities, _, _, _ = _reload_sentry_modules()
    settings = utilities.get_sentry_settings()

    assert settings["dsn"] == "https://dsn.example"
    assert settings["include_local_variables"] is False
    assert settings["traces_sample_rate"] == 0.25
    assert settings["profiles_sample_rate"] == 0.5
    assert "enable_tracing" not in settings
    assert settings["server_name"]


@pytest.mark.parametrize("include_locals", [True, False])
def test_sdk3_settings_and_loguru(monkeypatch, include_locals):
    _install_fake_sentry(monkeypatch, "3.0.0")
    utilities, _, _, _ = _reload_sentry_modules()

    settings = utilities.get_sentry_settings(include_local_variables=include_locals)

    assert settings["data_collection"]["stack_frame_variables"] == ({"mode": "denylist"} if include_locals else False)
    assert settings["profile_session_sample_rate"] == 1.0
    assert settings["profile_lifecycle"] == "trace"
    assert not {"include_local_variables", "send_default_pii", "profiles_sample_rate"} & settings.keys()
    assert utilities.SENTRY_LOGURU.kwargs == {"event_level": 50, "breadcrumb_level": 50, "level": None}


def test_install_error_monitor_initializes_sdk(monkeypatch):
    state = _install_fake_sentry(monkeypatch)
    utilities, _, _, sentry_dialogs = _reload_sentry_modules()

    monkeypatch.setattr(sentry_dialogs, "ask_opt_in", lambda settings, force=False, parent=None: settings)
    monkeypatch.setattr(
        utilities,
        "get_sentry_settings",
        lambda **overrides: {"dsn": "https://dsn.example", "release": "1.2.3", **overrides},
    )

    settings = SimpleNamespace(telemetry_enabled=True, telemetry_with_locals=False)
    sentry_dialogs.install_error_monitor(settings, app_name="demo")

    assert state.init_kwargs["dsn"] == "https://dsn.example"
    assert state.init_kwargs["include_local_variables"] is False
    assert "enable_tracing" not in state.init_kwargs
    assert state.user["username"]
    assert ("app_name", "demo") in state.tags


def test_get_sample_event_returns_preview_payload(monkeypatch):
    _install_fake_sentry(monkeypatch)
    utilities, _, _, _ = _reload_sentry_modules()

    event = utilities.get_sample_event(include_local_variables=True)

    assert event["exception"]["values"][0]["type"] == "ZeroDivisionError"
    assert "platform.system" in event["tags"]


def test_telemetry_dialog_updates_preview_and_tooltips(monkeypatch, qtbot):
    _install_fake_sentry(monkeypatch)
    _, telemetry, _, _ = _reload_sentry_modules()

    monkeypatch.setattr(
        telemetry,
        "get_sample_event",
        lambda include_local_variables=False: {"include_local_variables": include_local_variables},
    )

    dialog = telemetry.TelemetryOptInDialog(with_locals=False)
    qtbot.addWidget(dialog)

    assert "sensitive values" in dialog.send_locals.toolTip()
    assert "False" in dialog.txt.toPlainText() or "false" in dialog.txt.toPlainText()

    dialog.send_locals.setChecked(True)
    assert dialog._send_locals is True
    assert "True" in dialog.txt.toPlainText() or "true" in dialog.txt.toPlainText()


def test_submit_feedback_sends_standalone_envelope(monkeypatch: pytest.MonkeyPatch) -> None:
    _install_fake_sentry(monkeypatch)
    _, _, feedback, _ = _reload_sentry_modules()
    dsn = "https://public@feedback.example:8443/sentry/42"
    monkeypatch.setenv("QTEXTRA_TELEMETRY_SENTRY_DSN", dsn)
    requests: list[Request] = []

    @contextmanager
    def urlopen(request: Request, timeout: int) -> Iterator[SimpleNamespace]:
        requests.append(request)
        yield SimpleNamespace(status=200)

    monkeypatch.setattr(feedback, "urlopen", urlopen)
    event_id = feedback.submit_feedback(message="Something happened\nMore detail.")
    assert UUID(event_id).version == 4
    request = requests[0]
    assert request.full_url == "https://feedback.example:8443/sentry/api/42/envelope/"
    assert request.get_method() == "POST"
    assert request.get_header("Content-type") == "application/x-sentry-envelope"
    header, item, event = (json.loads(line) for line in request.data.splitlines())
    assert header == {"dsn": dsn, "event_id": event_id}
    assert item == {"type": "feedback"}
    assert event["event_id"] == event_id
    assert event["type"] == "feedback"
    assert event["platform"] == "python"
    assert event["contexts"] == {"feedback": {"message": "Something happened\nMore detail."}}
    assert set(event) == {"event_id", "type", "platform", "timestamp", "contexts"}

    assert feedback.submit_feedback(message="   ") is None
    assert feedback.submit_feedback(message="x" * 4097) is None
    monkeypatch.delenv("QTEXTRA_TELEMETRY_SENTRY_DSN")
    assert feedback.submit_feedback(message="No DSN") is None
    assert len(requests) == 1


@pytest.mark.parametrize("include_details", [False, True])
def test_feedback_form_preserves_failed_draft_and_retries(
    monkeypatch: pytest.MonkeyPatch, qtbot: QtBot, include_details: bool
) -> None:
    _install_fake_sentry(monkeypatch)
    _, _, feedback, _ = _reload_sentry_modules()
    requests: list[Request] = []
    thread_ids: list[int] = []

    @contextmanager
    def urlopen(request: Request, timeout: int) -> Iterator[SimpleNamespace]:
        requests.append(request)
        thread_ids.append(get_ident())
        if len(requests) == 1:
            raise URLError("offline")
        yield SimpleNamespace(status=200)

    monkeypatch.setattr(feedback, "urlopen", urlopen)
    monkeypatch.setattr(feedback, "QSysInfo", SimpleNamespace(prettyProductName=lambda: "Example OS 10"))
    form = feedback.FeedbackForm(dsn="https://public@feedback.example/42", app_version="1.2.3")
    qtbot.addWidget(form)
    assert not form.include_details.isChecked()
    assert form.details_preview.text() == "App version: 1.2.3; OS: Example OS 10"
    assert not form.feedback_type.currentData()
    assert form.bug_hint.isHidden()
    form.name.setText("Tester")
    form.email.setText("tester@example.com")
    form.message.setPlainText("Something happened")
    form.feedback_type.setCurrentText("Bug")
    assert not form.bug_hint.isHidden()
    form.include_details.setChecked(include_details)
    form.send_btn.click()
    assert not form.send_btn.isEnabled()
    assert not form.include_details.isEnabled()
    form.submit()
    qtbot.waitUntil(form.send_btn.isEnabled)
    assert len(requests) == 1
    assert "failed" in form.status.text()
    assert form.name.text() == "Tester"
    assert form.email.text() == "tester@example.com"
    assert form.message.toPlainText() == "Something happened"
    assert form.feedback_type.currentText() == "Bug"
    assert form.include_details.isChecked() is include_details

    with qtbot.waitSignal(form.evt_submitted):
        form.send_btn.click()
    assert len(requests) == 2
    assert get_ident() not in thread_ids
    event = json.loads(requests[-1].data.splitlines()[-1])
    assert event["contexts"]["feedback"] == {
        "name": "Tester",
        "contact_email": "tester@example.com",
        "message": "Something happened",
    }
    tags = {"feedback_type": "bug"}
    if include_details:
        tags.update(app_version="1.2.3", app_os="Example OS 10")
    assert event["tags"] == tags
    assert not (form.name.text() or form.email.text() or form.message.toPlainText())
    assert not form.feedback_type.currentData()
    assert form.bug_hint.isHidden()
    assert not form.include_details.isChecked()
    assert "Feedback sent" in form.status.text()


def test_feedback_dialog_accepts_after_sending(monkeypatch: pytest.MonkeyPatch, qtbot: QtBot) -> None:
    _install_fake_sentry(monkeypatch)
    _, _, feedback, _ = _reload_sentry_modules()
    monkeypatch.setattr(feedback, "submit_feedback", lambda **_: "event-123")
    toasts: list[str] = []
    monkeypatch.setattr(feedback.hp, "toast", lambda parent, title, **_: toasts.append(title))
    dialog = feedback.FeedbackDialog(dsn="https://public@feedback.example/42", app_version="1.2.3")
    qtbot.addWidget(dialog)
    dialog.show()
    assert dialog.form.details_preview.isVisible()
    assert not dialog.form.include_details.isChecked()
    dialog.accept()
    assert dialog.isVisible()
    assert "Enter a message" in dialog.form.status.text()

    dialog.form.message.setPlainText("Something happened")
    with qtbot.waitSignal(dialog.accepted):
        dialog.accept()
    assert toasts == ["Feedback sent"]
