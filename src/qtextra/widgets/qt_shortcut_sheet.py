"""A searchable overview of a window's keyboard shortcuts."""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from qtpy.QtCore import QEvent, QObject, QPoint, Qt
from qtpy.QtGui import (  # type: ignore[attr-defined]
    QAction,
    QKeyEvent,
    QKeySequence,
    QShortcut,
    QShowEvent,
)
from qtpy.QtWidgets import (
    QFrame,
    QMainWindow,
    QMenu,
    QMenuBar,
    QScrollArea,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

import qtextra.helpers as hp
from qtextra.assets import STYLE_PATH
from qtextra.config import THEMES
from qtextra.widgets.qt_command_palette import _action_text, _menu_for_action

__all__ = ("QtShortcutSheet", "ShortcutSheetController")

_DEFAULT_SHORTCUT = "F1"
_GENERAL = "General"
_MAC_MODIFIERS = "\u2303\u2325\u21e7\u2318"
_MAX_WIDTH = 960
_TWO_COLUMNS = 560
_THREE_COLUMNS = 900
_PLAIN = Qt.TextFormat.PlainText

_Manual = dict[str, list[tuple[str, str]]]


@dataclass(frozen=True)
class _Entry:
    description: str
    # alternatives -> chords -> key caps
    keys: tuple[tuple[tuple[str, ...], ...], ...]
    portable: tuple[str, ...]
    enabled: bool = True

    def matches(self, group: str, words: list[str]) -> bool:
        caps = ("+".join(cap for chord in alternative for cap in chord) for alternative in self.keys)
        text = " ".join((group, self.description, *self.portable, *caps)).casefold()
        return all(word in text for word in words)


def _split_keys(chord: str) -> tuple[str, ...]:
    """Split a single chord in native or portable notation into its keys."""
    caps = []
    while len(chord) > 1 and chord[0] in _MAC_MODIFIERS:
        caps.append(chord[0])
        chord = chord[1:]
    # a "+" separates keys unless it is the key itself
    return (*caps, *re.split(r"(?<=.)\+(?=.)", chord))


def _clean(text: str) -> str:
    return _action_text(text).rstrip(".\u2026 ")


def _action_entry(description: str, sequences: Iterable[QKeySequence], enabled: bool) -> _Entry:
    keys, portable = [], []
    for sequence in sequences:
        if sequence.isEmpty():
            continue
        chords = (QKeySequence(sequence[index]) for index in range(sequence.count()))
        keys.append(tuple(_split_keys(c.toString(QKeySequence.SequenceFormat.NativeText)) for c in chords))
        portable.append(sequence.toString(QKeySequence.SequenceFormat.PortableText))
    return _Entry(description, tuple(keys), tuple(portable), enabled)


def _walk_menu(menu: QMenu, enabled: bool, visible: bool) -> Iterator[tuple[QAction, bool, bool]]:
    """Yield (action, enabled, visible) for every action below a menu, hidden and disabled ones included."""
    for action in menu.actions():
        if action.isSeparator():
            continue
        is_enabled = enabled and action.isEnabled()
        is_visible = visible and action.isVisible()
        submenu = _menu_for_action(action)
        if submenu is None:
            yield action, is_enabled, is_visible
        else:
            yield from _walk_menu(submenu, is_enabled, is_visible)


def _belongs_to(obj: QObject, window: QWidget, exclude: QWidget | None) -> bool:
    """Whether an object's shortcut is part of this window rather than of a child window or the sheet."""
    widget: QObject | None = obj
    while widget is not None and widget is not window:
        if widget is exclude:
            return False
        if isinstance(widget, QWidget) and widget.isWindow() and not isinstance(widget, QMenu):
            return False
        widget = widget.parent()
    return True


def _collect(window: QWidget, manual: _Manual, exclude: QWidget | None = None) -> list[tuple[str, list[_Entry]]]:
    """Collect the shortcuts of a window, grouped and in display order."""
    groups: dict[str, list[_Entry]] = {}
    seen: set[QAction] = set()

    def _add(group: str, action: QAction, enabled: bool, visible: bool) -> None:
        if action in seen:
            return
        seen.add(action)
        description = _clean(action.text()) or _clean(action.toolTip())
        if not visible or not description:
            return
        entry = _action_entry(description, action.shortcuts(), enabled)
        if entry.keys:
            groups.setdefault(group, []).append(entry)

    menu_bar = window.menuWidget() if isinstance(window, QMainWindow) else window.findChild(QMenuBar)
    if isinstance(menu_bar, QMenuBar):
        for top in menu_bar.actions():
            menu = _menu_for_action(top)
            if menu is None:
                _add(_GENERAL, top, top.isEnabled(), top.isVisible())
                continue
            title = _clean(top.text()) or _GENERAL
            for action, enabled, visible in _walk_menu(menu, top.isEnabled(), top.isVisible()):
                _add(title, action, enabled, visible)

    for toolbar in window.findChildren(QToolBar):
        if not _belongs_to(toolbar, window, exclude):
            continue
        for action in toolbar.actions():
            _add(_clean(toolbar.windowTitle()) or _GENERAL, action, action.isEnabled(), action.isVisible())

    for action in (*window.actions(), *window.findChildren(QAction)):
        if _belongs_to(action, window, exclude):
            _add(_GENERAL, action, action.isEnabled(), action.isVisible())

    for shortcut in window.findChildren(QShortcut):
        description = _clean(shortcut.whatsThis())
        if description and _belongs_to(shortcut, window, exclude):
            entry = _action_entry(description, shortcut.keys(), shortcut.isEnabled())
            if entry.keys:
                groups.setdefault(_GENERAL, []).append(entry)

    for group, items in manual.items():
        groups.setdefault(group, []).extend(
            _Entry(description, ((_split_keys(keys),),), (keys,)) for keys, description in items
        )
    return list(groups.items())


def _to_markdown(groups: list[tuple[str, list[_Entry]]]) -> str:
    def _code(text: str) -> str:
        fence = "``" if "`" in text else "`"
        pad = " " if "`" in text else ""
        return f"{fence}{pad}{text}{pad}{fence}".replace("|", "\\|")

    sections = []
    for group, entries in groups:
        lines = [f"## {group}", "", "| Shortcut | Action |", "| --- | --- |"]
        for entry in entries:
            keys = " or ".join(_code(text) for text in entry.portable)
            description = entry.description.replace("|", "\\|")
            lines.append(f"| {keys} | {description} |")
        sections.append("\n".join(lines))
    return "\n\n".join(sections) + "\n" if sections else ""


class ShortcutSheetController(QObject):
    """Window-owned shortcut and manual entries for a lazily created :class:`QtShortcutSheet`."""

    def __init__(self, window: QWidget, shortcut: str | QKeySequence | None = _DEFAULT_SHORTCUT) -> None:
        super().__init__(window)
        self._window = window
        self._manual: _Manual = {}
        self._sheet: QtShortcutSheet | None = None
        self._sequence: QKeySequence | None = None
        if shortcut is not None:
            self._sequence = QKeySequence(shortcut)
            binding = QShortcut(self._sequence, window)
            binding.setWhatsThis("Show keyboard shortcuts")
            binding.setContext(Qt.ShortcutContext.WindowShortcut)
            binding.setAutoRepeat(False)
            binding.activated.connect(self.show_sheet)

    def add_entries(self, group: str, entries: Iterable[tuple[str, str]]) -> None:
        """Add `(keys, description)` pairs for things without an action, e.g. mouse gestures."""
        self._manual.setdefault(group, []).extend(entries)
        if self._sheet is not None and self._sheet.isVisible():
            self._sheet.show_sheet()

    def show_sheet(self) -> None:
        """Create the sheet on demand and show it."""
        if self._sheet is None:
            self._sheet = QtShortcutSheet(self._window)
            self._sheet._manual = self._manual
            self._sheet._toggle_sequence = self._sequence
        self._sheet.show_sheet()

    def as_markdown(self) -> str:
        """Return the shortcuts as markdown tables, without creating the sheet."""
        return _to_markdown(_collect(self._window, self._manual, self._sheet))


class QtShortcutSheet(QWidget):
    """A popup listing the keyboard shortcuts of a window, read from the window each time it is shown.

    Menu actions are grouped by their top-level menu, toolbar actions by the toolbar title and everything
    else under "General". A ``QShortcut`` is listed when it has ``whatsThis()`` text.

    Parameters
    ----------
    window : QWidget
        Window whose shortcuts are listed and over which the sheet is shown.
    """

    def __init__(self, window: QWidget) -> None:
        super().__init__(window, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self._window = window
        self._manual: _Manual = {}
        self._groups: list[tuple[str, list[_Entry]]] = []
        self._toggle_sequence: QKeySequence | None = None
        self._n_columns = 2

        self.setObjectName("shortcut_sheet")
        self.setAccessibleName("Keyboard shortcuts")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        panel = QFrame(self)
        panel.setObjectName("shortcut_sheet_panel")
        hp.make_v_layout(panel, margin=0, parent=self)

        self._title = hp.make_label(panel, "Keyboard shortcuts", object_name="shortcut_sheet_title")
        hint = hp.make_label(panel, "Esc to close", object_name="shortcut_sheet_hint")
        self._search = hp.make_line_edit(panel, placeholder="Search shortcuts...", object_name="shortcut_sheet_search")
        self._search.setAccessibleName("Search shortcuts")
        self._search.installEventFilter(self)
        self._search.textChanged.connect(self._show_matches)

        self._scroll = QScrollArea(panel)
        self._scroll.setObjectName("shortcut_sheet_scroll")
        self._scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        header = hp.make_h_layout(self._title, hint, stretch_id=0, margin=(4, 0, 4, 0))
        hp.make_v_layout(header, self._search, self._scroll, margin=12, spacing=8, parent=panel)

        self._stylesheet_template = (STYLE_PATH / "04_shortcut_sheet.qss").read_text(encoding="utf-8")
        THEMES.evt_theme_changed.connect(self._apply_theme)
        self._apply_theme()

    @classmethod
    def install(
        cls, window: QWidget, shortcut: str | QKeySequence | None = _DEFAULT_SHORTCUT
    ) -> ShortcutSheetController:
        """Register a window shortcut (e.g. "F1" or "?") and return a controller without creating the sheet."""
        return ShortcutSheetController(window, shortcut)

    def add_entries(self, group: str, entries: Iterable[tuple[str, str]]) -> None:
        """Add `(keys, description)` pairs for things without an action, e.g. mouse gestures."""
        self._manual.setdefault(group, []).extend(entries)
        if self.isVisible():
            self.show_sheet()

    def as_markdown(self) -> str:
        """Return the shortcuts as markdown tables, one per group."""
        return _to_markdown(_collect(self._window, self._manual, self))

    def show_sheet(self) -> None:
        """Read the shortcuts again and show the sheet over the window."""
        self._groups = _collect(self._window, self._manual, self)
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._resize_to_window()
        self.show()
        self._search.setFocus(Qt.FocusReason.PopupFocusReason)

    def showEvent(self, event: QShowEvent | None) -> None:
        """Keep the keyboard in the search field."""
        super().showEvent(event)
        self._search.setFocus(Qt.FocusReason.PopupFocusReason)

    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        """Close on Escape or the opening shortcut and scroll with the arrow keys."""
        if watched is self._search and isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
            key = event.key()
            if key == Qt.Key.Key_Escape or self._is_toggle(event):
                self.hide()
                return True
            bar = self._scroll.verticalScrollBar()
            steps = {
                Qt.Key.Key_Up: -40,
                Qt.Key.Key_Down: 40,
                Qt.Key.Key_PageUp: -bar.pageStep(),
                Qt.Key.Key_PageDown: bar.pageStep(),
            }
            if key in steps:
                bar.setValue(bar.value() + steps[key])
                return True
        return super().eventFilter(watched, event)

    def _is_toggle(self, event: QKeyEvent) -> bool:
        if self._toggle_sequence is None or self._toggle_sequence.isEmpty():
            return False
        combination = self._toggle_sequence[0]
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        printable = event.text().isprintable() and bool(event.text())
        if printable:
            # typing e.g. "?" into a query must not close the sheet
            if self._search.text():
                return False
            if not event.text().isalpha():
                modifiers &= ~Qt.KeyboardModifier.ShiftModifier
        return event.key() == combination.key() and modifiers == combination.keyboardModifiers()

    def _apply_theme(self) -> None:
        from qtextra.utils.template import template

        self.setStyleSheet(template(self._stylesheet_template, **THEMES.active.to_dict()))  # type: ignore[no-untyped-call]

    def _resize_to_window(self) -> None:
        window = self._window.window()
        screen = window.screen()
        available = screen.availableGeometry() if screen is not None else window.frameGeometry()
        width = min(_MAX_WIDTH, max(320, window.width() - 48), available.width())
        self._n_columns = 1 if width < _TWO_COLUMNS else 2 if width < _THREE_COLUMNS else 3
        self.setFixedWidth(width)
        self._show_matches("")

        # size once per opening, so that the sheet does not jump while searching
        content = self._scroll.widget()
        content_width = width - 26  # panel margins and border
        content.ensurePolished()
        layout = content.layout()
        content_height = (
            layout.totalHeightForWidth(content_width) if layout.hasHeightForWidth() else content.sizeHint().height()
        )
        # title, search box, two 8px gaps and 12px margins with a 1px border
        chrome = self._title.sizeHint().height() + self._search.sizeHint().height() + 2 * 8 + 2 * 13
        max_height = min(max(240, window.height() - 48), available.height()) - chrome
        scroll_height = max(80, min(content_height, max_height))
        self._scroll.setFixedHeight(scroll_height)
        self.setFixedHeight(chrome + scroll_height)

        centre = window.mapToGlobal(window.rect().center())
        position = centre - QPoint(self.width() // 2, self.height() // 2)
        x = max(available.left(), min(position.x(), available.right() - self.width() + 1))
        y = max(available.top(), min(position.y(), available.bottom() - self.height() + 1))
        self.move(x, y)

    def _show_matches(self, text: str) -> None:
        words = text.casefold().split()
        groups = [
            (group, matched)
            for group, entries in self._groups
            if (matched := [entry for entry in entries if entry.matches(group, words)])
        ]
        content = QWidget()
        content.setObjectName("shortcut_sheet_content")
        if groups:
            self._fill_columns(content, groups)
        else:
            empty = hp.make_label(
                content, "No matches", alignment=Qt.AlignmentFlag.AlignCenter, object_name="shortcut_sheet_empty"
            )
            hp.make_v_layout(empty, parent=content)
        self._scroll.setWidget(content)  # deletes the previous content

    def _fill_columns(self, content: QWidget, groups: list[tuple[str, list[_Entry]]]) -> None:
        layout = hp.make_h_layout(margin=(0, 0, 8, 0), spacing=28, parent=content)
        columns: list[QVBoxLayout] = []
        for _ in range(self._n_columns):
            column = hp.make_v_layout(margin=0, spacing=14)
            layout.addLayout(column, 1)
            columns.append(column)
        heights = [0] * len(columns)
        for group, entries in groups:
            shortest = heights.index(min(heights))
            heights[shortest] += 2 + sum(max(1, len(entry.keys)) for entry in entries)
            columns[shortest].addWidget(self._make_group(content, group, entries))
        for column in columns:
            column.addStretch(1)

    def _make_group(self, parent: QWidget, group: str, entries: list[_Entry]) -> QWidget:
        block = QWidget(parent)
        layout = hp.make_v_layout(margin=0, spacing=2, parent=block)
        layout.addWidget(hp.make_label(block, group, object_name="shortcut_sheet_group"))
        for entry in entries:
            layout.addWidget(self._make_row(block, entry))
        return block

    def _make_row(self, parent: QWidget, entry: _Entry) -> QWidget:
        row = QWidget(parent)
        row.setObjectName("shortcut_sheet_row")
        spoken = " or ".join(entry.portable)
        state = "" if entry.enabled else " (not available now)"
        row.setAccessibleName(f"{entry.description}: {spoken}{state}")
        if not entry.enabled:
            row.setToolTip("Not available now.")

        description = hp.make_label(
            row, entry.description, wrap=True, object_name="shortcut_sheet_description", text_format=_PLAIN
        )
        keys = hp.make_v_layout(margin=0, spacing=2)
        for alternative in entry.keys:
            line = hp.make_h_layout(margin=0, spacing=3)
            line.addStretch(1)
            for index, chord in enumerate(alternative):
                if index:
                    line.addWidget(hp.make_label(row, "then", object_name="shortcut_sheet_then"))
                for cap in chord:
                    label = hp.make_label(
                        row,
                        cap,
                        alignment=Qt.AlignmentFlag.AlignCenter,
                        object_name="shortcut_sheet_key",
                        text_format=_PLAIN,
                    )
                    line.addWidget(label)
            keys.addLayout(line)
        layout = hp.make_h_layout(margin=(0, 1, 0, 1), spacing=10, parent=row)
        layout.addWidget(description, 1)
        layout.addLayout(keys)
        for widget in (description, *row.findChildren(QWidget)):
            widget.setEnabled(entry.enabled)
        return row
