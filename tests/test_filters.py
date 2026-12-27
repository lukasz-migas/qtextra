"""Tests for the Qt-free filter rules."""

from __future__ import annotations

import datetime as dt
import json
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest

from qtextra.utils.filters import (
    FilterGroup,
    FilterRule,
    as_dataframe,
    column_kinds,
    column_names,
    distinct_values,
    load_filters,
    save_filters,
)

pd = pytest.importorskip("pandas")


@pytest.fixture
def df() -> pd.DataFrame:
    return pd.DataFrame(
        {
            "mz": [700.0, 850.5, 900.0, np.nan],
            "count": [1, 2, 3, 4],
            "class": ["PC", "pe", None, ""],
            "flag": [True, False, True, False],
            "when": pd.to_datetime(["2024-05-01 10:00", "2024-05-02 00:00", "2024-05-03 23:00", None]),
        },
        index=[5, 5, 1, 0],
    )


def _rows(df: pd.DataFrame, *args: object) -> list[int]:
    return np.flatnonzero(FilterGroup("all", [FilterRule(*args)]).mask(df)).tolist()


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("=", 700, [0]),
        ("!=", 700, [1, 2]),
        ("<", 850.5, [0]),
        ("<=", 850.5, [0, 1]),
        (">", "850.5", [2]),
        (">=", 850.5, [1, 2]),
        ("between", [700, 850.5], [0, 1]),
        ("between", [900, 850], [1, 2]),
        ("is empty", None, [3]),
        ("is not empty", None, [0, 1, 2]),
    ],
)
def test_number_operators(df: pd.DataFrame, operator: str, value: object, expected: list[int]) -> None:
    assert _rows(df, "mz", operator, value) == expected


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("contains", "P", [0, 1]),
        ("does not contain", "c", [1]),
        ("equals", "PE", [1]),
        ("does not equal", "pc", [1]),
        ("starts with", "p", [0, 1]),
        ("ends with", "C", [0]),
        ("matches regex", "^p[c]$", [0]),
        ("matches regex", "(?-i:pc)", []),
        ("is one of", ["PC", "PE"], [0]),
        ("is empty", None, [2, 3]),
        ("is not empty", None, [0, 1]),
    ],
)
@pytest.mark.parametrize("dtype", ["object", "category", None])
def test_text_operators(df: pd.DataFrame, operator: str, value: object, expected: list[int], dtype: str | None) -> None:
    if dtype:
        df["class"] = df["class"].astype(dtype)
    assert _rows(df, "class", operator, value) == expected


def test_boolean_operators(df: pd.DataFrame) -> None:
    assert _rows(df, "flag", "is true") == [0, 2]
    assert _rows(df, "flag", "is false") == [1, 3]
    for dtype in ("object", "boolean"):
        df["flag"] = pd.Series([True, None, False, None], index=df.index, dtype=dtype)
        assert _rows(df, "flag", "is true") == [0]
        assert _rows(df, "flag", "is false") == [2]
        assert _rows(df, "flag", "is empty") == [1, 3]


@pytest.mark.parametrize(
    ("operator", "value", "expected"),
    [
        ("before", "2024-05-02", [0]),
        ("after", "2024-05-01", [1, 2]),
        ("after", "2024-05-01 09:00", [0, 1, 2]),
        ("between", ["2024-05-02", "2024-05-03"], [1, 2]),
        ("between", ["2024-05-03", "2024-05-01"], [0, 1, 2]),
        ("is empty", None, [3]),
    ],
)
@pytest.mark.parametrize("convert", ["naive", "aware", "object"])
def test_date_operators(df: pd.DataFrame, operator: str, value: object, expected: list[int], convert: str) -> None:
    if convert == "aware":
        df["when"] = df["when"].dt.tz_localize("Europe/Brussels")
    elif convert == "object":
        df["when"] = df["when"].astype(object)
    assert _rows(df, "when", operator, value) == expected


def test_a_group_combines_its_rules(df: pd.DataFrame) -> None:
    high, pc = FilterRule("mz", ">", 800), FilterRule("class", "equals", "pc")
    assert FilterGroup("all", [high, pc]).mask(df).tolist() == [False] * 4
    assert FilterGroup("any", [high, pc]).mask(df).tolist() == [True, True, True, False]
    nested = FilterGroup("all", [FilterRule("count", "<", 3), FilterGroup("any", [high, pc])])
    assert nested.mask(df).tolist() == [True, True, False, False]


