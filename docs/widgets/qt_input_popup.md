# QtInputPopup

A compact popup beside a clicked control for editing one value: an integer, a float, a line of text or a choice.

## Screenshot

{{ show_example('qt_input_popup.py', 460) }}

## Usage

```
from qtextra.widgets.qt_input_popup import QtInputPopup

popup = QtInputPopup.floating(window, "Opacity", value=layer.opacity, minimum=0, maximum=1, step_size=0.05)
popup.evt_preview.connect(layer.set_opacity)  # also restores the original value on cancel
popup.evt_accepted.connect(layer.set_opacity)
popup.show_near(button)

popup = QtInputPopup.text(window, "Name", value=name, validator=lambda v: None if v.strip() else "Enter a name.")
popup.evt_accepted.connect(rename)
popup.show_near(name_button, "right")
```

## Example

Source: `examples/qt_input_popup.py`

{{ include_example('qt_input_popup.py') }}

## Notes

- Enter accepts. Escape and a click outside cancel.
- The popup deletes itself when closed, so create a new one for each edit.
- `validator` returns an error message or `None`. While it returns a message, the Accept button is disabled and no
  preview is emitted.
- `evt_preview` is emitted about 100 ms after the last edit. If the popup is cancelled after a preview, it is emitted
  once more with the original value.
- `show_near(widget, position)` takes `below`, `above`, `right` or `left` and keeps the popup on screen.

## API

{{ show_members('qtextra.widgets.qt_input_popup.QtInputPopup') }}
