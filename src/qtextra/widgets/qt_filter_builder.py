"""Query builder that narrows a results table by several conditions at once."""

from __future__ import annotations

import typing as ty
from contextlib import suppress
from pathlib import Path

import numpy as np
from loguru import logger
from qtpy.QtCore import QPoint, Qt, QTimer, Signal
from qtpy.QtWidgets import QFrame, QLayout, QLineEdit, QMenu, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.utils.filters import (
    NO_VALUE_OPERATORS,
    NUMBER_OPERATORS,
    OPERATORS,
    ColumnKind,
    FilterGroup,
    FilterMode,
    FilterRule,
    as_dataframe,
    column_kinds,
    distinct_values,
    format_value,
    load_filters,
    parse_date,
    parse_number,
    save_filters,
)
from qtextra.widgets.qt_combobox_multi import QtMultiSelectComboBox
from qtextra.widgets.qt_toggle_group import QtToggleGroup

if ty.TYPE_CHECKING:
    import pandas as pd

    from qtextra.widgets.qt_table_view_dataframe import QtDataFrameWidget

__all__ = ("QtFilterBuilder",)

TYPING_DELAY_MS = 200
MAX_CHOICES = 200
SEARCHABLE_FROM = 15
PICK_LIST_UP_TO = 50


class _TableInfo:
    """What the editors need to know about the filtered table. Shared by every row of a builder."""

    def __init__(self) -> None:
        self.df: pd.DataFrame | None = None
        self.kinds: dict[str, ColumnKind] | None = None
        self._choices: dict[str, tuple[list[str], int]] = {}

    def set_data(self, df: pd.DataFrame | None) -> None:
        """Replace the table."""
        self.df = df
        self.kinds = None if df is None else column_kinds(df)
        self.forget_values()

    def forget_values(self) -> None:
        """Forget values read from the table, e.g. after a cell was edited."""
        self._choices.clear()

    def _series(self, column: str) -> pd.Series | None:
        if self.df is None or self.kinds is None or column not in self.kinds:
            return None
        return self.df.iloc[:, list(self.kinds).index(column)]

    def choices(self, column: str) -> tuple[list[str], int]:
        """Return the most common values of a column and the number of distinct ones."""
        series = self._series(column)
        if series is None:
            return [], 0
        if column not in self._choices:
            self._choices[column] = distinct_values(series, MAX_CHOICES)
        return self._choices[column]

    def limits(self, column: str) -> tuple[str, str] | None:
        """Return the smallest and largest value of a number or date column as short text."""
        series = self._series(column)
        if series is None or series.dtype == object:
            return None
        values = series.dropna()
        if values.empty:
            return None
        low, high = values.min(), values.max()
        if self.kinds is not None and self.kinds[column] == "datetime":
            return str(low)[:10], str(high)[:10]
        return f"{low:.6g}", f"{high:.6g}"

    def default_rule(self) -> FilterRule:
        """Return an unfinished rule for the first column."""
        column, kind = next(iter((self.kinds or {}).items()), ("", "text"))
        return FilterRule(column, self.default_operator(column, kind))

    def default_operator(self, column: str, kind: ColumnKind) -> str:
        """Return the comparison most likely wanted for a column."""
        if kind == "text":
            return "is one of" if 0 < self.choices(column)[1] <= PICK_LIST_UP_TO else "contains"
        return ">=" if kind == "number" else OPERATORS[kind][0]


def _adapt_value(value: ty.Any, operator: str, kind: ColumnKind, choices: ty.Sequence[str]) -> ty.Any:
    """Return what can be kept of a value for another operator or column."""
    if operator in NO_VALUE_OPERATORS:
        return None
    items = [item for item in (value if isinstance(value, list) else [value]) if item is not None]
    if kind == "number":
        items = [item for item in items if parse_number(item) is not None]
    elif kind == "datetime":
        items = [item for item in items if parse_date(item) is not None]
    if operator == "is one of":
        return [text for text in map(format_value, items) if text in choices]
    if operator == "between":
        return [*items, None, None][:2]
    return items[0] if items else None


