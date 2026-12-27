"""Tests for QtSampleAttributeEditor."""

from __future__ import annotations

from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QItemSelectionModel, QLocale, Qt
from qtpy.QtGui import QDoubleValidator
from qtpy.QtWidgets import QApplication, QInputDialog, QLineEdit, QMenu

import qtextra.widgets.qt_attribute_editor as attribute_editor
from qtextra.utils.sample_attributes import read_table
from qtextra.widgets.qt_attribute_editor import ADD_COLUMN, NAME_COLUMN, QtSampleAttributeEditor, _natural_key

DATA = {
    "S01": {"tag": "Kidney 1", "group": "control", "age": 12, "polarity": "positive"},
    "S02": {"tag": "Kidney 2", "group": "treated", "age": 9, "outlier": True, "polarity": "positive"},
    "S03": {"tag": "Liver 1", "group": "treated", "acquired": "2025-03-01", "Group": "x"},
}


@pytest.fixture
def editor(qtbot) -> QtSampleAttributeEditor:
    widget = QtSampleAttributeEditor(sample_label="Dataset", display_key="tag", hidden_keys=("polarity",))
    qtbot.addWidget(widget)
    widget.set_data(DATA)
    widget.resize(1200, 600)
    widget.show()
    return widget


def _select(editor: QtSampleAttributeEditor, samples: list[str], key: str | None = None) -> None:
    selection = editor.table.selectionModel()
    selection.clearSelection()
    column = editor.model.column_of(key) if key else 0
    for row in range(editor.proxy.rowCount()):
        index = editor.proxy.index(row, column)
        if editor.proxy.mapToSource(index).row() in [editor.store.samples.index(s) for s in samples]:
            flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
            selection.select(index, flags)
            selection.setCurrentIndex(index, QItemSelectionModel.SelectionFlag.NoUpdate)


def test_columns_and_hidden_keys(editor):
    keys = [editor.model.key_at(c) for c in range(editor.model.columnCount())]
    assert keys[0] == NAME_COLUMN
    assert keys[1] == "tag"
    assert keys[-1] == ADD_COLUMN
    assert "polarity" not in keys
    editor.show_hidden.setChecked(True)
    assert editor.model.column_of("polarity") > 0
    assert editor.model.headerData(1, Qt.Orientation.Horizontal) == "Display name"
    # first non-display attribute is shown in the palette
    assert editor.current_attribute() == "group"


def test_apply_to_selection_and_save(editor):
    _select(editor, ["S01", "S03"])
    assert editor.palette_panel.n_selected == 2
    assert editor.apply_to_selection("sham") == 2
    assert editor.is_dirty()
    assert editor.save_btn.text() == "Save (2)"
    assert editor.legend.isVisible()

    assert editor.apply_to_selection("x", key="polarity") == 0  # read-only: nothing changes

    saved = []
    editor.evt_save_requested.connect(saved.append)
    editor.save_btn.click()
    assert saved == [{"S01": {"group": "sham"}, "S03": {"group": "sham"}}]

    editor.set_failed({"S03": "read-only file"})
    editor.mark_saved(["S01"])
    assert editor.changes() == {"S03": {"group": "sham"}}
    assert editor.model.failed == {"S03": "read-only file"}
    editor.mark_saved()
    assert not editor.is_dirty()
    assert not editor.model.failed
    assert not editor.legend.isVisible()


def test_palette_value_click_applies(editor):
    _select(editor, ["S01"])
    editor.palette_panel.values.bar("treated").evt_clicked.emit("treated")
    assert editor.data()["S01"]["group"] == "treated"


def test_invalid_number_is_reported(editor):
    _select(editor, ["S01"])
    editor.set_current_attribute("age")
    assert editor.apply_to_selection("old") == 0
    assert "not a number" in editor.status_left.text()


