"""Named sets of parameter values, kept in memory or in a JSON file."""

from __future__ import annotations

import json
import math
import os
import re
import typing as ty
from collections.abc import Iterable, Mapping, Sequence
from contextlib import suppress
from dataclasses import dataclass, field, replace
from numbers import Real
from pathlib import Path

from loguru import logger

__all__ = ("Preset", "PresetError", "PresetStore", "diff_values", "values_equal")

FILE_VERSION = 1


class PresetError(ValueError):
    """A preset cannot be created, changed, read or written. The message can be shown to the user."""


@dataclass(frozen=True)
class Preset:
    """Named set of parameter values.

    Parameters
    ----------
    key : str
        Stable identifier, e.g. to remember the selected preset in the settings. Renaming a preset keeps its key.
    label : str
        Name shown to the user. Defaults to the key.
    description : str
        One line that explains when to use the preset.
    values : Mapping[str, Any]
        Parameter values. A preset may hold only some of the parameters.
    builtin : bool
        Whether the preset ships with the application and is read-only.
    """

    key: str
    label: str = ""
    description: str = ""
    values: Mapping[str, ty.Any] = field(default_factory=dict)
    builtin: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "label", self.label or self.key)
        object.__setattr__(self, "values", dict(self.values))


def values_equal(first: ty.Any, second: ty.Any) -> bool:
    """Compare two parameter values: numbers with a small tolerance, sequences and mappings item by item."""
    first, second = _to_plain(first), _to_plain(second)
    if isinstance(first, Real) and isinstance(second, Real):
        if math.isnan(first) or math.isnan(second):
            return math.isnan(first) and math.isnan(second)
        return math.isclose(first, second, rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(first, (list, tuple)) and isinstance(second, (list, tuple)):
        return len(first) == len(second) and all(map(values_equal, first, second))
    if isinstance(first, Mapping) and isinstance(second, Mapping):
        return first.keys() == second.keys() and all(values_equal(first[key], second[key]) for key in first)
    return bool(first == second)


def diff_values(expected: Mapping[str, ty.Any], current: Mapping[str, ty.Any]) -> dict[str, tuple[ty.Any, ty.Any]]:
    """Return ``{key: (expected, current)}`` for the values that differ, ignoring keys that only one side has."""
    return {
        key: (value, current[key])
        for key, value in expected.items()
        if key in current and not values_equal(value, current[key])
    }


def _to_plain(value: ty.Any) -> ty.Any:
    """Convert numpy arrays and scalars to Python values."""
    return value.tolist() if hasattr(value, "tolist") else value


def _json_default(value: ty.Any) -> ty.Any:
    if hasattr(value, "tolist"):
        return value.tolist()
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f"values of type {type(value).__name__} are not supported")


