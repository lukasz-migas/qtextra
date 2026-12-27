"""Run button with progress, cancel, and a status line that says whether the last result is still up to date."""

from __future__ import annotations

import math
import typing as ty
from collections.abc import Mapping
from html import escape
from numbers import Real
from time import perf_counter

import numpy as np
from qtpy.QtCore import Qt, QTimer, Signal
from qtpy.QtGui import QFontDatabase, QKeySequence, QShortcut, QTextCursor
from qtpy.QtWidgets import QDialog, QProgressBar, QSizePolicy, QTextEdit, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.typing import StrEnum
from qtextra.utils.format import format_exception

__all__ = ("QtRunBar", "RunState")


class RunState(StrEnum):
    """State of the run shown by :class:`QtRunBar`."""

    IDLE = "idle"
    RUNNING = "running"
    CANCELLING = "cancelling"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


_ACTIVE = (RunState.RUNNING, RunState.CANCELLING)
_PROGRESS_STEPS = 1000  # resolution of the bar; the real values may not fit in its 32-bit range
_MAX_WIDTH = 16777215  # QWIDGETSIZE_MAX, which qtpy does not export


def _snapshot(value: ty.Any) -> ty.Any:
    """Copy containers and arrays so later in-place edits are noticed; other objects are kept by reference."""
    if isinstance(value, Mapping):
        return {key: _snapshot(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_snapshot(item) for item in value]
    if isinstance(value, (set, np.ndarray)):
        return value.copy()
    return value


def _is_same(a: ty.Any, b: ty.Any) -> bool:
    """Compare two setting values. Values that cannot be compared count as different."""
    if a is b:
        return True
    try:
        if isinstance(a, np.ndarray) or isinstance(b, np.ndarray):
            a, b = np.asarray(a), np.asarray(b)
            numeric = a.dtype.kind in "fc" and b.dtype.kind in "fc"
            return bool(np.array_equal(a, b, equal_nan=numeric))
        if isinstance(a, Mapping) and isinstance(b, Mapping):
            return a.keys() == b.keys() and all(_is_same(a[key], b[key]) for key in a)
        if isinstance(a, list) and isinstance(b, list):
            return len(a) == len(b) and all(map(_is_same, a, b))
        if isinstance(a, (float, np.floating)) or isinstance(b, (float, np.floating)):
            if not (isinstance(a, Real) and isinstance(b, Real)):
                return False
            return (math.isnan(a) and math.isnan(b)) or math.isclose(a, b, rel_tol=1e-12)
        return bool(a == b)
    except Exception:  # noqa: BLE001
        return False


def _changed_keys(before: Mapping[str, ty.Any], after: Mapping[str, ty.Any]) -> list[str]:
    """Return keys that were changed, added or removed, in the order of `after`."""
    changed = [str(key) for key, value in after.items() if key not in before or not _is_same(before[key], value)]
    return changed + [str(key) for key in before if key not in after]


def _format_elapsed(seconds: float, precise: bool = True) -> str:
    """Format a duration, e.g. `3.2 s`, `12 s`, `2 min 5 s` or `1 h 4 min`."""
    if precise and seconds < 9.95:
        return f"{seconds:.1f} s"
    total = round(seconds) if precise else int(seconds)
    if total < 60:
        return f"{total} s"
    if total < 3600:
        return f"{total // 60} min {total % 60} s"
    return f"{total // 3600} h {total % 3600 // 60} min"


class QtRunBar(QWidget):
    """Run button, cancel button, progress bar and a one-line status.

    The widget runs nothing itself. Start the work when `evt_run` is emitted and report back with :meth:`start`,
    :meth:`set_progress`, and one of :meth:`finish`, :meth:`fail` or :meth:`cancelled`. A call that makes no sense in
    the current state (e.g. :meth:`finish` while idle) changes nothing, emits nothing and returns False.

    Pass the current parameters to :meth:`set_settings` whenever they change. The bar compares them with those of the
    last successful run and says which ones differ.

    Parameters
    ----------
    parent : QWidget, optional
        Parent widget.
    text : str
        Text of the run button.
    rerun_text : str
        Text of the run button when the result is out of date.
    shortcut : str, optional
        Shortcut that presses the run button from anywhere in the window, e.g. ``"Ctrl+Return"``.
    tooltip : str
        Tooltip of the run button. The shortcut is added to it.
    """

    evt_run = Signal()
    """Emitted when the user asks for a run."""
    evt_cancel = Signal()
    """Emitted once per run when the user asks to cancel it."""
    evt_state_changed = Signal(object)
    """Emitted with the new `RunState`."""
    evt_stale_changed = Signal(bool)
    """Emitted when the last result becomes out of date (True) or up to date (False)."""

    def __init__(
        self,
        parent: QWidget | None = None,
        text: str = "Run",
        rerun_text: str = "Run again",
        shortcut: str | None = None,
        tooltip: str = "",
    ) -> None:
        super().__init__(parent)
        self._text = text
        self._rerun_text = rerun_text
        self._state = RunState.IDLE
        self._settings: dict[str, ty.Any] = {}
        self._run_settings: dict[str, ty.Any] = {}
        self._result_settings: dict[str, ty.Any] | None = None  # None until a run succeeds
        self._changed: list[str] = []
        self._reasons: list[str] = []
        self._n_reasons_at_start = 0
        self._emitted_stale = False
        self._value = 0
        self._maximum: int | None = None
        self._message = ""
        self._error = ""
        self._details = ""
        self._started_at = 0.0
        self._elapsed = 0.0

        self.run_btn = hp.make_active_btn(self, text, func=self._on_run)
        self.run_btn.setObjectName("run_bar_run")
        self.cancel_btn = hp.make_btn(
            self, "Cancel", tooltip="Stop the current run", func=self.cancel, object_name="run_bar_cancel", hide=True
        )
        self.cancel_btn.setAutoDefault(False)

        self.progress_bar = QProgressBar(self)
        self.progress_bar.setObjectName("run_bar_progress")
        self.progress_bar.setTextVisible(False)
        self.progress_bar.setAccessibleName("Progress")
        hp.set_retain_hidden_size_policy(self.progress_bar)
        self.progress_bar.hide()

        self.status_icon = hp.make_qta_label(self, "wait", size_preset="xsmall")
        self.status_label = hp.make_eliding_label(
            self, "", elide=Qt.TextElideMode.ElideRight, object_name="run_bar_status"
        )
        self.status_label.setTextFormat(Qt.TextFormat.PlainText)
        self.status_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.details_btn = hp.make_btn(
            self,
            "Details",
            tooltip="Show the full error message",
            func=self.show_details,
            object_name="run_bar_details",
        )
        self.details_btn.setAutoDefault(False)
        hp.set_retain_hidden_size_policy(self.details_btn)

        hp.make_v_layout(
            hp.make_h_layout(self.run_btn, self.cancel_btn, stretch_id=0, spacing=4, margin=0),
            self.progress_bar,
            hp.make_h_layout(self.status_icon, self.status_label, self.details_btn, stretch_id=1, spacing=4, margin=0),
            spacing=4,
            margin=0,
            parent=self,
        )
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        tooltip = escape(tooltip or text)
        if shortcut:
            sequence = QKeySequence(shortcut)
            QShortcut(sequence, self).activated.connect(self._on_run)
            tooltip += f" ({escape(sequence.toString(QKeySequence.SequenceFormat.NativeText))})"
        self.run_btn.setToolTip(tooltip)

        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._refresh_status)
        THEMES.evt_theme_changed.connect(self._refresh_status)
        self._refresh()

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def state(self) -> RunState:
        """Current state of the run."""
        return self._state

    @property
    def stale(self) -> bool:
        """Whether the result of the last successful run is out of date. Always False before the first one."""
        return self._result_settings is not None and bool(self._changed or self._reasons)

    @property
    def status(self) -> str:
        """Text of the status line."""
        return self.status_label.text()

    def set_settings(self, settings: Mapping[str, ty.Any]) -> None:
        """Set the current settings, as a mapping of display name to value.

        Call it once before the first run and again after every change, also while a run is in progress. Containers
        and numpy arrays are copied and compared by value.
        """
        self._settings = _snapshot(settings)
        self._update_stale()

    def mark_stale(self, reason: str = "") -> None:
        """Mark the result as out of date for a reason other than the settings, e.g. ``"new dataset"``.

        The mark stays until a run that was started afterwards succeeds. It has no effect before the first run.
        """
        if reason not in self._reasons[self._n_reasons_at_start :]:
            self._reasons.append(reason)
        self._update_stale()

    def start(self, maximum: int | None = None) -> bool:
        """Enter the running state and remember the current settings.

        Parameters
        ----------
        maximum : int, optional
            Number of steps. Leave out when unknown; the progress bar then shows activity only.
        """
        if self._state in _ACTIVE:
            return False
        self._run_settings = self._settings
        self._n_reasons_at_start = len(self._reasons)
        self._value, self._maximum, self._message = 0, maximum, ""
        self._elapsed, self._started_at = 0.0, perf_counter()
        self._timer.start()
        self._set_state(RunState.RUNNING)
        return True

    def set_progress(self, value: int, maximum: int | None = None, message: str | None = None) -> bool:
        """Update the progress of the current run.

        Parameters
        ----------
        value : int
            Number of completed steps.
        maximum : int, optional
            New number of steps. The previous one is kept when left out.
        message : str, optional
            Replaces "Running..." in the status line until another message is given.
        """
        if self._state not in _ACTIVE:
            return False
        self._value = value
        if maximum is not None:
            self._maximum = maximum
        if message is not None:
            self._message = message
        self._refresh_progress()
        self._refresh_status()
        return True

    def finish(self, message: str | None = None) -> bool:
        """End the run successfully. The optional `message` replaces "Finished" in the status line."""
        if self._state not in _ACTIVE:
            return False
        self._message = message or ""
        self._result_settings = self._run_settings
        del self._reasons[: self._n_reasons_at_start]
        self._changed = _changed_keys(self._result_settings, self._settings)
        self._end(RunState.DONE)
        return True

    def fail(self, error: str | BaseException) -> bool:
        """End the run with an error. An exception is shown with its traceback in the details."""
        if self._state not in _ACTIVE:
            return False
        text = str(error).strip()
        if isinstance(error, BaseException):
            self._details = format_exception(error)
            text = text or type(error).__name__
        else:
            self._details = text
        self._error = text.split("\n", 1)[0].strip() or "unknown error"
        self._end(RunState.FAILED)
        return True

    def cancel(self) -> bool:
        """Ask the owner to cancel the run, as if the user pressed Cancel. Confirm it with :meth:`cancelled`."""
        if self._state is not RunState.RUNNING:
            return False
        self._set_state(RunState.CANCELLING)
        self.evt_cancel.emit()
        return True

    def cancelled(self) -> bool:
        """End the run because it was cancelled. The previous result, if any, is kept."""
        if self._state not in _ACTIVE:
            return False
        self._end(RunState.CANCELLED)
        return True

    def reset(self) -> bool:
        """Forget the last result and go back to "Not run yet", e.g. after the dataset was closed."""
        if self._state in _ACTIVE:
            return False
        self._result_settings = None
        self._changed, self._reasons = [], []
        if self._state is RunState.IDLE:
            return True
        self._set_state(RunState.IDLE)
        return True

    def show_details(self) -> QDialog | None:
        """Show the full error of a failed run, with a button to copy it."""
        if self._state is not RunState.FAILED:
            return None
        dialog = QDialog(self)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.setWindowTitle("Error details")
        text_edit = hp.make_text_edit(dialog, read_only=True)
        text_edit.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont))
        text_edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        text_edit.setPlainText(self._details)
        text_edit.moveCursor(QTextCursor.MoveOperation.End)  # a traceback ends with the error itself
        text_edit.moveCursor(QTextCursor.MoveOperation.StartOfLine)
        text_edit.setAccessibleName("Error details")
        text_edit.setTabChangesFocus(True)
        copy_btn = hp.make_btn(
            dialog,
            "Copy",
            tooltip="Copy the full text",
            func=lambda: hp.copy_text_to_clipboard(text_edit.toPlainText()),
        )
        copy_btn.setAutoDefault(False)
        close_btn = hp.make_btn(dialog, "Close", func=dialog.close)
        buttons = hp.make_h_layout(copy_btn, close_btn, stretch_before=True, spacing=4, margin=0)
        hp.make_v_layout(text_edit, buttons, spacing=8, margin=10, parent=dialog)
        dialog.resize(560, 320)
        dialog.open()
        return dialog

    # Internals -------------------------------------------------------------------------------------------------------
    def _on_run(self) -> None:
        if self._state not in _ACTIVE:
            self.evt_run.emit()

    def _end(self, state: RunState) -> None:
        self._elapsed = perf_counter() - self._started_at
        self._timer.stop()
        self._n_reasons_at_start = 0
        self._set_state(state)

    def _set_state(self, state: RunState) -> None:
        self._state = state
        self._refresh()
        self.evt_state_changed.emit(state)
        self._emit_stale()

    def _update_stale(self) -> None:
        if self._result_settings is not None:
            self._changed = _changed_keys(self._result_settings, self._settings)
        self._refresh()
        self._emit_stale()

    def _emit_stale(self) -> None:
        # a slot of evt_state_changed may already have changed the state again, so compare with what was last sent
        stale = self.stale
        if stale != self._emitted_stale:
            self._emitted_stale = stale
            self.evt_stale_changed.emit(stale)

    def _refresh(self) -> None:
        """Update every part of the bar."""
        active = self._state in _ACTIVE
        # hiding or disabling the focused button would push the focus out of the bar, so hand it over explicitly
        has_focus = any(widget.hasFocus() for widget in (self, self.run_btn, self.cancel_btn))

        self.cancel_btn.setVisible(active)
        self.cancel_btn.setEnabled(self._state is RunState.RUNNING)
        self.run_btn.setEnabled(not active)
        if self.run_btn.isActive() != active:
            self.run_btn.setActive(active)
        if has_focus:
            targets = {RunState.RUNNING: self.cancel_btn, RunState.CANCELLING: self}
            targets.get(self._state, self.run_btn).setFocus()

        invite = self.stale and not active
        self.run_btn.setText(self._rerun_text if invite else self._text)
        self.run_btn.setAccessibleName(self.run_btn.text())
        if self.run_btn.property("stale") != invite:
            hp.set_properties(self.run_btn, {"stale": invite})

        failed = self._state is RunState.FAILED
        self.details_btn.setVisible(failed)
        # retained when hidden, so it keeps the height of the row; it should not keep the width
        self.details_btn.setMaximumWidth(_MAX_WIDTH if failed else 0)

        self.progress_bar.setVisible(active)
        self._refresh_progress()
        self._refresh_status()

    def _refresh_progress(self) -> None:
        if self._maximum and self._maximum > 0:
            self.progress_bar.setRange(0, _PROGRESS_STEPS)
            fraction = min(max(self._value / self._maximum, 0.0), 1.0)
            self.progress_bar.setValue(round(_PROGRESS_STEPS * fraction))
        else:
            # a hidden busy bar would keep its animation timer running
            self.progress_bar.setRange(0, 0 if self._state in _ACTIVE else _PROGRESS_STEPS)

    def _refresh_status(self) -> None:
        icon, color, text = self._get_status()
        # the names of the changed settings are at the end, so keep both ends when the bar is narrow
        mode = Qt.TextElideMode.ElideMiddle if icon == "retry" else Qt.TextElideMode.ElideRight
        if mode != self.status_label.elideMode():
            self.status_label.setElideMode(mode)
        self.status_icon.set_qta(icon, color=self._get_color(color))
        if text != self.status_label.text():
            self.status_label.setText(text)
            self.status_label.setToolTip(f"<qt>{escape(text)}</qt>")

    @staticmethod
    def _get_color(name: str) -> str:
        color = THEMES.get_hex_color(name)
        # the bright theme colors are hard to see on a light background
        return color if THEMES.is_dark or name == "icon" else THEMES.darken(color, 25, as_hex=True)

    def _get_status(self) -> tuple[str, str, str]:
        """Return icon, theme color and text of the status line."""
        if self._state is RunState.RUNNING:
            return "wait", "icon", self._get_running_text()
        if self._state is RunState.CANCELLING:
            return "wait", "icon", "Cancelling..."
        if self._state is RunState.FAILED:
            return "error", "error", f"Failed: {self._error}"
        elapsed = _format_elapsed(self._elapsed)
        if self._state is RunState.CANCELLED:
            suffix = ". The result shown is out of date." if self.stale else ""
            return "cancel", "icon", f"Cancelled after {elapsed}{suffix}"
        if self._state is RunState.DONE:
            if self.stale:
                return "retry", "info", self._get_stale_text()
            return "success", "success", f"{self._message} ({elapsed})" if self._message else f"Finished in {elapsed}"
        return "mdi6.circle-outline", "icon", "Not run yet"

    def _get_running_text(self) -> str:
        parts = [self._message or "Running..."]
        if self._maximum and self._maximum > 0:
            parts.append(f"{self._value:,} of {self._maximum:,}")
        elif self._value:
            parts.append(f"{self._value:,}")
        parts.append(f"({_format_elapsed(perf_counter() - self._started_at, precise=False)})")
        return " ".join(parts)

    def _get_stale_text(self) -> str:
        causes = [reason for reason in dict.fromkeys(self._reasons) if reason]
        if self._changed and not causes:
            return f"Settings changed since the last run: {', '.join(self._changed)}"
        causes += self._changed
        return f"Out of date since the last run: {', '.join(causes)}" if causes else "Out of date since the last run"


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        bar = QtRunBar(frame, shortcut="Ctrl+Return")
        bar.evt_run.connect(bar.start)
        bar.evt_cancel.connect(bar.cancelled)
        ha.addWidget(bar)
        frame.show()
        sys.exit(app.exec_())

    _main()
