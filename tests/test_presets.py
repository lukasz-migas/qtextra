"""Tests for the preset store."""

from __future__ import annotations

import json

import numpy as np
import pytest

from qtextra.utils.presets import Preset, PresetError, PresetStore, diff_values, values_equal

BUILTINS = [Preset("fast", "Fast", "Quick look.", {"tolerance": 10.0}), Preset("balanced", values={"tolerance": 5.0})]


def _labels(store: PresetStore) -> list[str]:
    return [preset.label for preset in store.user_presets]


@pytest.mark.parametrize(
    ("first", "second", "expected"),
    [
        (0.1 + 0.2, 0.3, True),
        (5, 5.0, True),
        (5.0, 5.01, False),
        (float("nan"), float("nan"), True),
        (float("nan"), 1.0, False),
        (np.float32(0.5), 0.5, True),
        ([1, 2.0], (1.0, 2), True),
        ([1, 2], [1, 2, 3], False),
        (np.array([1.0, 2.0]), [1.0, 2.0], True),
        (np.array([1.0, 2.0]), np.array([1.0, 3.0]), False),
        ({"a": [1]}, {"a": [1.0]}, True),
        ({"a": 1}, {"b": 1}, False),
        ("5", 5, False),
        (None, 0, False),
        ([1], None, False),
    ],
)
def test_values_equal(first, second, expected):
    assert values_equal(first, second) is expected


def test_diff_values_ignores_keys_of_one_side():
    assert diff_values({"a": 1, "b": 2, "old": 3}, {"a": 1.0, "b": 4, "new": 5}) == {"b": (2, 4)}


def test_builtins_are_read_only():
    store = PresetStore(BUILTINS)
    assert store.get("balanced").label == "balanced"
    assert all(preset.builtin for preset in store.builtins)
    for change in (
        lambda: store.update("fast", {}),
        lambda: store.rename("fast", "Slow"),
        lambda: store.delete("fast"),
    ):
        with pytest.raises(PresetError, match="built-in"):
            change()
    with pytest.raises(PresetError, match="different keys"):
        PresetStore([Preset("a"), Preset("a")])


def test_changes_are_written_and_read_back(tmp_path):
    path = tmp_path / "settings" / "presets.json"
    store = PresetStore(BUILTINS, path)
    preset = store.add(" My lipids ", {"tolerance": np.float64(3), "bins": np.arange(2)}, "For lipids.")
    assert (preset.key, preset.label, preset.values) == ("my-lipids", "My lipids", {"tolerance": 3.0, "bins": [0, 1]})
    store.update(preset.key, {"tolerance": 4.0})
    store.rename(preset.key, "Lipids")
    store.add("Peptides", {})

    again = PresetStore(BUILTINS, path)
    assert again.user_presets == store.user_presets
    assert again.get("my-lipids") == Preset("my-lipids", "Lipids", "For lipids.", {"tolerance": 4.0})
    again.delete("my-lipids")
    assert _labels(PresetStore(BUILTINS, path)) == ["Peptides"]
    assert [file.name for file in path.parent.iterdir()] == ["presets.json"]


def test_names_are_validated():
    store = PresetStore(BUILTINS)
    mine = store.add("Mine", {})
    assert "Enter a name" in store.name_error("  ")
    assert "'Fast' already exists" in store.name_error("fast ")
    assert store.name_error("MINE", mine.key) == ""
    with pytest.raises(PresetError):
        store.add("mine", {})
    with pytest.raises(PresetError):
        store.rename(mine.key, "Fast")
    # different names may give the same key
    assert store.add("Mine!", {}).key == "mine-2"
    assert store.add("???", {}).key == "preset"


def test_saved_values_are_independent_of_the_source():
    values = {"bins": [1, 2]}
    store = PresetStore()
    preset = store.add("Mine", values)
    values["bins"].append(3)
    assert preset.values == {"bins": [1, 2]}


def test_unsupported_value_changes_nothing(tmp_path):
    store = PresetStore(path=tmp_path / "presets.json")
    with pytest.raises(PresetError, match="object"):
        store.add("Mine", {"a": object()})
    assert store.user_presets == []
    assert not store.path.exists()


@pytest.mark.parametrize("content", [b"{not json", b"[]", b'{"presets": 3}', b"\xff\xfe\x00", b""])
def test_corrupt_file_is_kept_as_backup(tmp_path, content):
    path = tmp_path / "presets.json"
    path.write_bytes(content)
    store = PresetStore(BUILTINS, path)
    assert store.user_presets == []
    assert path.read_bytes() == content
    store.add("Mine", {"a": 1})
    assert (tmp_path / "presets.json.bak").read_bytes() == content
    assert _labels(PresetStore(BUILTINS, path)) == ["Mine"]


def test_invalid_entries_are_skipped(tmp_path):
    path = tmp_path / "presets.json"
    good = {"key": "a", "label": "A", "values": {"x": 1}}
    clash = {"key": "fast", "label": "Fast", "values": {"x": 2}}
    path.write_text(json.dumps({"presets": [3, {"label": ""}, {"label": "B", "values": []}, good, clash]}))
    store = PresetStore(BUILTINS, path)
    assert [(preset.key, preset.label) for preset in store.user_presets] == [("a", "A"), ("fast-2", "Fast (2)")]


def test_failed_write_changes_nothing(tmp_path, monkeypatch):
    path = tmp_path / "presets.json"
    store = PresetStore(path=path)
    store.add("First", {})
    before = path.read_text()

    def _fail(*_args):
        raise OSError("disk full")

    monkeypatch.setattr("qtextra.utils.presets.os.replace", _fail)
    with pytest.raises(OSError, match="disk full"):
        store.add("Second", {})
    assert _labels(store) == ["First"]
    assert path.read_text() == before
    assert [file.name for file in tmp_path.iterdir()] == ["presets.json"]


def test_import_numbers_clashing_names(tmp_path):
    store = PresetStore(BUILTINS)
    store.add("Mine", {"a": 1})
    path = tmp_path / "shared.json"
    store.export_file(path, ["fast", "mine"])

    added = store.import_file(path)
    assert [preset.label for preset in added] == ["Fast (2)", "Mine (2)"]
    assert not any(preset.builtin for preset in added)
    assert store.get("mine").values == {"a": 1}
    assert [preset.label for preset in store.import_file(path)] == ["Fast (3)", "Mine (3)"]
    assert len({preset.key for preset in store.presets}) == len(store.presets)


def test_export_defaults_to_user_presets(tmp_path):
    store = PresetStore(BUILTINS)
    store.add("Mine", {"a": 1})
    store.export_file(tmp_path / "all.json")
    assert [preset.label for preset in PresetStore().import_file(tmp_path / "all.json")] == ["Mine"]
    with pytest.raises(KeyError):
        store.export_file(tmp_path / "all.json", ["missing"])


@pytest.mark.parametrize("content", ["nonsense", "{}", '{"presets": [{"label": "A", "values": {}}, {"label": 3}]}'])
def test_invalid_import_adds_nothing(tmp_path, content):
    path = tmp_path / "shared.json"
    path.write_text(content)
    store = PresetStore()
    with pytest.raises(PresetError, match=r"shared\.json"):
        store.import_file(path)
    with pytest.raises(PresetError, match="missing"):
        store.import_file(tmp_path / "missing.json")
    assert store.user_presets == []
