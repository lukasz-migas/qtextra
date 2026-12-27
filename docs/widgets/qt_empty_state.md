# QtEmptyState

A panel shown in place of an empty table, list or plot: an icon, a title, one hint sentence and up to two
action buttons. It also covers the loading, no matches and error cases.

## Screenshot

{{ show_example('qt_empty_state.py', 900) }}

## Usage

```
from qtextra.widgets.qt_empty_state import QtEmptyState

state = QtEmptyState.attach(table_view, auto=True)  # shown while the model has no rows
state.set_empty("No results yet", "Run the annotation first.", action=("Run annotation", run))

state.set_loading("Annotating")
state.set_error("Annotation failed", "Check the database path.", details=traceback_text, action=("Try again", run))
state.clear()  # back to following the row count
```

## Example

Source: `examples/qt_empty_state.py`

{{ include_example('qt_empty_state.py') }}

## Notes

- `state` is one of `hidden`, `empty`, `loading`, `no_matches` or `error`. `evt_state_changed` is emitted once per
  change. The widget hides itself in the `hidden` state, so in a `QStackedWidget` switch pages from that signal.
- `attach(target)` covers the target (headers and scrollbars included) and is deleted with it. `QSplitter` cannot be
  a target; attach to one of its panes.
- With `auto=True` the loading and error states set by you take priority over the row count until you call `clear()`
  or set another state. Call `refresh()` after `setModel`.
- In auto mode call `set_no_matches` after the filter is applied. It is dropped as soon as the view has rows.
- When there is not enough height the icon is dropped first, then the hint, which moves to the tooltip.
- `details` open in a popup with selectable text and a copy button.

## API

{{ show_members('qtextra.widgets.qt_empty_state.QtEmptyState') }}
