# QtRecentList

A list of recently used files and folders for a start screen or an "Open recent" panel, with pinning, search and
handling of paths that no longer exist. The entries live in a `RecentPaths` store, which several running
applications can share.

## Screenshot

{{ show_example('qt_recent_list.py', 640) }}

## Usage

```python
from qtextra.utils.recent import RecentPaths
from qtextra.widgets.qt_recent_list import QtRecentList

store = RecentPaths(config_dir / "recent.json")
recent = QtRecentList(parent, store)


def open_path(path):
    if load_dataset(path):
        store.add(path, kind="dataset")
        recent.refresh()


recent.evt_open.connect(open_path)
```

## Example

Source: `examples/qt_recent_list.py`

{{ include_example('qt_recent_list.py') }}

## Notes

- The list does not open anything itself. Add the path to the store once your application has opened it, so that a
  failed attempt does not move to the top.
- Paths are looked up in a worker thread, so a slow network drive does not freeze the window. Until the answer
  arrives a path is shown as if it exists.
- Missing entries are greyed out and offer "Locate..." and "Remove". Removing an entry never deletes anything from
  disk.
- The search box appears from six entries on. It matches the label, the name and the folder.
- Keyboard: Up and Down move between rows, Enter opens, P pins or unpins, Delete removes, Tab reaches the buttons
  of the current row. Down in the search box goes to the first row and Enter opens it.
- `evt_changed` is emitted when the user pins, removes or locates an entry, and not for changes made in code.
- `RecentPaths(None)` keeps the entries in memory only. With a file, the list is read again before every change and
  the file is replaced in one step. Two applications that change it within the same few milliseconds can still lose
  one of the two changes.
- Pinned entries do not count towards `max_items`.
- Pass `kind` to show only one kind of entry from a shared store.

## API

{{ show_members('qtextra.widgets.qt_recent_list.QtRecentList') }}

### RecentPaths

{{ show_members('qtextra.utils.recent.RecentPaths') }}
