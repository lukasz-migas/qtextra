"""Tests for the Qt-free sample attribute store."""

from __future__ import annotations

import pytest

from qtextra.utils.sample_attributes import (
    SampleAttributeStore,
    coerce_value,
    infer_kind,
    infer_text_kind,
    plan_import,
    read_table,
    write_table,
)


@pytest.fixture
def store() -> SampleAttributeStore:
    store = SampleAttributeStore(hidden_keys=("polarity",), display_key="tag")
    store.set_data(
        {
            "S01": {"tag": "Kidney 1", "group": "control", "age": 12, "polarity": "positive"},
            "S02": {"tag": "Kidney 2", "group": "treated", "age": 14, "outlier": True},
            "S03": {"tag": "Liver 1", "group": "treated", "acquired": "2025-03-01", "Group": "x"},
        }
    )
    return store


@pytest.mark.parametrize(
    ("values", "kind"),
    [
        ([True, True], "tag"),
        ([1, 2.5], "number"),
        (["2025-01-01", "2024-12-31"], "date"),
        (["a", "b"], "categorical"),
        (["a", 1], "text"),
        ([True, 1], "text"),
        ([], "categorical"),
    ],
)
def test_infer_kind(values, kind):
    assert infer_kind(values) == kind


@pytest.mark.parametrize(
    ("texts", "kind"),
    [(["1", "2.5", ""], "number"), (["2025-01-01"], "date"), (["yes", "No"], "tag"), (["a", "1"], "categorical")],
)
def test_infer_text_kind(texts, kind):
    assert infer_text_kind(texts) == kind


def test_coerce_value():
    assert coerce_value("  ", "categorical") is None
    assert coerce_value("12", "number") == 12
    assert isinstance(coerce_value("12", "number"), int)
    assert coerce_value("1.5", "number") == 1.5
    assert coerce_value("yes", "tag") is True
    assert coerce_value("no", "tag") is None
    assert coerce_value(False, "tag") is None
    assert coerce_value("2025-02-03", "date") == "2025-02-03"
    assert coerce_value(3, "categorical") == "3"
    with pytest.raises(ValueError):
        coerce_value("abc", "number")
    with pytest.raises(ValueError):
        coerce_value("03/02/2025", "date")
    with pytest.raises(ValueError):
        coerce_value(True, "number")


def test_keys_and_kinds(store):
    assert store.all_keys()[0] == "tag"
    assert store.kind_of("group") == "categorical"
    assert store.kind_of("age") == "number"
    assert store.kind_of("outlier") == "tag"
    assert store.kind_of("acquired") == "date"
    assert store.kind_of("tag") == "text"
    hidden = {a.key for a in store.attributes() if a.hidden}
    assert hidden == {"polarity"}
    assert store.is_readonly("polarity")


def test_set_values_tracks_changes(store):
    assert not store.is_dirty
    assert store.set_values(["S01", "S02"], "group", "sham") == 2
    assert store.is_dirty
    assert store.dirty_samples() == ["S01", "S02"]
    assert store.changes() == {"S01": {"group": "sham"}, "S02": {"group": "sham"}}
    # clearing removes the key, reported as None
    store.set_values(["S03"], "acquired", None)
    assert "acquired" not in store.values["S03"]
    assert store.changes()["S03"] == {"acquired": None}
    # setting it back to the original value is no longer a change
    store.set_values(["S01"], "group", "control")
    assert "S01" not in store.changes()


def test_set_values_coerces_and_validates(store):
    store.set_values(["S03"], "age", "21")
    assert store.values["S03"]["age"] == 21
    with pytest.raises(ValueError):
        store.set_values(["S03"], "age", "old")
    assert store.set_values(["S01"], "polarity", "negative") == 0  # hidden keys are read-only


def test_untick_tag_removes_key(store):
    store.set_values(["S02"], "outlier", None)
    assert "outlier" not in store.values["S02"]
    # the column survives losing its last value and keeps its kind
    assert "outlier" in store.all_keys()
    assert store.kind_of("outlier") == "tag"
    store.set_values(["S01"], "outlier", True)
    assert store.values["S01"]["outlier"] is True


def test_undo_redo_revert(store):
    store.set_values(["S01"], "group", "sham")
    store.set_values(["S02"], "group", "sham")
    assert store.undo()
    assert store.values["S02"]["group"] == "treated"
    assert store.redo()
    assert store.values["S02"]["group"] == "sham"
    assert store.revert()
    assert not store.is_dirty
    assert store.undo()  # revert is undoable
    assert store.is_dirty
    assert not SampleAttributeStore().undo()


