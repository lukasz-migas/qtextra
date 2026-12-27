"""Store of recently used files and folders, optionally shared between processes."""

from __future__ import annotations

import json
import os
import tempfile
import time
import typing as ty
from contextlib import suppress
from dataclasses import dataclass, replace
from pathlib import Path

from koyo.typing import PathLike
from loguru import logger

__all__ = ("RecentPath", "RecentPaths", "format_age")

_UNITS = (
    ("year", 31_536_000),
    ("month", 2_592_000),
    ("week", 604_800),
    ("day", 86_400),
    ("hour", 3_600),
    ("minute", 60),
)
_MAX_TIMESTAMP = 1e11  # anything later (or infinite) cannot be shown as a date


@dataclass(frozen=True)
class RecentPath:
    """One recently used file or folder.

    Attributes
    ----------
    path : Path
        Location of the file or folder.
    label : str | None
        Text to show instead of the file name.
    kind : str | None
        Free-form group, such as "project" or "file".
    last_opened : float
        Time of last use, in seconds since the epoch.
    pinned : bool
        Pinned entries are listed first and are never dropped to make room.
    """

    path: Path
    label: str | None = None
    kind: str | None = None
    last_opened: float = 0.0
    pinned: bool = False

    @property
    def name(self) -> str:
        """Label, or the file name when there is no label."""
        return self.label or self.path.name or str(self.path)


def _normalise(path: PathLike) -> Path:
    # Path() already drops trailing slashes; absolute() and normcase() only work on the text, so a dead network
    # drive cannot block here
    return Path(path).absolute()


def _key(path: PathLike) -> str:
    return os.path.normcase(_normalise(path))


def _entry_from_dict(data: ty.Any) -> RecentPath | None:
    """Return the entry stored in `data`, or None when it makes no sense."""
    try:
        if not data["path"]:
            return None
        last_opened = float(data.get("last_opened") or 0.0)
        return RecentPath(
            path=_normalise(data["path"]),
            label=str(data["label"]) if data.get("label") else None,
            kind=str(data["kind"]) if data.get("kind") else None,
            last_opened=last_opened if 0 <= last_opened <= _MAX_TIMESTAMP else 0.0,
            pinned=bool(data.get("pinned", False)),
        )
    except (KeyError, TypeError, ValueError, AttributeError):
        return None


def _entry_to_dict(entry: RecentPath) -> dict[str, ty.Any]:
    return {
        "path": str(entry.path),
        "label": entry.label,
        "kind": entry.kind,
        "last_opened": entry.last_opened,
        "pinned": entry.pinned,
    }


