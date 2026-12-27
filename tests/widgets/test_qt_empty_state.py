"""Tests for QtEmptyState."""

import pytest
from qtpy.QtCore import QSortFilterProxyModel, Qt
from qtpy.QtGui import QStandardItem, QStandardItemModel
from qtpy.QtWidgets import (
    QApplication,
    QListWidget,
    QSplitter,
    QTableView,
    QTableWidget,
    QTreeWidget,
    QVBoxLayout,
    QWidget,
)

from qtextra.widgets.qt_empty_state import QtEmptyState


@pytest.fixture
def window(qtbot):
    """Return a shown window."""
    widget = QWidget()
    qtbot.addWidget(widget)
    widget.resize(500, 400)
    widget.show()
    return widget


def _table(window: QWidget, rows: int = 0) -> tuple[QTableView, QStandardItemModel]:
    view = QTableView(window)
    view.setGeometry(10, 20, 400, 300)
    model = QStandardItemModel(rows, 1, view)
    view.setModel(model)
    view.show()
    return view, model


def _states(panel: QtEmptyState) -> list[str]:
    states: list[str] = []
    panel.evt_state_changed.connect(states.append)
    return states


def test_states_emit_once_per_change(window):
    panel = QtEmptyState(window)
    states = _states(panel)
    assert panel.state() == "hidden"
    assert not panel.isVisible()

    panel.setEmpty("No results")
    panel.setEmpty("Still no results")
    assert panel._title.text() == "Still no results"
    assert panel.isVisible()
    panel.setLoading()
    panel.setNoMatches()
    panel.setError("Failed", "Try later.")
    assert panel.accessibleName() == "Failed"
    assert panel.accessibleDescription() == "Try later."
    panel.clear()
    panel.clear()

    assert states == ["empty", "loading", "no_matches", "error", "hidden"]
    assert not panel.isVisible()


def test_parentless_panel_opens_no_window_and_shows_in_layout(qtbot):
    panel = QtEmptyState()
    panel.setEmpty("No results")
    assert not panel.isVisible()

    host = QWidget()
    qtbot.addWidget(host)
    QVBoxLayout(host).addWidget(panel)
    host.show()
    assert panel.isVisible()


def test_hidden_panel_stays_hidden_when_window_is_shown(qtbot):
    host = QWidget()
    qtbot.addWidget(host)
    panel = QtEmptyState()
    QVBoxLayout(host).addWidget(panel)
    host.show()
    assert not panel.isVisible()


def test_actions_and_keyboard(window, qtbot):
    panel = QtEmptyState(window)
    panel.resize(400, 300)
    calls: list[str] = []
    panel.setError("Failed", action=("Try again", lambda: calls.append("retry")))
    primary, secondary = panel._buttons
    assert primary.accessibleName() == "Try again"
    assert primary.focusPolicy() & Qt.FocusPolicy.TabFocus
    assert not secondary.isVisible()
    assert not panel._details_button.isVisible()

    qtbot.keyClick(primary, Qt.Key.Key_Space)
    assert calls == ["retry"]

    panel.setEmpty("Empty", action=("A", lambda: calls.append("a")), secondary_action=("B", lambda: calls.append("b")))
    primary.click()
    secondary.click()
    assert calls == ["retry", "a", "b"]


def test_action_may_change_the_state(window):
    panel = QtEmptyState(window)
    panel.setError("Failed", action=("Try again", panel.setLoading))
    panel._buttons[0].click()
    assert panel.state() == "loading"


def test_details_popup_copies_text(window):
    panel = QtEmptyState(window)
    assert panel.showDetails() is None
    panel.setError("Failed", details="Traceback <boom>")
    popup = panel.showDetails()
    assert popup.text_edit.toPlainText() == "Traceback <boom>"
    assert popup.text_edit.isReadOnly()
    popup.copy_button.click()
    assert QApplication.clipboard().text() == "Traceback <boom>"

    panel.clear()
    assert not popup.isVisible()


def test_spinner_runs_only_while_loading_and_visible(window):
    panel = QtEmptyState(window)
    panel.resize(300, 200)
    panel.setLoading()
    assert panel._spinner.timer_id is not None
    window.hide()
    assert panel._spinner.timer_id is None
    window.show()
    assert panel._spinner.timer_id is not None
    panel.setEmpty("Done")
    assert panel._spinner.timer_id is None


