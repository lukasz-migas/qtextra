"""Filter rules for tables: evaluate, describe and store them. No Qt in here.

Missing values (NaN, None, NaT and empty text) match one operator only: "is empty". They never match a comparison, and
that includes the negative ones, so "does not equal", "does not contain" and "!=" leave rows without a value out. Put
the rule in an "any" group with "is empty" to keep them.
"""

from __future__ import annotations

import datetime as dt
import json
import math
import operator as op
import re
import typing as ty
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
from loguru import logger

if ty.TYPE_CHECKING:
    import pandas as pd

__all__ = (
    "OPERATORS",
    "FilterGroup",
    "FilterRule",
    "as_dataframe",
    "column_kinds",
    "column_names",
    "distinct_values",
    "load_filters",
    "save_filters",
)

ColumnKind = ty.Literal["number", "text", "boolean", "datetime"]
FilterMode = ty.Literal["all", "any"]

_EMPTY = ("is empty", "is not empty")
_COMPARE: dict[str, ty.Callable[[ty.Any, ty.Any], ty.Any]] = {
    "=": op.eq,
    "!=": op.ne,
    "<": op.lt,
    "<=": op.le,
    ">": op.gt,
    ">=": op.ge,
}
_TEXT = ("contains", "does not contain", "equals", "does not equal", "starts with", "ends with", "matches regex")

OPERATORS: dict[ColumnKind, tuple[str, ...]] = {
    "number": (*_COMPARE, "between", *_EMPTY),
    "text": (*_TEXT, "is one of", *_EMPTY),
    "boolean": ("is true", "is false", *_EMPTY),
    "datetime": ("before", "after", "between", *_EMPTY),
}
"""Operators that can be used with each kind of column."""

NO_VALUE_OPERATORS = frozenset((*_EMPTY, "is true", "is false"))
NUMBER_OPERATORS = frozenset(_COMPARE)
_INFERRED_KINDS: dict[str, ColumnKind] = {
    "boolean": "boolean",
    "integer": "number",
    "floating": "number",
    "mixed-integer-float": "number",
    "decimal": "number",
    "datetime": "datetime",
    "datetime64": "datetime",
    "date": "datetime",
}


# ----------------------------------------------------------------------------------------------------------------------
# Tables
# ----------------------------------------------------------------------------------------------------------------------


def as_dataframe(data: ty.Any) -> pd.DataFrame:
    """Return `data` (pandas or polars) as a pandas DataFrame. A pandas DataFrame is not copied."""
    import pandas as pd

    if isinstance(data, pd.DataFrame):
        return data
    if type(data).__module__.partition(".")[0] == "polars" and hasattr(data, "to_dicts"):
        try:
            return data.to_pandas()
        except ModuleNotFoundError:  # polars needs pyarrow for this
            return pd.DataFrame(data.to_dicts(), columns=data.columns)
    raise TypeError(f"Unsupported tabular data type: {type(data)!r}")


def _label_text(label: ty.Any) -> str:
    return " / ".join(str(part) for part in label) if isinstance(label, tuple) else str(label)


def column_names(df: pd.DataFrame) -> list[str]:
    """Return one unique text name per column; a repeated label becomes "name (2)", "name (3)" and so on."""
    labels = [_label_text(label) for label in df.columns]
    taken, seen, names = set(labels), set(), []
    for label in labels:
        name, count = label, 1
        while name in seen or (count > 1 and name in taken):
            count += 1
            name = f"{label} ({count})"
        seen.add(name)
        names.append(name)
    return names


def _column_kind(series: pd.Series) -> ColumnKind:
    """Return which operators apply to a column. Categories count as text, whatever they hold."""
    import pandas as pd
    from pandas.api import types

    dtype = series.dtype
    if isinstance(dtype, pd.CategoricalDtype):
        return "text"
    if types.is_object_dtype(dtype):
        return _INFERRED_KINDS.get(types.infer_dtype(series, skipna=True), "text")
    if types.is_bool_dtype(dtype):
        return "boolean"
    if types.is_numeric_dtype(dtype) and not types.is_complex_dtype(dtype):
        return "number"
    if types.is_datetime64_any_dtype(dtype):
        return "datetime"
    return "text"