def test_header_click_selects_and_sorts(editor):
    column = editor.model.column_of("age")
    editor.header.sectionClicked.emit(column)
    assert editor.current_attribute() == "age"
    assert editor.header.sort_key == "age"
    order = [editor.store.samples[editor.proxy.mapToSource(editor.proxy.index(r, 0)).row()] for r in range(3)]
    assert order == ["S02", "S01", "S03"]  # 9, 12, empty last
    editor.header.sectionClicked.emit(column)
    order = [editor.store.samples[editor.proxy.mapToSource(editor.proxy.index(r, 0)).row()] for r in range(3)]
    assert order == ["S01", "S02", "S03"]  # descending, empty still last
    editor.header.sectionClicked.emit(column)
    assert editor.header.sort_key is None


def test_text_sorts_naturally(editor):
    editor.set_data({"a": {"tag": "Kidney 19"}, "b": {"tag": "kidney 2"}, "c": {"tag": "Kidney 3"}})
    editor.sort_by("tag")
    order = [editor.store.samples[editor.proxy.mapToSource(editor.proxy.index(r, 0)).row()] for r in range(3)]
    assert order == ["b", "c", "a"]


def test_current_cell_switches_palette(editor):
    index = editor.proxy.index(0, editor.model.column_of("acquired"))
    editor.table.setCurrentIndex(index)
    assert editor.current_attribute() == "acquired"
    assert editor.palette_panel.date_row.isVisibleTo(editor.palette_panel)


def test_palette_without_value_list(editor):
    editor.set_current_attribute("tag")
    palette = editor.palette_panel
    assert len(palette.values) == 0
    # the empty list keeps its place (and stretch) so the panel stays packed at the top
    assert palette.values_scroll.isVisibleTo(palette)
    assert palette.value_edit.isVisibleTo(palette)
    assert "enter a value below" in palette.hint.text()
    _select(editor, ["S01"])
    editor.palette_panel.value_edit.setText("Renamed")
    editor.palette_panel._on_value_entered()
    assert editor.data()["S01"]["tag"] == "Renamed"


def test_case_duplicate_merge_from_palette(editor):
    editor.set_current_attribute("group")
    assert editor.palette_panel.issue_card.isVisibleTo(editor.palette_panel)
    assert "letter case" in editor.header.tooltip_for(editor.model.column_of("group"))
    editor.palette_panel.issue_btn.click()
    assert editor.model.column_of("Group") == -1
    assert editor.current_attribute() == "group"
    assert not editor.palette_panel.issue_card.isVisibleTo(editor.palette_panel)


def test_add_rename_delete_attribute(editor):
    assert editor.add_attribute("batch", "number")
    assert editor.current_attribute() == "batch"
    assert editor.model.column_of("batch") > 0
    assert editor.rename_attribute("batch", "run")
    assert editor.current_attribute() == "run"
    assert editor.delete_attribute("run")
    assert editor.model.column_of("run") == -1
    editor.undo()
    assert editor.model.column_of("run") > 0


def test_tag_toggle_and_delete_key(editor, qtbot):
    _select(editor, ["S01", "S02"], key="outlier")
    editor.set_current_attribute("outlier")
    assert editor.apply_to_selection(True) == 1
    assert editor.data()["S01"]["outlier"] is True
    qtbot.keyClick(editor.table, Qt.Key.Key_Delete)
    assert "outlier" not in editor.data()["S01"]
    assert editor.model.column_of("outlier") > 0  # column stays


def test_paste_block_and_fill(editor):
    _select(editor, ["S01"], key="group")
    assert editor.paste("a\t1\nb\t2") == 4
    rows = [editor.store.samples[editor.proxy.mapToSource(editor.proxy.index(r, 0)).row()] for r in range(2)]
    assert [editor.data()[s]["group"] for s in rows] == ["a", "b"]
    assert [editor.data()[s]["age"] for s in rows] == [1, 2]

    _select(editor, ["S01", "S02", "S03"], key="group")
    assert editor.paste("same") == 3
    assert {v["group"] for v in editor.data().values()} == {"same"}
    editor.undo()  # one step undoes the whole fill
    assert [editor.data()[s]["group"] for s in ("S01", "S02", "S03")] == ["a", "b", "treated"]