def test_nothing_to_match_shows_every_row(df: pd.DataFrame) -> None:
    assert FilterGroup().mask(df).all()
    assert FilterGroup().mask(df.iloc[:0]).shape == (0,)
    assert FilterGroup("any", [FilterRule("mz", ">", 1000, enabled=False)]).mask(df).all()


def test_an_empty_group_does_not_widen_an_any_group(df: pd.DataFrame) -> None:
    group = FilterGroup("any", [FilterRule("count", "=", 2), FilterGroup("all", [FilterRule("mz", ">")])])
    assert group.mask(df).tolist() == [False, True, False, False]


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        (FilterRule("mz", ">"), "Enter a number"),
        (FilterRule("mz", ">", "7oo"), "'7oo' is not a number"),
        (FilterRule("mz", ">", np.nan), "'nan' is not a number"),
        (FilterRule("mz", "between", [700, None]), "both limits"),
        (FilterRule("mz", "contains", "7"), "cannot be used"),
        (FilterRule("mz", "resembles", "7"), "cannot be used"),
        (FilterRule("class", "contains", ""), "Enter the text"),
        (FilterRule("class", "is one of", []), "Pick at least one"),
        (FilterRule("class", "matches regex", "("), "not valid"),
        (FilterRule("when", "after", "May"), "Enter dates"),
        (FilterRule("when", "after"), "Enter a date"),
        (FilterRule("lost", "=", 1), "no column 'lost'"),
    ],
)
def test_unusable_rules_are_ignored_and_reported(df: pd.DataFrame, rule: FilterRule, message: str) -> None:
    group = FilterGroup("all", [rule, FilterRule("count", "<=", 2)])
    assert group.mask(df).tolist() == [True, True, False, False]
    ((reported, reason),) = group.problems(df)
    assert reported is rule
    assert message in reason


def test_problems_without_a_table_check_the_value_only() -> None:
    fine = [
        FilterRule("a", "between", ["2024-01-01", "2024-02-01"]),
        FilterRule("a", "between", [1, 2]),
        FilterRule("a", "is true"),
    ]
    assert FilterGroup("all", fine).problems() == []
    assert len(FilterGroup("all", [FilterRule("a", "resembles", 1), FilterRule("a", "=")]).problems()) == 2


def test_unusual_column_labels() -> None:
    table = pd.DataFrame([[1, 10, "x", 5], [2, 20, "y", 6]], columns=["a", "a", 7, ("b", 1)])
    assert column_names(table) == ["a", "a (2)", "7", "b / 1"]
    assert _rows(table, "a", ">", 1) == [1]
    assert _rows(table, "a (2)", ">", 10) == [1]
    assert _rows(table, 7, "equals", "x") == [0]
    assert _rows(table, ("b", 1), "=", 6) == [1]
    assert column_names(pd.DataFrame([[1, 2, 3]], columns=["a", "a", "a (2)"])) == ["a", "a (3)", "a (2)"]


def test_column_kinds() -> None:
    table = pd.DataFrame(
        {
            "int": pd.array([1, None], dtype="Int64"),
            "decimal": [Decimal("1.5"), Decimal(2)],
            "mixed": [1, "a"],
            "clusters": pd.Categorical([1, 2]),
            "span": pd.to_timedelta([1, 2], "h"),
            "date": [dt.date(2024, 1, 1), None],
            "missing": [None, None],
            "lists": [[1], [2]],
        }
    )
    assert list(column_kinds(table).values()) == [
        "number", "number", "text", "text", "text", "datetime", "text", "text",
    ]  # fmt: skip
    assert _rows(table, "int", "!=", 5) == [0]
    assert _rows(table, "decimal", "=", 1.5) == [0]
    assert _rows(table, "mixed", "equals", 1) == [0]
    assert _rows(table, "clusters", "is one of", [2]) == [1]
    assert _rows(table, "date", "before", dt.date(2024, 2, 1)) == [0]
    assert _rows(table, "missing", "is empty") == [0, 1]
    assert _rows(table, "lists", "contains", "2") == [1]