def column_kinds(df: pd.DataFrame) -> dict[str, ColumnKind]:
    """Return the kind of every column, keyed by the names of :func:`column_names`."""
    return {name: _column_kind(df.iloc[:, index]) for index, name in enumerate(column_names(df))}


def _text_codes(series: pd.Series) -> tuple[np.ndarray, list[str]]:
    """Return an integer code per row (-1 when missing) and the text that each code stands for."""
    import pandas as pd
    from pandas.api import types

    if isinstance(series.dtype, pd.CategoricalDtype):
        return series.cat.codes.to_numpy(), [str(value) for value in series.cat.categories]
    if series.dtype == object and types.infer_dtype(series, skipna=True) != "string":
        series = series.map(str, na_action="ignore")
    codes, values = pd.factorize(series)
    return np.asarray(codes), [str(value) for value in np.asarray(values, dtype=object)]


def distinct_values(series: pd.Series, limit: int) -> tuple[list[str], int]:
    """Return the most common non-empty values of a column as sorted text, and how many there are in total."""
    codes, labels = _text_codes(series)
    counts = np.bincount(codes[codes >= 0], minlength=len(labels))
    order = np.argsort(-counts, kind="stable")
    values = list(dict.fromkeys(labels[index] for index in order if counts[index] and labels[index]))
    return sorted(values[:limit], key=str.casefold), len(values)


# ----------------------------------------------------------------------------------------------------------------------
# Values
# ----------------------------------------------------------------------------------------------------------------------


def parse_number(value: ty.Any) -> int | float | None:
    """Return `value` as a finite number, or None when it is not one."""
    if value is None or isinstance(value, bool):
        return None
    if not isinstance(value, (int, float)):
        text = str(value).strip()
        try:
            value = int(text)
        except ValueError:
            try:
                value = float(text)
            except ValueError:
                return None
    try:
        return value if math.isfinite(value) else None
    except OverflowError:
        return None


def parse_date(value: ty.Any) -> tuple[dt.datetime, bool] | None:
    """Return an ISO date or date and time as (datetime, whether the time was left out), or None."""
    try:
        parsed = dt.datetime.fromisoformat(str(value).strip())
    except ValueError:
        return None
    # dates are compared in the clock of the column, so a time zone in the value has no meaning here
    return None if parsed.tzinfo is not None else (parsed, len(str(value).strip()) <= 10)


def format_value(value: ty.Any) -> str:
    """Return a value as the text a person would type."""
    if value is None:
        return ""
    return repr(value).removesuffix(".0") if isinstance(value, float) else str(value)


def _json_safe(value: ty.Any) -> ty.Any:
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return float(value) if math.isfinite(value) else str(value)
    if isinstance(value, dt.datetime):
        return value.isoformat(sep=" ")
    if isinstance(value, dt.date):
        return value.isoformat()
    if isinstance(value, np.generic) and not isinstance(value, np.datetime64):
        return _json_safe(value.item())
    if isinstance(value, Iterable):
        return [_json_safe(item) for item in value]
    return str(value)


def _as_list(value: ty.Any) -> list[ty.Any]:
    if value is None:
        return []
    return list(value) if isinstance(value, list) else [value]


# ----------------------------------------------------------------------------------------------------------------------
# Rules and groups
# ----------------------------------------------------------------------------------------------------------------------