def test_copy_selection(editor):
    _select(editor, ["S02"])
    editor.copy_selection()
    lines = QApplication.clipboard().text().splitlines()
    assert lines[0].split("\t")[:3] == ["Dataset", "Display name", "group"]
    assert lines[1].split("\t")[:3] == ["S02", "Kidney 2", "treated"]


def test_filter_and_search(editor):
    editor.set_filter("group", {"treated"})
    assert editor.proxy.rowCount() == 2
    editor.search.setText("liver")
    assert editor.proxy.rowCount() == 1
    editor.search.setText("")
    editor.set_filter("group", None)
    assert editor.proxy.rowCount() == 3


def test_import_and_export(editor, tmp_path):
    path = tmp_path / "out.tsv"
    editor.export_table(path)
    text = path.read_text()
    assert text.splitlines()[0].split("\t")[:3] == ["dataset", "tag", "group"]

    sheet = tmp_path / "sheet.csv"
    sheet.write_text("dataset,group,dose\nS01,sham,1\nS02,,2\nnope,x,1\n")
    plan = editor.plan_import(sheet)
    assert plan.unmatched == ["nope"]
    assert editor.apply_import(plan, ["dose"]) == 2
    assert editor.data()["S01"]["dose"] == 1
    assert editor.data()["S01"]["group"] == "control"
    assert editor.model.column_of("dose") > 0


def test_header_actions_and_toolbar_hook(editor):
    calls = []
    editor.add_header_action("Use for outlines", calls.append, enabled=lambda key: key != "age")
    assert editor._header_actions[0][0] == "Use for outlines"
    editor._header_actions[0][1]("group")
    assert calls == ["group"]
    from qtpy.QtWidgets import QLabel

    label = QLabel("source")
    editor.add_toolbar_widget(label)
    assert label.parent() is editor


def test_colors(editor):
    seen = []
    editor.evt_color_changed.connect(lambda value, color: seen.append((value, color)))
    editor.set_colors({"control": "#000000"})
    assert editor.colors()["control"] == "#000000"
    editor.palette_panel.values.bar("treated").evt_color_changed.emit("treated", "#123456")
    assert editor.colors()["treated"] == "#123456"
    assert seen == [("treated", "#123456")]


def test_save_acknowledges_submitted_value_and_leaves_later_edit_pending(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="group")
    requests = []
    editor.evt_save_requested.connect(requests.append)
    editor.apply_to_selection("submitted")
    editor.save_btn.click()
    editor.apply_to_selection("new edit")
    editor.save_btn.click()
    assert requests == [{"S01": {"group": "submitted"}}]
    assert not editor.save_btn.isEnabled()

    editor.mark_saved(["S01"])
    assert editor.changes() == {"S01": {"group": "new edit"}}
    assert editor.save_btn.isEnabled()
    editor.revert()
    assert editor.data()["S01"]["group"] == "submitted"


def test_save_acknowledges_removal_without_saving_later_edits(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="group")
    assert editor.apply_to_selection(None) == 1
    editor.save_btn.click()
    _select(editor, ["S01"], key="group")
    assert editor.apply_to_selection("restored") == 1
    assert editor.apply_to_selection(15, key="age") == 1
    editor.mark_saved()
    assert editor.changes() == {"S01": {"age": 15, "group": "restored"}}
    editor.revert()
    assert editor.data()["S01"]["age"] == 12
    assert "group" not in editor.data()["S01"]


def test_failed_save_can_be_retried(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="group")
    editor.apply_to_selection("pending")
    editor.save_btn.click()
    editor.set_failed({"S01": "read-only file"})
    assert editor.changes() == {"S01": {"group": "pending"}}
    assert editor.save_btn.isEnabled()
    editor.save_btn.click()
    editor.mark_saved()
    assert not editor.is_dirty()
    assert not editor.model.failed