class RecentPaths:
    """Recently used files and folders, kept in memory or in a JSON file.

    Several processes may use the same file: it is read again before every change and replaced in one step, so a
    reader never sees a half-written file. Problems with the file are logged and never raised.

    Parameters
    ----------
    filename : PathLike | None
        JSON file that holds the entries. With None the entries live in memory only.
    max_items : int
        Number of unpinned entries to keep.
    """

    def __init__(self, filename: PathLike | None = None, max_items: int = 30) -> None:
        self.filename = Path(filename) if filename is not None else None
        self.max_items = max_items
        self._memory: list[RecentPath] = []

    def entries(self, kind: str | None = None) -> list[RecentPath]:
        """Return the entries, pinned first and then most recent first.

        Parameters
        ----------
        kind : str | None
            Only return entries of this kind.
        """
        entries = [entry for entry in self._load() or [] if kind is None or entry.kind == kind]
        return sorted(entries, key=lambda entry: (not entry.pinned, -entry.last_opened))

    def add(
        self, path: PathLike, label: str | None = None, kind: str | None = None, last_opened: float | None = None
    ) -> bool:
        """Record that `path` was used.

        A path that is already listed moves to the top; it stays pinned and keeps its label and kind unless new
        ones are given. The oldest unpinned entries are dropped when there are more than `max_items` of them.

        Parameters
        ----------
        path : PathLike
            File or folder that was used.
        label : str | None
            Text to show instead of the file name.
        kind : str | None
            Free-form group, such as "project".
        last_opened : float | None
            Time of use in seconds since the epoch, by default now.

        Returns
        -------
        bool
            Whether the change was saved.
        """
        entries = self._load()
        if entries is None:
            return False
        old = next((entry for entry in entries if _key(entry.path) == _key(path)), None)
        entry = RecentPath(
            path=_normalise(path),
            label=label or (old.label if old else None),
            kind=kind or (old.kind if old else None),
            last_opened=time.time() if last_opened is None else float(last_opened),
            pinned=old.pinned if old else False,
        )
        others = [item for item in entries if item is not old]
        unpinned = sorted(
            (item for item in [entry, *others] if not item.pinned), key=lambda item: item.last_opened, reverse=True
        )
        pinned = [item for item in [entry, *others] if item.pinned]
        return self._save(pinned + unpinned[: self.max_items])

    def remove(self, path: PathLike) -> bool:
        """Forget `path`. Return False when it was not listed or could not be saved."""
        entries = self._load() or []
        kept = [entry for entry in entries if _key(entry.path) != _key(path)]
        return len(kept) != len(entries) and self._save(kept)

    def pin(self, path: PathLike) -> bool:
        """Pin `path`. Return False when nothing changed."""
        return self._set_pinned(path, True)

    def unpin(self, path: PathLike) -> bool:
        """Unpin `path`. Return False when nothing changed."""
        return self._set_pinned(path, False)

    def clear(self, include_pinned: bool = False) -> bool:
        """Forget all entries, keeping the pinned ones unless `include_pinned` is set.

        Returns
        -------
        bool
            False when there was nothing to forget or the change could not be saved.
        """
        entries = self._load() or []
        kept = [] if include_pinned else [entry for entry in entries if entry.pinned]
        return len(kept) != len(entries) and self._save(kept)

    def relocate(self, old: PathLike, new: PathLike) -> bool:
        """Replace the path `old` with `new`, keeping its label, kind, time and pin.

        If `new` is already listed, the two entries are merged.

        Returns
        -------
        bool
            False when `old` is not listed, nothing changed or the change could not be saved.
        """
        entries = self._load() or []
        entry = next((item for item in entries if _key(item.path) == _key(old)), None)
        if entry is None or entry.path == _normalise(new):
            return False
        same = [item for item in entries if item is not entry and _key(item.path) == _key(new)]
        moved = replace(
            entry,
            path=_normalise(new),
            last_opened=max(item.last_opened for item in [entry, *same]),
            pinned=any(item.pinned for item in [entry, *same]),
        )
        return self._save([moved if item is entry else item for item in entries if item not in same])

    def _set_pinned(self, path: PathLike, pinned: bool) -> bool:
        entries = self._load() or []
        updated = [replace(entry, pinned=pinned) if _key(entry.path) == _key(path) else entry for entry in entries]
        return updated != entries and self._save(updated)

    def _load(self) -> list[RecentPath] | None:
        """Return the stored entries, or None when the file is there but cannot be read right now.

        None keeps a passing read error (a locked file, a network hiccup) from wiping the list with the next change.
        """
        if self.filename is None:
            return list(self._memory)
        try:
            data = json.loads(self.filename.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return []
        except OSError as exc:
            logger.warning(f"Could not read recent paths from '{self.filename}': {exc}")
            return None
        except (ValueError, RecursionError) as exc:
            logger.warning(f"Ignoring damaged list of recent paths in '{self.filename}': {exc}")
            return []
        entries: dict[str, RecentPath] = {}
        for item in data if isinstance(data, list) else []:
            entry = _entry_from_dict(item)
            if entry is not None:
                entries.setdefault(_key(entry.path), entry)
        return list(entries.values())

    def _save(self, entries: list[RecentPath]) -> bool:
        """Store the entries and return whether that worked."""
        if self.filename is None:
            self._memory = entries
            return True
        temporary = None
        try:
            self.filename.parent.mkdir(parents=True, exist_ok=True)
            handle, temporary = tempfile.mkstemp(prefix=f".{self.filename.name}.", dir=self.filename.parent)
            with os.fdopen(handle, "w", encoding="utf-8") as file:
                json.dump([_entry_to_dict(entry) for entry in entries], file, indent=1)
            os.replace(temporary, self.filename)
        except OSError as exc:
            logger.warning(f"Could not save recent paths to '{self.filename}': {exc}")
            if temporary is not None:
                with suppress(OSError):
                    os.unlink(temporary)
            return False
        return True


def format_age(timestamp: float, now: float | None = None) -> str:
    """Return how long ago `timestamp` was, such as "5 minutes ago" or "3 days ago".

    Parameters
    ----------
    timestamp : float
        Time in seconds since the epoch.
    now : float | None
        Time to compare with, by default the current time.
    """
    seconds = (time.time() if now is None else now) - timestamp
    for unit, size in _UNITS:
        if seconds >= size:
            count = int(seconds // size)
            return f"{count} {unit}{'s' if count > 1 else ''} ago"
    return "just now"
