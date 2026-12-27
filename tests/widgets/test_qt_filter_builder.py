"""Tests for QtFilterBuilder."""

from __future__ import annotations

import gc
import json
import weakref
from pathlib import Path

import numpy as np
import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QCoreApplication, QEvent, Qt
from qtpy.QtWidgets import QApplication

import qtextra.helpers as hp
from qtextra.utils.filters import FilterGroup, FilterRule

pd = pytest.importorskip("pandas")

from qtextra.widgets.qt_combobox_search import QtSearchableComboBox  # noqa: E402
from qtextra.widgets.qt_filter_builder import MAX_CHOICES, QtFilterBuilder, _RuleRow  # noqa: E402
from qtextra.widgets.qt_table_view_dataframe import QtDataFrameWidget  # noqa: E402


@pytest.fixture
def df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "mz": [700.0, 750.0, 800.0, 850.0],
            "fdr": [0.01, 0.2, 0.05, np.nan],
            "class": ["PC", "PE", "PC", "SM"],
            "flag": [True, False, False, True],
        }
    )


@pytest.fixture
def builder(qtbot: QtBot, df: pd.DataFrame) -> QtFilterBuilder:
    widget = QtFilterBuilder(None, df)
    qtbot.addWidget(widget)
    widget.show()
    return widget


@pytest.fixture
def emitted(builder: QtFilterBuilder) -> list[FilterGroup]:
    groups: list[FilterGroup] = []
    builder.evt_filter_changed.connect(groups.append)
    return groups


def _row(builder: QtFilterBuilder, index: int = 0) -> _RuleRow:
    row = builder._root.items[index]
    assert isinstance(row, _RuleRow)
    return row


def _show(builder: QtFilterBuilder, *rules: FilterRule | FilterGroup) -> None:
    builder.setFilter(FilterGroup("all", list(rules)))


def test_starts_empty_with_a_hint(builder: QtFilterBuilder) -> None:
    assert builder.filter() == FilterGroup()
    assert builder._root.hint_label.isVisible()
    assert "No conditions yet" in builder._root.hint_label.text()
    assert builder.count_label.text() == "4 of 4 rows match"
    assert not builder.reset_btn.isEnabled()
    assert builder.rowMask().all()


def test_without_a_table_nothing_can_be_added(qtbot: QtBot) -> None:
    widget = QtFilterBuilder(None)
    qtbot.addWidget(widget)
    assert not widget._root.add_rule_btn.isEnabled()
    assert "no table" in widget._root.hint_label.text()
    assert widget.rowMask().size == 0


def test_qt_mask_is_not_hidden(builder: QtFilterBuilder) -> None:
    assert builder.mask().isEmpty()


def test_set_filter_round_trips_and_emits_once(builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    group = FilterGroup(
        "any",
        [
            FilterRule("mz", "between", [700, 900.5]),
            FilterRule("fdr", "is empty", enabled=False),
            FilterRule("flag", "is true"),
            FilterGroup("all", [FilterRule("class", "is one of", ["PC", "SM"]), FilterRule("class", "contains", " a")]),
        ],
    )
    builder.setFilter(group)
    builder.setFilter(group)
    assert builder.filter() == group
    assert emitted == [group]
    builder.clear()
    builder.clear()
    assert emitted == [group, FilterGroup()]


def test_the_count_and_mask_follow_the_filter(builder: QtFilterBuilder) -> None:
    _show(builder, FilterRule("mz", ">", 700), FilterRule("class", "is one of", ["PC"]))
    assert builder.count_label.text() == "1 of 4 rows match"
    assert builder.rowMask().tolist() == [False, False, True, False]


def test_typed_values_apply_after_a_pause(qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("mz", ">"))
    emitted.clear()
    with qtbot.waitSignal(builder.evt_filter_changed):
        qtbot.keyClicks(_row(builder)._editors[0], "750")
        assert emitted == []
    assert [group.rules[0].value for group in emitted] == [750]


def test_enter_applies_a_typed_value_at_once(
    qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]
) -> None:
    _show(builder, FilterRule("mz", ">"))
    emitted.clear()
    editor = _row(builder)._editors[0]
    qtbot.keyClicks(editor, "750")
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert len(emitted) == 1
    assert not builder._timer.isActive()