def test_save_acknowledgement_ignores_replaced_samples(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="group")
    editor.apply_to_selection("submitted")
    editor.save_btn.click()
    editor.set_data({"S01": {"group": "loaded"}})
    _select(editor, ["S01"], key="group")
    editor.apply_to_selection("new edit")
    editor.mark_saved(["S01"])
    assert editor.changes() == {"S01": {"group": "new edit"}}
    editor.revert()
    assert editor.data()["S01"]["group"] == "loaded"


def test_sort_names_with_superscript_digits(editor: QtSampleAttributeEditor) -> None:
    # Check the helper before calling into Qt, where a comparator exception can abort the process.
    assert _natural_key("sample2²") < _natural_key("sample2³")
    editor.set_data({"sample2³": {}, "sample14": {}, "sample2²": {}})
    editor.sort_by(NAME_COLUMN)
    assert [editor._sample_at(row) for row in range(3)] == ["sample2²", "sample2³", "sample14"]


@pytest.mark.parametrize(
    ("order", "expected"),
    [
        (Qt.SortOrder.AscendingOrder, ["smaller", "larger", "text", "empty"]),
        (Qt.SortOrder.DescendingOrder, ["text", "larger", "smaller", "empty"]),
    ],
)
def test_sort_mixed_values_consistently(
    editor: QtSampleAttributeEditor, order: Qt.SortOrder, expected: list[str]
) -> None:
    editor.set_data({"text": {"dose": "2.7"}, "larger": {"dose": 2.5}, "empty": {}, "smaller": {"dose": 2.11}})
    editor.sort_by("dose", order)
    assert [editor._sample_at(row) for row in range(4)] == expected


def test_commit_unchanged_number_preserves_precision(editor: QtSampleAttributeEditor, qtbot: QtBot) -> None:
    value = 1.234567890123
    editor.set_data({"S01": {"dose": value}})
    index = editor.proxy.index(0, editor.model.column_of("dose"))
    editor.table.setCurrentIndex(index)
    editor.table.edit(index)
    line = editor.table.findChild(QLineEdit)
    assert line.text() == str(value)
    with qtbot.waitSignal(editor.table.itemDelegate().commitData):
        qtbot.keyClick(line, Qt.Key.Key_Return)
    assert editor.data()["S01"]["dose"] == value
    assert editor.changes() == {}


def test_numeric_inputs_use_the_store_decimal_format(editor: QtSampleAttributeEditor, qtbot: QtBot) -> None:
    locale = QLocale()
    QLocale.setDefault(QLocale("de_DE"))
    try:
        _select(editor, ["S01"], key="age")
        index = editor.table.currentIndex()
        editor.table.edit(index)
        line = editor.table.findChild(QLineEdit)
        palette = editor.palette_panel.value_edit
        for field in (line, palette):
            field.setText("1,25")
            assert not field.hasAcceptableInput()
            field.setText("1.25")
            assert field.hasAcceptableInput()
        with qtbot.waitSignal(editor.table.itemDelegate().commitData):
            qtbot.keyClick(line, Qt.Key.Key_Return)
        assert editor.data()["S01"]["age"] == 1.25
        palette.setText("2.5")
        qtbot.keyClick(palette, Qt.Key.Key_Return)
        assert editor.data()["S01"]["age"] == 2.5
    finally:
        QLocale.setDefault(locale)


def test_import_matches_using_the_configured_sample_header(qtbot: QtBot, tmp_path: Path) -> None:
    editor = QtSampleAttributeEditor(sample_label="Specimen")
    qtbot.addWidget(editor)
    editor.set_data({"S01": {"id": "study-a", "group": "exported"}})
    path = tmp_path / "table.csv"
    editor.export_table(path)
    editor.set_data({"S01": {"id": "study-a", "group": "original"}})
    plan = editor.plan_import(path)
    assert plan.id_column == "specimen"
    assert editor.apply_import(plan) == 1
    assert editor.data()["S01"]["group"] == "exported"


