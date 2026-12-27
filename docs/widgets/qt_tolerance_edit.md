# QtToleranceEdit

Edit a tolerance as a number with a switch between relative and absolute units, and see what it means in the other unit.

## Screenshot

{{ show_example('qt_tolerance_edit.py', 620) }}

## Usage

```python
from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit

edit = QtToleranceEdit(parent, value=2, units=("%", "mm"), reference=80, quantity="length")
edit.evt_value_changed.connect(lambda value, unit: print(value, unit))

low, high = edit.limits(25)  # one value
lows, highs = edit.limits(lengths)  # or many
half_mm = edit.valueIn("mm", 25)  # the same number whichever unit is shown

edit.setReference((10, 120))  # compare the units over a range
```

`"%"` and `"ppm"` are relative to the value. Any other name is an absolute unit, the one the values themselves are in.
Use `ToleranceUnit` for another scale, or to set the first number and the decimals of a unit:

```python
from qtextra.widgets.qt_tolerance_edit import ToleranceUnit

units = ("%", "mm", ToleranceUnit("um", factor=0.001, default=100, decimals=0))  # for values in mm

# mass spectrometry
QtToleranceEdit(
    parent, units=("ppm", ToleranceUnit("Da", default=0.01, decimals=5)), reference=(100, 2000), quantity="m/z"
)
```

## Example

Source: `examples/qt_tolerance_edit.py`

{{ include_example('qt_tolerance_edit.py') }}

## Notes

- The tolerance is a half-width: +/- 5 % covers 5 % below and 5 % above the value. The tooltip shows the resulting
  limits. For negative values a relative tolerance uses their size without the sign.
- Switching between a relative and an absolute unit converts the number at the reference, so the limits stay the same
  there. For a range the conversion is done at its middle, and the limits at both ends change.
- Without a reference such a switch converts nothing: each unit keeps the number that was last used with it. The same
  happens with `setUnit(unit, convert=False)`. Units of the same kind, e.g. mm and um, never need a reference.
- The reference cannot be zero, and a range cannot contain it, because a relative tolerance has no size there.
- The value is kept in full precision and rounded for display only. Switching back and forth returns the same number.
- `evt_value_changed(value, unit)` is emitted once per change. A typed number counts when it is finished with Enter, Tab
  or a click elsewhere.
- Values must be above zero. `setValue` raises `ValueError` otherwise.
- With one unit, which is the default, the switch is hidden.

## API

{{ show_members('qtextra.widgets.qt_tolerance_edit.QtToleranceEdit') }}

{{ show_members('qtextra.widgets.qt_tolerance_edit.ToleranceUnit') }}