def test_content_is_dropped_when_too_small(window):
    panel = QtEmptyState(window)
    panel.setEmpty("No results", "Run the annotation to match features against the database.", action=("Run", print))

    panel.resize(1200, 800)
    assert panel._icon.isVisible()
    assert panel._hint.isVisible()
    assert panel._column.width() == panel.MAX_TEXT_WIDTH

    panel.resize(200, 120)
    assert not panel._icon.isVisible()
    assert panel._column.width() <= 200
    assert panel._title.isVisible()
    assert panel._buttons[0].isVisible()
    if not panel._hint.isVisible():
        assert panel.toolTip()


def test_attach_covers_and_follows_target(window):
    view, _ = _table(window)
    panel = QtEmptyState.attach(view)
    assert not panel.isVisible()
    panel.setLoading()
    assert panel.isVisible()
    assert panel.geometry() == view.rect()

    view.resize(250, 150)
    assert panel.geometry() == view.rect()
    view.move(50, 60)
    assert panel.mapTo(window, panel.rect().topLeft()) == view.pos()
    view.hide()
    assert not panel.isVisible()
    view.show()
    assert panel.isVisible()


def test_attached_panel_is_deleted_with_target(window, qtbot):
    view, _ = _table(window)
    panel = QtEmptyState.attach(view, auto=True)
    with qtbot.waitSignal(panel.destroyed):
        view.deleteLater()


@pytest.mark.parametrize("make_view", [QListWidget, QTableWidget, QTreeWidget])
def test_view_that_owns_its_model_can_be_deleted(window, qtbot, make_view):
    view = make_view(window)
    if isinstance(view, QListWidget):
        view.addItem("item")
    panel = QtEmptyState.attach(view, auto=True)
    with qtbot.waitSignal(panel.destroyed):
        view.deleteLater()


def test_attach_rejects_bad_targets(window):
    with pytest.raises(TypeError):
        QtEmptyState.attach(QSplitter(window))
    with pytest.raises(TypeError):
        QtEmptyState.attach(window, auto=True)


def test_auto_follows_row_count(window):
    view, model = _table(window)
    panel = QtEmptyState.attach(view, auto=True)
    assert panel.state() == "empty"
    states = _states(panel)

    model.appendRow(QStandardItem("a"))
    model.appendRow(QStandardItem("b"))
    model.removeRow(0)
    model.removeRow(0)
    model.appendRow(QStandardItem("c"))
    model.clear()
    assert states == ["hidden", "empty", "hidden", "empty"]


def test_auto_owner_states_take_priority(window):
    view, model = _table(window)
    panel = QtEmptyState.attach(view, auto=True)
    panel.setEmpty("No results")

    panel.setLoading()
    model.appendRow(QStandardItem("a"))
    assert panel.state() == "loading"
    panel.clear()
    assert panel.state() == "hidden"

    panel.setError("Failed")
    assert panel.state() == "error"
    model.removeRow(0)
    assert panel.state() == "error"
    panel.clear()
    assert panel.state() == "empty"
    assert panel._title.text() == "No results"


def test_auto_no_matches_is_dropped_when_rows_return(window):
    view, source = _table(window)
    proxy = QSortFilterProxyModel(view)
    proxy.setSourceModel(source)
    source.appendRow(QStandardItem("liver"))
    view.setModel(proxy)
    panel = QtEmptyState.attach(view, auto=True)

    proxy.setFilterFixedString("brain")
    assert panel.state() == "empty"
    panel.setNoMatches()
    assert panel.state() == "no_matches"
    proxy.setFilterFixedString("")
    assert panel.state() == "hidden"
    proxy.setFilterFixedString("brain")
    assert panel.state() == "empty"


def test_refresh_follows_a_replaced_model(window):
    view, old = _table(window)
    panel = QtEmptyState.attach(view, auto=True)
    new = QStandardItemModel(2, 1, view)
    view.setModel(new)
    panel.refresh()
    assert panel.state() == "hidden"

    states = _states(panel)
    old.appendRow(QStandardItem("ignored"))
    new.clear()
    assert states == ["empty"]