@dataclass
class FilterRule:
    """One condition on one column.

    Parameters
    ----------
    column : str
        Column name. Other labels are turned into text, and the second column with the same label is "name (2)".
    operator : str
        One of :data:`OPERATORS` for the kind of the column.
    value : object
        Number, text or ISO date; a list of two for "between" and any number of texts for "is one of".
    enabled : bool
        A disabled rule is kept but not used.
    """

    column: str
    operator: str
    value: ty.Any = None
    enabled: bool = True

    def __post_init__(self) -> None:
        self.column = _label_text(self.column)
        self.value = _json_safe(self.value)

    def problem(self, kinds: Mapping[str, ColumnKind] | None = None) -> str | None:
        """Return why the rule cannot be used, or None when it can.

        Parameters
        ----------
        kinds : Mapping[str, str] | None
            Result of :func:`column_kinds`. Without it, only the operator and value are checked.
        """
        kind = None
        if kinds is not None:
            kind = kinds.get(self.column)
            if kind is None:
                return f"There is no column '{self.column}' in this table."
            if self.operator not in OPERATORS[kind]:
                return f"'{self.operator}' cannot be used with '{self.column}'. Choose another comparison."
        elif not any(self.operator in operators for operators in OPERATORS.values()):
            return f"'{self.operator}' is not a known comparison. Choose another one."
        return self._value_problem(kind)

    def _value_problem(self, kind: ColumnKind | None) -> str | None:
        values = [value for value in _as_list(self.value) if value is not None and value != ""]
        if self.operator in NO_VALUE_OPERATORS:
            return None
        if self.operator == "is one of":
            return None if values else "Pick at least one value."
        if self.operator in _TEXT:
            if not values:
                return "Enter the text to look for."
            if self.operator == "matches regex":
                try:
                    re.compile(str(values[0]))
                except re.error as error:
                    return f"The regular expression is not valid: {error}."
            return None

        is_date = kind == "datetime" or self.operator in ("before", "after")
        if len(values) < (2 if self.operator == "between" else 1):
            if self.operator == "between":
                return "Enter both limits."
            return "Enter a date such as 2024-05-31." if is_date else "Enter a number."
        dates_fit = all(parse_date(value) for value in values)
        if is_date or (kind is None and self.operator == "between" and dates_fit):
            return None if dates_fit else "Enter dates such as 2024-05-31 or 2024-05-31 14:30."
        wrong = next((value for value in values if parse_number(value) is None), None)
        return None if wrong is None else f"'{wrong}' is not a number. Write it like 0.05 or 1200."

    def describe(self) -> str:
        """Return the rule as words, e.g. "mz between 700 and 900"."""
        if self.operator in NO_VALUE_OPERATORS:
            return f"{self.column} {self.operator}"
        joiner = " and " if self.operator == "between" else ", "
        return f"{self.column} {self.operator} {joiner.join(format_value(value) for value in _as_list(self.value))}"

    def to_dict(self) -> dict[str, ty.Any]:
        """Return a JSON-safe dictionary."""
        return {
            "column": self.column,
            "operator": self.operator,
            "value": _json_safe(self.value),
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, ty.Any]) -> FilterRule:
        """Create a rule from :meth:`to_dict`. Raises ValueError when the data is malformed."""
        if not isinstance(data, Mapping) or not all(isinstance(data.get(key), str) for key in ("column", "operator")):
            raise ValueError(f"Not a filter rule: {data!r}")
        return cls(data["column"], data["operator"], data.get("value"), bool(data.get("enabled", True)))

    def _mask(self, series: pd.Series, kind: ColumnKind) -> np.ndarray:
        """Return the matching rows of a column. The rule must have no problem."""
        if kind == "text":
            codes, labels = _text_codes(series)
            matches = self._text_matcher()
            # the last entry answers for missing values, whose code is -1
            lookup = np.array([matches(label) for label in [*labels, ""]], dtype=bool)
            return lookup[codes]

        missing = series.isna().to_numpy(dtype=bool)
        if self.operator in _EMPTY:
            return missing if self.operator == "is empty" else ~missing
        if kind == "boolean":
            result = np.zeros(len(series), dtype=bool)
            result[~missing] = series[~missing].to_numpy(dtype=bool)
            return result if self.operator == "is true" else ~result & ~missing
        return (self._number_mask(series) if kind == "number" else self._date_mask(series)) & ~missing

    def _text_matcher(self) -> ty.Callable[[str], bool]:
        operator = self.operator
        if operator == "is empty":
            return lambda label: not label
        if operator == "is not empty":
            return bool
        if operator == "is one of":
            allowed = {format_value(value) for value in _as_list(self.value)} - {""}
            return allowed.__contains__
        text = format_value(_as_list(self.value)[0])
        if operator == "matches regex":
            search = re.compile(text, re.IGNORECASE).search
            return lambda label: bool(label) and search(label) is not None
        needle = text.casefold()
        tests: dict[str, ty.Callable[[str], bool]] = {
            "contains": lambda label: needle in label,
            "does not contain": lambda label: needle not in label,
            "equals": lambda label: needle == label,
            "does not equal": lambda label: needle != label,
            "starts with": lambda label: label.startswith(needle),
            "ends with": lambda label: label.endswith(needle),
        }
        test = tests[operator]
        return lambda label: bool(label) and test(label.casefold())

    def _number_mask(self, series: pd.Series) -> np.ndarray:
        import pandas as pd

        if isinstance(series.dtype, np.dtype) and series.dtype.kind in "iuf":
            values = series.to_numpy()
        else:
            values = pd.to_numeric(series, errors="coerce").to_numpy(dtype=float, na_value=np.nan)
        numbers = [ty.cast("float", parse_number(value)) for value in _as_list(self.value)]
        if self.operator == "between":
            return (values >= min(numbers)) & (values <= max(numbers))
        return _COMPARE[self.operator](values, numbers[0])

    def _date_mask(self, series: pd.Series) -> np.ndarray:
        """Compare dates. A limit without a time stands for that whole day."""
        import pandas as pd

        if series.dtype == object:
            series = pd.to_datetime(series, errors="coerce", utc=True)
        if series.dt.tz is not None:
            series = series.dt.tz_localize(None)
        limits = sorted(ty.cast("tuple[dt.datetime, bool]", parse_date(value)) for value in _as_list(self.value))
        start, (last, is_day) = limits[0][0], limits[-1]
        after_end = series >= last + dt.timedelta(days=1) if is_day else series > last
        if self.operator == "before":
            return (series < start).to_numpy(dtype=bool)
        if self.operator == "after":
            return after_end.to_numpy(dtype=bool)
        return (series >= start).to_numpy(dtype=bool) & ~after_end.to_numpy(dtype=bool)