def test_set_cells_is_one_undo_step(store):
    changed = store.set_cells([("S01", "group", "a"), ("S02", "group", "b"), ("S03", "age", "x")])
    assert changed == 2  # invalid number skipped
    store.undo()
    assert not store.is_dirty


def test_add_rename_delete_attribute(store):
    assert store.add_attribute("batch", "number")
    assert not store.add_attribute("batch")
    assert "batch" in store.all_keys()
    assert store.kind_of("batch") == "number"
    store.set_values(["S01"], "batch", "3")
    assert store.values["S01"]["batch"] == 3

    assert store.rename_attribute("batch", "run")
    assert store.values["S01"]["run"] == 3
    assert "batch" not in store.all_keys()

    assert store.delete_attribute("run")
    assert "run" not in store.all_keys()
    assert not store.delete_attribute("polarity")


def test_case_duplicate_issue_and_merge(store):
    issues = store.issues("group")
    assert len(issues) == 1
    assert (issues[0].source, issues[0].target) == ("Group", "group")
    assert "letter case" in issues[0].message
    store.rename_attribute(issues[0].source, issues[0].target)
    # existing target value wins on conflict
    assert store.values["S03"]["group"] == "treated"
    assert store.issues("group") == []


def test_rename_value_merges(store):
    store.set_values(["S01"], "group", "ctrl")
    assert store.rename_value("group", "ctrl", "control") == 1
    assert store.unique_values("group") == {"control": 1, "treated": 2}


def test_mark_saved_and_reload(store):
    store.set_values(["S01", "S02"], "group", "sham")
    store.mark_saved(["S01"])
    assert store.dirty_samples() == ["S02"]
    # changed on disk: new saved values, unsaved edit kept on top
    store.reload_sample("S02", {"tag": "Kidney 2", "group": "treated", "note": "x"})
    assert store.values["S02"] == {"tag": "Kidney 2", "group": "sham", "note": "x"}
    assert store.changes() == {"S02": {"group": "sham"}}


def test_add_and_remove_samples_keep_edits(store):
    store.set_values(["S01"], "group", "sham")
    assert store.add_samples({"S04": {"group": "control"}, "S01": {"group": "ignored"}}) == ["S04"]
    assert store.samples[-1] == "S04"
    assert store.changes() == {"S01": {"group": "sham"}}
    assert not store.can_undo  # history is cleared
    assert store.remove_samples(["S01", "missing"]) == ["S01"]
    assert "S01" not in store.values
    assert not store.is_dirty


def test_colors_are_deterministic(store):
    other = SampleAttributeStore(display_key="tag")
    other.set_data({s: dict(v) for s, v in reversed(list(store.original.items()))})
    assert other.colors == store.colors
    assert store.color_for("control") != store.color_for("treated")
    assert "Kidney 1" not in store.colors  # display names are not chips


def test_table_round_trip(store, tmp_path):
    for suffix in (".csv", ".tsv", ".txt"):
        path = tmp_path / f"table{suffix}"
        write_table(path, store.values, ["group", "age", "outlier"], sample_label="dataset")
        header, rows = read_table(path)
        assert header == ["dataset", "group", "age", "outlier"]
        assert rows[1] == ["S02", "treated", "14", "true"]


def test_plan_import(store, tmp_path):
    path = tmp_path / "sheet.csv"
    path.write_text(
        "Dataset,group,dose,age,polarity\n"
        "s01,sham,1.5,,negative\n"  # case-insensitive match, empty age ignored, hidden key ignored
        "Liver 1,treated,2,abc,\n"  # matched by display name; group unchanged; invalid age
        "S99,x,1,1,\n",
        encoding="utf-8",
    )
    header, rows = read_table(path)
    plan = plan_import(store, header, rows)
    assert plan.id_column == "Dataset"
    assert plan.columns == ["group", "dose", "age"]
    assert plan.matched == {"s01": "S01", "Liver 1": "S03"}
    assert plan.unmatched == ["S99"]
    assert plan.kinds["dose"] == "number"
    assert plan.invalid == [("S03", "age", "abc")]
    assert sorted(plan.changes) == [
        ("S01", "dose", None, 1.5),
        ("S01", "group", "control", "sham"),
        ("S03", "dose", None, 2),
    ]

    assert store.set_cells(plan.cells(["dose"]), kinds=plan.kinds) == 2
    assert store.values["S01"]["dose"] == 1.5
    assert store.values["S01"]["group"] == "control"
