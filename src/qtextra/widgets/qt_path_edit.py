"""Line edit to choose a file or a folder, with validation."""

from __future__ import annotations

import fnmatch
import os
import re
import typing as ty
from collections.abc import Sequence
from html import escape
from pathlib import Path

from koyo.typing import PathLike
from qtpy.QtCore import QEvent, QObject, Qt, QTimer, QUrl, Signal
from qtpy.QtGui import QDragEnterEvent, QDragLeaveEvent, QDragMoveEvent, QDropEvent
from qtpy.QtWidgets import QFrame, QLineEdit, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.utils.recent import RecentPaths

__all__ = ("QtPathEdit",)

PathMode = ty.Literal["open_file", "save_file", "directory"]
PathStatus = ty.Literal["empty", "valid", "warning", "error"]

_STATUS_ICONS = {
    "valid": ("fa5s.check", "success"),
    "warning": ("fa5s.exclamation-triangle", "warning"),
    "error": ("fa5s.times-circle", "error"),
}


def _patterns_from_filter(file_filter: str) -> list[str]:
    """Return the name patterns of a Qt file filter, or an empty list when it accepts every file."""
    groups = re.findall(r"\(([^()]*)\)", file_filter) or file_filter.split(";;")
    patterns = " ".join(groups).replace(";", " ").split()
    return [] if {"*", "*.*"} & set(patterns) else patterns


def _join_words(words: Sequence[str]) -> str:
    """Return the words as "a, b or c"."""
    return " or ".join(filter(None, (", ".join(words[:-1]), words[-1])))


def _parse_path(text: str) -> Path | None:
    """Return the path in typed or pasted text.

    Removes quotes, understands ``file://`` addresses, and expands ``~`` and environment variables.
    """
    text = text.strip()
    if len(text) > 1 and text[0] == text[-1] and text[0] in "'\"":
        text = text[1:-1].strip()
    if text.lower().startswith("file:"):
        text = QUrl(text).toLocalFile()
    else:
        text = os.path.expanduser(os.path.expandvars(text))
    return Path(text) if text else None


