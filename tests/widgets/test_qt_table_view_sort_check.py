"""Tests for proxy-sorted checkable table view."""

from __future__ import annotations

from qtpy.QtCore import Qt

from qtextra.utils.table_config import TableConfig
from qtextra.widgets.qt_table_view_sort_check import QtProxySortCheckableTableView


def test_proxy_sort_keeps_source_data_unsorted(qtbot):
    w = QtProxySortCheckableTableView(None, config=TableConfig().add("Name", "name").add("Value", "value"))
    qtbot.addWidget(w)
    w.add_data([["Bob", 2], ["Alice", 1], ["Carol", 3]])

    proxy = w.proxy_model()
    assert proxy is not None
    proxy.sort(0, Qt.SortOrder.AscendingOrder)

    assert w.get_col_data(0) == ["Alice", "Bob", "Carol"]
    assert w.model().get_data() == [["Bob", 2], ["Alice", 1], ["Carol", 3]]


def test_proxy_sort_visible_row_updates_map_back_to_source(qtbot):
    w = QtProxySortCheckableTableView(None, config=TableConfig().add("Name", "name").add("Value", "value"))
    qtbot.addWidget(w)
    w.add_data([["Bob", 2], ["Alice", 1], ["Carol", 3]])

    proxy = w.proxy_model()
    assert proxy is not None
    proxy.sort(0, Qt.SortOrder.AscendingOrder)

    w.update_value(0, 1, 99, match_to_sort=False)

    assert w.get_row_data(0) == ["Alice", 99]
    assert w.model().get_data()[1] == ["Alice", 99]


def test_proxy_sort_select_row_maps_source_to_view(qtbot):
    w = QtProxySortCheckableTableView(None, config=TableConfig().add("Name", "name").add("Value", "value"))
    qtbot.addWidget(w)
    w.add_data([["Bob", 2], ["Alice", 1], ["Carol", 3]])

    proxy = w.proxy_model()
    assert proxy is not None
    proxy.sort(0, Qt.SortOrder.AscendingOrder)

    w.select_row(0, match_to_sort=True)

    assert w.currentIndex().row() == 1


def test_proxy_sort_rows_by_value(qtbot):
    config = TableConfig().add("", "check", dtype="bool").add("Name", "name").add("Value", "value")
    w = QtProxySortCheckableTableView(None, config=config)
    qtbot.addWidget(w)
    w.add_data([[True, "Bob", 2], [False, "Alice", 1], [True, "Carol", 3]])
    w.sortByColumn(1, Qt.SortOrder.AscendingOrder)
    assert w.get_col_data(1) == ["Alice", "Bob", "Carol"]

    # rows are listed in source order, like in `get_all_checked`
    assert w.checkedValues(1) == ["Bob", "Carol"]
    w.setCheckedWhere(1, {"Alice"})
    assert w.checkedValues(1) == ["Alice"]
    assert w.updateRowWhere(1, "Alice", {2: 99})
    assert w.get_row_data(0) == [True, "Alice", 99]
