"""Tests for QtPathEdit."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from qtpy.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from qtpy.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from qtpy.QtWidgets import QMenu

import qtextra.helpers as hp
from qtextra.utils.recent import RecentPaths
from qtextra.widgets.qt_path_edit import QtPathEdit

PEAKLIST = "Peaklist (*.csv *.json)"


@pytest.fixture
def root(tmp_path):
    for name in ("a.csv", "b.csv", "c.json", "notes.txt"):
        (tmp_path / name).touch()
    (tmp_path / "folder.csv").mkdir()
    return tmp_path


@pytest.fixture
def make(qtbot):
    """Return a factory of shown widgets whose signals are recorded in ``widget.log``."""

    def _make(**kwargs) -> QtPathEdit:
        widget = QtPathEdit(**kwargs)
        qtbot.addWidget(widget)
        widget.log = []
        widget.evt_path_changed.connect(lambda path: widget.log.append(path))
        widget.evt_valid_changed.connect(lambda valid: widget.log.append(valid))
        widget.show()
        return widget

    return _make


def type_text(qtbot, widget: QtPathEdit, text: str) -> None:
    widget.line_edit.selectAll()
    qtbot.keyClicks(widget.line_edit, text)


@pytest.mark.parametrize(
    ("kwargs", "name", "status", "message"),
    [
        ({"file_filter": PEAKLIST}, "a.csv", "valid", ""),
        ({"file_filter": PEAKLIST}, "missing.csv", "error", "This file does not exist."),
        ({"file_filter": PEAKLIST}, "folder.csv", "error", "This is a folder. Choose a file."),
        (
            {"file_filter": PEAKLIST},
            "notes.txt",
            "error",
            "Wrong type of file. The name must end in .csv or .json.",
        ),
        ({"file_filter": "*.json *.csv"}, "a.csv", "valid", ""),
        ({"file_filter": "Upper (*.CSV);;Text (*.txt)"}, "notes.txt", "valid", ""),
        ({"file_filter": "Peaklist (*.csv);;All files (*)"}, "notes.txt", "valid", ""),
        ({"must_exist": False}, "missing.csv", "valid", "Does not exist yet."),
        ({"mode": "directory"}, "folder.csv", "valid", ""),
        ({"mode": "directory"}, "a.csv", "error", "This is a file. Choose a folder."),
        ({"mode": "directory"}, "missing", "error", "This folder does not exist."),
        ({"mode": "save_file"}, "new.csv", "valid", ""),
        ({"mode": "save_file"}, "a.csv", "warning", "File exists and will be replaced."),
        ({"mode": "save_file"}, "nowhere/new.csv", "error", "The folder 'nowhere' does not exist."),
        ({"mode": "save_file", "file_filter": PEAKLIST}, "new", "error", None),
        ({}, "nul\0byte", "error", "This file does not exist."),
        ({}, "x" * 5000, "error", "This file does not exist."),
    ],
)
def test_validation(make, root, kwargs, name, status, message):
    widget = make(**kwargs)
    widget.setPath(root / name)
    assert widget.status() == status
    assert widget.isValid() == (status != "error")
    if message is not None:
        assert widget.message() == message
        assert widget.message_label.text() == message


@pytest.mark.skipif(os.name == "nt" or (hasattr(os, "geteuid") and os.geteuid() == 0), reason="needs POSIX permissions")
def test_save_into_read_only_folder(make, root):
    folder = root / "locked"
    folder.mkdir()
    folder.chmod(0o500)
    try:
        widget = make(mode="save_file")
        widget.setPath(folder / "new.csv")
        assert widget.status() == "error"
        assert "cannot write" in widget.message()
    finally:
        folder.chmod(0o700)


def test_empty(make):
    optional, required = make(), make(required=True)
    assert (optional.status(), optional.isValid(), optional.message()) == ("empty", True, "")
    assert (required.status(), required.isValid(), required.message()) == ("empty", False, "Required")
    assert optional.path() is None
    assert optional.paths() == []


def test_signals_are_emitted_once_per_change(make, root):
    widget = make(required=True)
    widget.setPath(root / "a.csv")
    assert widget.log == [root / "a.csv", True]
    widget.setPath(str(root / "a.csv"))
    widget.validate()
    assert widget.log == [root / "a.csv", True]
    widget.setPath(root / "b.csv")
    assert widget.log[2:] == [root / "b.csv"]
    widget.clear()
    widget.clear()
    assert widget.log[3:] == [None, False]
    assert widget.line_edit.text() == ""


def test_typing_is_checked_after_a_pause(qtbot, make, root, monkeypatch):
    widget = make()
    checks = []
    check = widget._check
    monkeypatch.setattr(widget, "_check", lambda paths: checks.append(paths) or check(paths))
    widget._validate_timer.setInterval(50)
    with qtbot.waitSignal(widget.evt_path_changed) as blocker:
        type_text(qtbot, widget, str(root / "a.csv"))
        assert checks == []
    assert blocker.args == [root / "a.csv"]
    assert len(checks) == 1
    assert widget.log == [root / "a.csv"]


def test_reading_the_path_while_typing_is_up_to_date(qtbot, make, root):
    widget = make()
    type_text(qtbot, widget, str(root / "missing"))
    assert widget.log == []
    assert not widget.isValid()
    assert widget.path() == root / "missing"
    assert widget.log == [root / "missing", False]
    assert not widget._validate_timer.isActive()


@pytest.mark.parametrize("style", ['"{}"', "'{}'", "  {} ", "file://{}", "$QTEXTRA_TEST_ROOT/a.csv", "~/a.csv"])
def test_pasted_text_is_cleaned(qtbot, make, root, monkeypatch, style):
    monkeypatch.setenv("QTEXTRA_TEST_ROOT", str(root))
    monkeypatch.setenv("HOME", str(root))
    monkeypatch.setenv("USERPROFILE", str(root))
    text = QUrl.fromLocalFile(str(root / "a.csv")).toString() if "file" in style else style.format(root / "a.csv")
    widget = make()
    type_text(qtbot, widget, text)
    qtbot.keyClick(widget.line_edit, Qt.Key.Key_Return)
    assert widget.log == [root / "a.csv"]
    assert widget.line_edit.text() == str(root / "a.csv")


def test_file_url_with_spaces(qtbot, make, root):
    (root / "my file.csv").touch()
    widget = make()
    type_text(
        qtbot,
        widget,
        QUrl.fromLocalFile(str(root / "my file.csv")).toString(QUrl.ComponentFormattingOption.FullyEncoded),
    )
    assert widget.path() == root / "my file.csv"


def test_relative_text_is_refused(qtbot, make):
    widget = make(mode="save_file")
    type_text(qtbot, widget, "results.csv")
    assert not widget.isValid()
    assert "full path" in widget.message()


def test_validate_notices_disk_changes(make, root):
    widget = make()
    widget.setPath(root / "a.csv")
    (root / "a.csv").unlink()
    widget.log.clear()
    assert not widget.validate()
    assert widget.log == [False]


def test_several_files(qtbot, make, root):
    widget = make(multiple=True)
    widget.setPaths([root / "a.csv", root / "b.csv", root / "c.json"])
    assert widget.path() == root / "a.csv"
    assert widget.paths() == [root / "a.csv", root / "b.csv", root / "c.json"]
    assert widget.line_edit.text() == "3 files"
    assert widget.line_edit.isReadOnly()
    assert "c.json" in widget.line_edit.toolTip()
    widget.setPaths([root / "a.csv", root / "missing"])
    assert widget.message() == "missing: This file does not exist."
    assert widget.log == [root / "a.csv", root / "a.csv", False]
    qtbot.keyClick(widget.line_edit, Qt.Key.Key_Backspace)
    assert widget.paths() == []
    assert not widget.line_edit.isReadOnly()


def test_several_files_need_multiple(make, root):
    with pytest.raises(ValueError, match="Only one"):
        make().setPaths([root / "a.csv", root / "b.csv"])
    with pytest.raises(ValueError, match="opening files"):
        QtPathEdit(mode="directory", multiple=True)
    with pytest.raises(ValueError, match="Unknown mode"):
        QtPathEdit(mode="open")


def test_browse_starts_in_the_best_folder(make, root, monkeypatch):
    starts = []
    monkeypatch.setattr(
        hp, "get_filename", lambda _parent, _title, base_dir, *_args, **_kwargs: starts.append(base_dir)
    )
    (root / "used").mkdir()
    recent = RecentPaths()
    widget = make(recent=recent, start_dir=root / "start")
    widget.browse()
    recent.add(root / "used" / "x.csv")
    widget.browse()
    widget.setPath(root / "a.csv")
    widget.browse()
    widget.setPath("/not/here/a.csv")
    widget.browse()
    assert starts == [str(root / "start"), str(root / "used"), str(root), str(root / "used")]


@pytest.mark.parametrize(
    ("mode", "function", "name"),
    [
        ("open_file", "get_filename", "a.csv"),
        ("save_file", "get_save_filename", "a.csv"),
        ("directory", "get_directory", "folder.csv"),
    ],
)
def test_browse_sets_path_and_recent(make, root, monkeypatch, mode, function, name):
    recent = RecentPaths()
    widget = make(mode=mode, recent=recent)
    monkeypatch.setattr(hp, function, lambda *_args, **_kwargs: "")
    widget.browse_btn.click()
    assert widget.log == []
    monkeypatch.setattr(hp, function, lambda *_args, **_kwargs: str(root / name))
    widget.browse_btn.click()
    assert widget.log == [root / name]
    assert [entry.path for entry in recent.entries()] == [root / name]


def test_only_finished_valid_paths_are_recorded(qtbot, make, root):
    recent = RecentPaths()
    widget = make(mode="directory", recent=recent)
    widget.setPath(root)
    assert recent.entries() == []
    type_text(qtbot, widget, str(root / "folder.csv"))
    assert widget.isValid()
    assert recent.entries() == []
    qtbot.keyClick(widget.line_edit, Qt.Key.Key_Return)
    assert [entry.path for entry in recent.entries()] == [root / "folder.csv"]
    type_text(qtbot, widget, str(root / "missing"))
    qtbot.keyClick(widget.line_edit, Qt.Key.Key_Return)
    assert len(recent.entries()) == 1


def test_recent_menu(qtbot, make, root):
    assert not make().recent_btn.isVisible()
    recent = RecentPaths()
    recent.add(root / "a.csv")
    recent.add(root / "notes.txt")
    widget = make(file_filter=PEAKLIST, recent=recent)
    widget.recent_btn.click()
    (menu,) = [menu for menu in widget.findChildren(QMenu) if menu.isVisible()]
    (action,) = menu.actions()
    assert action.text().startswith("a.csv")
    action.trigger()
    menu.close()
    assert widget.path() == root / "a.csv"


def test_message_line_can_be_hidden_and_never_moves(make, root):
    widget = make()
    height = widget.sizeHint().height()
    widget.setPath(root / "missing")
    assert widget.sizeHint().height() == height
    compact = make(show_message=False)
    assert compact.sizeHint().height() < height
    compact.setPath(root / "missing")
    assert not compact.message_label.isVisible()
    assert "does not exist" in compact.line_edit.toolTip()


class Drag:
    """Drag files over a widget without a window system."""

    def __init__(self, widget: QtPathEdit, *paths: Path) -> None:
        self.widget = widget
        self.mime = QMimeData()
        self.mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
        self.args = (self.mime, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier)

    def enter(self) -> bool:
        event = QDragEnterEvent(QPoint(5, 5), Qt.DropAction.CopyAction, *self.args)
        self.widget.dragEnterEvent(event)
        return event.isAccepted()

    def move(self) -> bool:
        event = QDragMoveEvent(QPoint(5, 5), Qt.DropAction.CopyAction, *self.args)
        self.widget.dragMoveEvent(event)
        return event.isAccepted()

    def leave(self) -> None:
        self.widget.dragLeaveEvent(QDragLeaveEvent())

    def drop(self) -> bool:
        event = QDropEvent(QPointF(5, 5), Qt.DropAction.CopyAction, *self.args)
        self.widget.dropEvent(event)
        return event.isAccepted()


def test_drop(make, root):
    recent = RecentPaths()
    widget = make(file_filter=PEAKLIST, recent=recent)
    drag = Drag(widget, root / "a.csv")
    assert drag.enter()
    assert drag.move()
    assert widget.line_edit.property("drop") == "accept"
    assert drag.drop()
    assert widget.line_edit.property("drop") == ""
    assert widget.log == [root / "a.csv"]
    assert len(recent.entries()) == 1


@pytest.mark.parametrize(
    ("kwargs", "names", "reason"),
    [
        ({"file_filter": PEAKLIST}, ["notes.txt"], "Wrong type of file"),
        ({}, ["folder.csv"], "This is a folder"),
        ({"mode": "directory"}, ["a.csv"], "This is a file"),
        ({}, ["a.csv", "b.csv"], "Drop one file only."),
        ({"multiple": True, "file_filter": PEAKLIST}, ["a.csv", "notes.txt"], "notes.txt: Wrong type"),
    ],
)
def test_unsuitable_drop_is_refused_with_a_reason(qtbot, make, root, kwargs, names, reason):
    widget = make(**kwargs)
    widget._reason_timer.setInterval(10)
    drag = Drag(widget, *(root / name for name in names))
    drag.enter()
    assert not drag.move()
    assert widget.line_edit.property("drop") == "refuse"
    assert reason in widget.message_label.text()
    drag.leave()
    qtbot.waitUntil(lambda: widget.message_label.text() == "")
    assert not drag.drop()
    assert reason in widget.message_label.text()
    assert widget.log == []


def test_drop_several(make, root):
    widget = make(multiple=True)
    assert Drag(widget, root / "a.csv", root / "b.csv").drop()
    assert len(widget.paths()) == 2


def test_text_drag_is_ignored(make):
    widget = make()
    drag = Drag(widget)
    drag.mime.clear()
    drag.mime.setText("hello")
    assert not drag.enter()
