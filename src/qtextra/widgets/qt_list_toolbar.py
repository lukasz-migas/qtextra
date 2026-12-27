"""Header for list widgets: select all, count of selected rows, bulk actions, search and sort."""

from __future__ import annotations

import typing as ty
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import partial
from operator import itemgetter
from weakref import WeakSet

from qtpy.compat import isalive
from qtpy.QtCore import QEvent, QObject, QSize, Qt, QTimer, Signal
from qtpy.QtWidgets import QMenu, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.typing import IconType
from qtextra.widgets.qt_button_icon import QtImagePushButton
from qtextra.widgets.qt_label_elide import QtElidingLabel
from qtextra.widgets.qt_list_widget import ListMixin, QtListItem, QtListScrollWidget, QtListWidget

__all__ = ("QtListToolbar",)

Requires = ty.Literal["any", "checked", "single", "items"]
SortKey = Callable[[ty.Any], ty.Any]

_REASONS: dict[str, str] = {
    "any": "",
    "checked": "Select at least one row first.",
    "single": "Select exactly one row first.",
    "items": "The list is empty.",
}


@dataclass
class _Action:
    button: QtImagePushButton
    tooltip: str
    requires: Requires

    def is_available(self, n_checked: int, n_rows: int) -> bool:
        return {"any": True, "checked": n_checked > 0, "single": n_checked == 1, "items": n_rows > 0}[self.requires]


