"""List of recently used files and folders."""

from __future__ import annotations

import os
import typing as ty
from collections.abc import Iterator
from datetime import datetime
from html import escape
from pathlib import Path

from koyo.path import open_directory_universal
from koyo.system import IS_MAC, IS_WIN
from loguru import logger
from qtpy.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal
from qtpy.QtGui import QContextMenuEvent, QFocusEvent, QHideEvent, QKeyEvent, QMouseEvent, QResizeEvent, QShowEvent
from qtpy.QtWidgets import QFrame, QMenu, QPushButton, QSizePolicy, QWidget
from superqt.utils import create_worker

import qtextra.helpers as hp
from qtextra.utils.recent import RecentPath, RecentPaths, format_age

__all__ = ("QtRecentList",)

_SHOW_IN_FOLDER = "Show in Finder" if IS_MAC else "Show in Explorer" if IS_WIN else "Show in folder"


def _check_paths(paths: list[Path]) -> Iterator[tuple[Path, bool, bool]]:
    """Yield each path with whether it exists and whether it is a folder. Runs in a worker thread."""
    for path in paths:
        is_dir = os.path.isdir(path)
        yield path, is_dir or os.path.exists(path), is_dir


class _RecentRow(QFrame):
    """One entry of a :class:`QtRecentList`."""

    WIDE = 460  # width from which a missing entry has room for all its buttons

    def __init__(self, owner: QtRecentList, parent: QWidget, entry: RecentPath) -> None:
        super().__init__(parent)
        self._owner = owner
        self.entry = entry
        self.missing = False
        self.setObjectName("recent_row")
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        self.icon = hp.make_qta_label(self, self._guess_icon(), size_preset="small")
        self.name_label = hp.make_eliding_label(
            self, "", bold=True, object_name="recent_name", elide=Qt.TextElideMode.ElideRight
        )
        self.parent_label = hp.make_eliding_label(self, "", object_name="recent_parent")
        self.missing_label = hp.make_label(self, "Not found in", object_name="recent_parent", hide=True)
        self.time_label = hp.make_label(self, "", object_name="recent_time")
        for label in (self.name_label, self.parent_label):
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        for label in (self.icon, self.name_label, self.missing_label, self.parent_label, self.time_label):
            # the row handles the mouse and shows the tooltip
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

        self.locate_btn = hp.make_btn(
            self,
            "Locate...",
            tooltip="Choose where this file or folder is now.",
            func=lambda: owner._show_locate_menu(self),
            hide=True,
        )
        self.remove_btn = hp.make_btn(
            self,
            "Remove",
            tooltip="Remove from this list. Nothing is deleted from disk.",
            func=lambda: owner._remove(self),
            hide=True,
        )
        self.pin_btn = hp.make_qta_btn(
            self, "pin_off", size_preset="small", func=lambda: owner._toggle_pin(self), retain_size=True
        )
        self.menu_btn = hp.make_qta_btn(
            self,
            "mdi6.dots-horizontal",
            tooltip="More actions",
            size_preset="small",
            func=lambda: owner._show_menu(self, self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft())),
            retain_size=True,
        )
        self.menu_btn.setAccessibleName("More actions")
        self.buttons: tuple[QPushButton, ...] = (self.locate_btn, self.remove_btn, self.pin_btn, self.menu_btn)
        for button in self.buttons:
            button.setAutoDefault(False)
            button.setCursor(Qt.CursorShape.ArrowCursor)
            button.installEventFilter(self)

        folder = hp.make_h_layout(self.missing_label, self.parent_label, stretch_id=1, spacing=4, margin=0)
        text = hp.make_v_layout(self.name_label, folder, spacing=0, margin=0)
        layout = hp.make_h_layout(self.icon, text, self.time_label, spacing=8, margin=(10, 5, 6, 5), parent=self)
        layout.setStretch(1, 1)
        layout.addWidget(self.locate_btn)
        layout.addWidget(self.remove_btn)
        layout.addLayout(hp.make_h_layout(self.pin_btn, self.menu_btn, spacing=2, margin=0))
        self.set_current(False)
        self.set_entry(entry)

    def _guess_icon(self) -> str:
        return "mdi6.file-outline" if self.entry.path.suffix else "mdi6.folder-outline"

    def set_entry(self, entry: RecentPath) -> None:
        """Show `entry`, which has the same path as before."""
        self.entry = entry
        self.name_label.setText(entry.name)
        self.pin_btn.set_qta("pin_on" if entry.pinned else "pin_off")
        text = "Unpin" if entry.pinned else "Pin to the top"
        self.pin_btn.setToolTip(text)
        self.pin_btn.setAccessibleName(text)
        self.update_texts()
        self._update_buttons()

    def set_exists(self, exists: bool, is_dir: bool) -> None:
        """Show whether the path was found."""
        self.missing = not exists
        if exists:
            self.icon.set_qta("mdi6.folder-outline" if is_dir else "mdi6.file-outline")
        else:
            self.icon.set_qta("mdi6.file-question-outline")
        self.locate_btn.setVisible(self.missing)
        self._update_remove_button()
        self.time_label.setVisible(exists)
        self.missing_label.setVisible(self.missing)
        self.setCursor(Qt.CursorShape.PointingHandCursor if exists else Qt.CursorShape.ArrowCursor)
        hp.update_property(self.name_label, "missing", self.missing)
        self.update_texts()

    def update_texts(self) -> None:
        """Update everything that depends on the time or on whether the path exists."""
        entry = self.entry
        folder = str(entry.path.parent)
        self.parent_label.setText(folder)
        age = format_age(entry.last_opened) if entry.last_opened else ""
        self.time_label.setText(age)
        lines = [str(entry.path)]
        if entry.last_opened:
            lines.append(f"Opened {datetime.fromtimestamp(entry.last_opened):%d %b %Y, %H:%M}")
        if self.missing:
            lines.append("Not found. It may have been moved, renamed or deleted.")
        self.setToolTip(f"<p style='white-space:pre'>{escape(chr(10).join(lines))}</p>")
        state = "not found" if self.missing else f"opened {age}" if age else ""
        self.setAccessibleName(", ".join(filter(None, (entry.name, "pinned" if entry.pinned else "", state, folder))))

    def set_current(self, current: bool) -> None:
        """Let Tab reach this row and its buttons, or skip them."""
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if current else Qt.FocusPolicy.ClickFocus)
        for button in self.buttons:
            button.setFocusPolicy(Qt.FocusPolicy.TabFocus if current else Qt.FocusPolicy.NoFocus)

    def has_focus_within(self) -> bool:
        """Return whether the row or one of its buttons has the keyboard focus."""
        return self.hasFocus() or any(button.hasFocus() for button in self.buttons)

    def _update_buttons(self) -> None:
        active = self.underMouse() or self.has_focus_within()
        self.menu_btn.setVisible(active)
        self.pin_btn.setVisible(active or self.entry.pinned)

    def _update_remove_button(self) -> None:
        # a narrow row needs the space for the name; the menu and the Delete key still remove it
        self.remove_btn.setVisible(self.missing and self.width() >= self.WIDE)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Drop the Remove button when there is no room for it."""
        super().resizeEvent(event)
        self._update_remove_button()

    def enterEvent(self, event: ty.Any) -> None:
        """Show the buttons."""
        super().enterEvent(event)
        self._update_buttons()

    def leaveEvent(self, event: ty.Any) -> None:
        """Hide the buttons."""
        super().leaveEvent(event)
        self._update_buttons()

    def focusInEvent(self, event: QFocusEvent) -> None:
        """Make this the current row."""
        super().focusInEvent(event)
        self._owner._set_current(self)
        self._update_buttons()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        """Hide the buttons unless one of them got the focus."""
        super().focusOutEvent(event)
        self._update_buttons()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Follow the focus of the buttons, and let Enter press them on every platform."""
        if event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self._update_buttons()
        elif event.type() == QEvent.Type.KeyPress and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            ty.cast(QPushButton, watched).click()
            return True
        return super().eventFilter(watched, event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Open the entry on a left click."""
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            self._owner._open(self)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """Show the actions of this row."""
        self._owner._show_menu(self, event.globalPos())
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Handle the shortcuts of the list."""
        owner, key = self._owner, event.key()
        if key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            owner._step(self, 1 if key == Qt.Key.Key_Down else -1)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.missing:
                owner._show_locate_menu(self)
            else:
                owner._open(self)
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            owner._remove(self)
        elif key == Qt.Key.Key_P and event.modifiers() == Qt.KeyboardModifier.NoModifier:
            owner._toggle_pin(self)
        else:
            super().keyPressEvent(event)


class QtRecentList(QWidget):
    """List of recently used files and folders, with pinning, search and handling of missing paths.

    Clicking a row, or pressing Enter on it, emits ``evt_open(path)``. The widget does not open anything itself:
    call ``store.add(path)`` and :meth:`refresh` once the application has opened the path.

    Paths that are gone are looked up in a worker thread, so a slow network drive does not block the interface.
    They are greyed out and can be located again or removed.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    store : RecentPaths | None
        Entries to show.
    kind : str | None
        Only show entries of this kind.
    """

    evt_open = Signal(object)  # Path to open
    evt_changed = Signal()  # the user pinned, removed or located an entry

    SEARCH_FROM = 6  # number of entries from which the search box is shown

    def __init__(
        self, parent: QWidget | None = None, store: RecentPaths | None = None, kind: str | None = None
    ) -> None:
        super().__init__(parent)
        self._store = store if store is not None else RecentPaths()
        self._kind = kind
        self._rows: dict[Path, _RecentRow] = {}
        self._current: _RecentRow | None = None
        self._worker: ty.Any = None

        self.search_edit = hp.make_line_edit(self, placeholder="Search by name or folder", func_changed=self._filter)
        self.search_edit.setAccessibleName("Search recent files")
        self.search_edit.installEventFilter(self)
        self._empty_label = hp.make_label(
            self, "", alignment=Qt.AlignmentFlag.AlignCenter, object_name="recent_empty", wrap=True
        )
        self._empty_label.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)

        self._content, self._scroll = hp.make_scroll_area(
            self, horizontal=Qt.ScrollBarPolicy.ScrollBarAlwaysOff, vertical=Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._scroll.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._pinned_label = hp.make_label(self._content, "Pinned", object_name="recent_group")
        self._recent_label = hp.make_label(self._content, "Recent", object_name="recent_group")
        self._row_layout = hp.make_v_layout(spacing=2, margin=0, parent=self._content)

        layout = hp.make_v_layout(self.search_edit, self._empty_label, spacing=6, margin=0, parent=self)
        layout.addWidget(self._scroll, stretch=1)

        self._timer = QTimer(self)
        self._timer.setInterval(60_000)
        self._timer.timeout.connect(self._update_times)
        self.refresh()

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def store(self) -> RecentPaths:
        """Entries shown by the list."""
        return self._store

    def set_store(self, store: RecentPaths) -> None:
        """Show the entries of another store."""
        self._store = store
        self.refresh()

    def set_filter(self, text: str) -> None:
        """Only show entries whose label, name or folder contains every word of `text`."""
        self.search_edit.setText(text)

    def refresh(self) -> None:
        """Read the store again and check which paths still exist."""
        self._sync()
        self._check(list(self._rows))

    def paths(self) -> list[Path]:
        """Return the paths of the visible rows, from top to bottom."""
        return [row.entry.path for row in self._visible_rows()]

    # Rows ------------------------------------------------------------------------------------------------------------
    def _visible_rows(self) -> list[_RecentRow]:
        return [row for row in self._rows.values() if not row.isHidden()]

    def _sync(self) -> None:
        """Make the rows match the store, reusing rows so that focus, scroll position and known states survive."""
        entries = self._store.entries(self._kind)
        old_rows = list(self._rows.values())
        old_index = old_rows.index(self._current) if self._current in old_rows else 0
        had_focus = self._current is not None and self._current.has_focus_within()

        rows: dict[Path, _RecentRow] = {}
        for entry in entries:
            row = self._rows.pop(entry.path, None)
            if row is None:
                row = _RecentRow(self, self._content, entry)
            else:
                row.set_entry(entry)
            rows[entry.path] = row
        removed = list(self._rows.values())
        self._rows = rows

        while self._row_layout.count():
            self._row_layout.takeAt(0)
        ordered = list(rows.values())
        self._row_layout.addWidget(self._pinned_label)
        for row in ordered:
            if row.entry.pinned:
                self._row_layout.addWidget(row)
        self._row_layout.addWidget(self._recent_label)
        for row in ordered:
            if not row.entry.pinned:
                self._row_layout.addWidget(row)
        self._row_layout.addStretch(1)

        if self._current in removed:
            self._current = None
        self._apply_filter()
        if self._current is None and ordered:
            # keep the place in the list after a removal
            visible = self._visible_rows()
            following = [row for row in old_rows[old_index:] if row in visible]
            preceding = [row for row in old_rows[:old_index] if row in visible]
            self._set_current((following or preceding[-1:] or visible or ordered)[0])
        if had_focus and self._current is not None and not self._current.has_focus_within():
            self._current.setFocus(Qt.FocusReason.OtherFocusReason)
        for row in removed:
            row.hide()
            row.deleteLater()

    def _apply_filter(self) -> None:
        words = self.search_edit.text().casefold().split()
        groups = {True: 0, False: 0}
        for row in self._rows.values():
            text = f"{row.entry.name} {row.entry.path}".casefold()
            visible = all(word in text for word in words)
            row.setVisible(visible)
            groups[row.entry.pinned] += visible
        self._pinned_label.setVisible(groups[True] > 0)
        self._recent_label.setVisible(groups[True] > 0 and groups[False] > 0)
        found = any(groups.values())
        self._scroll.setVisible(found)
        self._empty_label.setVisible(not found)
        self._empty_label.setText("No matches" if self._rows else "Nothing opened yet")
        self.search_edit.setVisible(len(self._rows) >= self.SEARCH_FROM or bool(words))

    def _filter(self, _text: str) -> None:
        self._apply_filter()
        visible = self._visible_rows()
        if visible and self._current not in visible:
            self._set_current(visible[0])

    def _update_times(self) -> None:
        for row in self._rows.values():
            row.update_texts()

    def _set_current(self, row: _RecentRow) -> None:
        if row is not self._current:
            if self._current is not None:
                self._current.set_current(False)
            self._current = row
            row.set_current(True)
        if row.hasFocus():
            self._scroll.ensureWidgetVisible(row, 0, 24)

    def _step(self, row: _RecentRow, step: int) -> None:
        rows = self._visible_rows()
        index = rows.index(row) + step
        if 0 <= index < len(rows):
            rows[index].setFocus(Qt.FocusReason.OtherFocusReason)
        elif index < 0 and not self.search_edit.isHidden():
            self.search_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    # Existence -------------------------------------------------------------------------------------------------------
    def _check(self, paths: list[Path]) -> None:
        """Look up the paths in a worker thread."""
        if self._worker is not None:
            self._worker.quit()
            self._worker = None
        if paths:
            self._worker = create_worker(
                _check_paths, paths, _start_thread=True, _connect={"yielded": self._on_checked}
            )

    def _on_checked(self, result: tuple[Path, bool, bool]) -> None:
        path, exists, is_dir = result
        row = self._rows.get(path)
        if row is not None:
            row.set_exists(exists, is_dir)

    # Actions ---------------------------------------------------------------------------------------------------------
    def _open(self, row: _RecentRow) -> None:
        if not row.missing:
            self.evt_open.emit(row.entry.path)

    def _toggle_pin(self, row: _RecentRow) -> None:
        change = self._store.unpin if row.entry.pinned else self._store.pin
        self._finish(change(row.entry.path))

    def _remove(self, row: _RecentRow) -> None:
        self._finish(self._store.remove(row.entry.path))

    def _finish(self, changed: bool) -> None:
        self._sync()
        if changed:
            self.evt_changed.emit()

    def _locate(self, row: _RecentRow, folder: bool) -> None:
        old = row.entry.path
        title = f"Locate '{old.name}'"
        if folder:
            new = hp.get_directory(self, title, str(old.parent))
        else:
            new = hp.open_filename(self, title, str(old.parent))
        if new:
            self._finish(self._store.relocate(old, new))
            self._check(list(self._rows))

    def _show_in_folder(self, row: _RecentRow) -> None:
        folder = row.entry.path.parent
        try:
            open_directory_universal(folder)
        except (OSError, RuntimeError) as exc:
            logger.warning(f"Could not open '{folder}': {exc}")
            hp.toast(self, "Could not open the folder", str(folder), icon="error")

    def _add_locate_items(self, menu: QMenu, row: _RecentRow) -> None:
        # nothing on disk tells whether the missing path was a file or a folder, and some data folders have a suffix
        hp.make_menu_item(menu, "Locate file...", menu=menu, func=lambda: self._locate(row, folder=False))
        hp.make_menu_item(menu, "Locate folder...", menu=menu, func=lambda: self._locate(row, folder=True))

    def _make_menu(self, row: _RecentRow) -> QMenu:
        """Return the context menu of `row`."""
        menu = hp.make_menu(self)
        path = row.entry.path
        if row.missing:
            self._add_locate_items(menu, row)
        else:
            hp.make_menu_item(menu, "Open", menu=menu, func=lambda: self._open(row))
        menu.addSeparator()
        text = "Unpin" if row.entry.pinned else "Pin to the top"
        hp.make_menu_item(menu, text, menu=menu, func=lambda: self._toggle_pin(row))
        if not row.missing:
            hp.make_menu_item(menu, _SHOW_IN_FOLDER, menu=menu, func=lambda: self._show_in_folder(row))
        hp.make_menu_item(menu, "Copy path", menu=menu, func=lambda: hp.copy_text_to_clipboard(str(path)))
        menu.addSeparator()
        hp.make_menu_item(menu, "Remove from list", menu=menu, func=lambda: self._remove(row))
        return menu

    def _show_menu(self, row: _RecentRow, position: QPoint) -> None:
        self._set_current(row)
        hp.delete_menu_on_hide(self._make_menu(row)).popup(position)

    def _show_locate_menu(self, row: _RecentRow) -> None:
        menu = hp.make_menu(self)
        self._add_locate_items(menu, row)
        button = row.locate_btn
        hp.delete_menu_on_hide(menu).popup(button.mapToGlobal(button.rect().bottomLeft()))

    # Events ----------------------------------------------------------------------------------------------------------
    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Move from the search box to the rows with Down, open the first match with Enter, clear with Escape."""
        if watched is self.search_edit and event.type() == QEvent.Type.KeyPress:
            key, rows = event.key(), self._visible_rows()
            if key == Qt.Key.Key_Down and rows:
                rows[0].setFocus(Qt.FocusReason.OtherFocusReason)
                return True
            if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and rows and self.search_edit.text().strip():
                self._open(rows[0])
                return True
            if key == Qt.Key.Key_Escape and self.search_edit.text():
                self.search_edit.clear()
                return True
        return super().eventFilter(watched, event)

    def showEvent(self, event: QShowEvent) -> None:
        """Pick up changes made while the list was hidden, also by other processes."""
        super().showEvent(event)
        self.refresh()
        self._timer.start()

    def hideEvent(self, event: QHideEvent) -> None:
        """Stop updating the times."""
        self._timer.stop()
        super().hideEvent(event)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(520, 400)
        store = RecentPaths()
        store.add(Path.home(), label="Home")
        store.pin(Path.home())
        store.add(Path.home() / "missing.csv")
        store.add(__file__)
        widget = QtRecentList(frame, store)
        widget.evt_open.connect(print)
        ha.addWidget(widget)
        frame.show()
        sys.exit(app.exec_())

    _main()
