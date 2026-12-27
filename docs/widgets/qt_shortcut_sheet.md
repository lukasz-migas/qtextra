# QtShortcutSheet

A searchable overview of a window's keyboard shortcuts, read from the window itself so it cannot go out of date.

## Screenshot

{{ show_example('qt_shortcut_sheet.py', 1000) }}

## Usage

```python
from qtextra.widgets.qt_shortcut_sheet import QtShortcutSheet

sheet = QtShortcutSheet.install(window, shortcut="F1")  # or "?"
sheet.add_entries("Canvas", [("Space", "Pan while held"), ("Shift+drag", "Zoom to box")])

sheet.show_sheet()  # e.g. from a Help menu item
text = sheet.as_markdown()  # the same content as tables, for documentation
```

## Example

Source: `examples/qt_shortcut_sheet.py`

{{ include_example('qt_shortcut_sheet.py') }}

## Notes

- The window is read again on every opening. Menu actions are grouped by their top-level menu, toolbar actions by the
  toolbar's window title, everything else is listed under "General".
- A `QShortcut` has no text, so it is listed only when `setWhatsThis()` was called on it.
- Hidden actions are left out and disabled ones are shown muted.
- The search matches the description, the group and the keys (also as written portably, e.g. `ctrl+s` on macOS).
- Close with Escape, a click outside or the opening shortcut. A shortcut that types a character, such as `?`, only
  closes the sheet while the search box is empty.
- Manual entries are shown as written; keys are split into caps at `+`.
- `as_markdown()` uses portable key names (`Ctrl+S`), so the result does not depend on the platform.

## API

{{ show_members('qtextra.widgets.qt_shortcut_sheet.QtShortcutSheet') }}

{{ show_members('qtextra.widgets.qt_shortcut_sheet.ShortcutSheetController') }}
