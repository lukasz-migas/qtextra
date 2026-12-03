"""Qt-free state behind ``QtSampleAttributeEditor``: per-sample ``{key: value}`` attributes with change tracking.

The data is a mapping of ``sample -> {key: value}`` where values are JSON scalars (str, int, float, bool).
A missing key means "not set"; there are no ``None`` values.
"""

from __future__ import annotations

import csv
import datetime as dt
import math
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
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError(f"'{value}' is not a finite number.")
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
            number = float(text)
        except ValueError:
            raise ValueError(f"'{text}' is not a number.") from None
        if not math.isfinite(number):
            raise ValueError(f"'{text}' is not a finite number.")
        return number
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
    kinds: dict[str, Kind]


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
        # Explicit kinds and the last known kinds of columns that were cleared.
        self._kinds: dict[str, Kind] = {}
        self._saved_kinds: dict[str, Kind] = {}
        self._undo: list[_Snapshot] = []
        self._redo: list[_Snapshot] = []

    # Loading -------------------------------------------------------------------------------------------------------
    def set_data(self, data: ty.Mapping[str, ty.Mapping[str, Value]]) -> None:
        """Replace all samples; clears edits and history."""
        self.samples = list(data)
        self.original = {s: dict(tags) for s, tags in data.items()}
        self.values = deepcopy(self.original)
        self._kinds.clear()
        self._saved_kinds.clear()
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
        keys.update(dict.fromkeys(self._kinds))
        return list(keys)

    def kind_of(self, key: str) -> Kind:
        """Return the chosen kind, or infer it from the stored values."""
        if key == self.display_key:
            return "text"
        if key in self._kinds:
            return self._kinds[key]
        return infer_kind(tags[key] for tags in self.values.values() if key in tags)

    def declared_kinds(self) -> dict[str, Kind]:
        """Return the column kinds retained independently of the current values."""
        return dict(self._kinds)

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
        """Return sorted value counts as a dict, grouping equal Python keys such as True and 1."""
        counts: dict[Value, int] = {}
        for value, count in self.value_counts(key):
            counts[value] = counts.get(value, 0) + count
        return counts

    def value_counts(self, key: str) -> list[tuple[Value, int]]:
        """Return sorted counts, distinguishing values with different scalar types."""
        counts: dict[tuple[type, Value], int] = {}
        for tags in self.values.values():
            if key in tags:
                value = tags[key]
                identity = (type(value), value)
                counts[identity] = counts.get(identity, 0) + 1
        return sorted(
            ((value, count) for (_, value), count in counts.items()),
            key=lambda item: (_is_number(item[0]), str(item[0]).casefold()),
        )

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
        self._undo.append(_Snapshot(deepcopy(self.values), dict(self._kinds)))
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
        snapshot = _Snapshot(deepcopy(self.values), dict(self._kinds))
        changed = 0
        changed_keys: dict[str, Kind] = {}
        kind_cache: dict[str, Kind] = dict(kinds or {})
        for sample, key, value in cells:
            if sample not in self.values or self.is_readonly(key):
                continue
            if key not in kind_cache:
                kind_cache[key] = self.kind_of(key)
            try:
                coerced = coerce_value(value, kind_cache[key])
            except ValueError:
                continue
            if self._write(sample, key, coerced):
                changed += 1
                changed_keys[key] = kind_cache[key]
        if changed:
            self._undo.append(snapshot)
            self._redo.clear()
            for key, kind in changed_keys.items():
                if key not in self._kinds and self.count_set(key) == 0:
                    self._kinds[key] = kind
            self.assign_colors()
        return changed

    def set_values(self, samples: ty.Iterable[str], key: str, value: ty.Any) -> int:
        """Set ``key`` to ``value`` for many samples (``None`` clears). Raises ``ValueError`` for invalid input."""
        if self.is_readonly(key):
            return 0
        kind = self.kind_of(key)
        coerce_value(value, kind)  # raise early for invalid input
        return self.set_cells(((s, key, value) for s in samples), kinds={key: kind})

    def add_attribute(self, key: str, kind: Kind = "categorical") -> bool:
        """Add an empty attribute. Returns ``False`` if the key already exists."""
        key = key.strip()
        if not key or key in self.all_keys():
            return False
        self._snapshot()
        self._kinds[key] = kind
        return True

    def rename_attribute(self, old: str, new: str) -> bool:
        """Rename or merge an attribute, retaining existing target cells and validating moved values."""
        new = new.strip()
        if not new or old == new or self.is_readonly(old) or self.is_readonly(new):
            return False
        target_exists = new in self.all_keys()
        target_kind = self._kinds.get(new)
        moved: dict[str, Value] = {}
        for sample, tags in self.values.items():
            if old not in tags or new in tags:
                continue
            value = tags[old]
            if target_kind is not None and (
                target_kind in ("number", "date")
                or (target_kind == "tag" and not isinstance(value, bool))
                or (target_kind == "categorical" and not isinstance(value, str))
            ):
                try:
                    coerced = coerce_value(value, target_kind)
                except ValueError:
                    return False
                if coerced is None:
                    return False
                value = coerced
            moved[sample] = value
        self._snapshot()
        for sample, tags in self.values.items():
            tags.pop(old, None)
            if sample in moved:
                tags[new] = moved[sample]
        if old in self._kinds:
            kind = self._kinds.pop(old)
            if not target_exists:
                self._kinds[new] = kind
        return True

    def delete_attribute(self, key: str) -> bool:
        """Remove an attribute from every sample."""
        if self.is_readonly(key) or key not in self.all_keys():
            return False
        self._snapshot()
        for tags in self.values.values():
            tags.pop(key, None)
        self._kinds.pop(key, None)
        return True

    def rename_value(self, key: str, old: Value, new: ty.Any) -> int:
        """Replace every ``old`` value of ``key`` with ``new`` (merging when ``new`` exists)."""
        if self.is_readonly(key):
            return 0
        kind = self.kind_of(key)
        try:
            new = coerce_value(new, kind)
        except ValueError:
            return 0
        samples = []
        for sample in self.samples:
            value = self.get(sample, key)
            if type(value) is type(old) and value == old:
                samples.append(sample)
        old_color = self.colors.get(str(old))
        copy_color = new is not None and str(new) not in self.colors
        changed = self.set_cells(((s, key, new) for s in samples), kinds={key: kind})
        if changed and copy_color and old_color is not None:
            self.colors[str(new)] = old_color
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
        self._redo.append(_Snapshot(deepcopy(self.values), dict(self._kinds)))
        snap = self._undo.pop()
        self.values, self._kinds = snap.values, snap.kinds
        return True

    def redo(self) -> bool:
        """Redo the last undone edit."""
        if not self._redo:
            return False
        self._undo.append(_Snapshot(deepcopy(self.values), dict(self._kinds)))
        snap = self._redo.pop()
        self.values, self._kinds = snap.values, snap.kinds
        return True

    def revert(self) -> bool:
        """Discard all unsaved edits (can be undone)."""
        if not self.is_dirty:
            return False
        self._snapshot()
        self.values = deepcopy(self.original)
        restored_keys = {key for tags in self.values.values() for key in tags}
        self._kinds = {key: kind for key, kind in self._saved_kinds.items() if key in restored_keys}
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

    def mark_saved(
        self,
        samples: ty.Iterable[str] | None = None,
        *,
        changes: ty.Mapping[str, ty.Mapping[str, Value | None]] | None = None,
        kinds: ty.Mapping[str, Kind] | None = None,
    ) -> None:
        """Accept saved values and their kinds, optionally from a submitted save payload."""
        kinds = self._kinds if kinds is None else kinds
        removed_keys: set[str] = set()
        for s in self.samples if samples is None else samples:
            if s not in self.values:
                continue
            saved: ty.Mapping[str, Value | None]
            if changes is None:
                saved = self.values[s]
                removed_keys.update(self.original[s].keys() - saved.keys())
                self.original[s] = dict(self.values[s])
            else:
                saved = changes.get(s, {})
                for key, value in saved.items():
                    if value is None:
                        self.original[s].pop(key, None)
                        removed_keys.add(key)
                    else:
                        self.original[s][key] = value
            self._saved_kinds.update(
                {key: kinds[key] for key, value in saved.items() if value is not None and key in kinds}
            )
        if removed_keys & self._saved_kinds.keys():
            original_keys = {key for tags in self.original.values() for key in tags}
            for key in self._saved_kinds.keys() - original_keys:
                del self._saved_kinds[key]

    def reload_sample(self, sample: str, tags: ty.Mapping[str, Value]) -> None:
        """Replace the saved values of a sample (e.g. after it changed on disk), keeping unsaved edits on top."""
        previous = self.original[sample]

        def rebase(values: dict[str, Value]) -> dict[str, Value]:
            updated = dict(tags)
            for key in previous.keys() | values.keys():
                old, value = previous.get(key), values.get(key)
                if type(old) is type(value) and old == value:
                    continue
                if value is None:
                    updated.pop(key, None)
                else:
                    updated[key] = value
            return updated

        self.values[sample] = rebase(self.values[sample])
        for snapshot in (*self._undo, *self._redo):
            snapshot.values[sample] = rebase(snapshot.values[sample])
        self.original[sample] = dict(tags)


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
    with path.open(encoding="utf-8-sig", newline="") as handle:
        delimiter = _delimiter_for(path, handle.read(4096))
        handle.seek(0)
        rows = [row for row in csv.reader(handle, delimiter=delimiter) if any(cell.strip() for cell in row)]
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
    ambiguous: list[str] = field(default_factory=list)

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
    first column): exact name first, then ignoring case, then the display key's value. Ambiguous
    IDs are skipped and duplicate column names are rejected. For repeated rows, the last valid
    nonempty value per cell wins. Empty cells are ignored. A negative tag cancels an earlier
    proposal for that cell and leaves any stored value intact.
    """
    if not header:
        return ImportPlan(id_column="", columns=[])
    if id_column is None:
        id_column = next((h for h in header if h.casefold() in ID_COLUMNS), header[0])
    indexes: dict[str, int] = {}
    for index, key in enumerate(header):
        if not key:
            continue
        if key in indexes:
            raise ValueError(f"Duplicate import column '{key}'.")
        indexes[key] = index
    id_index = list(header).index(id_column)
    columns = [key for key, index in indexes.items() if index != id_index and not store.is_readonly(key)]

    by_lower: dict[str, list[str]] = {}
    by_display: dict[str, list[str]] = {}
    for s in store.samples:
        by_lower.setdefault(s.casefold(), []).append(s)
        if store.display_key:
            label = store.original[s].get(store.display_key)
            if label is not None:
                by_display.setdefault(str(label).casefold(), []).append(s)

    plan = ImportPlan(id_column=id_column, columns=columns)
    existing = set(store.all_keys())
    for key in columns:
        col = indexes[key]
        plan.kinds[key] = store.kind_of(key) if key in existing else infer_text_kind(r[col] for r in rows)
    proposed: dict[tuple[str, str], Value] = {}
    for row in rows:
        row_id = row[id_index].strip()
        if not row_id:
            continue
        folded = row_id.casefold()
        matches = [row_id] if row_id in store.values else by_lower.get(folded) or by_display.get(folded, [])
        if not matches:
            plan.unmatched.append(row_id)
            continue
        if len(matches) > 1:
            plan.ambiguous.append(row_id)
            continue
        sample = matches[0]
        plan.matched[row_id] = sample
        for key in columns:
            text = row[indexes[key]].strip()
            if not text:
                continue
            try:
                new = coerce_value(text, plan.kinds[key])
            except ValueError:
                plan.invalid.append((sample, key, text))
                continue
            if new is None:
                proposed.pop((sample, key), None)
            else:
                proposed[sample, key] = new
    for (sample, key), new in proposed.items():
        old = store.get(sample, key)
        if old != new or type(old) is not type(new):
            plan.changes.append((sample, key, old, new))
    return plan