def test_export_distinguishes_sample_ids_from_attributes_with_the_same_header(
    editor: QtSampleAttributeEditor, tmp_path: Path
) -> None:
    editor.set_data({"S01": {"dataset": "exported"}})
    path = tmp_path / "table.csv"
    editor.export_table(path)
    header, _ = read_table(path)
    assert header == ["dataset (sample id 1)", "tag", "dataset"]
    editor.set_data({"S01": {"dataset": "original"}})
    plan = editor.plan_import(path)
    assert editor.apply_import(plan) == 1
    assert editor.data()["S01"]["dataset"] == "exported"


def test_numeric_paste_skips_non_finite_values(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="age")
    assert editor.paste("NaN\n1e999") == 0
    assert editor.changes() == {}


def test_palette_and_filter_distinguish_mixed_values(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {"mixed": True}, "B": {"mixed": 1}})
    editor.set_current_attribute("mixed")
    assert editor.palette_panel.values.bar(True).currentCount() == 1
    assert type(editor.palette_panel.values.bar(1).value) is int
    editor.set_filter("mixed", [1])
    assert editor.proxy.rowCount() == 1
    assert editor._sample_at(0) == "B"


def test_filter_menu_can_clear_filter_after_last_value_is_removed(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {"group": "control"}, "B": {}})
    editor.set_filter("group", ["control"])
    _select(editor, ["A"], key="group")
    assert editor.apply_to_selection(None) == 1
    assert editor.proxy.rowCount() == 0
    menu = QMenu(editor)
    editor._add_filter_menu(menu, "group")
    clear = menu.actions()[0].menu().actions()[0]
    assert clear.text() == "Show all"
    clear.trigger()
    assert editor.proxy.rowCount() == 2


def test_false_tag_is_not_counted_as_tagged(editor: QtSampleAttributeEditor, qtbot: QtBot) -> None:
    editor.set_data({"A": {"flag": False}, "B": {"flag": True}, "C": {}})
    editor.set_current_attribute("flag")
    assert editor.palette_panel.values.bar(True).currentCount() == 1
    column = editor.model.column_of("flag")
    assert "Set on 1 of 3" in editor.header.tooltip_for(column)
    index = editor.proxy.index(0, column)
    qtbot.mouseClick(editor.table.viewport(), Qt.MouseButton.LeftButton, pos=editor.table.visualRect(index).center())
    assert editor.data()["A"]["flag"] is True
    assert editor.palette_panel.values.bar(True).currentCount() == 2


def test_model_reset_updates_palette_selection(editor: QtSampleAttributeEditor) -> None:
    _select(editor, ["S01"], key="group")
    assert editor.palette_panel.n_selected == 1
    editor.add_attribute("dose", "number")
    assert editor.selected_samples() == []
    assert editor.palette_panel.n_selected == 0
    assert not editor.palette_panel.value_edit.isEnabled()


def test_palette_reuses_numeric_validator_across_refreshes(editor: QtSampleAttributeEditor) -> None:
    editor.set_current_attribute("age")
    line = editor.palette_panel.value_edit
    original = line.validator()
    for key in ("group", "age", "age"):
        editor.set_current_attribute(key)
    assert line.validator() is original
    assert line.findChildren(QDoubleValidator) == [original]


def test_reject_incompatible_merge_into_number_column(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {"note": "unknown"}, "B": {}})
    editor.add_attribute("dose", "number")
    _select(editor, ["B"], key="dose")
    assert editor.apply_to_selection(10) == 1
    assert not editor.merge_attributes("note", "dose")
    assert editor.data() == {"A": {"note": "unknown"}, "B": {"dose": 10}}
    assert "target column type" in editor.status_left.text()