@dataclass
class FilterGroup:
    """Rules, and further groups, that must match together ("all") or one at a time ("any").

    Rules that are disabled, unfinished or about a missing column are left out, and so are groups without a usable
    rule. A group with nothing left matches every row.
    """

    mode: FilterMode = "all"
    rules: list[FilterRule | FilterGroup] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.mode not in ("all", "any"):
            raise ValueError(f"The mode of a filter group is 'all' or 'any', not {self.mode!r}.")

    def mask(self, df: ty.Any) -> np.ndarray:
        """Return a boolean array with True for every row of a pandas or polars table that matches."""
        df = as_dataframe(df)
        columns = self._used_columns(df)
        kinds = {name: _column_kind(series) for name, series in columns.items()}
        mask = self._mask(columns, kinds)
        return np.ones(len(df), dtype=bool) if mask is None else mask

    def _mask(self, columns: dict[str, pd.Series], kinds: dict[str, ColumnKind]) -> np.ndarray | None:
        """Return the matching rows, or None when no rule can be used."""
        result = None
        for rule in self.rules:
            if isinstance(rule, FilterGroup):
                mask = rule._mask(columns, kinds)
            elif rule.enabled and rule.problem(kinds) is None:
                mask = rule._mask(columns[rule.column], kinds[rule.column])
            else:
                mask = None
            if mask is not None:
                result = mask if result is None else (result & mask if self.mode == "all" else result | mask)
        return result

    def _used_columns(self, df: pd.DataFrame) -> dict[str, pd.Series]:
        used = {rule.column for rule in self.iter_rules()}
        return {name: df.iloc[:, index] for index, name in enumerate(column_names(df)) if name in used}

    def iter_rules(self) -> ty.Iterator[FilterRule]:
        """Go through every rule, including those of nested groups."""
        for rule in self.rules:
            if isinstance(rule, FilterGroup):
                yield from rule.iter_rules()
            else:
                yield rule

    def problems(self, df: ty.Any = None) -> list[tuple[FilterRule, str]]:
        """Return the enabled rules that are ignored, each with the reason."""
        kinds = None
        if df is not None:
            kinds = {name: _column_kind(series) for name, series in self._used_columns(as_dataframe(df)).items()}
        found = ((rule, rule.problem(kinds)) for rule in self.iter_rules() if rule.enabled)
        return [(rule, problem) for rule, problem in found if problem is not None]

    def describe(self) -> str:
        """Return the filter as a sentence, leaving out rules that are disabled or unfinished."""
        return self._joiner.join(self._descriptions()) or "every row"

    @property
    def _joiner(self) -> str:
        return " and " if self.mode == "all" else " or "

    def _descriptions(self) -> list[str]:
        """Return the words for each usable rule; a nested group with several rules goes in parentheses."""
        parts = []
        for rule in self.rules:
            if isinstance(rule, FilterGroup):
                nested = rule._descriptions()
                parts.extend([f"({rule._joiner.join(nested)})"] if len(nested) > 1 else nested)
            elif rule.enabled and rule.problem() is None:
                parts.append(rule.describe())
        return parts

    def to_dict(self) -> dict[str, ty.Any]:
        """Return a JSON-safe dictionary."""
        return {"mode": self.mode, "rules": [rule.to_dict() for rule in self.rules]}

    @classmethod
    def from_dict(cls, data: Mapping[str, ty.Any]) -> FilterGroup:
        """Create a group from :meth:`to_dict`. Raises ValueError when the data is malformed."""
        if not isinstance(data, Mapping) or not isinstance(data.get("rules"), list):
            raise ValueError(f"Not a filter group: {data!r}")  # noqa: TRY004 - one error type for any bad file
        rules = [
            cls.from_dict(rule) if isinstance(rule, Mapping) and "rules" in rule else FilterRule.from_dict(rule)
            for rule in data["rules"]
        ]
        return cls(data.get("mode", "all"), rules)