class _CountLabel(QtElidingLabel):
    """Label that asks for the width of its widest text, so the buttons after it stay put while the count changes."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent=parent, elide=Qt.TextElideMode.ElideRight)
        self._widest = self._minimum = ""
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def set_texts(self, text: str, widest: str, minimum: str) -> None:
        """Set the text, the text to reserve room for, and the text that must fit when there is little room."""
        self._widest, self._minimum = widest, minimum
        if text != self.text():
            self.setText(text)
        self.updateGeometry()

    def _get_size(self, *texts: str) -> QSize:
        metrics = self.fontMetrics()
        return QSize(max(map(metrics.horizontalAdvance, texts)) + 8, super().minimumSizeHint().height())

    def sizeHint(self) -> QSize:
        """Size of the widest text."""
        return self._get_size(self.text(), self._widest)

    def minimumSizeHint(self) -> QSize:
        """Size of the unfiltered text."""
        return self._get_size(self._minimum)


class QtListToolbar(QWidget):
    """Toolbar that acts on the rows of a :class:`QtListWidget` or :class:`QtListScrollWidget`.

    From left to right: a checkbox that selects all shown rows, the number of selected rows, the bulk actions added
    with :meth:`add_action`, a search box, and a sort button (see :meth:`set_sort_options`).

    "Selected" means that the checkbox of the row is checked. Rows that are selected and then hidden by the search stay
    selected: they are counted, they are passed to the actions, and the count says how many are hidden.

    Parameters
    ----------
    parent : QWidget, optional
        Parent widget.
    list_widget : QtListWidget | QtListScrollWidget, optional
        List to control. It can also be set later with :meth:`set_list`.
    search : bool
        Whether to show the search box.
    placeholder : str
        Placeholder of the search box.
    """

    evt_selection_changed = Signal(int)
    """Emitted with the number of selected rows when the selection changes."""
    evt_filter_changed = Signal(str)
    """Emitted with the search text after it was applied to the list."""

    SEARCH_DELAY = 150
    """Time in ms after the last key press before the search is applied."""

    def __init__(
        self,
        parent: QWidget | None = None,
        list_widget: QtListWidget | QtListScrollWidget | None = None,
        search: bool = True,
        placeholder: str = "Search...",
    ) -> None:
        super().__init__(parent)
        self._list: ty.Any = None
        self._rows: WeakSet[QtListItem] = WeakSet()  # rows whose signals are connected
        self._checked: frozenset[int] = frozenset()
        self._filter_text = ""
        self._actions: list[_Action] = []
        self._sort_options: dict[str, SortKey] = {}
        self._sort_label: str | None = None
        self._sort_descending = False

        self.check_all = hp.make_checkbox(self, "", expand=False, clicked=self._on_check_all)
        self.check_all.setAccessibleName("Select all rows")
        self.count_label = _CountLabel(self)
        self.search_edit = hp.make_line_edit(
            self,
            placeholder=placeholder,
            tooltip="Show only the rows that contain this text (Esc clears it)",
            func_changed=self._on_search_changed,
            hide=not search,
        )
        self.search_edit.setAccessibleName("Search")
        self.search_edit.setMinimumWidth(80)
        self.search_edit.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.search_edit.installEventFilter(self)
        self.sort_btn = hp.make_qta_btn(
            self, "sort_ascending", size_preset="normal", func=self._on_show_sort_menu, is_menu=True, hide=True
        )
        self.sort_btn.setAccessibleName("Sort")
        self.sort_btn.setFocusPolicy(Qt.FocusPolicy.TabFocus)

        self._action_layout = hp.make_h_layout(spacing=2, margin=0)
        layout = hp.make_h_layout(self.check_all, self.count_label, self._action_layout, spacing=6, margin=0)
        layout.addStretch(1)
        layout.addWidget(self.search_edit)
        layout.addWidget(self.sort_btn)
        self.setLayout(layout)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

        # changes come one row at a time, so collect them and update once
        self._sync_timer = QTimer(self)
        self._sync_timer.setSingleShot(True)
        self._sync_timer.timeout.connect(self._sync)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.timeout.connect(self._commit_search)

        self._update_sort_button()
        self.set_list(list_widget)

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def list_widget(self) -> QtListWidget | QtListScrollWidget | None:
        """List controlled by the toolbar."""
        if self._list is not None and not isalive(self._list):  # type: ignore[no-untyped-call]
            self._list = None
        return self._list

    @property
    def n_checked(self) -> int:
        """Number of selected rows, including those hidden by the search."""
        return len(self._get_checked())

    @property
    def filter_text(self) -> str:
        """Search text currently applied to the list."""
        return self._filter_text

    def set_list(self, list_widget: QtListWidget | QtListScrollWidget | None) -> None:
        """Control another list. The search text and the sort order are applied to it; the old list shows all rows."""
        if self.list_widget is not None:
            if self._filter_text:
                self._apply_filter("")
            self._connect_list(False)
        self._list = list_widget
        self._rows = WeakSet()
        if list_widget is not None:
            self._connect_list(True)
        self.refresh()

    def add_action(
        self,
        name: str,
        icon: IconType,
        func: Callable[[list[ty.Any]], ty.Any],
        tooltip: str = "",
        requires: Requires = "checked",
    ) -> QtImagePushButton:
        """Add a button for an action on many rows.

        Parameters
        ----------
        name : str
            Name of the action. Used as the tooltip when no tooltip is given, and by screen readers.
        icon : str
            Icon name.
        func : callable
            Called with a list of item models in list order. For "checked" and "single" these are the selected rows,
            for "any" and "items" all rows. Rows hidden by the search are included.
        tooltip : str
            Tooltip of the button. When the button is disabled, the reason is added to it.
        requires : {"any", "checked", "single", "items"}
            When the button is enabled: always, when at least one row is selected, when exactly one row is selected, or
            when the list is not empty.
        """
        if requires not in _REASONS:
            raise ValueError(f"Unknown value for `requires`: {requires!r}. Expected one of {tuple(_REASONS)}.")
        button = hp.make_qta_btn(self, icon, size_preset="normal")
        button.setAccessibleName(name)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        action = _Action(button, tooltip or name, requires)
        button.clicked.connect(partial(self._run_action, action, func))
        self._action_layout.addWidget(button)
        self._actions.append(action)
        self._update_actions()
        return button

    def set_sort_options(self, options: Mapping[str, SortKey]) -> None:
        """Set the entries of the sort menu, as label to a function that returns the sort key of an item model.

        Rows whose key is None come last. The sort button is hidden when there are no options.
        """
        self._sort_options = dict(options)
        if self._sort_label not in self._sort_options:
            self._sort_label = None
        self.sort_btn.setVisible(bool(self._sort_options))
        self._update_sort_button()

    def sort_by(self, label: str | None, descending: bool = False) -> None:
        """Sort the list by one of the sort options and keep it sorted when rows are added. None stops sorting."""
        if label is not None and label not in self._sort_options:
            raise ValueError(f"Unknown sort option: {label!r}. Expected one of {tuple(self._sort_options)}.")
        self._sort_label = label
        self._sort_descending = descending
        self._update_sort_button()
        self._apply_sort()

    def set_filter_text(self, text: str) -> None:
        """Set the search text and apply it immediately."""
        with hp.qt_signals_blocked(self.search_edit):
            self.search_edit.setText(text)
        self._commit_search()

    def set_all_checked(self, state: bool) -> None:
        """Select or deselect all shown rows. Rows hidden by the search are left alone.

        Uses `set_checked` of the row if it has one, and `set_state` otherwise.
        """
        if self.list_widget is None:
            return
        with self._frozen_rows():
            for row in list(self._list.widget_iter()):
                if row.isChecked() != state:
                    getattr(row, "set_checked", row.set_state)(state)
        self._sync()

    def checked_models(self) -> list[ty.Any]:
        """Return the item models of the selected rows in list order, including those hidden by the search."""
        return [row.itemModel() for row in self._get_checked()]

    def refresh(self) -> None:
        """Search, sort and count again.

        Only needed after a change that the list does not announce: a model was edited, or rows were checked or hidden
        with signals blocked.
        """
        if self._filter_text:
            self._apply_filter(self._filter_text)
        self._apply_sort()
        self._sync()

    # List ------------------------------------------------------------------------------------------------------------
    def _connect_list(self, state: bool) -> None:
        signals = [self._list.evt_updated, self._list.evt_cleared]
        if isinstance(self._list, QtListWidget):
            # `QListWidget.clear` and `takeItem` do not emit the signals above
            model = self._list.model()
            signals += [model.rowsInserted, model.rowsRemoved, model.modelReset]
        for signal in signals:
            hp.connect(signal, self._schedule_sync, state=state)
        if not state:
            for row in self._rows:
                if isalive(row):  # type: ignore[no-untyped-call]
                    self._connect_row(row, False)

    def _connect_row(self, row: QtListItem, state: bool) -> None:
        # rows that override the check handling may announce it with a public `evt_checked` instead
        for name in ("_evt_checked", "evt_checked"):
            if hasattr(row, name):
                hp.connect(getattr(row, name), self._schedule_sync, state=state)

    def _get_rows(self) -> list[QtListItem]:
        return [] if self.list_widget is None else list(self._list.all_widget_iter())

    def _get_checked(self) -> list[QtListItem]:
        return [row for row in self._get_rows() if row.isChecked()]

    @contextmanager
    def _frozen_rows(self) -> Iterator[None]:
        """Lay out and paint the list once instead of after each row."""
        # the scroll list activates its layout for every row it shows or hides, which is slow for long lists
        layout = self._list.widget().layout() if isinstance(self._list, QtListScrollWidget) else None
        self._list.setUpdatesEnabled(False)
        if layout is not None:
            layout.setEnabled(False)
        try:
            yield
        finally:
            if layout is not None:
                layout.setEnabled(True)
                layout.invalidate()
                layout.activate()
            self._list.setUpdatesEnabled(True)

    def _schedule_sync(self, *_: ty.Any) -> None:
        self._sync_timer.start(0)

    def _sync(self) -> None:
        """Connect new rows, then update the count and the buttons."""
        self._sync_timer.stop()
        rows = self._get_rows()
        new_rows = [row for row in rows if row not in self._rows]
        for row in new_rows:
            self._connect_row(row, True)
            self._rows.add(row)
        if new_rows and self._filter_text:
            self._apply_filter(self._filter_text)
        if new_rows and self._apply_sort():
            rows = self._get_rows()

        shown = {id(row) for row in self._list.widget_iter()} if rows else set()
        checked = frozenset(id(row) for row in rows if row.isChecked())
        self._update_count(len(rows), len(shown), len(checked), len(checked & shown))
        self._update_actions(len(checked), len(rows))
        if checked != self._checked:
            self._checked = checked
            self.evt_selection_changed.emit(len(checked))

    # Count and selection ---------------------------------------------------------------------------------------------
    def _update_count(self, n_rows: int, n_shown: int, n_checked: int, n_shown_checked: int) -> None:
        n_hidden = n_checked - n_shown_checked
        minimum = f"{n_rows} of {n_rows} selected"
        if n_rows == 0:
            text = widest = "No rows"
            minimum = text
        elif self._filter_text or n_shown < n_rows:
            hidden = f" ({n_hidden} hidden)" if n_hidden else ""
            text = f"{n_checked} selected{hidden}, {n_shown} of {n_rows} shown"
            widest = f"{n_rows} selected, {n_rows} of {n_rows} shown"
        else:
            text, widest = f"{n_checked} of {n_rows} selected", minimum
        self.count_label.set_texts(text, widest, minimum)
        note = "\nActions also apply to the selected rows that are hidden by the search." if n_hidden else ""
        self.count_label.setToolTip(text + note)

        all_checked = 0 < n_shown == n_shown_checked
        if all_checked:
            state = Qt.CheckState.Checked
        else:
            state = Qt.CheckState.PartiallyChecked if n_shown_checked else Qt.CheckState.Unchecked
        self.check_all.setCheckState(state)
        self.check_all.setEnabled(n_shown > 0)
        what = "all rows" if n_shown == n_rows else f"the {n_shown} rows shown"
        self.check_all.setToolTip(f"Deselect {what}" if all_checked else f"Select {what}")

    def _on_check_all(self) -> None:
        # the click already moved the box to its next state, which may differ from what the user should get
        self.set_all_checked(not all(row.isChecked() for row in self._list.widget_iter()))

    # Actions ---------------------------------------------------------------------------------------------------------
    def _update_actions(self, n_checked: int | None = None, n_rows: int | None = None) -> None:
        if n_checked is None or n_rows is None:
            n_checked, n_rows = self.n_checked, len(self._get_rows())
        for action in self._actions:
            available = action.is_available(n_checked, n_rows)
            hp.disable_widgets(action.button, disabled=not available)
            action.button.setToolTip(action.tooltip if available else f"{action.tooltip}\n{_REASONS[action.requires]}")

    def _run_action(self, action: _Action, func: Callable[[list[ty.Any]], ty.Any], *_: ty.Any) -> None:
        rows, checked = self._get_rows(), self._get_checked()
        if action.is_available(len(checked), len(rows)):
            func([row.itemModel() for row in (checked if action.requires in ("checked", "single") else rows)])
        # the click may have come before a pending update, or `func` may have changed rows silently
        self._schedule_sync()

    # Search ----------------------------------------------------------------------------------------------------------
    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        """Handle Escape and Enter in the search box."""
        if obj is self.search_edit and event.type() in (QEvent.Type.ShortcutOverride, QEvent.Type.KeyPress):
            is_press = event.type() == QEvent.Type.KeyPress
            if event.key() == Qt.Key.Key_Escape and self.search_edit.text():
                # also claimed as a shortcut, otherwise a dialog or window would act on the key instead
                event.accept()
                if is_press:
                    self.set_filter_text("")
                return True
            if is_press and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self._commit_search()
                return True
        return super().eventFilter(obj, event)

    def _on_search_changed(self, text: str) -> None:
        self._search_timer.start(self.SEARCH_DELAY if text else 0)

    def _commit_search(self) -> None:
        self._search_timer.stop()
        text = self.search_edit.text().strip()
        if text == self._filter_text:
            return
        self._filter_text = text
        self._apply_filter(text)
        self._sync()
        self.evt_filter_changed.emit(text)

    def _apply_filter(self, text: str) -> None:
        if self.list_widget is None:
            return
        cls = type(self._list)
        # without search terms the default filter of the list hides every row, so match the name of the row instead
        by_name = cls._get_search_terms is ListMixin._get_search_terms and cls.apply_filter is ListMixin.apply_filter
        with self._frozen_rows():
            if by_name:
                self._list.filter_by_text(text)
            else:
                self._list.set_filter_text(text)

    # Sort ------------------------------------------------------------------------------------------------------------
    def _update_sort_button(self) -> None:
        self.sort_btn.set_qta("sort_descending" if self._sort_descending else "sort_ascending")
        direction = "descending" if self._sort_descending else "ascending"
        self.sort_btn.setToolTip(f"Sorted by {self._sort_label}, {direction}" if self._sort_label else "Sort the list")

    def _make_sort_menu(self) -> QMenu:
        menu = hp.make_menu(self, "Sort")
        by = [
            hp.make_menu_item(
                menu,
                label,
                menu=menu,
                checkable=True,
                checked=label == self._sort_label,
                func=lambda _=False, label=label: self.sort_by(label, self._sort_descending),
            )
            for label in self._sort_options
        ]
        menu.addSeparator()
        directions = [
            hp.make_menu_item(
                menu,
                "Descending" if descending else "Ascending",
                menu=menu,
                checkable=True,
                checked=descending == self._sort_descending,
                func=lambda _=False, descending=descending: self.sort_by(self._sort_label, descending),
            )
            for descending in (False, True)
        ]
        hp.make_menu_group(menu, *by)
        hp.make_menu_group(menu, *directions)
        return menu

    def _on_show_sort_menu(self) -> None:
        menu = hp.delete_menu_on_hide(self._make_sort_menu())
        menu.popup(self.sort_btn.mapToGlobal(self.sort_btn.rect().bottomLeft()))

    def _apply_sort(self) -> bool:
        """Sort the rows and return whether the order changed."""
        if self._sort_label is None:
            return False
        key = self._sort_options[self._sort_label]
        rows = self._get_rows()
        keyed = [(key(row.itemModel()), row) for row in rows]
        ordered = sorted((k for k in keyed if k[0] is not None), key=itemgetter(0), reverse=self._sort_descending)
        ordered += [k for k in keyed if k[0] is None]
        new_rows = [row for _, row in ordered]
        if new_rows == rows:
            return False
        with self._frozen_rows():
            if isinstance(self._list, QtListScrollWidget):
                self._reorder_scroll_list(new_rows)
            else:
                self._reorder_list(new_rows)
        return True

    def _reorder_scroll_list(self, rows: list[QtListItem]) -> None:
        keys = {id(row): key for key, row in self._list.widgets.items()}
        layout = self._list.widget().layout()
        for index, row in enumerate(rows):
            layout.insertWidget(index, row)
        self._list.widgets = {keys[id(row)]: row for row in rows}

    def _reorder_list(self, rows: list[QtListItem]) -> None:
        # moving an item with takeItem/insertItem makes Qt delete its row widget; sorting in place keeps the widgets,
        # the selection and the hidden rows, but compares display data, so use that for the rank for a moment
        rank = {id(row): index for index, row in enumerate(rows)}
        items = [self._list.item(index) for index in range(self._list.count())]
        texts = [item.data(Qt.ItemDataRole.DisplayRole) for item in items]
        with hp.qt_signals_blocked(self._list):
            for item in items:
                item.setData(Qt.ItemDataRole.DisplayRole, rank.get(id(self._list.itemWidget(item)), len(rows)))
            self._list.sortItems(Qt.SortOrder.AscendingOrder)
            for item, text in zip(items, texts):
                item.setData(Qt.ItemDataRole.DisplayRole, text)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        toolbar = QtListToolbar(frame)
        toolbar.add_action("Export", "export", print, "Export the selected rows")
        ha.addWidget(toolbar)
        frame.show()
        sys.exit(app.exec_())

    _main()
