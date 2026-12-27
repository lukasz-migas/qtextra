"""Tests for the keyboard shortcut sheet."""

from __future__ import annotations

from pytestqt.qtbot import QtBot
from qtpy.QtCore import Qt
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QLabel, QLineEdit, QMainWindow, QWidget

from qtextra.widgets.qt_shortcut_sheet import QtShortcutSheet, _split_keys


def _window(qtbot: QtBot) -> QMainWindow:
    window = QMainWindow()
    qtbot.addWidget(window)
    window.resize(800, 600)
    file = window.menuBar().addMenu("&File")
    file.addAction("&Open...").setShortcut("Ctrl+O")
    export = file.addMenu("Export")
    export.addAction("Save && close").setShortcuts([QKeySequence("Ctrl+S"), QKeySequence("F2")])
    export.addAction("No shortcut")
    disabled = file.addAction("Disabled")
    disabled.setShortcut("Ctrl+D")
    disabled.setEnabled(False)
    hidden = file.addAction("Hidden")
    hidden.setShortcut("Ctrl+H")
    hidden.setVisible(False)
    hidden_menu = file.addMenu("Gone")
    hidden_menu.addAction("Inside hidden menu").setShortcut("Ctrl+G")
    hidden_menu.menuAction().setVisible(False)
    return window


def _rows(sheet: QtShortcutSheet) -> list[str]:
    return [row.accessibleName() for row in sheet.findChildren(QWidget, "shortcut_sheet_row")]


def _groups(sheet: QtShortcutSheet) -> list[str]:
    return sorted(label.text() for label in sheet.findChildren(QLabel, "shortcut_sheet_group"))


def _search(sheet: QtShortcutSheet) -> QLineEdit:
    return sheet.findChild(QLineEdit, "shortcut_sheet_search")


def test_collects_menus_toolbars_window_actions_and_shortcuts(qtbot: QtBot) -> None:
    window = _window(qtbot)
    toolbar = window.addToolBar("Tools")
    toolbar.addAction("Crop").setShortcut("C")
    toolbar.addAction(window.menuBar().actions()[0].menu().actions()[0])  # already listed under File
    reset = toolbar.addAction("Reset view")
    reset.setShortcut("R")
    window.addAction(reset)
    named = QShortcut(QKeySequence("Ctrl+Right"), window)
    named.setWhatsThis("Next image.")
    QShortcut(QKeySequence("Ctrl+Left"), window)  # no text, so it is skipped
    dialog = QMainWindow(window)
    dialog.addToolBar("Other window").addAction("Elsewhere").setShortcut("Ctrl+J")

    text = QtShortcutSheet(window).as_markdown()

    assert text.count("## File") == 1
    assert "| `Ctrl+O` | Open |" in text
    assert text.count("| Open |") == 1
    assert "| `Ctrl+S` or `F2` | Save & close |" in text
    assert "| `Ctrl+D` | Disabled |" in text
    assert "## Tools" in text
    assert "| `C` | Crop |" in text
    assert text.count("Reset view") == 1
    assert "| `Ctrl+Right` | Next image |" in text
    for missing in ("Ctrl+Left", "Hidden", "Inside hidden menu", "No shortcut", "Elsewhere"):
        assert missing not in text


def test_manual_entries_and_markdown_escaping(qtbot: QtBot) -> None:
    window = _window(qtbot)
    controller = QtShortcutSheet.install(window, shortcut=None)
    controller.add_entries("Canvas", [("Shift+drag", "Zoom | box"), ("`", "Console")])

    text = controller.as_markdown()

    assert "## Canvas\n\n| Shortcut | Action |\n| --- | --- |\n| `Shift+drag` | Zoom \\| box |" in text
    assert "| `` ` `` | Console |" in text
    assert window.findChild(QtShortcutSheet) is None


