"""Bar to label items one by one from the keyboard."""

from __future__ import annotations

import typing as ty
from collections.abc import Hashable, Iterable, Mapping, Sequence
from typing import NamedTuple

from qtpy.compat import isalive
from qtpy.QtCore import QRectF, Qt, Signal
from qtpy.QtGui import QColor, QKeySequence, QPainter, QPainterPath, QPaintEvent, QShortcut
from qtpy.QtWidgets import (
    QAbstractButton,
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFrame,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QTextEdit,
    QWidget,
)

import qtextra.helpers as hp
from qtextra.config import THEMES

__all__ = ("QtReviewBar", "ReviewItem", "ReviewLabel")

# theme colours of the labels that do not set their own
_DEFAULT_COLORS = ("success", "progress", "error", "info", "warning", "secondary")
_ACTION_KEYS = {
    "Accept": ("Return", "Enter", "A"),
    "Previous": ("Left", "K"),
    "Next": ("Right", "J"),
    "Clear": ("Backspace",),
    "Undo": ("Ctrl+Z",),
}


class ReviewLabel(NamedTuple):
    """One label that an item can get.

    Parameters
    ----------
    value : Hashable
        Value that is stored and emitted, e.g. ``"good"``.
    text : str
        Name on the button.
    key : str
        Shortcut key, e.g. ``"G"`` or ``"1"``.
    color : str or None
        Colour, or the name of a theme colour such as ``"success"``. Taken from the theme by default.
    icon : str or None
        Icon name. A dot in the colour of the label by default.
    """

    value: Hashable
    text: str
    key: str
    color: str | None = None
    icon: str | None = None


class ReviewItem(NamedTuple):
    """One item to review.

    Parameters
    ----------
    item : Hashable
        Identifier that is emitted and used as the key of the labels.
    text : str
        Text to show. Defaults to the identifier.
    suggestion : Hashable or None
        Value of the suggested label.
    reason : str
        Short explanation of the suggestion.
    """

    item: Hashable
    text: str = ""
    suggestion: Hashable | None = None
    reason: str = ""


def _in_sentence(text: str) -> str:
    """Return a label name without its capital, unless it holds others, e.g. an abbreviation."""
    return text.lower() if text[1:].islower() else text


def _is_typing(widget: QWidget | None) -> bool:
    """Return whether key presses in ``widget`` enter text or a number."""
    if isinstance(widget, (QLineEdit, QTextEdit, QPlainTextEdit)):
        return not widget.isReadOnly()
    if isinstance(widget, QComboBox):
        return widget.isEditable()
    return isinstance(widget, QAbstractSpinBox)


class _ReviewProgress(QWidget):
    """Thin bar with one segment per label, as wide as the share of the items with that label."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self._segments: list[tuple[str, int]] = []
        self._total = 0
        self.setFixedHeight(8)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Review progress")

    def set_segments(self, segments: list[tuple[str, int]], total: int) -> None:
        """Set the colour and count of each label and the number of items."""
        self._segments = segments
        self._total = total
        self.update()

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Paint the segments on a neutral track."""
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        path = QPainterPath()
        path.addRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.setClipPath(path)
        painter.fillRect(rect, THEMES.get_qt_color("foreground"))
        left = 0.0
        for color, count in self._segments:
            width = rect.width() * count / self._total if self._total else 0.0
            if width > 0:
                gap = 1.0 if width > 3 else 0.0
                painter.fillRect(QRectF(left, 0, width - gap, rect.height()), QColor(color))
            left += width


