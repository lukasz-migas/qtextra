# QtPathEdit

A form row to choose a file or a folder. Type or paste a path, browse for it, drop it on the row or pick a recent
one. The path is checked as you go, with an icon in the field and a one-line message below it.

## Screenshot

{{ show_example('qt_path_edit.py', 600) }}

## Usage

```python
from qtextra.widgets.qt_path_edit import QtPathEdit

peaklist = QtPathEdit(parent, file_filter="Peaklist (*.csv *.json)", required=True, recent=store)
output = QtPathEdit(parent, mode="directory", required=True)


def update_export(*_):
    export_btn.setEnabled(peaklist.isValid() and output.isValid())


peaklist.evt_valid_changed.connect(update_export)
output.evt_valid_changed.connect(update_export)
update_export()
```

## Example

Source: `examples/qt_path_edit.py`

{{ include_example('qt_path_edit.py') }}

## Notes

- `status()` is "empty", "valid", "warning" or "error". A warning, such as a file that will be replaced, is still
  valid. An empty field is valid unless `required` is set.
- Typed text is checked 400 ms after the last keystroke, and at once when you press Enter, leave the field, browse,
  drop or call a setter. Calling `path()` or `isValid()` checks pending text first, so the answer is never out of date.
- `evt_path_changed` is emitted once per change of the path, and `evt_valid_changed` only when validity flips. Both
  fire for changes made in code too. Neither fires at start-up, so read `isValid()` once yourself.
- Call `validate()` right before using the path to notice files that were deleted or created in the meantime.
- Quotes and `file://` are removed from pasted text, and `~` and environment variables are expanded. Relative paths
  are refused, because the working directory of a desktop application means little to its user.
- The line for the message is always reserved, so a form does not jump. Use `show_message=False` to drop it; the
  message then stays available as a tooltip. In a `QFormLayout` this also keeps the label level with the field.
- With `multiple=True` and more than one file the field shows a summary such as "3 files", with the paths in its
  tooltip. Clear it with the button in the field, Delete or Backspace.
- With `recent`, valid paths that the user chooses are added to the store. Paths set in code are not. The menu only
  lists paths that match the file filter.
- There is no Tab completion: Qt's file system completer looks at the disk on every keystroke, which freezes the
  window when a network drive is slow.

## API

{{ show_members('qtextra.widgets.qt_path_edit.QtPathEdit') }}
