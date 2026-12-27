# QtRangeEdit

Edit a (low, high) pair with two spin boxes, a two-handle slider and an optional histogram that shows what is cut off.

## Screenshot

{{ show_example('qt_range_edit.py', 640) }}

## Usage

```python
from qtextra.widgets.qt_range_edit import QtRangeEdit

edit = QtRangeEdit(parent, decimals=3, suffix=" Da")
edit.set_data(mz_values)  # bounds, histogram and the "62% of values" readout
edit.set_value(300, 900)

edit.evt_value_changed.connect(update_label)  # follows every drag
edit.evt_value_committed.connect(run_filter)  # once the user has finished

low, high = edit.value
keep = (mz_values >= low) & (mz_values <= high)
```

Without data, give the bounds yourself: `QtRangeEdit(parent, minimum=0, maximum=100, decimals=0)`.

## Example

Source: `examples/qt_range_edit.py`

{{ include_example('qt_range_edit.py') }}

## Notes

- Drag a handle to change one limit, or drag between the handles to move both. A click on the track moves the nearest
  handle. A double-click selects the full range.
- The low value never passes the high one. A dragged handle stops at the other handle. A number typed past the other
  limit is kept and pushes that limit along, so a new range can be typed in any order.
- Tab goes through the low field, both handles and the high field. Arrow keys move a handle by one step, Page Up and
  Page Down by ten, Home and End as far as it can go.
- The wheel only changes a value when the field or slider has the focus, so it does not get in the way of scrolling a
  form.
- `evt_value_committed` is emitted on mouse release, on Enter and when a field loses focus, and 0.3 seconds after the
  last key press, wheel turn or click on a spin box button. Changes made from code emit `evt_value_changed` only.
- `set_data` copies and sorts the values once, so the readout is exact and dragging never touches the data again. Ten
  million values take around half a second. NaN and infinite values are ignored.
- `set_data` and `set_bounds` keep the current range where possible: a full range stays full, any other range is limited
  to the new bounds, and it is reset when nothing of it is left.
- With `log=True`, values at or below zero have no place on the track. They get no bar and count as outside the range.
  Check `is_full_range` to skip a filter that should keep them. The lowest bound is the smallest number that can be
  shown with `decimals`.
- With `decimals=0` the value is a pair of `int`.

## API

{{ show_members('qtextra.widgets.qt_range_edit.QtRangeEdit') }}
