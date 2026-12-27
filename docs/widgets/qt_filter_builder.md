# QtFilterBuilder

Narrow a results table by several conditions at once, such as "mz between 700 and 900 and (class is PC or adduct is
[M+K]+)", and save the filters that are used often.

## Screenshot

{{ show_example('qt_filter_builder.py', 980) }}

## Usage

```python
from qtextra.utils.filters import FilterGroup, FilterRule
from qtextra.widgets.qt_filter_builder import QtFilterBuilder

builder = QtFilterBuilder(parent, filters_path=config_dir / "filters.json")
builder.setTable(table)  # a QtDataFrameWidget, its rows are filtered from now on

builder.setFilter(FilterGroup("all", [FilterRule("fdr", "<=", 0.05), FilterRule("class", "is one of", ["PC", "PE"])]))
builder.evt_filter_changed.connect(lambda group: print(group.describe()))
```

Without a table widget, pass the dataframe and use the mask:

```python
builder = QtFilterBuilder(parent, df)
selected = df[builder.rowMask()]
```

The rules also work without any widget: `FilterGroup.from_dict(settings["filter"]).mask(df)`.

## Example

Source: `examples/qt_filter_builder.py`

{{ include_example('qt_filter_builder.py') }}

## Notes

- Picks, switches and buttons apply at once, typed values after a pause of 0.2 seconds or on Enter.
  `evt_filter_changed` is emitted once per change, and not when the conditions end up the same.
- A condition that is unfinished or does not fit the table (unknown column, wrong type, invalid regular expression) is
  outlined, explains itself in a tooltip and is ignored. The footer says how many there are. A group in which nothing
  can be used is ignored as well, and a filter without conditions matches every row.
- Missing values (NaN, None, NaT and empty text) only match "is empty". They do not match "!=", "does not equal" or
  "does not contain" either. Add "is empty" in an "any" group to keep them.
- Text is compared without regard to case. "is one of" is the exception, since its values are picked from the column.
  For a case-sensitive regular expression write `(?-i:PC)`.
- Dates are written as `2024-01-31` or `2024-01-31 14:30`. A date without a time means the whole day, so "after
  2024-01-31" starts on the first of February. "between" includes both limits, in either order.
- "is one of" lists the 200 most common values of a column, with a search field.
- The conditions work on top of the column filters, hidden rows and sorting of the table. They are applied again when
  the table gets new data or a cell is edited. `setTable(None)` lets go of the table and shows all its rows.
- Repeated column labels are told apart as `name (2)`, `name (3)`. Labels that are not text are used as text.
- pandas and polars dataframes are supported. Polars data is converted to pandas once.
- Saved filters are kept in the JSON file given as `filters_path`, or in memory without one. A file that cannot be read
  never raises; it is kept with the suffix `.bak` before a new one is written.
- The builder is as tall as its conditions. Put it in a scroll area when users may add many.

## API

{{ show_members('qtextra.widgets.qt_filter_builder.QtFilterBuilder') }}

{{ show_members('qtextra.utils.filters.FilterGroup') }}

{{ show_members('qtextra.utils.filters.FilterRule') }}