class _ValuePicker(QtMultiSelectComboBox):
    """Multi-pick list where Enter in the search field toggles the first match, so no mouse is needed."""

    def __init__(self, parent: QWidget, items: list[str], selected: list[str]) -> None:
        super().__init__(items, placeholder="Pick values", parent=parent)
        self.set_selected(selected)
        self._btn.setAccessibleName("Values")
        self._btn.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocusProxy(self._btn)
        self._panel._search.setPlaceholderText("Search, then Enter to pick")
        self._panel._search.returnPressed.connect(self._toggle_first)

    def _toggle_first(self) -> None:
        row = next((row for row in self._panel._rows if not row.isHidden()), None)
        if row is not None:
            row.set_checked(not row._checked)
            self._panel._on_toggle(row._label, row._checked)


class _RuleRow(QFrame):
    """One condition: a switch, the column, the comparison, a value editor and two buttons."""

    evt_changed = Signal(bool)  # True while the user is typing
    evt_duplicate = Signal(object)
    evt_remove = Signal(object)

    def __init__(self, parent: QWidget, info: _TableInfo, rule: FilterRule) -> None:
        super().__init__(parent)
        self.setObjectName("filter_rule")
        self._info = info
        self._kind: ColumnKind | None = None
        self._column = rule.column
        self._editors: list[QWidget] = []

        # drawn with qtawesome icons, because the indicator of a plain checkbox needs SVGs that only host apps provide
        self.enabled_check = hp.make_qta_btn(
            self,
            "toggle_off",
            checked_icon_name="toggle_on",
            tooltip="Use this condition",
            checkable=True,
            checked=rule.enabled,
            size_preset="average",
            object_name="filter_enabled",
        )
        self.enabled_check.toggled.connect(self._on_enabled)
        self.enabled_check.setAccessibleName("Use this condition")

        columns = list(info.kinds or ())
        if rule.column not in columns:
            columns.append(rule.column)
        make_combobox = hp.make_searchable_combobox if len(columns) >= SEARCHABLE_FROM else hp.make_combobox
        self.column_combo = make_combobox(self, data={name: name for name in columns}, value=rule.column)
        self.column_combo.setCurrentIndex(columns.index(rule.column))
        self.column_combo.setAccessibleName("Column")
        self.column_combo.currentIndexChanged.connect(self._on_column_changed)
        line_edit = self.column_combo.lineEdit()
        if line_edit is not None:
            line_edit.editingFinished.connect(self._restore_column_text)

        self.operator_combo = hp.make_combobox(self)
        self.operator_combo.setAccessibleName("Comparison")
        self.operator_combo.currentIndexChanged.connect(self._on_operator_changed)

        self._editor = QWidget(self)
        self._editor_layout = hp.make_h_layout(parent=self._editor, spacing=6, margin=0)
        for widget, width in ((self.column_combo, 90), (self.operator_combo, 90), (self._editor, 140)):
            # sizes come from the stretch factors alone, so that the columns of all rows line up
            widget.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            widget.setMinimumWidth(width)
        self._editor.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        self.duplicate_btn = hp.make_qta_btn(self, "copy", tooltip="Duplicate this condition", func=self._duplicate)
        self.remove_btn = hp.make_qta_btn(self, "cross", tooltip="Remove this condition", func=self._remove)
        hp.make_h_layout(
            self.enabled_check,
            self.column_combo,
            self.operator_combo,
            self._editor,
            self.duplicate_btn,
            self.remove_btn,
            parent=self,
            spacing=6,
            margin=(4, 3, 4, 3),
            stretch_id=(1, 2, 3),
            stretch_ratio=(3, 3, 5),
        )
        self._set_rule(rule.column, rule.operator, rule.value)
        self._update_enabled()

    # ------------------------------------------------------------------
    # State
    # ------------------------------------------------------------------

    def rule(self) -> FilterRule:
        """Return the condition as shown."""
        return FilterRule(self._column, self._operator(), self._value(), self.enabled_check.isChecked())

    def show_problem(self) -> bool:
        """Mark the row when its condition cannot be used, and return whether that is so."""
        rule = self.rule()
        problem = rule.problem(self._info.kinds) if rule.enabled else None
        if bool(self.property("invalid")) != (problem is not None):
            hp.update_property(self, "invalid", problem is not None)
        self.setToolTip(problem or "")
        self.setAccessibleDescription(problem or "")
        self.column_combo.setToolTip(problem or self._column)  # a long name is cut off
        return problem is not None

    def focus_value(self) -> None:
        """Move the keyboard focus to the value, or to the column when there is no value."""
        editor = self._editors[0] if self._editors else self.column_combo
        editor.setFocus(Qt.FocusReason.TabFocusReason)  # selects the text, so typing replaces it

    def tab_widgets(self) -> list[QWidget]:
        """Return the widgets that take the focus, from left to right."""
        editors = [editor.focusProxy() or editor for editor in self._editors]
        return [
            self.enabled_check, self.column_combo, self.operator_combo, *editors, self.duplicate_btn, self.remove_btn,
        ]  # fmt: skip

    def _operator(self) -> str:
        return self.operator_combo.currentText()

    def _value(self) -> ty.Any:
        values = [
            editor.selected() if isinstance(editor, _ValuePicker) else self._read(ty.cast("QLineEdit", editor).text())
            for editor in self._editors
        ]
        if not values:
            return None
        return values if self._operator() == "between" else values[0]

    def _read(self, text: str) -> ty.Any:
        """Return typed text as a number where one is wanted, or as text when it is not one yet."""
        operator = self._operator()
        if operator in NUMBER_OPERATORS or (operator == "between" and self._kind != "datetime"):
            number = parse_number(text)
            text = text.strip()
            if number is not None:
                return number
        return text or None

    def _set_rule(self, column: str, operator: str, value: ty.Any) -> None:
        """Fill the comparison and value editors. A comparison that does not fit is kept, so it can be explained."""
        self._column = column
        self._kind = (self._info.kinds or {}).get(column)
        operators = list(OPERATORS[self._kind]) if self._kind is not None else []
        if operator not in operators:
            operators.append(operator)
        with hp.qt_signals_blocked(self.operator_combo):
            self.operator_combo.clear()
            self.operator_combo.addItems(operators)
            self.operator_combo.setCurrentIndex(operators.index(operator))
        self._make_editors(value)

    def _make_editors(self, value: ty.Any) -> None:
        for editor in self._editors:
            self._editor_layout.removeWidget(editor)
            editor.hide()
            editor.deleteLater()
        self._editors = []
        operator = self._operator()
        if operator in NO_VALUE_OPERATORS:
            return
        if operator == "is one of":
            self._editors = [self._make_picker(value)]
        else:
            values = value if isinstance(value, list) else [value]
            hints = self._hints()
            for index, hint in enumerate(hints):
                editor = hp.make_line_edit(
                    self._editor,
                    text=format_value(values[index]) if index < len(values) else "",
                    placeholder=hint,
                    func_changed=self._on_typed,
                    func_enter=self._on_entered,
                )
                editor.setSizePolicy(
                    QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding
                )  # as tall as the comboboxes
                editor.setCursorPosition(0)  # show the start of a long value
                editor.setAccessibleName(("From", "To")[index] if len(hints) > 1 else "Value")
                self._editors.append(editor)
        for editor in self._editors:
            self._editor_layout.addWidget(editor, 1)

    def _make_picker(self, value: ty.Any) -> _ValuePicker:
        choices, total = self._info.choices(self._column)
        selected = [format_value(item) for item in (value if isinstance(value, list) else [value]) if item is not None]
        # values that are saved but absent from this table stay visible, so they can be removed
        picker = _ValuePicker(self._editor, list(dict.fromkeys([*choices, *selected])), selected)
        if total > len(choices):
            picker.setToolTip(
                f"The list has the {len(choices)} most common of {total:,} values. Use 'contains' or 'matches regex' "
                "to find the others."
            )
        picker.evt_selection_changed.connect(self._on_picked)
        return picker

    def _hints(self) -> tuple[str, ...]:
        """Return the placeholder of each text field."""
        if self._operator() == "between":
            low, high = self._info.limits(self._column) or ("", "")
            return f"from {low}".strip(), f"to {high}".strip()
        if self._kind in ("number", "datetime"):
            limits = self._info.limits(self._column)
            if limits is not None:
                return (" to ".join(limits),)
            return ("number" if self._kind == "number" else "YYYY-MM-DD",)
        return ("regular expression" if self._operator() == "matches regex" else "text",)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def _on_column_changed(self, *_args: ty.Any) -> None:
        column = self.column_combo.currentData()
        if column is None or column == self._column:
            return
        operator, value = self._operator(), self._value()
        kind = (self._info.kinds or {}).get(column)
        if kind is not None:
            if operator not in OPERATORS[kind]:
                operator = self._info.default_operator(column, kind)
            choices = self._info.choices(column)[0] if operator == "is one of" else []
            value = _adapt_value(value, operator, kind, choices)
        self._set_rule(column, operator, value)
        self.evt_changed.emit(False)

    def _on_operator_changed(self, *_args: ty.Any) -> None:
        value = [editor.selected() if isinstance(editor, _ValuePicker) else editor.text() for editor in self._editors]
        flat = value[0] if value and isinstance(value[0], list) else [text for text in value if text]
        choices = self._info.choices(self._column)[0] if self._operator() == "is one of" else []
        self._make_editors(_adapt_value(flat, self._operator(), self._kind or "text", choices))
        self.evt_changed.emit(False)

    def _restore_column_text(self) -> None:
        """Drop search text that does not name a column."""
        self.column_combo.setEditText(self.column_combo.itemText(self.column_combo.currentIndex()))

    def _on_enabled(self, *_args: ty.Any) -> None:
        self._update_enabled()
        self.evt_changed.emit(False)

    def _update_enabled(self) -> None:
        for widget in (self.column_combo, self.operator_combo, self._editor):
            widget.setEnabled(self.enabled_check.isChecked())

    def _on_typed(self, *_args: ty.Any) -> None:
        self.evt_changed.emit(True)

    def _on_entered(self) -> None:
        self.evt_changed.emit(False)

    def _on_picked(self, *_args: ty.Any) -> None:
        self.evt_changed.emit(False)

    def _duplicate(self, *_args: ty.Any) -> None:
        self.evt_duplicate.emit(self)

    def _remove(self, *_args: ty.Any) -> None:
        self.evt_remove.emit(self)