class QtPathEdit(QWidget):
    """Row to choose a file or a folder by typing, browsing, dropping or picking a recent one.

    The path is checked shortly after the last keystroke, and at once when it is chosen in any other way. The result
    is shown as an icon in the field and a one-line message below it.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    mode : {"open_file", "save_file", "directory"}
        What to choose.
    file_filter : str
        Qt file filter such as ``"Peaklist (*.csv *.json)"``. Names that do not match it are invalid; in directory
        mode it is applied to the name of the folder.
    multiple : bool
        Accept several files. Only for ``mode="open_file"``.
    must_exist : bool
        Whether a missing file or folder is an error. Ignored in ``save_file`` mode.
    recent : RecentPaths | None
        Store of recent paths. Adds a button to pick one of them, and records the valid paths that the user chooses.
    placeholder : str
        Text shown while the field is empty. By default it follows the mode.
    required : bool
        Whether an empty field is invalid.
    start_dir : PathLike | None
        Folder to browse first when there is neither a current nor a recent path.
    show_message : bool
        Whether to reserve a line below the field for the message. Without it, the message is only in the tooltip.
    """

    evt_path_changed = Signal(object)  # first path or None
    evt_valid_changed = Signal(bool)

    VALIDATE_DELAY = 400  # ms after the last keystroke
    REASON_DURATION = 4000  # ms to show why a drop was refused
    MAX_RECENT = 12  # entries in the recent menu
    MAX_NAMES = 20  # paths in the tooltip

    def __init__(
        self,
        parent: QWidget | None = None,
        mode: PathMode = "open_file",
        file_filter: str = "",
        multiple: bool = False,
        must_exist: bool = True,
        recent: RecentPaths | None = None,
        placeholder: str | None = None,
        required: bool = False,
        start_dir: PathLike | None = None,
        show_message: bool = True,
    ) -> None:
        super().__init__(parent)
        if mode not in ("open_file", "save_file", "directory"):
            raise ValueError(f"Unknown mode '{mode}'. Expected 'open_file', 'save_file' or 'directory'.")
        if multiple and mode != "open_file":
            raise ValueError("Several paths are only supported when opening files.")
        self._mode = mode
        self._file_filter = file_filter
        self._patterns = _patterns_from_filter(file_filter)
        self._multiple = multiple
        self._must_exist = must_exist
        self._recent = recent
        self._required = required
        self._start_dir = start_dir
        self._paths: list[Path] = []
        self._edited = False  # typed since the field was last left
        self._pending = False  # typed since the last check
        self._drop_reason = ""
        self._status, self._message = self._check([])

        noun = "folder" if mode == "directory" else "files" if multiple else "file"
        if placeholder is None:
            placeholder = "Save as..." if mode == "save_file" else f"Choose or drop {noun if multiple else f'a {noun}'}"
        self._row = QFrame(self)
        self._row.setObjectName("path_edit_row")
        self.line_edit: QLineEdit = hp.make_line_edit(self._row, placeholder=placeholder)
        self.line_edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.line_edit.setAcceptDrops(False)  # the whole widget takes drops
        self.line_edit.textEdited.connect(self._on_edited)
        self.line_edit.editingFinished.connect(self._on_finished)
        self.line_edit.installEventFilter(self)
        self._clear_action = hp.make_menu_item(
            self.line_edit, "Clear", icon="mdi6.close-circle", tooltip="Clear", func=self._on_clear
        )
        self._status_action = hp.make_menu_item(self.line_edit, "")
        for action in (self._status_action, self._clear_action):
            self.line_edit.addAction(action, QLineEdit.ActionPosition.TrailingPosition)
            action.setVisible(False)  # the line edit only notices changes made after adding the action

        self.recent_btn = hp.make_qta_btn(
            self._row, "mdi6.history", tooltip="Recently used", size_preset="medium", func=self._show_recent_menu
        )
        self.recent_btn.setAccessibleName("Recently used")
        self.recent_btn.setVisible(recent is not None)
        self.browse_btn = hp.make_qta_btn(
            self._row, "mdi6.folder-open-outline", tooltip=f"Browse for a {noun}", size_preset="medium"
        )
        if multiple:
            self.browse_btn.setToolTip("Browse for files")
        self.browse_btn.setAccessibleName("Browse")
        self.browse_btn.clicked.connect(self.browse)
        hp.make_h_layout(
            self.line_edit, self.recent_btn, self.browse_btn, stretch_id=0, spacing=2, margin=0, parent=self._row
        )

        self.message_label = hp.make_eliding_label(
            self, "", object_name="path_edit_message", elide=Qt.TextElideMode.ElideRight
        )
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.message_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.message_label.setVisible(show_message)
        # the gap below the message ties it to its own field when several are stacked
        margin = (0, 0, 0, 4 if show_message else 0)
        hp.make_v_layout(self._row, self.message_label, spacing=1, margin=margin, parent=self)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFocusProxy(self.line_edit)
        self.setAcceptDrops(True)

        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(self.VALIDATE_DELAY)
        self._validate_timer.timeout.connect(self._flush)
        self._reason_timer = QTimer(self)
        self._reason_timer.setSingleShot(True)
        self._reason_timer.setInterval(self.REASON_DURATION)
        self._reason_timer.timeout.connect(self._show_status)
        THEMES.evt_theme_icon_changed.connect(self._update_status_icon)
        self._show_status()

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def path(self) -> Path | None:
        """Chosen path, or the first one when there are several."""
        return next(iter(self.paths), None)

    @property
    def paths(self) -> list[Path]:
        """All chosen paths. They are not necessarily valid."""
        self._flush()
        return list(self._paths)

    @property
    def status(self) -> PathStatus:
        """Result of the last check: "empty", "valid", "warning" or "error". A warning is still valid."""
        self._flush()
        return self._status

    @property
    def message(self) -> str:
        """Explanation of the status, empty when there is nothing to say."""
        self._flush()
        return self._message

    def is_valid(self) -> bool:
        """Return whether the current path can be used."""
        self._flush()
        return self._is_valid()

    def set_path(self, path: PathLike | None) -> None:
        """Set the path and check it at once. None or an empty text clears the field."""
        self.set_paths([] if path is None or not str(path) else [path])

    def set_paths(self, paths: Sequence[PathLike]) -> None:
        """Set all paths and check them at once.

        Raises
        ------
        ValueError
            If there is more than one path and the widget was not created with ``multiple=True``.
        """
        if len(paths) > 1 and not self._multiple:
            raise ValueError("Only one path can be set.")
        self._commit([Path(os.path.expanduser(path)).absolute() for path in paths], update_text=True)

    def clear(self) -> None:
        """Remove the path."""
        self.set_paths([])

    def validate(self) -> bool:
        """Check the current path again, in case the disk changed, and return whether it is valid."""
        self._flush()
        self._commit(self._paths, update_text=False)
        return self._is_valid()

    def browse(self) -> None:
        """Let the user choose in a file dialog, starting from the current or the most recent folder."""
        self._flush()
        folder = self._browse_dir()
        if self._mode == "directory":
            chosen: ty.Any = hp.get_directory(self, "Choose a folder", folder)
        elif self._mode == "save_file":
            name = self._paths[0].name if self._paths else None
            chosen = hp.get_save_filename(self, "Save as", folder, self._file_filter or "*", base_filename=name)
        else:
            title = "Choose files" if self._multiple else "Choose a file"
            chosen = hp.get_filename(self, title, folder, self._file_filter or "*", multiple=self._multiple)
        if chosen:
            self._choose([Path(path) for path in ([chosen] if isinstance(chosen, str) else chosen)])

    # Validation ------------------------------------------------------------------------------------------------------
    def _is_valid(self) -> bool:
        return not self._required if self._status == "empty" else self._status != "error"

    def _check(self, paths: Sequence[Path]) -> tuple[PathStatus, str]:
        """Return the status and message for `paths`. Reads the disk."""
        if not paths:
            return "empty", "Required" if self._required else ""
        results = [self._check_one(path) for path in paths]
        for wanted in ("error", "warning"):
            for path, (status, message) in zip(paths, results):
                if status == wanted:
                    return status, f"{path.name}: {message}" if len(paths) > 1 else message
        return results[0]

    def _check_one(self, path: Path) -> tuple[PathStatus, str]:
        if not path.is_absolute():
            return "error", "Enter the full path, starting from the drive or root folder."
        is_dir = os.path.isdir(path)
        exists = is_dir or os.path.exists(path)
        if self._mode == "directory" and exists and not is_dir:
            return "error", "This is a file. Choose a folder."
        if self._mode != "directory" and is_dir:
            return "error", "This is a folder. Choose a file."
        if not self._matches_filter(path):
            noun = "folder" if self._mode == "directory" else "file"
            suffixes = _join_words([pattern.removeprefix("*") for pattern in self._patterns])
            return "error", f"Wrong type of {noun}. The name must end in {suffixes}."
        if self._mode == "save_file":
            return self._check_save(path, exists)
        if not exists and self._must_exist:
            return "error", "This folder does not exist." if self._mode == "directory" else "This file does not exist."
        return "valid", "" if exists else "Does not exist yet."

    @staticmethod
    def _check_save(path: Path, exists: bool) -> tuple[PathStatus, str]:
        folder = path.parent
        if not os.path.isdir(folder):
            return "error", f"The folder '{folder.name or folder}' does not exist."
        if exists:
            if not os.access(path, os.W_OK):
                return "error", "This file is read-only. Choose another name."
            return "warning", "File exists and will be replaced."
        if not os.access(folder, os.W_OK):
            return "error", f"You cannot write to the folder '{folder.name or folder}'. Choose another one."
        return "valid", ""

    def _matches_filter(self, path: Path) -> bool:
        name = path.name.casefold()
        return not self._patterns or any(fnmatch.fnmatchcase(name, pattern.casefold()) for pattern in self._patterns)

    def _on_edited(self, _text: str) -> None:
        self._edited = self._pending = True
        self._validate_timer.start()

    def _flush(self) -> None:
        """Check typed text now if that is still to be done."""
        if self._pending:
            path = _parse_path(self.line_edit.text())
            self._commit([path] if path else [], update_text=False)

    def _on_finished(self) -> None:
        """Take over the typed text once the user pressed Enter or left the field."""
        if not self._edited:
            return
        self._flush()
        self._edited = False
        self._show_paths()
        self._remember()

    def _on_clear(self) -> None:
        self.clear()
        self.line_edit.setFocus(Qt.FocusReason.OtherFocusReason)

    def _choose(self, paths: Sequence[Path]) -> None:
        """Use paths that the user picked in one go."""
        self.set_paths(paths)
        self._remember()

    def _remember(self) -> None:
        if self._recent is not None and self._paths and self._is_valid():
            for path in reversed(self._paths):
                self._recent.add(path)

    def _commit(self, paths: list[Path], update_text: bool) -> None:
        """Check and store `paths`, update the display and emit what changed."""
        self._validate_timer.stop()
        self._pending = False
        was_valid = self._is_valid()
        changed = paths != self._paths
        self._paths = paths
        self._status, self._message = self._check(paths)
        if update_text:
            self._edited = False
            self._show_paths()
        self._show_status()
        is_valid = self._is_valid()
        if changed:
            self.evt_path_changed.emit(paths[0] if paths else None)
        if is_valid != was_valid:
            self.evt_valid_changed.emit(is_valid)

    # Display ---------------------------------------------------------------------------------------------------------
    def _show_paths(self) -> None:
        """Write the paths to the field."""
        several = len(self._paths) > 1
        if several:
            self.line_edit.setText(f"{len(self._paths)} files")
        else:
            self.line_edit.setText(str(self._paths[0]) if self._paths else "")
        self.line_edit.setReadOnly(several)
        self.line_edit.setClearButtonEnabled(not several)
        self._clear_action.setVisible(several)

    def _show_status(self) -> None:
        """Show the result of the last check."""
        self._reason_timer.stop()
        self._drop_reason = ""
        self._show_message(self._message)
        self._update_status_icon()
        lines = [str(path) for path in self._paths[: self.MAX_NAMES]]
        if len(self._paths) > self.MAX_NAMES:
            lines.append(f"and {len(self._paths) - self.MAX_NAMES} more")
        if self._message:
            lines.append(self._message)
        self.line_edit.setToolTip(f"<p style='white-space:pre'>{escape(chr(10).join(lines))}</p>" if lines else "")
        self.line_edit.setAccessibleDescription(self._message)

    def _show_message(self, text: str) -> None:
        self.message_label.setText(text)
        self.message_label.setToolTip(escape(text))

    def _update_status_icon(self) -> None:
        icon = _STATUS_ICONS.get(self._status)
        if icon is not None:
            color = THEMES.get_qt_color(icon[1])
            if THEMES.is_dark and self._status == "error":  # the dark red is hard to see on a dark field
                color = color.lighter(130)
            self._status_action.set_qta(icon[0], color=color.name())
            self._status_action.setToolTip(self._message or "This path can be used.")
        self._status_action.setVisible(icon is not None)

    # Browse and recent -----------------------------------------------------------------------------------------------
    def _browse_dir(self) -> str:
        """Return the folder in which to start browsing."""
        candidates = list(self._paths[:1])
        if self._recent is not None:
            entries = self._recent.entries()
            if entries:
                candidates.append(max(entries, key=lambda entry: entry.last_opened).path)
        for path in candidates:
            for folder in (path, path.parent) if self._mode == "directory" else (path.parent,):
                if path.is_absolute() and os.path.isdir(folder):
                    return str(folder)
        return str(self._start_dir) if self._start_dir is not None else ""

    def _show_recent_menu(self) -> None:
        """Show the recent paths that match the file filter."""
        menu = hp.make_menu(self)
        entries = self._recent.entries() if self._recent is not None else []
        entries = [entry for entry in entries if self._matches_filter(entry.path)][: self.MAX_RECENT]
        for entry in entries:
            text = f"{entry.name}  ({self.fontMetrics().elidedText(str(entry.path.parent), Qt.TextElideMode.ElideMiddle, 320)})"
            hp.make_menu_item(
                menu, text.replace("&", "&&"), menu=menu, func=lambda _=None, path=entry.path: self._choose([path])
            )
        if not entries:
            hp.make_menu_item(menu, "Nothing used recently", menu=menu, disabled=True)
        hp.delete_menu_on_hide(menu).popup(self.recent_btn.mapToGlobal(self.recent_btn.rect().bottomLeft()))

    # Drag and drop ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _dropped_paths(event: QDropEvent) -> list[Path]:
        return [Path(url.toLocalFile()) for url in event.mimeData().urls() if url.isLocalFile()]

    def _refusal(self, paths: Sequence[Path]) -> str:
        """Return why the dropped paths cannot be used, or an empty text."""
        if not paths:
            return "Only files and folders from this computer can be dropped here."
        if len(paths) > 1 and not self._multiple:
            return f"Drop one {'folder' if self._mode == 'directory' else 'file'} only."
        status, message = self._check(paths)
        return message if status == "error" else ""

    def _set_drop_state(self, state: ty.Literal["", "accept", "refuse"]) -> None:
        hp.update_property(self._row, "drop", state)
        hp.update_property(self.line_edit, "drop", state)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Highlight the row, or say why the items cannot be dropped."""
        if not event.mimeData().hasUrls():
            event.ignore()
            return
        self._drop_reason = self._refusal(self._dropped_paths(event))
        self._set_drop_state("refuse" if self._drop_reason else "accept")
        if self._drop_reason:
            self._reason_timer.stop()
            self._show_message(self._drop_reason)
        # Qt sends no leave event after a refused enter, so refuse in dragMoveEvent instead
        event.acceptProposedAction()

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        """Refuse items that cannot be used."""
        if self._drop_reason:
            event.ignore()
        else:
            event.acceptProposedAction()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        """Remove the highlight."""
        self._set_drop_state("")
        if self._drop_reason:
            self._reason_timer.start()
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        """Use the dropped paths, or say why they are refused."""
        self._set_drop_state("")
        paths = self._dropped_paths(event)
        reason = self._refusal(paths)
        if reason:
            self._show_message(reason)
            self._reason_timer.start()
            event.ignore()
            return
        event.acceptProposedAction()
        self._choose(paths)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Let Delete and Backspace clear the summary of several files."""
        if (
            watched is self.line_edit
            and event.type() == QEvent.Type.KeyPress
            and self.line_edit.isReadOnly()
            and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
        ):
            self._on_clear()
            return True
        return super().eventFilter(watched, event)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(520, 100)
        widget = QtPathEdit(frame, file_filter="Peaklist (*.csv *.json)", recent=RecentPaths(), required=True)
        widget.evt_path_changed.connect(print)
        widget.evt_valid_changed.connect(print)
        ha.addWidget(widget)
        frame.show()
        sys.exit(app.exec_())

    _main()