def test_retyping_the_same_number_is_not_a_change(
    qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]
) -> None:
    _show(builder, FilterRule("mz", ">", 700))
    emitted.clear()
    editor = _row(builder)._editors[0]
    editor.end(False)
    qtbot.keyClicks(editor, ".0")
    assert editor.text() == "700.0"
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert emitted == []


def test_unusable_conditions_are_outlined_and_explained(builder: QtFilterBuilder) -> None:
    _show(
        builder,
        FilterRule("mz", ">", "7oo"),
        FilterRule("lost", "=", 1),
        FilterRule("class", "matches regex", "(", enabled=False),
        FilterRule("mz", "<", 800),
    )
    rows = [_row(builder, index) for index in range(4)]
    assert [bool(row.property("invalid")) for row in rows] == [True, True, False, False]
    assert "not a number" in rows[0].toolTip()
    assert "no column 'lost'" in rows[1].toolTip()
    assert builder.count_label.text() == "2 of 4 rows match. 2 outlined conditions are ignored."
    rows[0]._editors[0].setText("700")
    rows[0]._editors[0].returnPressed.emit()
    assert not rows[0].property("invalid")
    assert rows[0].toolTip() == ""


def test_add_duplicate_and_remove(qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    qtbot.mouseClick(builder._root.add_rule_btn, Qt.MouseButton.LeftButton)
    assert builder.filter().rules == [FilterRule("mz", ">=")]
    assert not builder._root.hint_label.isVisible()
    _row(builder)._editors[0].setText("750")
    _row(builder)._duplicate()
    assert builder.filter().rules == [FilterRule("mz", ">=", 750)] * 2
    _row(builder)._remove()
    _row(builder)._remove()
    assert builder.filter() == FilterGroup()
    assert len(emitted) == 4
    assert builder._root.hint_label.isVisible()


def test_add_group_uses_the_other_mode(builder: QtFilterBuilder) -> None:
    builder._root._on_add_group()
    nested = builder._root.items[0]
    assert builder.filter() == FilterGroup("all", [FilterGroup("any", [FilterRule("mz", ">=")])])
    assert nested.add_group_btn is None
    nested.items[0]._remove()
    assert "no effect" in nested.hint_label.text()
    assert builder.rowMask().all()
    nested._on_remove_clicked()
    assert builder.filter() == FilterGroup()


def test_match_any(qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("mz", "<", 750), FilterRule("mz", ">", 800))
    emitted.clear()
    all_button, any_button = builder._root.mode_toggle.buttonList()
    qtbot.mouseClick(all_button, Qt.MouseButton.LeftButton)
    assert emitted == []
    qtbot.mouseClick(any_button, Qt.MouseButton.LeftButton)
    assert [group.mode for group in emitted] == ["any"]
    assert builder.rowMask().tolist() == [True, False, False, True]


def test_match_any_again_after_reset(qtbot: QtBot, builder: QtFilterBuilder) -> None:
    rules = FilterRule("mz", "<", 750), FilterRule("mz", ">", 800)
    any_button = builder._root.mode_toggle.buttonList()[1]
    for _ in range(2):
        builder.clear()
        _show(builder, *rules)
        qtbot.mouseClick(any_button, Qt.MouseButton.LeftButton)
        assert builder.count_label.text() == "2 of 4 rows match"


def test_disabled_condition(builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("mz", "<", 750))
    _row(builder).enabled_check.click()
    assert builder.filter().rules[0].enabled is False
    assert builder.rowMask().all()
    assert not _row(builder)._editor.isEnabled()
    assert len(emitted) == 2


def test_changing_the_column_keeps_what_fits(builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("mz", "<=", 750))
    row = _row(builder)
    row.column_combo.setCurrentText("fdr")
    assert row.rule() == FilterRule("fdr", "<=", 750)
    row.column_combo.setCurrentText("class")
    assert row.rule() == FilterRule("class", "is one of", [])
    row.column_combo.setCurrentText("flag")
    assert row.rule() == FilterRule("flag", "is true")
    assert row._editors == []
    assert len(emitted) == 4


def test_changing_the_operator_keeps_what_fits(builder: QtFilterBuilder) -> None:
    _show(builder, FilterRule("mz", ">", 750), FilterRule("class", "equals", "PC"))
    number, text = _row(builder, 0), _row(builder, 1)
    number.operator_combo.setCurrentText("between")
    assert number.rule().value == [750, None]
    number.operator_combo.setCurrentText("<")
    assert number.rule().value == 750
    number.operator_combo.setCurrentText("is empty")
    assert number.rule().value is None
    text.operator_combo.setCurrentText("is one of")
    assert text.rule().value == ["PC"]
    text.operator_combo.setCurrentText("contains")
    assert text.rule().value == "PC"


def test_pick_list_with_the_keyboard(qtbot: QtBot, builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("class", "is one of", ["PC", "gone"]))
    emitted.clear()
    picker = _row(builder)._editors[0]
    qtbot.keyClick(picker._btn, Qt.Key.Key_Space)
    search = picker._panel._search
    qtbot.waitUntil(picker._panel.isVisible)
    for text in ("sm", "gone"):
        search.clear()
        qtbot.keyClicks(search, text)
        qtbot.keyClick(search, Qt.Key.Key_Return)
    picker._panel.hide()
    assert builder.filter().rules[0].value == ["PC", "SM"]
    assert len(emitted) == 2


def test_long_pick_lists_are_cut(qtbot: QtBot) -> None:
    names = pd.DataFrame({"name": [f"lipid {index}" for index in range(MAX_CHOICES + 50)]})
    widget = QtFilterBuilder(None, names)
    qtbot.addWidget(widget)
    assert widget._info.default_rule().operator == "contains"
    _show(widget, FilterRule("name", "is one of", ["lipid 249"]))
    picker = _row(widget)._editors[0]
    assert len(picker._panel._rows) == MAX_CHOICES + 1
    assert "most common" in picker.toolTip()
    assert picker.selected() == ["lipid 249"]


def test_many_columns_can_be_searched(qtbot: QtBot) -> None:
    wide = pd.DataFrame(np.arange(40).reshape(2, 20), columns=[f"feature {index}" for index in range(20)])
    widget = QtFilterBuilder(None, wide)
    qtbot.addWidget(widget)
    _show(widget, FilterRule("feature 3", ">", 4))
    combo = _row(widget).column_combo
    assert isinstance(combo, QtSearchableComboBox)
    assert combo.currentText() == "feature 3"
    combo.setEditText("nonsense")
    combo.lineEdit().editingFinished.emit()
    assert combo.currentText() == "feature 3"
    combo.setCurrentIndex(combo.findText("feature 12"))
    assert widget.filter().rules == [FilterRule("feature 12", ">", 4)]


def test_new_data_keeps_the_conditions(builder: QtFilterBuilder, emitted: list[FilterGroup]) -> None:
    _show(builder, FilterRule("mz", ">", 700), FilterRule("class", "is one of", ["PC"]))
    emitted.clear()
    builder.setData(pd.DataFrame({"mz": [1, 1000]}))
    assert builder.filter().rules == [FilterRule("mz", ">", 700), FilterRule("class", "is one of", ["PC"])]
    assert builder.count_label.text() == "1 of 2 rows match. 1 outlined condition is ignored."
    assert emitted == []
    builder.setData(None)
    assert builder.count_label.text() == ""
    assert len(builder.filter().rules) == 2


def test_unusual_tables(qtbot: QtBot) -> None:
    table = pd.DataFrame([[1, 2, None, pd.NaT]], columns=["a", "a", 3, ("b", "c")])
    widget = QtFilterBuilder(None, table)
    qtbot.addWidget(widget)
    for name in ("a (2)", "3", "b / c"):
        widget._root._on_add_rule()
        _row(widget, -1).column_combo.setCurrentText(name)
        for index in range(_row(widget, -1).operator_combo.count()):
            _row(widget, -1).operator_combo.setCurrentIndex(index)
    widget.setData(table.iloc[:0])
    assert widget.count_label.text().startswith("0 of 0 rows match")


def test_polars_data(qtbot: QtBot, df: pd.DataFrame) -> None:
    pl = pytest.importorskip("polars")
    widget = QtFilterBuilder(None, pl.from_pandas(df))
    qtbot.addWidget(widget)
    _show(widget, FilterRule("class", "equals", "pc"))
    assert widget.rowMask().tolist() == [True, False, True, False]


def test_filters_a_table_and_follows_its_data(qtbot: QtBot, df: pd.DataFrame, builder: QtFilterBuilder) -> None:
    table = QtDataFrameWidget(None, df, editable=True)
    qtbot.addWidget(table)
    _show(builder, FilterRule("mz", ">", 700))
    builder.setTable(table)
    assert table.visible_rows() == [1, 2, 3]
    table.set_value_filter(2, ["PC"])
    assert table.visible_rows() == [2]
    table.clear_filters()

    table.set_data(pd.DataFrame({"mz": [900, 1, 800]}))
    assert table.visible_rows() == [0, 2]
    assert builder.count_label.text() == "2 of 3 rows match"

    model = table.proxyModel()
    assert model.setData(model.index(0, 0), 5, Qt.ItemDataRole.EditRole)
    qtbot.waitUntil(lambda: table.visible_rows() == [2])
    assert builder.count_label.text() == "1 of 3 rows match"

    builder.setTable(None)
    assert table.visible_rows() == [0, 1, 2]
    table.set_data(df)
    assert builder.rowMask().size == 0


def test_a_replaced_table_is_let_go(qtbot: QtBot, df: pd.DataFrame, builder: QtFilterBuilder) -> None:
    first, second = QtDataFrameWidget(None, df), QtDataFrameWidget(None, df)
    qtbot.addWidget(first)
    qtbot.addWidget(second)
    _show(builder, FilterRule("mz", ">", 800))
    builder.setTable(first)
    builder.setTable(second)
    assert first.visible_rows() == [0, 1, 2, 3]
    assert second.visible_rows() == [3]
    second.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    builder.clear()
    builder.setData(df)
    assert builder.count_label.text() == "4 of 4 rows match"


def test_saved_filters_are_shared_through_the_file(qtbot: QtBot, df: pd.DataFrame, tmp_path: Path) -> None:
    path = tmp_path / "filters.json"
    first, second = QtFilterBuilder(None, df, path), QtFilterBuilder(None, df, path)
    qtbot.addWidget(first)
    qtbot.addWidget(second)
    _show(first, FilterRule("mz", ">", 750))
    first.saveFilter("heavy")
    second.saveFilter("light", FilterGroup("all", [FilterRule("mz", "<", 750)]))
    assert list(json.loads(path.read_text())) == ["heavy", "light"]
    second.loadFilter("heavy")
    assert second.filter() == first.filter()
    second.renameFilter("heavy", "over 750")
    second.deleteFilter("light")
    second.deleteFilter("light")
    assert list(second.savedFilters()) == ["over 750"]
    assert list(QtFilterBuilder(second, df, path).savedFilters()) == ["over 750"]


def test_a_saved_filter_does_not_follow_later_edits(builder: QtFilterBuilder) -> None:
    group = FilterGroup("all", [FilterRule("mz", ">", 1)])
    builder.saveFilter("a", group)
    group.rules.clear()
    assert len(builder.savedFilters()["a"].rules) == 1


def test_a_corrupt_or_unwritable_file_never_raises(qtbot: QtBot, df: pd.DataFrame, tmp_path: Path) -> None:
    path = tmp_path / "filters.json"
    path.write_text("{oops")
    widget = QtFilterBuilder(None, df, path)
    qtbot.addWidget(widget)
    assert widget.savedFilters() == {}

    (tmp_path / "file").write_text("")
    blocked = QtFilterBuilder(None, df, tmp_path / "file" / "filters.json")
    qtbot.addWidget(blocked)
    blocked.saveFilter("a")
    assert "Could not write" in blocked.count_label.text()
    assert list(blocked.savedFilters()) == ["a"]
    blocked._root._on_add_rule()
    assert "rows match" in blocked.count_label.text()


def test_saved_filter_menu(qtbot: QtBot, builder: QtFilterBuilder, monkeypatch: pytest.MonkeyPatch) -> None:
    def _labels() -> list[str]:
        menu = builder._make_saved_menu()
        labels = [action.text() for action in menu.actions() if not action.isSeparator()]
        hp.delete_menu(menu)
        return labels

    assert _labels() == ["Save as...", "No saved filters yet"]
    _show(builder, FilterRule("mz", ">", 750))
    answers = iter(["  R&D ", "", None, "R&D", "renamed"])
    monkeypatch.setattr(hp, "get_text", lambda *_args, **_kwargs: next(answers))
    confirmed: list[str] = []
    monkeypatch.setattr(hp, "confirm", lambda _parent, message, *_args: bool(confirmed.append(message)))
    builder._on_save_as()
    assert _labels() == ["Save as...", "R&&D", "Rename", "Delete"]
    builder._on_save_as()
    builder._on_save_as()
    assert list(builder.savedFilters()) == ["R&D"]
    builder.clear()
    builder._on_save_as()  # the name exists and replacing it is declined
    assert confirmed == ["Replace the saved filter 'R&D'?"]
    assert builder.savedFilters()["R&D"].rules

    menu = builder._make_saved_menu()
    next(action for action in menu.actions() if action.text() == "R&&D").trigger()
    hp.delete_menu(menu)
    assert builder.filter().rules == [FilterRule("mz", ">", 750)]

    builder._on_rename("R&D")
    assert list(builder.savedFilters()) == ["renamed"]
    builder._on_delete("renamed")
    assert list(builder.savedFilters()) == ["renamed"]
    monkeypatch.setattr(hp, "confirm", lambda *_args: True)
    builder._on_delete("renamed")
    assert builder.savedFilters() == {}


def test_menu_opens_and_is_deleted_once_hidden(qtbot: QtBot, builder: QtFilterBuilder) -> None:
    qtbot.mouseClick(builder.saved_btn, Qt.MouseButton.LeftButton)
    menu = QApplication.activePopupWidget()
    assert menu is not None
    with qtbot.waitSignal(menu.destroyed):
        menu.hide()


def test_tab_follows_the_reading_order(builder: QtFilterBuilder) -> None:
    _show(builder, FilterRule("mz", ">", 1), FilterRule("class", "is one of", ["PC"]))
    first = _row(builder, 0)
    first._duplicate()
    first.operator_combo.setCurrentText("between")
    duplicate, last = _row(builder, 1), _row(builder, 2)
    wanted = [
        builder._root.add_rule_btn,
        first.column_combo,
        *first._editors,
        duplicate.enabled_check,
        *duplicate._editors,
        last._editors[0]._btn,
        last.remove_btn,
        builder.reset_btn,
    ]
    widget, seen = builder.nextInFocusChain(), []
    while widget is not builder:
        seen.append(widget)
        widget = widget.nextInFocusChain()
    positions = [seen.index(widget) for widget in wanted]
    assert positions == sorted(positions)
    assert all(widget.focusPolicy() & Qt.FocusPolicy.TabFocus for widget in wanted)


def test_values_show_their_start_and_long_columns_have_a_tooltip(builder: QtFilterBuilder) -> None:
    _show(builder, FilterRule("mz", ">", 123456789), FilterRule("mz", ">"))
    assert _row(builder, 0)._editors[0].cursorPosition() == 0
    assert _row(builder, 0).column_combo.toolTip() == "mz"
    assert _row(builder, 1).column_combo.toolTip() == _row(builder, 1).toolTip() != ""


def test_can_be_garbage_collected_while_its_table_lives(qtbot: QtBot, df: pd.DataFrame) -> None:
    table = QtDataFrameWidget(None, df)
    qtbot.addWidget(table)
    widget = QtFilterBuilder(None)
    widget.setTable(table)
    widget._root._on_add_rule()
    widget._timer.start()
    reference = weakref.ref(widget)
    widget.deleteLater()
    del widget
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    gc.collect()
    assert reference() is None
    table.set_data(df)