def test_show_recollects_and_disabled_rows_are_muted(qtbot: QtBot) -> None:
    window = _window(qtbot)
    controller = QtShortcutSheet.install(window)
    window.show()
    controller.show_sheet()
    sheet = window.findChild(QtShortcutSheet)
    rows = {row.accessibleName(): row for row in sheet.findChildren(QWidget, "shortcut_sheet_row")}
    muted = rows["Disabled: Ctrl+D (not available now)"]
    assert not muted.findChild(QLabel, "shortcut_sheet_description").isEnabled()
    assert "Show keyboard shortcuts: F1" in rows
    sheet.hide()

    window.menuBar().addMenu("View").addAction("Zoom").setShortcut("Z")
    controller.show_sheet()

    assert window.findChild(QtShortcutSheet) is sheet
    assert "Zoom: Z" in _rows(sheet)


def test_search_matches_description_group_and_keys(qtbot: QtBot) -> None:
    window = _window(qtbot)
    sheet = QtShortcutSheet(window)
    sheet.add_entries("Canvas", [("Space", "Pan while held")])
    window.show()
    sheet.show_sheet()

    _search(sheet).setText("pan")
    assert _rows(sheet) == ["Pan while held: Space"]
    assert _groups(sheet) == ["Canvas"]
    _search(sheet).setText("canvas")
    assert len(_rows(sheet)) == 1
    _search(sheet).setText("ctrl+o")
    assert _rows(sheet) == ["Open: Ctrl+O"]
    _search(sheet).setText("file close")
    assert _rows(sheet) == ["Save & close: Ctrl+S or F2"]

    _search(sheet).setText("zzz")
    assert not _rows(sheet)
    assert sheet.findChild(QLabel, "shortcut_sheet_empty").text() == "No matches"

    sheet.show_sheet()
    assert _search(sheet).text() == ""
    assert len(_rows(sheet)) == 4


def test_closes_on_escape_and_on_the_opening_shortcut(qtbot: QtBot) -> None:
    window = _window(qtbot)
    controller = QtShortcutSheet.install(window, shortcut="F1")
    window.show()
    window.findChild(QShortcut).activated.emit()
    sheet = window.findChild(QtShortcutSheet)
    assert sheet.isVisible()
    assert _search(sheet).hasFocus()

    qtbot.keyClick(_search(sheet), Qt.Key.Key_Escape)
    assert not sheet.isVisible()
    controller.show_sheet()
    qtbot.keyClick(_search(sheet), Qt.Key.Key_F1)
    assert not sheet.isVisible()


def test_question_mark_shortcut_can_still_be_typed_in_a_query(qtbot: QtBot) -> None:
    window = _window(qtbot)
    controller = QtShortcutSheet.install(window, shortcut="?")
    window.show()
    controller.show_sheet()
    sheet = window.findChild(QtShortcutSheet)
    _search(sheet).setText("a")

    qtbot.keyClick(_search(sheet), "?", Qt.KeyboardModifier.ShiftModifier)
    assert sheet.isVisible()
    assert _search(sheet).text() == "a?"

    _search(sheet).clear()
    qtbot.keyClick(_search(sheet), "?", Qt.KeyboardModifier.ShiftModifier)
    assert not sheet.isVisible()


def test_split_keys() -> None:
    assert _split_keys("Ctrl+Shift+S") == ("Ctrl", "Shift", "S")
    assert _split_keys("Ctrl++") == ("Ctrl", "+")
    assert _split_keys("+") == ("+",)
    assert _split_keys("\u21e7\u2318S") == ("\u21e7", "\u2318", "S")
    assert _split_keys("\u2318+") == ("\u2318", "+")


def test_chords_show_both_parts(qtbot: QtBot) -> None:
    window = QMainWindow()
    qtbot.addWidget(window)
    window.menuBar().addMenu("View").addAction("Console").setShortcut("Ctrl+K, Ctrl+S")
    window.show()
    sheet = QtShortcutSheet(window)
    sheet.show_sheet()

    caps = [label.text() for label in sheet.findChildren(QLabel, "shortcut_sheet_key")]
    assert caps[-1] == "S"
    assert "K" in caps
    assert sheet.findChild(QLabel, "shortcut_sheet_then").text() == "then"