# ----------------------------------------------------------------------------------------------------------------------
# Saved filters
# ----------------------------------------------------------------------------------------------------------------------


def _read_filters(path: Path) -> tuple[dict[str, FilterGroup], bool]:
    """Return the filters that could be read, and whether all of the file was understood."""
    if not path.exists():
        return {}, True
    try:
        data = dict(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, TypeError, ValueError, RecursionError) as error:
        logger.warning(f"Could not read saved filters from '{path}': {error}")
        return {}, False
    filters, complete = {}, True
    for name, group in data.items():
        try:
            filters[name] = FilterGroup.from_dict(group)
        except (ValueError, RecursionError) as error:
            logger.warning(f"Skipped saved filter '{name}' in '{path}': {error}")
            complete = False
    return filters, complete


def load_filters(path: str | Path) -> dict[str, FilterGroup]:
    """Return the filters saved in a JSON file. A missing file or an unreadable entry is skipped, not an error."""
    return _read_filters(Path(path))[0]


def save_filters(path: str | Path, filters: Mapping[str, FilterGroup]) -> None:
    """Write filters to a JSON file. A file that could not be fully read before is kept as "<name>.bak"."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not _read_filters(path)[1]:
        path.replace(path.with_name(f"{path.name}.bak"))
    text = json.dumps({name: group.to_dict() for name, group in filters.items()}, indent=2)
    temporary = path.with_name(f"{path.name}.tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)
