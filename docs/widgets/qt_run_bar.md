# QtRunBar

A run button that also says whether the result on screen still matches the current settings,
with progress, elapsed time, cancel and error details in a bar of constant height.

## Screenshot

{{ show_example('qt_run_bar.py', 520) }}

## Example

Source: `examples/qt_run_bar.py`

{{ include_example('qt_run_bar.py') }}

## Usage

```python
bar = QtRunBar(parent, text="Find peaks", shortcut="Ctrl+Return")
bar.evt_run.connect(start_worker)
bar.evt_cancel.connect(stop_worker)

# whenever a setting changes, and once at the start
bar.setSettings({"method": "Centroid", "tolerance": 5.0})

# from the worker's callbacks, in the GUI thread
bar.start(maximum=100)
bar.setProgress(40)
bar.finish()  # or bar.fail(exception), or bar.cancelled()
```

## Notes

- The bar runs nothing itself. It emits `evt_run` and `evt_cancel`, and shows what you report back.
- `start()` remembers the settings. The result is out of date (`isStale()`) while the current settings
  differ from those of the last successful run, and valid again when the user sets them back.
- A change made during a run is reported once the run finishes.
- A run that fails or is cancelled does not replace the result, so the bar keeps comparing with the
  last successful run.
- Settings are compared by value, including numpy arrays, NaN and float rounding. Values that cannot
  be compared count as changed. Only containers and arrays are copied, so pass a copy of any other
  object that you edit in place.
- Use `markStale("new dataset")` for changes that are not settings. The mark stays until a run
  started afterwards succeeds.
- Cancel changes the state to "cancelling" and emits `evt_cancel` once. Call `cancelled()` when the
  work has stopped. `finish()` and `fail()` are also accepted, in case the work ended first.
- A call that makes no sense in the current state, such as `finish()` while idle, changes nothing,
  emits nothing and returns `False`.
- `reset()` forgets the last result, for example after the dataset was closed.
- Pass an exception to `fail()` to show its traceback behind the "Details" button.

## API

{{ show_members('qtextra.widgets.qt_run_bar.QtRunBar') }}
