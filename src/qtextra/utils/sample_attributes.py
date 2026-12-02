"""Qt-free state behind ``QtSampleAttributeEditor``: per-sample ``{key: value}`` attributes with change tracking.

The data is a mapping of ``sample -> {key: value}`` where values are JSON scalars (str, int, float, bool).
A missing key means "not set"; there are no ``None`` values.
"""

from __future__ import annotations

import csv
import datetime as dt
import re
import typing as ty
from copy import deepcopy
from dataclasses import dataclass, field
from pathlib import Path

__all__ = (
    "KINDS",
    "AttributeInfo",
    "AttributeIssue",
    "ImportPlan",
    "SampleAttributeStore",
    "Value",
    "coerce_value",
    "infer_kind",
    "infer_text_kind",
    "plan_import",
    "read_table",
    "write_table",
)

Value = str | int | float | bool
Kind = ty.Literal["categorical", "number", "date", "tag", "text"]
KINDS: tuple[Kind, ...] = ("categorical", "number", "date", "tag", "text")
DEFAULT_PALETTE: tuple[str, ...] = (
    "#4E79A7", "#F28E2B", "#E15759", "#76B7B2", "#59A14F", "#EDC948", "#B07AA1", "#FF9DA7", "#9C755F",
    "#A0CBE8", "#FFBE7D", "#8CD17D", "#B6992D", "#499894", "#D37295", "#FABFD2", "#86BCB6", "#F1CE63",
)  # fmt: skip
_INT_RE = re.compile(r"^[+-]?\d+$")
_TRUE = {"true", "yes", "y"}
_FALSE = {"false", "no", "n"}