class QtReviewBar(QFrame):
    """Label items one by one with buttons or keys.

    The bar keeps the position in the list, the labels and the history; the owner shows the item that
    ``evt_item_changed`` gives. Besides the key of each label: Enter or A accepts the suggestion, Left or K goes to the
    previous item, Right or J to the next one, Backspace clears the label and Ctrl+Z undoes the last change. The keys
    work while the focus is inside the bar, or inside the widget given to :meth:`set_shortcut_scope`, and never while
    the user types in a text field or a spin box.

    Parameters
    ----------
    parent : QWidget or None
        Parent widget.
    labels : Sequence[ReviewLabel]
        Labels to choose from. Raises ``ValueError`` when two of them share a value or a key, or when a key is one of
        the keys above.
    items : Iterable[ReviewItem or Hashable] or None
        Items to review, see :meth:`set_items`.
    auto_advance : bool
        Whether to go to the next item after an item gets a label. The user can change it.
    skip_reviewed : bool
        Whether to step over items that already have a label, until every item has one. The user can change it.
    compact : bool
        Wrap the controls over several rows instead of asking for enough width, for narrow panels.
    """

    #: Another item is current; its identifier, or None when there are no items.
    evt_item_changed = Signal(object)
    #: The label of an item changed: its identifier and the new label, or None when it was cleared.
    evt_labelled = Signal(object, object)
    #: The last item without a label got one.
    evt_finished = Signal()

    def __init__(
        self,
        parent: QWidget | None,
        labels: Sequence[ReviewLabel],
        items: Iterable[ReviewItem | Hashable] | None = None,
        auto_advance: bool = True,
        skip_reviewed: bool = False,
        compact: bool = False,
    ) -> None:
        super().__init__(parent)
        _check_labels(labels)
        self._label_info = {label.value: label for label in labels}
        self._items: list[ReviewItem] = []
        self._positions: dict[Hashable, int] = {}
        self._labels: dict[Hashable, Hashable] = {}
        self._counts: dict[Hashable, int] = dict.fromkeys(self._label_info, 0)
        self._history: list[tuple[int, Hashable | None]] = []
        self._index = -1
        self._shortcuts: list[QShortcut] = []

        # Clicking a button does not focus it on macOS; the focus then falls through to the bar and the keys work.
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._make_controls(auto_advance, skip_reviewed)
        self._make_layout(compact)
        self._apply_theme()
        self.set_shortcut_scope(self)
        QApplication.instance().focusChanged.connect(self._on_focus_changed)
        THEMES.evt_theme_changed.connect(self._apply_theme)
        self.set_items(items or ())

    # Public API ------------------------------------------------------------------------------------------------------
    def set_items(self, items: Iterable[ReviewItem | Hashable]) -> None:
        """Replace the items, drop all labels and go to the first item.

        Give plain identifiers, or :class:`ReviewItem` to add a text and a suggestion. Identifiers must differ.
        """
        new = [item if isinstance(item, ReviewItem) else ReviewItem(item) for item in items]
        positions = {item.item: index for index, item in enumerate(new)}
        if len(positions) != len(new):
            raise ValueError("Items to review must have different identifiers.")
        for item in new:
            if item.suggestion is not None:
                self._check_label(item.suggestion)
        previous = self.current_item
        self._items, self._positions = new, positions
        self._index = 0 if new else -1
        self.set_labels({})
        if self.current_item != previous:
            self.evt_item_changed.emit(self.current_item)

    def labels(self) -> dict[ty.Any, ty.Any]:
        """Return ``{item: label}`` for the reviewed items, in the order of the items."""
        return {item.item: self._labels[item.item] for item in self._items if item.item in self._labels}

    def set_labels(self, labels: Mapping[ty.Any, ty.Any]) -> None:
        """Replace all labels, e.g. with saved ones, without emitting signals. This also clears the undo history.

        Labels of items that are not in the list are ignored.
        """
        for label in set(labels.values()):
            self._check_label(label)
        self._labels = {item: label for item, label in labels.items() if item in self._positions}
        self._counts = dict.fromkeys(self._label_info, 0)
        for label in self._labels.values():
            self._counts[label] += 1
        self._history.clear()
        self._refresh()

    def counts(self) -> dict[ty.Any, int]:
        """Return the number of items with each label."""
        return dict(self._counts)

    @property
    def current_item(self) -> ty.Any:
        """Identifier of the current item, or None when there are no items."""
        return self._items[self._index].item if self._index >= 0 else None

    def go_to(self, item: Hashable) -> None:
        """Make an item current. Raises ``KeyError`` when it is not in the list."""
        self._move(self._positions[item])

    def go_to_unreviewed(self) -> bool:
        """Go to the first item without a label. Returns False when every item has one."""
        for index, item in enumerate(self._items):
            if item.item not in self._labels:
                self._move(index)
                return True
        return False

    def next_item(self) -> None:
        """Go to the next item, or to the next one without a label when reviewed items are skipped."""
        self._step(1)

    def previous_item(self) -> None:
        """Go to the previous item, or to the previous one without a label when reviewed items are skipped."""
        self._step(-1)

    def set_label(self, label: Hashable | None) -> None:
        """Label the current item as if its button was clicked, or clear the label with None."""
        if label is not None:
            self._check_label(label)
        if self._index < 0:
            return
        items, index = self._items, self._index
        previous = self._labels.get(items[index].item)
        if label != previous:
            self._history.append((index, previous))
            self._store_label(index, label)
        self._refresh()
        finished = label != previous and len(self._labels) == len(items)
        # A slot may have replaced the items or moved on already.
        moved = self._items is not items or self._index != index
        if label is not None and self.auto_advance_check.isChecked() and not finished and not moved:
            self._step(1)

    def accept_suggestion(self) -> None:
        """Label the current item with its suggestion, if it has one."""
        if self._index >= 0 and self._items[self._index].suggestion is not None:
            self.set_label(self._items[self._index].suggestion)

    def undo(self) -> None:
        """Take back the last label change and return to that item."""
        if self._history:
            index, label = self._history.pop()
            self._move(index)
            self._store_label(index, label)
            self._refresh()

    def set_shortcut_scope(self, widget: QWidget) -> None:
        """Make the keys work while the focus is anywhere inside ``widget``, e.g. the window with the image."""
        for shortcut in self._live_shortcuts():
            shortcut.setEnabled(False)
            shortcut.deleteLater()
        self._shortcuts = []
        for button, keys in self._button_keys():
            for key in keys:
                shortcut = QShortcut(QKeySequence(key), widget)
                shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.setAutoRepeat(button in (self.previous_btn, self.next_btn))
                shortcut.activated.connect(button.click)
                self.destroyed.connect(shortcut.deleteLater)
                self._shortcuts.append(shortcut)
        self._on_focus_changed(None, QApplication.focusWidget())

    # Internals -------------------------------------------------------------------------------------------------------
    def _make_controls(self, auto_advance: bool, skip_reviewed: bool) -> None:
        self.item_label = hp.make_eliding_label(self, "", bold=True, object_name="review_item")
        self.item_label.setTextFormat(Qt.TextFormat.PlainText)
        self.progress_label = hp.make_eliding_label(self, "", elide=Qt.TextElideMode.ElideRight)
        self.progress = _ReviewProgress(self)
        self.suggestion_label = hp.make_eliding_label(self, "", elide=Qt.TextElideMode.ElideRight)
        self.suggestion_label.setTextFormat(Qt.TextFormat.PlainText)
        self.accept_btn = QPushButton("Accept (Enter)", self)
        self.accept_btn.setToolTip(f"Use the suggested label. {_describe_keys('Accept')}")
        self.accept_btn.clicked.connect(self.accept_suggestion)
        self.accept_btn.setAccessibleName("Accept suggestion")

        self.label_buttons: dict[Hashable, QPushButton] = {}
        for label in self._label_info.values():
            key = hp.make_shortcut_str(label.key)
            button = QPushButton(f"{label.text} ({key})".replace("&", "&&"), self)
            button.setCheckable(True)
            button.setToolTip(f"Label this item as {_in_sentence(label.text)}. Key: {key}")
            button.setAccessibleName(label.text)
            button.setProperty("review_label", True)
            button.clicked.connect(self._on_label_clicked)
            self.label_buttons[label.value] = button

        self.previous_btn = self._make_action("Previous", "mdi6.chevron-left", "Go to the previous item.")
        self.next_btn = self._make_action("Next", "mdi6.chevron-right", "Go to the next item.")
        self.clear_btn = self._make_action("Clear", "mdi6.eraser", "Remove the label of this item.")
        self.undo_btn = self._make_action("Undo", "mdi6.undo-variant", "Take back the last change and return to it.")
        self.previous_btn.clicked.connect(self.previous_item)
        self.next_btn.clicked.connect(self.next_item)
        self.clear_btn.clicked.connect(self._on_clear_clicked)
        self.undo_btn.clicked.connect(self.undo)

        self.auto_advance_check = hp.make_checkbox(
            self,
            "Auto-advance",
            tooltip="Go to the next item after labelling one.",
            value=auto_advance,
            expand=False,
        )
        self.skip_reviewed_check = hp.make_checkbox(
            self,
            "Skip reviewed",
            tooltip="Step over items that already have a label.",
            value=skip_reviewed,
            expand=False,
            func=self._refresh,
        )
        self.unreviewed_btn = QPushButton(self)
        self.unreviewed_btn.setToolTip("Some earlier items have no label. Go to the first one.")
        self.unreviewed_btn.clicked.connect(self.go_to_unreviewed)

    def _make_action(self, name: str, icon: str, tooltip: str) -> QAbstractButton:
        button = hp.make_qta_btn(self, icon, tooltip=f"{tooltip} {_describe_keys(name)}", size_preset="normal")
        button.setAccessibleName(name)
        return button

    def _make_layout(self, compact: bool) -> None:
        labels = tuple(self.label_buttons.values())
        actions = (self.previous_btn, self.next_btn, self.clear_btn, self.undo_btn)
        options = (self.auto_advance_check, self.skip_reviewed_check)
        if compact:
            self.progress_label.setWordWrap(True)
            rows = [
                self.item_label,
                self.suggestion_label,
                *(
                    hp.make_flow_layout(*widgets, margin=0, horizontal_spacing=4, vertical_spacing=4)
                    for widgets in ((self.accept_btn, *labels), (*actions, *options))
                ),
                self.progress,
                self.progress_label,
                self.unreviewed_btn,
            ]
        else:
            hp.set_retain_hidden_size_policy(self.unreviewed_btn)  # keeps the height of its row
            rows = [
                hp.make_h_layout(self.item_label, *options, stretch_id=0, spacing=6, margin=0),
                hp.make_h_layout(self.suggestion_label, self.accept_btn, stretch_id=0, spacing=6, margin=0),
                hp.make_h_layout(
                    hp.make_h_layout(*labels, spacing=4, margin=0),
                    hp.make_h_layout(*actions, spacing=4, margin=0),
                    stretch_id=0,
                    spacing=12,
                    margin=0,
                ),
                self.progress,
                hp.make_h_layout(self.progress_label, self.unreviewed_btn, stretch_id=0, spacing=6, margin=0),
            ]
        hp.make_v_layout(*rows, spacing=6, margin=6, parent=self)

    def _button_keys(self) -> list[tuple[QAbstractButton, tuple[str, ...]]]:
        buttons = [(self.label_buttons[label.value], (label.key,)) for label in self._label_info.values()]
        actions = (self.accept_btn, self.previous_btn, self.next_btn, self.clear_btn, self.undo_btn)
        return [*buttons, *zip(actions, _ACTION_KEYS.values())]

    def _check_label(self, label: Hashable) -> None:
        if label not in self._label_info:
            raise ValueError(f"Unknown label {label!r}. Use one of {list(self._label_info)}.")

    def _find(self, step: int) -> int | None:
        """Return the position that a step leads to, or None at the end of the list."""
        index = self._index + step
        if self.skip_reviewed_check.isChecked() and len(self._labels) < len(self._items):
            while 0 <= index < len(self._items) and self._items[index].item in self._labels:
                index += step
        return index if 0 <= index < len(self._items) else None

    def _step(self, step: int) -> None:
        index = self._find(step)
        if index is not None:
            self._move(index)

    def _move(self, index: int) -> None:
        if index != self._index:
            self._index = index
            self._refresh()
            self.evt_item_changed.emit(self.current_item)

    def _store_label(self, index: int, label: Hashable | None) -> None:
        item = self._items[index].item
        previous = self._labels.pop(item, None)
        if previous is not None:
            self._counts[previous] -= 1
        if label is not None:
            self._labels[item] = label
            self._counts[label] += 1
        finished = previous is None and label is not None and len(self._labels) == len(self._items)
        self.evt_labelled.emit(item, label)
        if finished:
            self.evt_finished.emit()

    def _refresh(self) -> None:
        """Show the current item and the progress. No per-item work, except for finding the next unreviewed item."""
        focused = QApplication.focusWidget()
        total, reviewed = len(self._items), len(self._labels)
        item = self._items[self._index] if self._index >= 0 else None
        label = self._labels.get(item.item) if item is not None else None

        self.item_label.setText((item.text or str(item.item)) if item is not None else "No items to review.")
        self.item_label.setToolTip(f"Item {self._index + 1:,} of {total:,}" if item is not None else "")
        has_suggestion = item is not None and item.suggestion is not None
        suggestion = "No suggestion for this item." if item is not None else ""
        if has_suggestion:
            suggestion = f"Suggested: {_in_sentence(self._label_info[item.suggestion].text)}"
            suggestion += f" - {item.reason}" if item.reason else ""
        self.suggestion_label.setText(suggestion)
        self.accept_btn.setEnabled(has_suggestion)
        for value, button in self.label_buttons.items():
            button.setEnabled(item is not None)
            button.setChecked(value == label and label is not None)
        has_next = self._find(1) is not None
        for button, enabled in (
            (self.previous_btn, self._find(-1) is not None),
            (self.next_btn, has_next),
            (self.clear_btn, label is not None),
            (self.undo_btn, bool(self._history)),
        ):
            hp.disable_widgets(button, disabled=not enabled, min_opacity=0.5)

        counts = ", ".join(f"{_in_sentence(info.text)} {self._counts[v]:,}" for v, info in self._label_info.items())
        done = total > 0 and reviewed == total
        progress = f"All {total:,} reviewed" if done else f"{reviewed:,} of {total:,} reviewed"
        self.progress_label.setText(f"{progress} ({counts})" if total else "")
        self.progress_label.setToolTip(self.progress_label.full_text())
        self.progress.setAccessibleDescription(self.progress_label.full_text())
        self._refresh_progress()

        earlier = 0 if has_next else total - reviewed - (item is not None and label is None)
        # no text while hidden, because the button keeps its place in the row
        self.unreviewed_btn.setText(f"Go to unreviewed ({earlier:,})" if earlier else "")
        self.unreviewed_btn.setVisible(earlier > 0)

        # Qt moves the focus on from a button that is disabled, possibly out of the reach of the shortcuts.
        if focused is not None and self.isAncestorOf(focused) and not (focused.isEnabled() and focused.isVisible()):
            self.setFocus()

    def _refresh_progress(self) -> None:
        segments = [(self._color(value), self._counts[value]) for value in self._label_info]
        self.progress.set_segments(segments, len(self._items))

    def _color(self, value: Hashable) -> str:
        color = self._label_info[value].color
        if color is None:
            color = _DEFAULT_COLORS[list(self._label_info).index(value) % len(_DEFAULT_COLORS)]
        return THEMES.get_hex_color(color) if color in THEMES.REQUIRED_KEYS else color

    def _apply_theme(self) -> None:
        for value, button in self.label_buttons.items():
            icon = self._label_info[value].icon or "mdi6.circle"
            button.setIcon(hp.make_qta_icon(icon, color=self._color(value)))
        self._refresh_progress()

    def _on_label_clicked(self) -> None:
        button = self.sender()
        self.set_label(next(value for value, other in self.label_buttons.items() if other is button))

    def _on_clear_clicked(self) -> None:
        self.set_label(None)

    def _on_focus_changed(self, _old: QWidget | None, new: QWidget | None) -> None:
        """Turn the keys off while the user types, so that Enter also keeps its meaning in a text field."""
        enabled = not _is_typing(new)
        for shortcut in self._live_shortcuts():
            shortcut.setEnabled(enabled)

    def _live_shortcuts(self) -> list[QShortcut]:
        """Return the shortcuts that were not deleted together with the scope."""
        return [shortcut for shortcut in self._shortcuts if isalive(shortcut)]  # type: ignore[no-untyped-call]


def _describe_keys(action: str) -> str:
    keys = [hp.make_shortcut_str(key) for key in _ACTION_KEYS[action] if key != "Return"]
    return f"Key{'s' if len(keys) > 1 else ''}: {' or '.join(keys)}"


def _check_labels(labels: Sequence[ReviewLabel]) -> None:
    """Raise when labels cannot be told apart, or cannot be reached with their key."""
    if not labels:
        raise ValueError("At least one label is required.")
    values = [label.value for label in labels]
    if None in values or len(set(values)) != len(values):
        raise ValueError("Labels must have different values, and None is reserved for items without a label.")
    used = {QKeySequence(key).toString(): action for action, keys in _ACTION_KEYS.items() for key in keys}
    for label in labels:
        key = QKeySequence(label.key).toString()
        if not key:
            raise ValueError(f"Label '{label.text}' has no valid key: {label.key!r}.")
        if key in used:
            raise ValueError(f"Key '{key}' of label '{label.text}' is already used by '{used[key]}'.")
        used[key] = label.text
        if label.color is not None and label.color not in THEMES.REQUIRED_KEYS and not QColor(label.color).isValid():
            raise ValueError(f"Label '{label.text}' has an unknown color: {label.color!r}.")
