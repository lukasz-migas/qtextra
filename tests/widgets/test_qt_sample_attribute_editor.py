"""Tests for QtSampleAttributeEditor."""

from __future__ import annotations

import pytest
from qtpy.QtCore import QItemSelectionModel, Qt
from qtpy.QtWidgets import QApplication

from qtextra.widgets.qt_sample_attribute_editor import ADD_COLUMN, NAME_COLUMN, QtSampleAttributeEditor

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
