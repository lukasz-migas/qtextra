# QtToleranceEdit

Edit a mass tolerance as a number with a ppm/Da switch, and see what it means in the other unit.

## Screenshot

{{ show_example('qt_tolerance_edit.py', 620) }}

## Usage

```python
from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit

edit = QtToleranceEdit(parent, value=5, unit="ppm", reference=800)
edit.evt_value_changed.connect(lambda value, unit: print(value, unit))

low, high = edit.mzWindow(760.5851)  # one ion
lows, highs = edit.mzWindow(mz_array)  # or many
half_da = edit.asDa(760.5851)  # the same number whichever unit is shown

edit.setReference((100, 2000))  # compare the units over a mass range
```

The conversions are also available without the widget:

```python
from qtextra.widgets.qt_tolerance_edit import da_to_ppm, ppm_to_da, tolerance_window

ppm_to_da(5, 800)  # 0.004
da_to_ppm(0.004, 800)  # 5.0
tolerance_window(5, "ppm", 800)  # (799.996, 800.004)
```

## Example

Source: `examples/qt_tolerance_edit.py`

{{ include_example('qt_tolerance_edit.py') }}

## Notes

- The tolerance is a half-window: +/- 5 ppm covers 5 ppm below and 5 ppm above the m/z. The tooltip shows the resulting
  limits.
- Switching the unit converts the number at `reference`, so the physical window stays the same there. For a mass range
  the conversion is done at its middle, and the windows at both ends change.
- Without a reference nothing is converted: each unit keeps the number that was last used with it. The same happens with
  `setUnit(unit, convert=False)`.
- The value is kept in full precision and rounded for display only. Switching back and forth returns the same number.
- `evt_value_changed(value, unit)` is emitted once per change. A typed number counts when it is finished with Enter, Tab
  or a click elsewhere.
- Values must be above zero. `setValue` raises `ValueError` otherwise.
- Pass `units=("ppm",)` to offer one unit and hide the switch.

## API

{{ show_members('qtextra.widgets.qt_tolerance_edit.QtToleranceEdit') }}
