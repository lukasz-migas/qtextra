"""Tests for the Qt-free sample attribute store."""

from __future__ import annotations

from pathlib import Path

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


def test_reload_rebases_undo_and_redo_without_overwriting_disk_changes() -> None:
    store = SampleAttributeStore()
    store.set_data({"A": {"group": "old"}, "B": {"note": "old", "flag": True}})
    store.set_values(["A"], "group", "edited")
    store.set_values(["B"], "flag", None)
    assert store.undo()
    store.reload_sample("B", {"note": "external", "flag": True, "batch": 2})

    assert store.undo()
    assert store.changes() == {}
    assert store.data()["B"] == {"note": "external", "flag": True, "batch": 2}
    assert store.redo()
    assert store.redo()
    assert store.changes() == {"A": {"group": "edited"}, "B": {"flag": None}}
    assert store.data()["B"] == {"note": "external", "batch": 2}


@pytest.mark.parametrize(
    "value",
    ["nan", "inf", "-Infinity", "1e999", float("nan"), float("inf")],
)
def test_reject_non_finite_numbers(value: str | float) -> None:
    with pytest.raises(ValueError, match="finite number"):
        coerce_value(value, "number")


def test_import_reports_non_finite_numbers_in_new_column(store: SampleAttributeStore) -> None:
    plan = plan_import(store, ["sample", "dose"], [["S01", "NaN"], ["S02", "1e999"], ["S03", "2"]])
    assert plan.invalid == [("S01", "dose", "NaN"), ("S02", "dose", "1e999")]
    assert plan.cells() == [("S03", "dose", 2)]


def test_text_attribute_keeps_its_chosen_kind_across_edits_and_rename(store: SampleAttributeStore) -> None:
    assert store.add_attribute("comment", "text")
    assert store.set_values(["S01"], "comment", "2025-03-01") == 1
    assert store.kind_of("comment") == "text"
    assert store.rename_attribute("comment", "note")
    assert store.kind_of("note") == "text"
    assert store.set_values(["S01"], "note", "follow-up") == 1
    assert store.undo() and store.undo() and store.redo()
    store.mark_saved()
    assert store.set_values(["S01"], "note", "draft") == 1
    assert store.revert()
    assert store.get("S01", "note") == "2025-03-01"
    assert store.kind_of("note") == "text"


def test_mixed_value_counts_and_rename_distinguish_scalar_types() -> None:
    store = SampleAttributeStore()
    store.set_data({"A": {"mixed": True}, "B": {"mixed": 1}, "C": {"mixed": 1.0}})
    assert [(type(value), count) for value, count in store.value_counts("mixed")] == [
        (bool, 1),
        (int, 1),
        (float, 1),
    ]
    assert store.rename_value("mixed", True, "yes") == 1
    assert store.changes() == {"A": {"mixed": "yes"}}


def test_bulk_edit_infers_each_kind_once(monkeypatch: pytest.MonkeyPatch) -> None:
    store = SampleAttributeStore()
    data = {str(i): {"dose": i} for i in range(100)}
    store.set_data(data)
    kind_of = store.kind_of
    calls = []

    def count_calls(key: str) -> str:
        calls.append(key)
        return kind_of(key)

    monkeypatch.setattr(store, "kind_of", count_calls)
    assert store.set_cells((sample, "dose", "100") for sample in data) == 100
    assert calls == ["dose", "dose"]  # edit and subsequent colour refresh


def test_rename_value_keeps_custom_colour_without_replacing_existing_colour(store: SampleAttributeStore) -> None:
    store.colors["control"] = "#112233"
    existing = store.colors["treated"]
    assert store.rename_value("group", "control", "  baseline  ") == 1
    assert store.colors["baseline"] == "#112233"
    assert store.rename_value("group", "baseline", "treated") == 1
    assert store.colors["treated"] == existing


@pytest.mark.parametrize("suffix", [".csv", ".tsv", ".txt"])
def test_table_round_trip_preserves_quoted_line_breaks(tmp_path: Path, suffix: str) -> None:
    path = tmp_path / f"multiline{suffix}"
    value = 'first\nsecond\r\n"third"'
    write_table(path, {"S01": {"note": value}}, ["note"])
    assert read_table(path) == (["sample", "note"], [["S01", value]])


def test_import_skips_ambiguous_matches_but_prefers_exact_ids() -> None:
    store = SampleAttributeStore(display_key="label")
    store.set_data({"Id": {"label": "Kidney"}, "ID": {"label": "Kidney"}})
    plan = plan_import(store, ["sample", "group"], [["id", "a"], ["Kidney", "b"], ["ID", "c"], ["missing", "d"]])
    assert plan.ambiguous == ["id", "Kidney"]
    assert plan.unmatched == ["missing"]
    assert plan.matched == {"ID": "ID"}
    assert plan.cells() == [("ID", "group", "c")]


def test_import_rejects_duplicate_headers(store: SampleAttributeStore) -> None:
    with pytest.raises(ValueError, match="Duplicate import column 'group'"):
        plan_import(store, ["sample", "group", "group"], [["S01", "a", "b"]])


def test_import_resolves_repeated_matches_per_cell_before_diffing(store: SampleAttributeStore) -> None:
    plan = plan_import(
        store,
        ["sample", "group", "age"],
        [["S01", "a", "8"], ["s01", "control", ""], ["Kidney 1", "", "invalid"]],
    )
    assert plan.invalid == [("S01", "age", "invalid")]
    assert plan.changes == [("S01", "age", 12, 8)]
    assert store.set_cells(plan.cells(), kinds=plan.kinds) == 1
    assert store.get("S01", "group") == "control"


@pytest.mark.parametrize("operation", ["rename", "delete"])
def test_revert_restores_saved_text_kind_after_structural_change(operation: str) -> None:
    store = SampleAttributeStore()
    store.set_data({"A": {}})
    store.add_attribute("comment", "text")
    store.set_values(["A"], "comment", "2025-03-01")
    store.mark_saved()
    if operation == "rename":
        assert store.rename_attribute("comment", "note")
    else:
        assert store.delete_attribute("comment")
    assert store.revert()
    assert store.get("A", "comment") == "2025-03-01"
    assert store.kind_of("comment") == "text"
    assert store.set_values(["A"], "comment", "follow-up") == 1


def test_merge_validates_declared_target_before_changing_any_rows() -> None:
    store = SampleAttributeStore()
    store.set_data({"A": {"source": "2.5"}, "B": {"source": "unknown"}, "C": {"source": "invalid"}})
    store.add_attribute("dose", "number")
    store.set_values(["C"], "dose", 10)
    before = store.data()
    assert not store.rename_attribute("source", "dose")
    assert store.data() == before

    store.set_values(["B"], "source", "3")
    assert store.rename_attribute("source", "dose")
    assert store.data() == {"A": {"dose": 2.5}, "B": {"dose": 3}, "C": {"dose": 10}}
    assert store.kind_of("dose") == "number"


def test_later_negative_tag_cancels_earlier_proposal_without_clearing_saved_tag() -> None:
    store = SampleAttributeStore()
    store.set_data({"A": {}, "B": {"flag": True}, "C": {}})
    plan = plan_import(
        store,
        ["sample", "flag"],
        [["A", "yes"], ["A", "no"], ["B", "no"], ["C", "false"], ["C", "true"]],
    )
    assert plan.cells() == [("C", "flag", True)]
    assert store.set_cells(plan.cells(), kinds=plan.kinds) == 1
    assert store.data() == {"A": {}, "B": {"flag": True}, "C": {"flag": True}}