def _is_date(value: ty.Any) -> bool:
    if not isinstance(value, str) or len(value) != 10:
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_float(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _is_number(value: ty.Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def infer_kind(values: ty.Iterable[Value]) -> Kind:
    """Infer the attribute kind from stored (JSON-typed) values.

    All bools is a tag, all numbers a number, all ISO dates a date, all other strings categorical,
    and a mix of types is text.
    """
    values = list(values)
    if not values:
        return "categorical"
    if all(isinstance(v, bool) for v in values):
        return "tag"
    if all(_is_number(v) for v in values):
        return "number"
    if all(isinstance(v, str) for v in values):
        return "date" if all(_is_date(v) for v in values) else "categorical"
    return "text"


def infer_text_kind(texts: ty.Iterable[str]) -> Kind:
    """Infer the kind of a column of strings (e.g. read from a CSV file), ignoring empty cells."""
    texts = [t.strip() for t in texts if t and t.strip()]
    if not texts:
        return "categorical"
    if all(_is_float(t) for t in texts):
        return "number"
    if all(_is_date(t) for t in texts):
        return "date"
    if all(t.lower() in _TRUE | _FALSE for t in texts):
        return "tag"
    return "categorical"


def coerce_value(value: ty.Any, kind: Kind) -> Value | None:
    """Convert user input to the stored value for ``kind``.

    Returns ``None`` when the value means "not set" (empty text, ``None``, an unticked tag).
    Raises ``ValueError`` when the input is not valid for the kind.
    """
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        if not value:
            return None
    if kind == "tag":
        if isinstance(value, str):
            low = value.lower()
            if low in _TRUE:
                return True
            if low in _FALSE:
                return None
            raise ValueError(f"'{value}' is not a yes/no value.")
        return True if value else None
    if kind == "number":
        if isinstance(value, bool):
            raise ValueError("Expected a number, got a yes/no value.")
        if _is_number(value):
            return value
        text = str(value)
        if _INT_RE.match(text):
            return int(text)
        try:
            return float(text)
        except ValueError:
            raise ValueError(f"'{text}' is not a number.") from None
    if kind == "date":
        if isinstance(value, (dt.date, dt.datetime)):
            return value.isoformat()[:10]
        if not _is_date(value):
            raise ValueError(f"'{value}' is not a date (expected YYYY-MM-DD).")
        return str(value)
    # categorical / text keep the type for scalars from JSON, but user text stays text
    if isinstance(value, (bool, int, float)) and kind == "text":
        return value
    return str(value)


@dataclass
class AttributeInfo:
    """Description of one attribute (column)."""

    key: str
    kind: Kind
    readonly: bool = False
    hidden: bool = False


@dataclass
class AttributeIssue:
    """A problem with an attribute, optionally fixable by merging ``source`` into ``target``."""

    message: str
    source: str | None = None
    target: str | None = None


@dataclass
class _Snapshot:
    values: dict[str, dict[str, Value]]
    extra: dict[str, Kind]


class SampleAttributeStore:
    """Attributes of many samples, with the originally loaded values, unsaved edits and undo/redo.

    Parameters
    ----------
    readonly_keys
        Keys that can be shown but never edited.
    hidden_keys
        Keys that are hidden unless the user asks to see them (also read-only).
    display_key
        Optional key shown as the second, pinned column (e.g. a display name).
    palette
        Colours handed out to values that do not have one yet.
    """

    def __init__(
        self,
        readonly_keys: ty.Iterable[str] = (),
        hidden_keys: ty.Iterable[str] = (),
        display_key: str | None = None,
        palette: ty.Sequence[str] = DEFAULT_PALETTE,
    ) -> None:
        self.readonly_keys = set(readonly_keys)
        self.hidden_keys = set(hidden_keys)
        self.display_key = display_key
        self.palette = tuple(palette)
        self.samples: list[str] = []
        self.original: dict[str, dict[str, Value]] = {}
        self.values: dict[str, dict[str, Value]] = {}
        self.colors: dict[str, str] = {}
        # attributes the user added that have no value yet, with their chosen kind
        self._extra: dict[str, Kind] = {}
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []

    # Loading -------------------------------------------------------------------------------------------------------
    def set_data(self, data: ty.Mapping[str, ty.Mapping[str, Value]]) -> None:
        """Replace all samples; clears edits and history."""
        self.samples = list(data)
        self.original = {s: dict(tags) for s, tags in data.items()}
        self.values = deepcopy(self.original)
        self._extra.clear()
        self._undo.clear()
        self._redo.clear()
        self.assign_colors()

    def data(self) -> dict[str, dict[str, Value]]:
        """Return a copy of the current (edited) values."""
        return deepcopy(self.values)

    def add_samples(self, data: ty.Mapping[str, ty.Mapping[str, Value]]) -> list[str]:
        """Append samples (existing names are skipped), keeping other samples' edits. Clears undo history."""
        added = []
        for sample, tags in data.items():
            if sample in self.values:
                continue
            self.samples.append(sample)
            self.original[sample] = dict(tags)
            self.values[sample] = dict(tags)
            added.append(sample)
        if added:
            self._undo.clear()
            self._redo.clear()
            self.assign_colors()
        return added

    def remove_samples(self, samples: ty.Iterable[str]) -> list[str]:
        """Remove samples (and their unsaved edits), keeping other samples' edits. Clears undo history."""
        removed = [s for s in dict.fromkeys(samples) if s in self.values]
        for sample in removed:
            self.samples.remove(sample)
            del self.original[sample], self.values[sample]
        if removed:
            self._undo.clear()
            self._redo.clear()
        return removed

    # Attributes ----------------------------------------------------------------------------------------------------
    def all_keys(self) -> list[str]:
        """All attribute keys in first-seen order, display key first."""
        keys: dict[str, None] = {}
        if self.display_key:
            keys[self.display_key] = None
        for tags in self.values.values():
            keys.update(dict.fromkeys(tags))
        keys.update(dict.fromkeys(self._extra))
        return list(keys)

    def kind_of(self, key: str) -> Kind:
        """Kind of an attribute, inferred from its values."""
        if key == self.display_key:
            return "text"
        values = [tags[key] for tags in self.values.values() if key in tags]
        if not values:
            return self._extra.get(key, "categorical")
        return infer_kind(values)

    def is_readonly(self, key: str) -> bool:
        """Whether a key cannot be edited."""
        return key in self.readonly_keys or key in self.hidden_keys

    def attributes(self) -> list[AttributeInfo]:
        """All attributes with their kind and flags."""
        return [
            AttributeInfo(key, self.kind_of(key), readonly=self.is_readonly(key), hidden=key in self.hidden_keys)
            for key in self.all_keys()
        ]

    def unique_values(self, key: str) -> dict[Value, int]:
        """Values of an attribute with their counts, sorted."""
        counts: dict[Value, int] = {}
        for tags in self.values.values():
            if key in tags:
                counts[tags[key]] = counts.get(tags[key], 0) + 1
        return dict(sorted(counts.items(), key=lambda kv: (_is_number(kv[0]), str(kv[0]).casefold())))

    def count_set(self, key: str) -> int:
        """Number of samples that have ``key``."""
        return sum(key in tags for tags in self.values.values())

    def get(self, sample: str, key: str) -> Value | None:
        """Current value of a cell."""
        return self.values[sample].get(key)

    def issues(self, key: str) -> list[AttributeIssue]:
        """Problems with an attribute, currently keys that only differ by letter case."""
        out = []
        for other in self.all_keys():
            if other != key and other.casefold() == key.casefold():
                n_key, n_other = self.count_set(key), self.count_set(other)
                target, source = (other, key) if n_other >= n_key else (key, other)
                out.append(
                    AttributeIssue(
                        f"'{key}' ({n_key} sample(s)) and '{other}' ({n_other} sample(s)) differ only by letter "
                        f"case, so they are stored as two separate attributes.",
                        source=source,
                        target=target,
                    )
                )
        return out

    # Colours -------------------------------------------------------------------------------------------------------
    def assign_colors(self) -> None:
        """Give values without a colour one, deterministically (sorted keys and values, unused colours first)."""
        for key in sorted(self.all_keys()):
            kind = self.kind_of(key)
            if kind == "tag":
                new = [key]
            elif kind == "categorical" and key != self.display_key:
                new = [str(v) for v in self.unique_values(key)]
            else:
                continue
            for value in new:
                if value not in self.colors:
                    used = set(self.colors.values())
                    free = [c for c in self.palette if c not in used]
                    self.colors[value] = free[0] if free else self.palette[len(self.colors) % len(self.palette)]

    def color_for(self, value: Value) -> str:
        """Colour of a value (or of a tag key)."""
        if str(value) not in self.colors:
            self.assign_colors()
        return self.colors.get(str(value), self.palette[0])

    # Edits ---------------------------------------------------------------------------------------------------------
    def _snapshot(self) -> None:
        self._undo.append(_Snapshot(deepcopy(self.values), dict(self._extra)))
        self._redo.clear()

    def _write(self, sample: str, key: str, value: Value | None) -> bool:
        tags = self.values[sample]
        if value is None:
            if key not in tags:
                return False
            del tags[key]
            return True
        if tags.get(key) == value and type(tags.get(key)) is type(value):
            return False
        tags[key] = value
        return True

    def set_cells(self, cells: ty.Iterable[tuple[str, str, ty.Any]], kinds: ty.Mapping[str, Kind] | None = None) -> int:
        """Set many ``(sample, key, value)`` cells as a single undo step.

        Values are coerced to each key's kind (or ``kinds[key]`` when given); ``None``/empty removes the key.
        Read-only keys and invalid values are skipped. Returns the number of cells that changed.
        """
        snapshot = _Snapshot(deepcopy(self.values), dict(self._extra))
        changed = 0
        kind_cache: dict[str, Kind] = dict(kinds or {})
        for sample, key, value in cells:
            if sample not in self.values or self.is_readonly(key):
                continue
            kind = kind_cache.setdefault(key, self.kind_of(key))
            try:
                coerced = coerce_value(value, kind)
            except ValueError:
                continue
            changed += self._write(sample, key, coerced)
        if changed:
            self._undo.append(snapshot)
            self._redo.clear()
            # added attributes that now have values no longer need their kind remembered, while attributes that
            # just lost their last value keep their column and kind until deleted explicitly
            self._extra = {k: v for k, v in self._extra.items() if self.count_set(k) == 0}
            self._extra.update({k: v for k, v in kind_cache.items() if self.count_set(k) == 0})
            self.assign_colors()
        return changed

    def set_values(self, samples: ty.Iterable[str], key: str, value: ty.Any) -> int:
        """Set ``key`` to ``value`` for many samples (``None`` clears). Raises ``ValueError`` for invalid input."""
        if not self.is_readonly(key):
            coerce_value(value, self.kind_of(key))  # raise early for invalid input
        return self.set_cells((s, key, value) for s in samples)

    def add_attribute(self, key: str, kind: Kind = "categorical") -> bool:
        """Add an empty attribute. Returns ``False`` if the key already exists."""
        key = key.strip()
        if not key or key in self.all_keys():
            return False
        self._snapshot()
        self._extra[key] = kind
        return True

    def rename_attribute(self, old: str, new: str) -> bool:
        """Rename (or merge into an existing) attribute; on conflict the existing ``new`` value wins."""
        new = new.strip()
        if not new or old == new or self.is_readonly(old) or self.is_readonly(new):
            return False
        self._snapshot()
        for tags in self.values.values():
            if old in tags:
                value = tags.pop(old)
                tags.setdefault(new, value)
        if old in self._extra:
            self._extra.setdefault(new, self._extra.pop(old))
        return True

    def delete_attribute(self, key: str) -> bool:
        """Remove an attribute from every sample."""
        if self.is_readonly(key) or key not in self.all_keys():
            return False
        self._snapshot()
        for tags in self.values.values():
            tags.pop(key, None)
        self._extra.pop(key, None)
        return True

    def rename_value(self, key: str, old: Value, new: ty.Any) -> int:
        """Replace every ``old`` value of ``key`` with ``new`` (merging when ``new`` exists)."""
        samples = [s for s in self.samples if self.values[s].get(key) == old]
        changed = self.set_cells((s, key, new) for s in samples)
        if changed and str(new) not in self.colors and str(old) in self.colors:
            self.colors[str(new)] = self.colors[str(old)]
        return changed

    # History -------------------------------------------------------------------------------------------------------
    @property
    def can_undo(self) -> bool:
        """Whether there is something to undo."""
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        """Whether there is something to redo."""
        return bool(self._redo)

    def undo(self) -> bool:
        """Undo the last edit."""
        if not self._undo:
            return False
        self._redo.append(_Snapshot(deepcopy(self.values), dict(self._extra)))
        snap = self._undo.pop()
        self.values, self._extra = snap.values, snap.extra
        return True

    def redo(self) -> bool:
        """Redo the last undone edit."""
        if not self._redo:
            return False
        self._undo.append(_Snapshot(deepcopy(self.values), dict(self._extra)))
        snap = self._redo.pop()
        self.values, self._extra = snap.values, snap.extra
        return True

    def revert(self) -> bool:
        """Discard all unsaved edits (can be undone)."""
        if not self.is_dirty:
            return False
        self._snapshot()
        self.values = deepcopy(self.original)
        self._extra.clear()
        return True

    # Dirty tracking ------------------------------------------------------------------------------------------------
    def is_cell_dirty(self, sample: str, key: str) -> bool:
        """Whether a cell differs from its loaded value."""
        a, b = self.values[sample].get(key), self.original[sample].get(key)
        return a != b or type(a) is not type(b)

    def is_sample_dirty(self, sample: str) -> bool:
        """Whether a sample has unsaved edits."""
        return any(self.is_cell_dirty(sample, k) for k in set(self.values[sample]) | set(self.original[sample]))

    @property
    def is_dirty(self) -> bool:
        """Whether there are unsaved edits."""
        return any(self.is_sample_dirty(s) for s in self.samples)

    def dirty_samples(self) -> list[str]:
        """Samples with unsaved edits."""
        return [s for s in self.samples if self.is_sample_dirty(s)]

    def dirty_cell_count(self) -> int:
        """Number of edited cells."""
        return sum(self.is_cell_dirty(s, k) for s in self.samples for k in set(self.values[s]) | set(self.original[s]))

    def changes(self) -> dict[str, dict[str, Value | None]]:
        """Unsaved edits per sample: ``{sample: {key: new_value}}``, where ``None`` means the key was removed."""
        out: dict[str, dict[str, Value | None]] = {}
        for s in self.dirty_samples():
            keys = set(self.values[s]) | set(self.original[s])
            out[s] = {k: self.values[s].get(k) for k in sorted(keys) if self.is_cell_dirty(s, k)}
        return out

    def mark_saved(self, samples: ty.Iterable[str] | None = None) -> None:
        """Accept the current values of ``samples`` (default all) as saved."""
        for s in self.samples if samples is None else samples:
            if s in self.values:
                self.original[s] = deepcopy(self.values[s])

    def reload_sample(self, sample: str, tags: ty.Mapping[str, Value]) -> None:
        """Replace the saved values of a sample (e.g. after it changed on disk), keeping unsaved edits on top."""
        keys = set(self.values[sample]) | set(self.original[sample])
        edits = {k: self.values[sample].get(k) for k in keys if self.is_cell_dirty(sample, k)}
        self.original[sample] = dict(tags)
        self.values[sample] = dict(tags)
        for key, value in edits.items():
            self._write(sample, key, value)


# ---------------------------------------------------------------------------------------------------------------------
# Delimited text import / export
# ---------------------------------------------------------------------------------------------------------------------
ID_COLUMNS = ("sample", "dataset", "name", "id")


def _delimiter_for(path: Path, sample: str = "") -> str:
    suffix = path.suffix.lower()
    if suffix == ".csv":
        return ","
    if suffix == ".tsv":
        return "\t"
    try:
        return csv.Sniffer().sniff(sample, delimiters=",\t;").delimiter
    except csv.Error:
        return "\t"


def read_table(path: str | Path) -> tuple[list[str], list[list[str]]]:
    """Read a CSV / TSV / TXT file. Returns the header and the data rows (all strings)."""
    path = Path(path)
    text = path.read_text(encoding="utf-8-sig")
    reader = csv.reader(text.splitlines(), delimiter=_delimiter_for(path, text[:4096]))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if not rows:
        return [], []
    header = [h.strip() for h in rows[0]]
    width = len(header)
    return header, [(row + [""] * width)[:width] for row in rows[1:]]


def write_table(
    path: str | Path,
    data: ty.Mapping[str, ty.Mapping[str, Value]],
    keys: ty.Sequence[str],
    sample_label: str = "sample",
) -> None:
    """Write ``{sample: {key: value}}`` to CSV (``.csv``) or tab-separated text (``.tsv`` / ``.txt``)."""
    path = Path(path)
    delimiter = "," if path.suffix.lower() == ".csv" else "\t"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        writer.writerow([sample_label, *keys])
        for sample, tags in data.items():
            writer.writerow([sample, *(_format_cell(tags.get(k)) for k in keys)])


def _format_cell(value: Value | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


@dataclass
class ImportPlan:
    """What importing a table would do."""

    id_column: str
    columns: list[str]
    matched: dict[str, str] = field(default_factory=dict)  # row id -> sample
    unmatched: list[str] = field(default_factory=list)
    kinds: dict[str, Kind] = field(default_factory=dict)
    # (sample, key, old value, new value) for cells that would change
    changes: list[tuple[str, str, Value | None, Value]] = field(default_factory=list)
    invalid: list[tuple[str, str, str]] = field(default_factory=list)  # (sample, key, text)

    def cells(self, columns: ty.Iterable[str] | None = None) -> list[tuple[str, str, Value]]:
        """Cells to apply, optionally limited to some columns."""
        keep = set(self.columns if columns is None else columns)
        return [(s, k, new) for s, k, _, new in self.changes if k in keep]


def plan_import(
    store: SampleAttributeStore,
    header: ty.Sequence[str],
    rows: ty.Sequence[ty.Sequence[str]],
    id_column: str | None = None,
) -> ImportPlan:
    """Work out how a table maps onto ``store`` without changing it.

    Rows are matched to samples by the id column (default: a column named sample/dataset/name/id, else the
    first column): exact name first, then ignoring case, then the display key's value. Empty cells are
    ignored, so importing never clears a value.
    """
    if not header:
        return ImportPlan(id_column="", columns=[])
    if id_column is None:
        id_column = next((h for h in header if h.casefold() in ID_COLUMNS), header[0])
    id_index = list(header).index(id_column)
    columns = [h for i, h in enumerate(header) if i != id_index and h and not store.is_readonly(h)]

    by_lower = {s.casefold(): s for s in store.samples}
    by_display = {}
    if store.display_key:
        for s in store.samples:
            label = store.original[s].get(store.display_key)
            if label is not None:
                by_display.setdefault(str(label).casefold(), s)

    plan = ImportPlan(id_column=id_column, columns=columns)
    existing = set(store.all_keys())
    for key in columns:
        col = list(header).index(key)
        plan.kinds[key] = store.kind_of(key) if key in existing else infer_text_kind(r[col] for r in rows)
    for row in rows:
        row_id = row[id_index].strip()
        if not row_id:
            continue
        sample = (
            row_id if row_id in store.values else by_lower.get(row_id.casefold(), by_display.get(row_id.casefold()))
        )
        if sample is None:
            plan.unmatched.append(row_id)
            continue
        plan.matched[row_id] = sample
        for key in columns:
            text = row[list(header).index(key)].strip()
            if not text:
                continue
            try:
                new = coerce_value(text, plan.kinds[key])
            except ValueError:
                plan.invalid.append((sample, key, text))
                continue
            old = store.get(sample, key)
            if new is not None and (old != new or type(old) is not type(new)):
                plan.changes.append((sample, key, old, new))
    return plan