class _GroupBox(QFrame):
    """Conditions that share one "match all / any" switch. The root group can hold further groups."""

    evt_changed = Signal(bool)
    evt_remove = Signal(object)

    def __init__(self, parent: QWidget, info: _TableInfo, *, nested: bool) -> None:
        super().__init__(parent)
        self.setObjectName("filter_group")
        self.setProperty("nested", nested)
        self._info = info
        self._nested = nested
        self.items: list[_RuleRow | _GroupBox] = []

        self.mode_toggle = QtToggleGroup(self, ["all", "any"], value="all")
        self.mode_toggle.setAccessibleName("Match all or any of the conditions")
        # not evt_changed: it misses a click that follows a change made from code, e.g. by Reset
        self.mode_toggle.button_group.buttonClicked.connect(self._on_mode_changed)
        self.add_rule_btn = hp.make_btn(
            self, "Add condition", tooltip="Add a condition to this group", func=self._on_add_rule
        )
        header: list[QWidget] = [
            hp.make_label(self, "Match"),
            self.mode_toggle,
            hp.make_label(self, "of these"),
            self.add_rule_btn,
        ]
        self.add_group_btn = None
        if not nested:
            self.add_group_btn = hp.make_btn(
                self,
                "Add group",
                tooltip="Add conditions with their own all / any switch, e.g. 'mz above 700 and (PC or PE)'",
                func=self._on_add_group,
            )
            header.append(self.add_group_btn)
        self.header_layout = hp.make_h_layout(*header, spacing=6, margin=(4, 0, 4, 0), stretch_after=True)
        self.remove_btn = None
        if nested:
            self.remove_btn = hp.make_qta_btn(self, "cross", tooltip="Remove this group", func=self._on_remove_clicked)
            self.header_layout.addWidget(self.remove_btn)

        self.hint_label = hp.make_label(self, "", object_name="filter_hint", wrap=True)
        self._items_layout = hp.make_v_layout(spacing=2, margin=0)
        hp.make_v_layout(
            self.header_layout,
            self.hint_label,
            self._items_layout,
            parent=self,
            spacing=4,
            margin=(8, 2, 0, 2) if nested else 0,
        )
        self.refresh()

    def group(self) -> FilterGroup:
        """Return the conditions as shown."""
        rules = [item.group() if isinstance(item, _GroupBox) else item.rule() for item in self.items]
        return FilterGroup(ty.cast("FilterMode", self.mode_toggle.currentValue()), rules)

    def set_group(self, group: FilterGroup) -> None:
        """Replace the conditions without emitting."""
        for item in self.items:
            self._discard(item)
        self.items = []
        self.mode_toggle.setValue(group.mode)
        for rule in group.rules:
            self.insert(rule)
        self.refresh()

    def insert(self, rule: FilterRule | FilterGroup, index: int | None = None) -> _RuleRow | _GroupBox:
        """Add an item without emitting."""
        item: _RuleRow | _GroupBox
        if isinstance(rule, FilterGroup):
            item = _GroupBox(self, self._info, nested=True)
            item.set_group(rule)
        else:
            item = _RuleRow(self, self._info, rule)
            item.evt_duplicate.connect(self._on_duplicate)
        item.evt_changed.connect(self.evt_changed)
        item.evt_remove.connect(self._on_remove)
        index = len(self.items) if index is None else index
        self.items.insert(index, item)
        self._items_layout.insertWidget(index, item)
        return item

    def show_problems(self) -> int:
        """Mark the conditions that cannot be used and return how many there are."""
        return sum(item.show_problems() if isinstance(item, _GroupBox) else item.show_problem() for item in self.items)

    def tab_widgets(self) -> list[QWidget]:
        """Return the widgets that take the focus, in reading order."""
        header = [*self.mode_toggle.buttonList(), self.add_rule_btn, self.add_group_btn, self.remove_btn]
        rows = [widget for item in self.items for widget in item.tab_widgets()]
        return [widget for widget in header if widget is not None] + rows

    def refresh(self) -> None:
        """Update the hint and buttons after a change of the table or the number of conditions."""
        has_columns = bool(self._info.kinds)
        for button in (self.add_rule_btn, self.add_group_btn):
            if button is not None:
                button.setEnabled(has_columns)
        if self._nested:
            hint = "This group is empty, so it has no effect. Add a condition or remove the group."
        elif has_columns:
            hint = "No conditions yet, so every row is shown. Add a condition to narrow the table."
        else:
            hint = "There is no table to filter yet."
        self.hint_label.setText(hint)
        self.hint_label.setVisible(not self.items)

    def _discard(self, item: _RuleRow | _GroupBox) -> None:
        self._items_layout.removeWidget(item)
        item.hide()
        item.deleteLater()

    def _on_mode_changed(self, *_args: ty.Any) -> None:
        self.evt_changed.emit(False)

    def _add(self, rule: FilterRule | FilterGroup, index: int | None = None) -> None:
        item = self.insert(rule, index)
        self.refresh()
        row = item.items[0] if isinstance(item, _GroupBox) else item
        ty.cast("_RuleRow", row).focus_value()
        self.evt_changed.emit(False)

    def _on_add_rule(self, *_args: ty.Any) -> None:
        self._add(self._info.default_rule())

    def _on_add_group(self, *_args: ty.Any) -> None:
        mode: FilterMode = "any" if self.mode_toggle.currentValue() == "all" else "all"
        self._add(FilterGroup(mode, [self._info.default_rule()]))

    def _on_duplicate(self, item: _RuleRow) -> None:
        self._add(item.rule(), self.items.index(item) + 1)

    def _on_remove(self, item: _RuleRow | _GroupBox) -> None:
        index = self.items.index(item)
        self.items.remove(item)
        self._discard(item)
        self.refresh()
        neighbour = self.items[min(index, len(self.items) - 1)] if self.items else None
        (neighbour.enabled_check if isinstance(neighbour, _RuleRow) else self.add_rule_btn).setFocus()
        self.evt_changed.emit(False)

    def _on_remove_clicked(self, *_args: ty.Any) -> None:
        self.evt_remove.emit(self)


