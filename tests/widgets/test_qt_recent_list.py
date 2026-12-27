"""Tests for QtRecentList."""

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication

import qtextra.helpers as hp
from qtextra.utils.recent import RecentPaths
from qtextra.widgets import qt_recent_list
from qtextra.widgets.qt_recent_list import QtRecentList


@pytest.fixture
def store(tmp_path):
    """Store with a pinned folder, two files and a missing file, from top to bottom."""
    store = RecentPaths(tmp_path / "recent.json")
    now = time.time()
    (tmp_path / "project").mkdir()
    for name, age in (("project", 90_000), ("a.csv", 60), ("b.csv", 7300), ("gone.csv", 9000)):
        path = tmp_path / name
        if name not in ("project", "gone.csv"):
            path.touch()
        store.add(path, last_opened=now - age)
    store.pin(tmp_path / "project")
    return store


@pytest.fixture
def widget(qtbot, store):
    widget = QtRecentList(store=store)
    qtbot.addWidget(widget)
    widget.resize(600, 500)
    widget.show()
    qtbot.waitExposed(widget)
    qtbot.waitUntil(lambda: row(widget, "gone.csv").missing)
    return widget


def row(widget: QtRecentList, name: str):
    return next(row for row in widget._rows.values() if row.entry.path.name == name)


def names(widget: QtRecentList) -> list[str]:
    return [path.name for path in widget.paths()]


def focus(qtbot, target):
    target.window().activateWindow()
    target.setFocus()
    qtbot.waitUntil(target.hasFocus)


def test_groups_and_texts(widget, tmp_path):
    assert names(widget) == ["project", "a.csv", "b.csv", "gone.csv"]
    assert widget._pinned_label.isVisible()
    assert widget._recent_label.isVisible()
    assert row(widget, "b.csv").time_label.text() == "2 hours ago"
    assert row(widget, "b.csv").parent_label.text() == str(tmp_path)
    assert str(tmp_path / "b.csv") in row(widget, "b.csv").toolTip()


def test_no_headings_without_pins(qtbot, widget, store, tmp_path):
    store.unpin(tmp_path / "project")
    widget.refresh()
    assert not widget._pinned_label.isVisible()
    assert not widget._recent_label.isVisible()


def test_click_opens(qtbot, widget, tmp_path):
    with qtbot.waitSignal(widget.evt_open) as blocker:
        qtbot.mouseClick(row(widget, "a.csv"), Qt.MouseButton.LeftButton)
    assert blocker.args == [tmp_path / "a.csv"]


def test_missing_path_does_not_open(qtbot, widget):
    missing = row(widget, "gone.csv")
    assert missing.missing_label.isVisible()
    assert missing.locate_btn.isVisible()
    assert missing.remove_btn.isVisible()
    assert not missing.time_label.isVisible()
    with qtbot.assertNotEmitted(widget.evt_open):
        qtbot.mouseClick(missing, Qt.MouseButton.LeftButton)
    texts = [action.text() for action in widget._make_menu(missing).actions()]
    assert "Open" not in texts
    assert "Locate file..." in texts


def test_narrow_row_drops_remove_button(qtbot, widget):
    widget.resize(360, 500)
    qtbot.waitUntil(lambda: not row(widget, "gone.csv").remove_btn.isVisible())
    assert row(widget, "gone.csv").locate_btn.isVisible()


def test_existence_check_does_not_block(qtbot, tmp_path, monkeypatch):
    release = threading.Event()
    exists = os.path.exists
    main_thread = threading.get_ident()

    def slow_exists(path):
        if Path(path).name == "network.csv":
            assert threading.get_ident() != main_thread
            release.wait(10)
            return False
        return exists(path)

    monkeypatch.setattr(qt_recent_list.os.path, "exists", slow_exists)
    store = RecentPaths()
    store.add(tmp_path / "network.csv")
    try:
        widget = QtRecentList(store=store)
        qtbot.addWidget(widget)
        widget.show()
        assert not row(widget, "network.csv").missing
    finally:
        release.set()
    qtbot.waitUntil(lambda: row(widget, "network.csv").missing)


def test_locate(qtbot, widget, store, tmp_path, monkeypatch):
    (tmp_path / "found.csv").touch()
    monkeypatch.setattr(hp, "open_filename", lambda *_args, **_kwargs: str(tmp_path / "found.csv"))
    with qtbot.waitSignals([widget.evt_changed], timeout=1000):
        widget._locate(row(widget, "gone.csv"), folder=False)
    assert names(widget) == ["project", "a.csv", "b.csv", "found.csv"]
    assert not row(widget, "found.csv").missing


def test_locate_cancelled(qtbot, widget, monkeypatch):
    monkeypatch.setattr(hp, "get_directory", lambda *_args, **_kwargs: "")
    with qtbot.assertNotEmitted(widget.evt_changed):
        widget._locate(row(widget, "gone.csv"), folder=True)
    assert "gone.csv" in names(widget)


