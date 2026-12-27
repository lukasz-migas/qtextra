# QtPlaybackBar

Transport controls for stepping through frames: mobility frames, serial sections or a list of ions.

## Screenshot

{{ show_example('qt_playback_bar.py', 680) }}

## Usage

```python
from qtextra.widgets.qt_playback_bar import QtPlaybackBar

bar = QtPlaybackBar(parent, fps=10)
bar.evt_frame_changed.connect(show_frame)  # called with the frame index

bar.setFrames(len(stack), labels=lambda i: f"m/z {mz[i]:.2f}")
show_frame(bar.value())
bar.setRange(10, 40)  # optional: play only a part
bar.play()
```

## Example

Source: `examples/qt_playback_bar.py`

{{ include_example('qt_playback_bar.py') }}

## Notes

- `evt_frame_changed` is emitted once per change and not when the frame stays the same. It is not emitted for the
  frame that is already current, so show `bar.value()` yourself after loading.
- The current frame is always inside the range; scrubbing outside it is clamped.
- Playback is paced by elapsed time. When drawing a frame takes too long, frames are skipped and none are queued.
- Playback pauses when the bar is hidden or closed, including when its window is minimised or its tab is switched.
- Drag the triangles under the slider to set the range and double click the slider to use all frames again.
- Keys, when the slider or a button has focus: Space play or pause (on a button it presses that button), Left/Right
  step, Shift+Left/Right 10 frames, Home/End, `[` and `]` set the start and end of the range, backslash uses all
  frames again.
- With fewer than two frames the controls are disabled.

## API

{{ show_members('qtextra.widgets.qt_playback_bar.QtPlaybackBar') }}