class QtFilterBuilder(QWidget):
    """Builds a filter for a table from conditions, and shows how many rows match.

    Conditions are matched together ("all") or one at a time ("any"), and can be put in groups with their own switch.
    Changes apply at once, typed values after a short pause. A condition that is unfinished or does not fit the table
    is outlined and ignored.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    df : pandas.DataFrame | polars.DataFrame | None
        Table to filter. Use :meth:`set_table` instead to filter a ``QtDataFrameWidget`` directly.
    filters_path : str | Path | None
        JSON file for saved filters. Without it, saved filters last as long as the widget.
    """

    evt_filter_changed = Signal(object)
    """Emitted with the new ``FilterGroup``, once per change."""

    def __init__(
        self,
        parent: QWidget | None = None,
        df: ty.Any = None,
        filters_path: str | Path | None = None,
    ) -> None:
        super().__init__(parent)
        self._info = _TableInfo()
        self._table: QtDataFrameWidget | None = None
        self._cells: ty.Any = None
        self._applied = FilterGroup()
        self._filters_path = None if filters_path is None else Path(filters_path)
        self._saved = {} if self._filters_path is None else load_filters(self._filters_path)
        self._save_problem = ""

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(TYPING_DELAY_MS)
        self._timer.timeout.connect(self._apply)

        self._root = _GroupBox(self, self._info, nested=False)
        self._root.evt_changed.connect(self._on_changed)
        self.saved_btn = hp.make_btn(
            self, "Saved filters", tooltip="Save these conditions, or use saved ones", func=self._show_saved_menu
        )
        self._root.header_layout.addWidget(self.saved_btn)
        self.count_label = hp.make_label(self, "", object_name="filter_count")
        self.count_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.reset_btn = hp.make_btn(self, "Reset", tooltip="Remove all conditions", func=self.clear)
        hp.make_v_layout(
            self._root,
            hp.make_h_layout(self.count_label, self.reset_btn, spacing=6, margin=(4, 0, 4, 0), stretch_id=0),
            parent=self,
            spacing=6,
            margin=0,
        ).setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.set_data(df)

    # ------------------------------------------------------------------
    # Table
    # ------------------------------------------------------------------

    def set_data(self, df: ty.Any) -> None:
        """Set the table to filter, or None. The conditions stay, and a table bound before is let go."""
        self._release_table()
        self._load(None if df is None else as_dataframe(df))

    def set_table(self, table: QtDataFrameWidget | None) -> None:
        """Filter the rows of a table widget and follow its data. ``None`` lets go of the table and shows all its rows.

        Column filters, hidden rows and sorting of the table keep working on top of the conditions.
        """
        self._release_table()
        self._table = table
        if table is None:
            self._load(None)
            return
        table.evt_data_changed.connect(self._on_table_data)
        table.destroyed.connect(self._on_table_destroyed)
        self._on_table_data()

    def mask(self) -> np.ndarray:
        """Return a boolean array with True for every row that matches the conditions as shown."""
        df = self._info.df
        return np.empty(0, dtype=bool) if df is None else self.filter.mask(df)

    def _on_table_data(self) -> None:
        """Take over the data of the bound table, and watch its cells for edits."""
        if self._table is None:
            return
        self._release_cells()
        proxy_model = self._table.proxyModel()
        self._cells = proxy_model.source_model
        self._cells.dataChanged.connect(self._on_cells_changed)
        self._load(proxy_model.dataFrame())

    def _on_cells_changed(self, *_args: ty.Any) -> None:
        self._info.forget_values()
        self._timer.start()

    def _on_table_destroyed(self, *_args: ty.Any) -> None:
        self._table = self._cells = None

    def _release_cells(self) -> None:
        if self._cells is not None:
            with suppress(RuntimeError, TypeError):  # the model is already deleted
                self._cells.dataChanged.disconnect(self._on_cells_changed)
        self._cells = None

    def _release_table(self) -> None:
        self._release_cells()
        if self._table is not None:
            with suppress(RuntimeError, TypeError):  # the table is already deleted
                self._table.evt_data_changed.disconnect(self._on_table_data)
                self._table.destroyed.disconnect(self._on_table_destroyed)
                self._table.set_row_mask(None)
        self._table = None

    def _load(self, df: pd.DataFrame | None) -> None:
        group = self.filter
        self._info.set_data(df)
        self._show(group)

    # ------------------------------------------------------------------
    # Filter
    # ------------------------------------------------------------------

    @property
    def filter(self) -> FilterGroup:
        """Conditions as shown, including unfinished and disabled ones. Changing the result changes nothing here."""
        return self._root.group()

    def set_filter(self, group: FilterGroup) -> None:
        """Replace the conditions. Emits ``evt_filter_changed`` when they differ."""
        if group != self.filter:
            self._show(group)

    def clear(self, *_args: ty.Any) -> None:
        """Remove all conditions."""
        self.set_filter(FilterGroup())

    def _show(self, group: FilterGroup) -> None:
        self.setUpdatesEnabled(False)
        try:
            self._root.set_group(group)
            self._order_tabs()
            self._apply()
        finally:
            self.setUpdatesEnabled(True)

    def _on_changed(self, typing: bool) -> None:
        if typing:
            self._timer.start()
        else:
            self._order_tabs()
            self._apply()

    def _order_tabs(self) -> None:
        """Let Tab follow the reading order, since conditions and editors are created in any order."""
        widgets = [*self._root.tab_widgets(), self.saved_btn, self.reset_btn]
        for first, second in zip(widgets, widgets[1:]):
            QWidget.setTabOrder(first, second)

    def _apply(self) -> None:
        """Filter the bound table, update the count and tell listeners when the conditions changed."""
        self._timer.stop()
        group = self.filter
        ignored = self._root.show_problems()
        mask = None if self._info.df is None else group.mask(self._info.df)
        self._update_footer(group, mask, ignored)
        if self._table is not None and mask is not None:
            self._table.set_row_mask(None if mask.all() else mask)
        if group != self._applied:
            self._applied = group
            self.evt_filter_changed.emit(group)

    def _update_footer(self, group: FilterGroup, mask: np.ndarray | None, ignored: int) -> None:
        text = "" if mask is None else f"{np.count_nonzero(mask):,} of {mask.size:,} rows match"
        if ignored and mask is not None:
            text += f". {ignored} outlined condition{'s are' if ignored > 1 else ' is'} ignored."
        self.count_label.setText(self._save_problem or text)
        self.count_label.setToolTip(self._save_problem or group.describe())
        self._save_problem = ""
        self.reset_btn.setEnabled(group != FilterGroup())

    # ------------------------------------------------------------------
    # Saved filters
    # ------------------------------------------------------------------

    @property
    def saved_filters(self) -> dict[str, FilterGroup]:
        """Saved filters by name."""
        return dict(self._saved)

    def save_filter(self, name: str, group: FilterGroup | None = None) -> None:
        """Save the conditions as shown, or `group`, under a name. An existing filter of that name is replaced."""
        self._reload_saved()
        self._saved[name] = FilterGroup.from_dict((group or self.filter).to_dict())
        self._write_saved()

    def load_filter(self, name: str) -> None:
        """Replace the conditions with a saved filter. Raises KeyError when there is no such filter."""
        self.set_filter(self._saved[name])

    def rename_filter(self, name: str, new_name: str) -> None:
        """Rename a saved filter. An existing filter with the new name is replaced."""
        self._reload_saved()
        if name in self._saved and name != new_name:
            self._saved.pop(new_name, None)
            self._saved = {new_name if key == name else key: group for key, group in self._saved.items()}
            self._write_saved()

    def delete_filter(self, name: str) -> None:
        """Delete a saved filter."""
        self._reload_saved()
        if self._saved.pop(name, None) is not None:
            self._write_saved()

    def _reload_saved(self) -> None:
        """Read the file again, since another window may have changed it."""
        if self._filters_path is not None:
            self._saved = load_filters(self._filters_path)

    def _write_saved(self) -> None:
        if self._filters_path is None:
            return
        try:
            save_filters(self._filters_path, self._saved)
        except OSError as error:
            logger.warning(f"Could not write saved filters to '{self._filters_path}': {error}")
            self._save_problem = f"Could not write '{self._filters_path}'. Saved filters last until this is closed."
            self._filters_path = None
            self._apply()

    def _show_saved_menu(self, *_args: ty.Any) -> None:
        self._reload_saved()
        menu = hp.delete_menu_on_hide(self._make_saved_menu())
        menu.popup(self.saved_btn.mapToGlobal(QPoint(0, self.saved_btn.height())))

    def _make_saved_menu(self) -> QMenu:
        menu = hp.make_menu(self)
        menu.setToolTipsVisible(True)
        hp.make_menu_item(menu, "Save as...", menu=menu, func=self._on_save_as, disabled=not self._root.items)
        menu.addSeparator()
        if not self._saved:
            hp.make_menu_item(menu, "No saved filters yet", menu=menu, disabled=True)
            return menu
        for name, group in self._saved.items():
            self._add_name(menu, name, self.load_filter, group.describe())
        menu.addSeparator()
        rename_menu, delete_menu = hp.make_menu(menu, "Rename", menu), hp.make_menu(menu, "Delete", menu)
        for name in self._saved:
            self._add_name(rename_menu, name, self._on_rename)
            self._add_name(delete_menu, name, self._on_delete)
        return menu

    @staticmethod
    def _add_name(menu: QMenu, name: str, func: ty.Callable[[str], None], tooltip: str | None = None) -> None:
        def _triggered(_checked: bool = False) -> None:
            func(name)

        # an ampersand in a menu would underline the next letter
        hp.make_menu_item(menu, name.replace("&", "&&"), menu=menu, tooltip=tooltip, func=_triggered)

    def _ask_name(self, title: str, value: str = "") -> str | None:
        """Ask for a filter name, and confirm when it would replace another filter."""
        name = (hp.get_text(self, "Name of the filter", title, value) or "").strip()
        if not name or name == value:
            return None
        if name in self._saved and not hp.confirm(self, f"Replace the saved filter '{name}'?", "Replace filter"):
            return None
        return name

    def _on_save_as(self, *_args: ty.Any) -> None:
        name = self._ask_name("Save filter")
        if name is not None:
            self.save_filter(name)

    def _on_rename(self, name: str) -> None:
        new_name = self._ask_name("Rename filter", name)
        if new_name is not None:
            self.rename_filter(name, new_name)

    def _on_delete(self, name: str) -> None:
        if hp.confirm(self, f"Delete the saved filter '{name}'?", "Delete filter"):
            self.delete_filter(name)
