# QtPresetBar

A row to pick, change and save named presets for the settings of a form, which shows when the
current values no longer match the chosen preset.

## Screenshot

{{ show_example('qt_preset_bar.py', 560) }}

## Example

Source: `examples/qt_preset_bar.py`

{{ include_example('qt_preset_bar.py') }}

## Usage

```python
from qtextra.utils.presets import Preset, PresetStore
from qtextra.widgets.qt_preset_bar import QtPresetBar

builtins = [
    Preset("fast", "Fast", "Quick look at the data.", {"tolerance": 10.0, "smooth": False}, builtin=True),
    Preset("accurate", "Accurate", "Slower, fewer false peaks.", {"tolerance": 3.0, "smooth": True}, builtin=True),
]
store = PresetStore(builtins, path=config_dir / "peak_presets.json")

bar = QtPresetBar(parent, store)
bar.bind({"tolerance": tolerance_spin, "smooth": smooth_check})
bar.set_preset("fast")
bar.evt_preset_applied.connect(lambda preset: recompute())
```

For a form with its own settings object, pass `getter` (returns a dictionary) and `setter` (takes
one) instead of `bind`, and call `refresh()` after the form changes.

## Notes

- Built-in presets are read-only. To change one, edit the form and use "Save as".
- A preset may hold only some of the settings. The others keep their value and never count as
  modified. Settings in a preset that the form does not know are ignored.
- Decimal numbers are compared with a small tolerance, so the rounding of a spin box does not mark
  the preset as modified.
- `evt_preset_applied` is emitted after all values are set, also after "Revert" and "Save as".
  `evt_modified_changed` is not emitted while a preset is being applied.
- Values must be types that JSON can store. Bound comboboxes are matched by their text.
- The file is read once, when the store is created. If two programs write the same file, the last
  one wins.
- A missing or damaged file never raises: the store starts with the built-in presets only. The
  damaged file is kept with the extension `.bak` when the store next saves.
- An imported preset whose name is taken gets a number, for example "Fast (2)".
- `show_mode=True` adds a Basic/Advanced switch. The bar only emits `evt_mode_changed`; hiding the
  advanced settings is up to the form.

## API

{{ show_members('qtextra.widgets.qt_preset_bar.QtPresetBar') }}

{{ show_members('qtextra.utils.presets.PresetStore') }}

{{ show_members('qtextra.utils.presets.Preset') }}