def test_keyboard(qtbot, widget, store, tmp_path):
    changes = []
    widget.evt_changed.connect(lambda: changes.append(1))
    focus(qtbot, row(widget, "project"))
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Up)
    assert row(widget, "project").hasFocus()
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Down)
    assert row(widget, "a.csv").hasFocus()

    with qtbot.waitSignal(widget.evt_open) as blocker:
        qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Return)
    assert blocker.args == [tmp_path / "a.csv"]

    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_P)
    assert names(widget)[:2] == ["a.csv", "project"]
    assert row(widget, "a.csv").hasFocus()
    assert len(changes) == 1

    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Delete)
    assert names(widget) == ["project", "b.csv", "gone.csv"]
    assert row(widget, "project").hasFocus()
    assert len(changes) == 2


def test_removing_the_last_row_moves_focus_up(qtbot, widget):
    focus(qtbot, row(widget, "gone.csv"))
    qtbot.keyClick(QApplication.focusWidget(), Qt.Key.Key_Delete)
    assert row(widget, "b.csv").hasFocus()


def test_buttons_follow_focus_without_moving_anything(qtbot, widget):
    target = row(widget, "a.csv")
    before = target.time_label.geometry()
    assert not target.pin_btn.isVisible()
    focus(qtbot, target)
    assert target.pin_btn.isVisible()
    assert target.menu_btn.isVisible()
    assert target.time_label.geometry() == before
    target.menu_btn.setFocus()
    assert target.menu_btn.isVisible()
    focus(qtbot, row(widget, "b.csv"))
    assert not target.menu_btn.isVisible()
    assert row(widget, "project").pin_btn.isVisible()  # pinned rows always show the pin


def test_only_the_current_row_is_a_tab_stop(qtbot, widget):
    focus(qtbot, row(widget, "a.csv"))
    stops = [name for name in names(widget) if row(widget, name).focusPolicy() & Qt.FocusPolicy.TabFocus]
    assert stops == ["a.csv"]
    assert row(widget, "gone.csv").locate_btn.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_enter_on_a_button_does_not_open_the_row(qtbot, widget):
    target = row(widget, "a.csv")
    focus(qtbot, target)
    focus(qtbot, target.pin_btn)
    with qtbot.assertNotEmitted(widget.evt_open), qtbot.waitSignal(widget.evt_changed):
        qtbot.keyClick(target.pin_btn, Qt.Key.Key_Return)
    assert names(widget)[0] == "a.csv"


def test_filter(qtbot, widget, tmp_path):
    widget.setFilter("CSV b.c")
    assert names(widget) == ["b.csv"]
    assert widget.search_edit.isVisible()
    assert not widget._pinned_label.isVisible()
    with qtbot.waitSignal(widget.evt_open) as blocker:
        qtbot.keyClick(widget.search_edit, Qt.Key.Key_Return)
    assert blocker.args == [tmp_path / "b.csv"]
    widget.setFilter("nothing like this")
    assert names(widget) == []
    assert widget._empty_label.isVisible()
    assert widget._empty_label.text() == "No matches"
    qtbot.keyClick(widget.search_edit, Qt.Key.Key_Escape)
    assert len(names(widget)) == 4
    assert not widget.search_edit.isVisible()


def test_down_moves_from_search_to_rows(qtbot, widget, store):
    for index in range(3):
        store.add(f"/data/{index}")
    widget.refresh()
    assert widget.search_edit.isVisible()
    focus(qtbot, widget.search_edit)
    qtbot.keyClick(widget.search_edit, Qt.Key.Key_Down)
    assert row(widget, "project").hasFocus()
    qtbot.keyClick(row(widget, "project"), Qt.Key.Key_Up)
    assert widget.search_edit.hasFocus()


def test_empty_and_set_store(qtbot, store):
    widget = QtRecentList()
    qtbot.addWidget(widget)
    widget.show()
    assert widget._empty_label.text() == "Nothing opened yet"
    assert widget._empty_label.isVisible()
    with qtbot.assertNotEmitted(widget.evt_changed):
        widget.setStore(store)
    assert widget.store() is store
    assert len(names(widget)) == 4
    assert not widget._empty_label.isVisible()


def test_kind(qtbot):
    store = RecentPaths()
    store.add("/data/a", kind="project")
    store.add("/data/b", kind="file")
    widget = QtRecentList(store=store, kind="project")
    qtbot.addWidget(widget)
    assert names(widget) == ["a"]


def test_refresh_keeps_rows_and_picks_up_other_processes(qtbot, widget, store, tmp_path):
    kept = row(widget, "gone.csv")
    RecentPaths(store.filename).add(tmp_path / "a.csv", label="Renamed")
    RecentPaths(store.filename).remove(tmp_path / "b.csv")
    widget.refresh()
    assert names(widget) == ["project", "a.csv", "gone.csv"]
    assert row(widget, "a.csv").name_label.text() == "Renamed"
    assert row(widget, "gone.csv") is kept
    assert kept.missing


def test_menu_actions(qtbot, widget, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(qt_recent_list, "open_directory_universal", opened.append)
    menu = widget._make_menu(row(widget, "a.csv"))
    actions = {action.text(): action for action in menu.actions()}
    actions[qt_recent_list._SHOW_IN_FOLDER].trigger()
    assert opened == [tmp_path]
    actions["Copy path"].trigger()
    assert QApplication.clipboard().text() == str(tmp_path / "a.csv")
    with qtbot.waitSignal(widget.evt_changed):
        actions["Remove from list"].trigger()
    assert "a.csv" not in names(widget)


def test_timer_only_runs_while_visible(widget):
    assert widget._timer.isActive()
    widget.hide()
    assert not widget._timer.isActive()
