"""Tests for the store of recent paths."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from qtextra.utils.recent import RecentPaths, format_age


@pytest.fixture(params=["memory", "file"])
def store(request, tmp_path):
    return RecentPaths(tmp_path / "config" / "recent.json" if request.param == "file" else None, max_items=3)


def names(store: RecentPaths, kind: str | None = None) -> list[str]:
    return [entry.name for entry in store.entries(kind)]


def test_add_orders_most_recent_first(store):
    store.add("/data/a", last_opened=10)
    store.add("/data/b", last_opened=30)
    store.add("/data/c", last_opened=20)
    assert names(store) == ["b", "c", "a"]
    store.add("/data/a")
    assert names(store) == ["a", "b", "c"]


@pytest.mark.parametrize("other", ["/data/set/", Path("/data/set"), "/data//set", "/data/./set"])
def test_same_path_is_one_entry(store, other):
    store.add("/data/set", label="Label", kind="project")
    store.add(other)
    (entry,) = store.entries()
    assert (entry.path, entry.label, entry.kind) == (Path("/data/set").absolute(), "Label", "project")


def test_symlinks_are_kept(store, tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        link.symlink_to(target)
    except OSError:
        pytest.skip("symlinks are not available")
    store.add(target)
    store.add(link)
    assert sorted(names(store)) == ["link", "target"]


def test_normalising_does_not_touch_the_disk(monkeypatch):
    def fail(*_args, **_kwargs):
        raise AssertionError("disk access")

    store = RecentPaths()
    for name in ("stat", "lstat", "readlink", "scandir"):
        monkeypatch.setattr(os, name, fail)
    store.add("/network/share/data/")
    store.pin("/network/share/data")
    assert store.remove(Path("/network/share/data"))


def test_eviction_ignores_pinned(store):
    store.add("/data/keep", last_opened=1)
    store.pin("/data/keep")
    for index in range(5):
        store.add(f"/data/{index}", last_opened=10 + index)
    assert names(store) == ["keep", "4", "3", "2"]


def test_pin_and_unpin(store):
    store.add("/data/a", last_opened=1)
    store.add("/data/b", last_opened=2)
    assert store.pin("/data/a")
    assert not store.pin("/data/a")
    assert not store.pin("/data/unknown")
    assert names(store) == ["a", "b"]
    store.add("/data/a", last_opened=1)
    assert store.entries()[0].pinned
    assert store.unpin("/data/a")
    assert names(store) == ["b", "a"]


def test_remove_and_clear(store):
    for name in "abc":
        store.add(f"/data/{name}")
    store.pin("/data/a")
    assert store.remove("/data/b")
    assert not store.remove("/data/b")
    assert store.clear()
    assert names(store) == ["a"]
    assert not store.clear()
    assert store.clear(include_pinned=True)
    assert names(store) == []


def test_kind(store):
    store.add("/data/a", kind="project")
    store.add("/data/b", kind="file")
    assert names(store, "project") == ["a"]
    assert names(store, "other") == []


def test_relocate_keeps_details(store):
    store.add("/old/a", label="Mine", kind="file", last_opened=5)
    store.pin("/old/a")
    assert store.relocate("/old/a", "/new/a.csv")
    (entry,) = store.entries()
    assert entry.path == Path("/new/a.csv").absolute()
    assert (entry.label, entry.kind, entry.last_opened, entry.pinned) == ("Mine", "file", 5, True)
    assert not store.relocate("/old/a", "/new/b")
    assert not store.relocate("/new/a.csv", "/new/a.csv")


def test_relocate_onto_listed_path_merges(store):
    store.add("/old/a", last_opened=5)
    store.add("/new/a", last_opened=9)
    store.pin("/new/a")
    assert store.relocate("/old/a", "/new/a")
    (entry,) = store.entries()
    assert (entry.path, entry.last_opened, entry.pinned) == (Path("/new/a").absolute(), 9, True)


def test_two_processes_share_a_file(tmp_path):
    first, second = (RecentPaths(tmp_path / "recent.json") for _ in range(2))
    first.add("/data/a", last_opened=1)
    second.add("/data/b", last_opened=2)
    first.add("/data/c", last_opened=3)
    assert names(first) == names(second) == ["c", "b", "a"]
    assert [path.name for path in tmp_path.iterdir()] == ["recent.json"]


@pytest.mark.parametrize("content", [b"", b"{oops", b'"text"', b"{}", b"\xff\xfe\x00", b"null"])
def test_damaged_file_counts_as_empty(tmp_path, content):
    filename = tmp_path / "recent.json"
    filename.write_bytes(content)
    store = RecentPaths(filename)
    assert store.entries() == []
    assert store.add("/data/a")
    assert names(store) == ["a"]


def test_damaged_entries_are_skipped(tmp_path):
    filename = tmp_path / "recent.json"
    data = [
        {"path": "/data/ok", "last_opened": 5, "added_by_a_newer_version": 1},
        {"path": "/data/ok/", "last_opened": 4},
        {"path": "/data/infinite", "last_opened": float("inf")},
        {"label": "no path"},
        {"path": ""},
        {"path": 5},
        {"path": "/data/bad", "last_opened": "yesterday"},
        None,
    ]
    filename.write_text(json.dumps(data))
    assert [(entry.name, entry.last_opened) for entry in RecentPaths(filename).entries()] == [
        ("ok", 5),
        ("infinite", 0),
    ]


def test_failed_write_does_not_raise(tmp_path, monkeypatch):
    store = RecentPaths(tmp_path / "recent.json")
    store.add("/data/a")

    def fail(*_args):
        raise PermissionError("locked")

    monkeypatch.setattr(os, "replace", fail)
    assert not store.add("/data/b")
    assert not store.pin("/data/a")
    assert names(store) == ["a"]
    assert [path.name for path in tmp_path.iterdir()] == ["recent.json"]


def test_parent_of_file_cannot_be_created(tmp_path):
    (tmp_path / "blocker").touch()
    store = RecentPaths(tmp_path / "blocker" / "recent.json")
    assert store.entries() == []
    assert not store.add("/data/a")


def test_passing_read_error_does_not_wipe_the_list(tmp_path, monkeypatch):
    store = RecentPaths(tmp_path / "recent.json")
    store.add("/data/a")

    def fail(*_args, **_kwargs):
        raise PermissionError("in use")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_text", fail)
        assert store.entries() == []
        assert not store.add("/data/b")
    assert names(store) == ["a"]


@pytest.mark.parametrize(
    ("seconds", "expected"),
    [
        (-50, "just now"),
        (59, "just now"),
        (60, "1 minute ago"),
        (7300, "2 hours ago"),
        (86_400, "1 day ago"),
        (15 * 86_400, "2 weeks ago"),
        (70 * 86_400, "2 months ago"),
        (800 * 86_400, "2 years ago"),
    ],
)
def test_format_age(seconds, expected):
    assert format_age(1_000_000_000 - seconds, now=1_000_000_000) == expected