def test_large_integers_are_compared_exactly() -> None:
    table = pd.DataFrame({"id": [2**60, 2**60 + 1]})
    assert _rows(table, "id", "=", str(2**60 + 1)) == [1]
    assert _rows(table, "id", "<", 10**30) == [0, 1]
    assert FilterRule("id", "=", 10**400).problem() is not None


def test_distinct_values_prefers_common_ones() -> None:
    series = pd.Series(["b", "b", "c", "a", "a", None, ""])
    assert distinct_values(series, 2) == (["a", "b"], 3)
    assert distinct_values(pd.Series(["x"], dtype=pd.CategoricalDtype(["x", "unused"])), 5) == (["x"], 1)


def test_polars_tables(monkeypatch: pytest.MonkeyPatch) -> None:
    pl = pytest.importorskip("polars")
    table = pl.DataFrame({"mz": [1.0, None, 3.0], "class": ["PC", None, "PE"]})
    group = FilterGroup("any", [FilterRule("mz", ">", 2), FilterRule("class", "is empty")])
    assert group.mask(table).tolist() == [False, True, True]

    def _no_pyarrow(*_args: object, **_kwargs: object) -> None:
        raise ModuleNotFoundError

    monkeypatch.setattr(pl.DataFrame, "to_pandas", _no_pyarrow)
    assert group.mask(table).tolist() == [False, True, True]
    with pytest.raises(TypeError):
        as_dataframe([1, 2])


def test_describe() -> None:
    group = FilterGroup(
        "all",
        [
            FilterRule("mz", "between", [700.0, 900]),
            FilterRule("class", "is one of", ["PC", "PE"]),
            FilterRule("fdr", "<=", 0.05, enabled=False),
            FilterRule("fdr", "<="),
        ],
    )
    assert group.describe() == "mz between 700 and 900 and class is one of PC, PE"
    group.rules.append(FilterGroup("any", [FilterRule("flag", "is true"), FilterRule("n", "=", 1)]))
    assert group.describe().endswith("PE and (flag is true or n = 1)")
    assert FilterGroup().describe() == "every row"


def test_dictionaries_are_json_safe_and_round_trip() -> None:
    group = FilterGroup(
        "any",
        [
            FilterRule("a", "=", np.float32(0.5)),
            FilterRule("a", "between", (np.int64(1), float("inf"))),
            FilterRule("b", "is one of", {"x"}, enabled=False),
            FilterGroup("all", [FilterRule("c", "after", dt.datetime(2024, 5, 1, 12))]),
            FilterRule("c", "before", np.datetime64("2024-05-01")),
        ],
    )
    text = json.dumps(group.to_dict(), allow_nan=False)
    assert FilterGroup.from_dict(json.loads(text)) == group
    assert group.rules[0].value == 0.5


@pytest.mark.parametrize(
    "data", [None, [], {}, {"rules": 1}, {"mode": "none", "rules": []}, {"rules": [{"column": 1}]}]
)
def test_malformed_dictionaries_raise_value_error(data: object) -> None:
    with pytest.raises(ValueError):
        FilterGroup.from_dict(data)


def test_saved_filters_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "new folder" / "filters.json"
    assert load_filters(path) == {}
    filters = {"Hits": FilterGroup("all", [FilterRule("fdr", "<=", 0.05)])}
    save_filters(path, filters)
    assert load_filters(path) == filters
    assert [item.name for item in path.parent.iterdir()] == ["filters.json"]


@pytest.mark.parametrize(
    "content",
    [b"{not json", b"[1, 2]", b"3", b"\xff\xfe", b"[" * 100_000],
    ids=["syntax", "list", "number", "encoding", "nesting"],
)
def test_a_corrupt_file_is_skipped_and_kept(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "filters.json"
    path.write_bytes(content)
    assert load_filters(path) == {}
    save_filters(path, {"a": FilterGroup()})
    assert load_filters(path) == {"a": FilterGroup()}
    assert (tmp_path / "filters.json.bak").read_bytes() == content


def test_a_corrupt_entry_does_not_hide_the_others(tmp_path: Path) -> None:
    path = tmp_path / "filters.json"
    path.write_text(json.dumps({"bad": {"rules": "x"}, "good": {"mode": "any", "rules": []}}))
    assert load_filters(path) == {"good": FilterGroup("any")}