class PresetStore:
    """Built-in presets plus the presets of the user.

    Parameters
    ----------
    builtins : Sequence[Preset]
        Read-only presets that ship with the application.
    path : str or Path or None
        JSON file with the presets of the user. It is read once, here, and rewritten after each change. A missing or
        unreadable file gives an empty list; an unreadable one is kept as ``<name>.bak`` before it is replaced. Use
        ``None`` to keep the presets in memory only.
    """

    def __init__(self, builtins: Sequence[Preset] = (), path: str | os.PathLike[str] | None = None) -> None:
        self._builtins = {preset.key: replace(preset, builtin=True) for preset in builtins}
        if len(self._builtins) != len(builtins):
            raise PresetError("Built-in presets must have different keys.")
        self._user: dict[str, Preset] = {}
        self._path = Path(path) if path is not None else None
        self._needs_backup = False
        self._load()

    @property
    def path(self) -> Path | None:
        """File with the presets of the user, or None when they are kept in memory only."""
        return self._path

    @property
    def builtins(self) -> list[Preset]:
        """Presets that ship with the application."""
        return list(self._builtins.values())

    @property
    def user_presets(self) -> list[Preset]:
        """Presets of the user, oldest first."""
        return list(self._user.values())

    @property
    def presets(self) -> list[Preset]:
        """All presets, built-in ones first."""
        return [*self.builtins, *self.user_presets]

    def __contains__(self, key: object) -> bool:
        return key in self._builtins or key in self._user

    def get(self, key: str) -> Preset:
        """Return the preset with this key, or raise ``KeyError``."""
        return self._builtins[key] if key in self._builtins else self._user[key]

    def name_error(self, name: str, key: str | None = None) -> str:
        """Explain why ``name`` cannot be used, or return an empty string.

        Parameters
        ----------
        name : str
            Name to check. Upper and lower case count as the same name.
        key : str or None
            Preset that is being renamed, which may keep its own name.
        """
        name = name.strip()
        if not name:
            return "Enter a name for the preset."
        for preset in self.presets:
            if preset.key != key and preset.label.casefold() == name.casefold():
                return f"A preset named '{preset.label}' already exists. Choose another name."
        return ""

    def add(self, name: str, values: Mapping[str, ty.Any], description: str = "") -> Preset:
        """Add a user preset and return it."""
        self._check_name(name)
        name = name.strip()
        preset = Preset(_unique_key(name, self), name, description.strip(), _serializable(name, values))
        self._commit({**self._user, preset.key: preset})
        return preset

    def update(self, key: str, values: Mapping[str, ty.Any]) -> Preset:
        """Replace the values of a user preset and return the new preset."""
        preset = self._get_user(key)
        preset = replace(preset, values=_serializable(preset.label, values))
        self._commit({**self._user, key: preset})
        return preset

    def rename(self, key: str, name: str, description: str | None = None) -> Preset:
        """Change the name, and optionally the description, of a user preset. Its key stays the same."""
        preset = self._get_user(key)
        self._check_name(name, key)
        description = preset.description if description is None else description.strip()
        preset = replace(preset, label=name.strip(), description=description)
        self._commit({**self._user, key: preset})
        return preset

    def delete(self, key: str) -> None:
        """Delete a user preset."""
        self._get_user(key)
        self._commit({other: preset for other, preset in self._user.items() if other != key})

    def import_file(self, path: str | os.PathLike[str]) -> list[Preset]:
        """Add every preset from an exported file and return the new presets.

        A preset whose name is taken gets a numbered name, e.g. ``"Fast (2)"``. Nothing is added when the file is not
        a valid preset file.
        """
        path = Path(path)
        try:
            entries = _read_entries(path)
            imported = [_from_dict(entry) for entry in entries]
        except (OSError, ValueError) as error:
            raise PresetError(f"Could not import presets from '{path.name}': {error}") from error
        user = dict(self._user)
        added = [self._insert(user, preset) for preset in imported]
        if added:
            self._commit(user)
        return added

    def export_file(self, path: str | os.PathLike[str], keys: Iterable[str] | None = None) -> None:
        """Write presets to a file that :meth:`import_file` can read.

        Parameters
        ----------
        path : str or Path
            File to write.
        keys : Iterable[str] or None
            Presets to export, built-in ones included. All presets of the user by default.
        """
        presets = self.user_presets if keys is None else [self.get(key) for key in keys]
        _write(Path(path), presets)

    def _get_user(self, key: str) -> Preset:
        if key in self._builtins:
            raise PresetError(f"'{self._builtins[key].label}' is a built-in preset and cannot be changed.")
        return self._user[key]

    def _check_name(self, name: str, key: str | None = None) -> None:
        if error := self.name_error(name, key):
            raise PresetError(error)

    def _insert(self, user: dict[str, Preset], preset: Preset) -> Preset:
        """Add a preset read from a file to ``user``, with a new name and key when these are taken."""
        names = {other.label.casefold() for other in (*self._builtins.values(), *user.values())}
        label, number = preset.label, 2
        while label.casefold() in names:
            label = f"{preset.label} ({number})"
            number += 1
        taken = {*self._builtins, *user}
        key = preset.key if preset.key and preset.key not in taken else _unique_key(label, taken)
        user[key] = replace(preset, key=key, label=label)
        return user[key]

    def _load(self) -> None:
        if self._path is None or not self._path.exists():
            return
        try:
            entries = _read_entries(self._path)
        except (OSError, ValueError) as error:
            logger.warning(f"Could not read presets from {self._path}: {error}")
            self._needs_backup = True
            return
        for entry in entries:
            try:
                self._insert(self._user, _from_dict(entry))
            except ValueError as error:
                logger.warning(f"Skipped a preset in {self._path}: {error}")
                self._needs_backup = True

    def _commit(self, user: dict[str, Preset]) -> None:
        """Write the presets, then make them current, so that a failed write changes nothing."""
        if self._path is not None:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            if self._needs_backup and self._path.exists():
                os.replace(self._path, self._path.with_name(f"{self._path.name}.bak"))
            self._needs_backup = False
            _write(self._path, user.values())
        self._user = user


def _unique_key(name: str, taken: ty.Container[str]) -> str:
    base = re.sub(r"\W+", "-", name.casefold()).strip("-") or "preset"
    key, number = base, 2
    while key in taken:
        key = f"{base}-{number}"
        number += 1
    return key


def _serializable(name: str, values: Mapping[str, ty.Any]) -> dict[str, ty.Any]:
    """Return an independent copy of ``values`` as it would be read back from the file."""
    try:
        return json.loads(json.dumps(dict(values), default=_json_default))
    except (TypeError, ValueError) as error:
        raise PresetError(f"Could not save '{name}': {error}.") from error


def _read_entries(path: Path) -> list[ty.Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("presets"), list):
        raise PresetError("the file does not contain presets")
    return data["presets"]


def _from_dict(entry: ty.Any) -> Preset:
    if not isinstance(entry, dict):
        raise PresetError("a preset is not a JSON object")
    key, label, description = (entry.get(name, "") for name in ("key", "label", "description"))
    if not all(isinstance(text, str) for text in (key, label, description)) or not label.strip():
        raise PresetError("a preset has no valid name")
    values = entry.get("values")
    if not isinstance(values, dict):
        raise PresetError(f"preset '{label}' has no values")
    return Preset(key, label.strip(), description, values)


def _write(path: Path, presets: Iterable[Preset]) -> None:
    """Write presets through a temporary file, so that an interrupted write cannot damage an existing file."""
    data = {
        "version": FILE_VERSION,
        "presets": [
            {"key": preset.key, "label": preset.label, "description": preset.description, "values": preset.values}
            for preset in presets
        ],
    }
    text = json.dumps(data, indent=2, default=_json_default)
    temporary = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    finally:
        with suppress(OSError):
            temporary.unlink()
