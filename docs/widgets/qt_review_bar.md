# QtReviewBar

A bar to label many items one after the other from the keyboard, with suggestions, undo and
progress.

## Screenshot

{{ show_example('qt_review_bar.py', 600) }}

## Example

Source: `examples/qt_review_bar.py`

{{ include_example('qt_review_bar.py') }}

## Usage

```python
from qtextra.widgets.qt_review_bar import QtReviewBar, ReviewItem, ReviewLabel

labels = [ReviewLabel("good", "Good", "G"), ReviewLabel("bad", "Bad", "B", color="error")]
items = [ReviewItem(ion.id, ion.name, "good", "low noise") for ion in ions]

bar = QtReviewBar(parent, labels, items)
bar.evt_item_changed.connect(show_ion)
bar.evt_labelled.connect(lambda ion_id, label: save(ion_id, label))
bar.evt_finished.connect(close_review)
bar.set_labels(labels_from_last_time)
bar.go_to_unreviewed()
bar.set_shortcut_scope(window)
```

## Keys

| Key | Action |
| --- | --- |
| The key of a label | Set that label |
| Enter, A | Accept the suggestion |
| Left, K | Previous item |
| Right, J | Next item |
| Backspace | Clear the label |
| Ctrl+Z | Undo |

## Notes

- The bar does not draw the items. Connect `evt_item_changed` and show the item yourself.
- The keys work while the focus is in the bar. `set_shortcut_scope(window)` makes them work in all
  of `window`; Enter and the arrow keys then no longer reach its other widgets.
- The keys are off while the user types in a text field or spin box.
- Two labels with the same key, or a label that uses a key from the table, raise a `ValueError`.
- The bar never jumps from the last item back to the first. If earlier items were left out, a button
  offers to go to them.
- `evt_finished` is emitted when the last item without a label gets one.
- "Skip reviewed" has no effect once every item has a label, so that they can still be browsed.
- `set_items` removes all labels and the undo history. `set_labels` replaces the labels, clears the
  undo history, ignores unknown items and emits no signals.
- Labels without a `color` get one from the theme. `color` takes a theme colour name, such as
  `"warning"`, or a hex colour.
- `compact=True` wraps the buttons, for use in a narrow side panel.

## API

{{ show_members('qtextra.widgets.qt_review_bar.QtReviewBar') }}

{{ show_members('qtextra.widgets.qt_review_bar.ReviewItem') }}

{{ show_members('qtextra.widgets.qt_review_bar.ReviewLabel') }}
