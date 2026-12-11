"""Widgets built for a single use must not outlive that use."""

from __future__ import annotations

import gc
import weakref

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QCoreApplication, QEvent, QTimer
from qtpy.QtWidgets import QApplication, QDialog, QMenu, QWidget

import qtextra.helpers as hp


def _flush() -> None:
    """Run the deletions that were deferred to the event loop."""
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    QCoreApplication.processEvents()
    gc.collect()


def _n_menus(parent: QWidget) -> int:
    return len(parent.findChildren(QMenu))


def test_delete_menu_on_hide_releases_menu_and_actions(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    for _ in range(3):
        menu = hp.make_menu(parent)
        hp.make_menu_item(parent, "Item", menu=menu)
        hp.make_menu_item(parent, "Nested", menu=hp.make_menu(parent, "Sub", menu=menu))
        assert hp.delete_menu_on_hide(menu) is menu
        menu.show()
        menu.hide()
    _flush()
    assert _n_menus(parent) == 0
    assert parent.actions() == []
    assert not [child for child in parent.children() if child.metaObject().className() == "QAction"]


def test_multi_state_button_does_not_pile_up_menus(qtbot: QtBot) -> None:
    from qtextra.widgets.qt_button_icon import QtPriorityButton

    button = QtPriorityButton(None, auto_show_menu_on_hover=False)
    qtbot.addWidget(button)
    for _ in range(3):
        button.set_and_show_menu()
        assert button._menu is not None
        button._menu.close()
        assert button._menu is None
    _flush()
    assert _n_menus(button) == 0


def test_choose_dialog_is_deleted_after_use(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)

    def _reject() -> None:
        for widget in QApplication.topLevelWidgets():
            if isinstance(widget, QDialog) and widget.isVisible():
                widget.reject()

    for _ in range(3):
        QTimer.singleShot(0, _reject)
        assert hp.choose(parent, ["a", "b"]) is None
    # no garbage collection here, the dialog must not have to wait for one
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert parent.findChildren(QDialog) == []


def test_line_progress_bar_is_released_with_its_parent(qtbot: QtBot) -> None:
    from qtextra.widgets.qt_progress_bar import QtLineProgressBar

    parent = QWidget()
    qtbot.addWidget(parent)
    bar = QtLineProgressBar(parent)
    bar.start()
    parent.resize(321, 123)
    QCoreApplication.sendEvent(parent, QEvent(QEvent.Type.Resize))
    assert bar.width() == 321
    assert bar.y() == 0

    ref = weakref.ref(bar)
    del bar
    parent.deleteLater()
    _flush()
    assert ref() is None


def test_telemetry_dialog_is_released_with_its_parent(qtbot: QtBot) -> None:
    pytest.importorskip("sentry_sdk")
    from qtextra.dialogs.sentry.telemetry import TelemetryOptInDialog

    parent = QWidget()
    qtbot.addWidget(parent)
    ref = weakref.ref(TelemetryOptInDialog(parent))
    parent.deleteLater()
    _flush()
    assert ref() is None


def test_call_later_runs_once_and_leaves_no_timer(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    calls: list[int] = []
    for index in range(3):
        hp.call_later(parent, lambda index=index: calls.append(index), 1)
    hp.call_later(None, lambda: calls.append(3), 1)
    qtbot.waitUntil(lambda: len(calls) == 4, timeout=1000)
    qtbot.wait(20)
    _flush()
    assert sorted(calls) == [0, 1, 2, 3]
    assert parent.findChildren(QTimer) == []


def test_call_later_is_dropped_when_parent_is_destroyed(qtbot: QtBot) -> None:
    """A call that outlives its parent would run against a deleted widget, which aborts the process on PyQt6."""
    parent = QWidget()
    calls: list[int] = []
    hp.call_later(parent, lambda: calls.append(1), 1)
    parent.deleteLater()
    _flush()
    qtbot.wait(30)
    assert calls == []


def test_delete_menu_on_hide_passes_a_missing_menu_through() -> None:
    assert hp.delete_menu_on_hide(None) is None


@pytest.mark.parametrize("delete_on_close", [False, True])
def test_exec_dialog_deletes_dialog_after_its_result_was_read(qtbot: QtBot, delete_on_close: bool) -> None:
    from qtpy.QtCore import Qt

    parent = QWidget()
    qtbot.addWidget(parent)
    for _ in range(3):
        dialog = QDialog(parent)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, delete_on_close)
        QTimer.singleShot(0, dialog.accept)
        assert hp.exec_dialog(dialog) == QDialog.DialogCode.Accepted
        assert dialog.result() == QDialog.DialogCode.Accepted  # still readable by the caller
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert parent.findChildren(QDialog) == []