def test_reloaded_incompatible_value_does_not_break_number_palette(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {}, "B": {}})
    editor.add_attribute("dose", "number")
    _select(editor, ["B"], key="dose")
    assert editor.apply_to_selection(10) == 1
    editor.reload_sample("A", {"dose": "unknown"})
    assert editor.data()["A"]["dose"] == "unknown"
    assert "mean 10" in editor.palette_panel.summary.text()


def test_import_prefers_leading_recognized_id_with_configured_name_elsewhere(
    editor: QtSampleAttributeEditor, tmp_path: Path
) -> None:
    editor.set_data({"A": {}, "B": {}})
    path = tmp_path / "table.csv"
    path.write_text("sample,dataset,group\nA,B,for A\nB,A,for B\n")
    plan = editor.plan_import(path)
    assert plan.id_column == "sample"
    assert editor.apply_import(plan) == 4
    assert editor.data() == {"A": {"dataset": "B", "group": "for A"}, "B": {"dataset": "A", "group": "for B"}}
    assert editor.plan_import(path, id_column="dataset").matched == {"B": "B", "A": "A"}


def test_import_button_uses_the_selected_id_column(
    editor: QtSampleAttributeEditor, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    editor.set_data({"A": {}, "B": {}})
    path = tmp_path / "table.csv"
    path.write_text("sample,dataset,group\nA,B,edit\n")
    monkeypatch.setattr(attribute_editor.hp, "get_filename", lambda *args, **kwargs: str(path))

    def pick_column(
        _parent: QtSampleAttributeEditor, _title: str, _label: str, choices: list[str], *_: object
    ) -> tuple[str, bool]:
        assert choices == ["sample", "dataset"]
        return "dataset", True

    monkeypatch.setattr(QInputDialog, "getItem", pick_column)
    monkeypatch.setattr(attribute_editor.SampleAttributeImportDialog, "exec", lambda _: True)
    editor.import_btn.click()
    assert editor.data() == {"A": {}, "B": {"sample": "A", "group": "edit"}}


def test_save_keeps_submitted_kind_if_column_is_deleted_before_ack(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {}})
    editor.add_attribute("comment", "text")
    _select(editor, ["A"], key="comment")
    assert editor.apply_to_selection("2025-03-01") == 1
    editor.save_btn.click()
    assert editor.delete_attribute("comment")
    editor.mark_saved()
    assert editor.changes() == {"A": {"comment": None}}
    editor.revert()
    assert editor.data() == {"A": {"comment": "2025-03-01"}}
    assert editor.store.kind_of("comment") == "text"


def test_cancelling_an_old_save_unblocks_a_replacement_dataset(editor: QtSampleAttributeEditor) -> None:
    requests = []
    editor.evt_save_requested.connect(requests.append)
    _select(editor, ["S01"], key="group")
    assert editor.apply_to_selection("submitted") == 1
    editor.save_btn.click()
    editor.set_data({"new sample": {"group": "loaded"}})
    _select(editor, ["new sample"], key="group")
    assert editor.apply_to_selection("new edit") == 1
    assert not editor.save_btn.isEnabled()
    editor.cancel_save()
    assert editor.save_btn.isEnabled()
    editor.save_btn.click()
    assert requests == [{"S01": {"group": "submitted"}}, {"new sample": {"group": "new edit"}}]
    editor.mark_saved()
    assert not editor.is_dirty()


def test_palette_and_filter_labels_distinguish_equal_looking_values(editor: QtSampleAttributeEditor) -> None:
    editor.set_data({"A": {"mixed": 1}, "B": {"mixed": 1.0}, "C": {"mixed": True}, "D": {"mixed": "1"}})
    editor.set_current_attribute("mixed")
    labels = [bar.currentLabel() for bar in editor.palette_panel.values.bars()]
    assert set(labels) == {"1", "1.0", "True", "'1'"}
    menu = QMenu(editor)
    editor._add_filter_menu(menu, "mixed")
    actions = menu.actions()[0].menu().actions()
    assert [action.text() for action in actions] == labels
