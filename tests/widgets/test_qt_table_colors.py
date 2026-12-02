"""Tests for the shared table column coloring."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QMenu

from qtextra.utils.table_config import TableConfig
from qtextra.widgets.qt_table_colors import categorical_colors, is_numeric_values, numeric_colors
from qtextra.widgets.qt_table_view_check import MultiColumnSingleValueProxyModel, QtCheckableTableView
from qtextra.widgets.qt_table_view_dataframe import QtDataFrameWidget


def _background(model, row: int, column: int):
    brush = model.data(model.index(row, column), Qt.ItemDataRole.BackgroundRole)
    if brush is None or brush.style() == Qt.BrushStyle.NoBrush:
        return None
    return brush.color().name()


@pytest.fixture
def checkable_table(qtbot) -> QtCheckableTableView:
    table = QtCheckableTableView(None)
    qtbot.addWidget(table)
    config = TableConfig().add("", "check", dtype="bool").add("Name", "name").add("Score", "score")
    table.setup_model_from_config(config)
    table.add_data([[True, "b", 3.0], [False, "a", 1.0], [True, "c", None]])
    return table


def test_numeric_colors_leave_nan_transparent():
    colors = numeric_colors([1.0, np.nan, 3.0], colormap="viridis")
    assert colors.shape == (3, 4)
    assert colors[1, 3] == 0
    assert colors[0, 3] == colors[2, 3] == 255
    assert numeric_colors([np.nan, None]) is None


def test_categorical_colors_are_stable_and_accept_explicit_colors():
    colors = categorical_colors([True, False, True, None], colors={"True": "#00ff00"})
    assert tuple(colors[0]) == (0, 255, 0, 255)
    assert np.array_equal(colors[0], colors[2])
    assert colors[3, 3] == 0
    # unique values are sorted, so the colors do not depend on row order
    assert np.array_equal(categorical_colors(["x", "y"])[0], categorical_colors(["y", "x"])[1])


def test_is_numeric_values():
    assert is_numeric_values([1, 2.5, None])
    assert not is_numeric_values([True, False])
    assert not is_numeric_values(["a", "b"])


def test_checkable_model_colors_follow_sort_and_edits(checkable_table):
    model = checkable_table.model()

    def row_of(value):
        return [row[2] for row in model.get_data()].index(value)

    model.set_numeric_colormap("Score", colormap="viridis")
    color_of_three = _background(model, row_of(3.0), 2)
    assert color_of_three is not None
    assert _background(model, row_of(None), 2) is None  # missing value is not colored

    model.sort(2, Qt.SortOrder.DescendingOrder)
    model.sort(2, Qt.SortOrder.AscendingOrder)
    row_of_three = row_of(3.0)
    assert _background(model, row_of_three, 2) == color_of_three

    model.update_value(row_of_three, 2, 1.0)
    assert _background(model, row_of_three, 2) != color_of_three

    model.clear_all_colors()
    assert _background(model, row_of_three, 2) is None


def test_checkable_model_does_not_color_swatch_columns(qtbot):
    table = QtCheckableTableView(None)
    qtbot.addWidget(table)
    config = TableConfig().add("", "check", dtype="bool").add("Color", "color", is_color=True)
    table.setup_model_from_config(config)
    assert not table.model().can_color_column(1)
    assert table.model().can_color_column(0)


def test_checkable_header_menu_offers_sort_filter_and_color(checkable_table):
    proxy = MultiColumnSingleValueProxyModel(checkable_table)
    proxy.setSourceModel(checkable_table.model())
    checkable_table.model().table_proxy = proxy
    checkable_table.setModel(proxy)

    menu = QMenu(checkable_table)
    checkable_table._populate_header_menu(menu, 1)
    texts = [action.text() for action in menu.actions()]
    assert "Sort Name ascending" in texts
    assert "Filter Name..." in texts
    assert "Color" in texts

    menu = QMenu(checkable_table)
    checkable_table._populate_header_menu(menu, 0)
    texts = [action.text() for action in menu.actions()]
    assert not any(text.startswith("Sort") for text in texts)
    assert "Show checked only" in texts


def test_checkable_proxy_text_filter_handles_numbers(checkable_table):
    proxy = MultiColumnSingleValueProxyModel(checkable_table)
    proxy.setSourceModel(checkable_table.model())
    proxy.setFilterByColumn("3", 2)
    assert proxy.rowCount() == 2  # matching row plus the empty cell, which is always accepted


def test_dataframe_widget_colors_update_after_in_place_change(qtbot):
    widget = QtDataFrameWidget(None, pd.DataFrame({"include": [True, False], "snr": [1.0, 5.0]}))
    qtbot.addWidget(widget)
    widget.color_categorical("include")
    model = widget.dataView.source_model
    before = _background(model, 1, 0)
    assert before is not None and before != _background(model, 0, 0)

    model.df.iloc[1, 0] = True
    model.invalidate_column_colors(0)
    assert _background(model, 1, 0) == _background(model, 0, 0)
