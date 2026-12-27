# QtListToolbar

A header for `QtListWidget` and `QtListScrollWidget` with select all, the number of selected rows,
bulk actions, search and sort.

## Screenshot

{{ show_example('qt_list_toolbar.py', 640) }}

## Example

Source: `examples/qt_list_toolbar.py`

{{ include_example('qt_list_toolbar.py') }}

## Usage

```python
toolbar = QtListToolbar(parent, mask_list, placeholder="Search masks...")
toolbar.addListAction("Export", "export", export_masks, "Export the selected masks")
toolbar.addListAction("Rename", "edit", rename_mask, "Rename the mask", requires="single")
toolbar.setSortOptions(
    {
        "Name": lambda mask: mask.name.lower(),
        "Size": lambda mask: mask.n_pixels,
    }
)
toolbar.sortBy("Name")
toolbar.evt_selection_changed.connect(lambda n: print(n, "selected"))
```

## Notes

- "Selected" means that the checkbox of the row is checked, not that the row is highlighted.
- The checkbox on the left acts on the rows that are shown. Rows that are selected and then hidden by
  the search stay selected; the count says how many are hidden, and the actions include them.
- `requires` sets when an action is enabled: `"checked"` (at least one row, the default), `"single"`
  (exactly one row), `"items"` (the list is not empty) or `"any"` (always). The tooltip of a disabled
  button gives the reason.
- The function of an action gets a list of item models: the selected ones for `"checked"` and
  `"single"`, all of them for `"any"` and `"items"`. For `"single"` it is a list with one model.
- The search uses `_get_search_terms` of the list. When the list does not override it, the name of the
  row is searched instead. Escape clears the search and Enter applies it without the short delay.
- The search and the sort order also apply to rows that are added later. Rows whose sort key is `None`
  come last.
- Updates are collected and applied once, so changing many rows at a time is cheap.
- Rows are followed through their check signal. Call `refresh()` after a change that emits none, such
  as an edited model or rows checked with signals blocked.

## API

{{ show_members('qtextra.widgets.qt_list_toolbar.QtListToolbar') }}
