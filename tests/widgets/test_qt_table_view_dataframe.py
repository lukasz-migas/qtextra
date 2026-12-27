"""Tests for QtDataFrameWidget."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pandas.testing as pdt
import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtCore import QRect, Qt
from qtpy.QtGui import QGuiApplication
from qtpy.QtWidgets import QProxyStyle, QStyle, QStyleOption, QWidget

from qtextra.widgets.qt_table_view_dataframe import ColumnVisibilityDialog, QtDataFrameWidget, RowVisibilityDialog


def test_dataframe_headers_ignore_style_layout_margins(qtbot: QtBot, monkeypatch: pytest.MonkeyPatch) -> None:
    """Style-provided frame margins must not create gaps between the table views."""
    from qtextra.widgets.qt_table_view_dataframe import CornerView

    class FrameMarginStyle(QProxyStyle):
        def subElementRect(
            self, element: QStyle.SubElement, option: QStyleOption, widget: QWidget | None = None
        ) -> QRect:
            rect = super().subElementRect(element, option, widget)
            if element == QStyle.SubElement.SE_FrameLayoutItem:
                return rect.adjusted(-1, -1, 1, 1)
            return rect

    original_init = CornerView.__init__

    def init_with_style(self: CornerView, parent: QtDataFrameWidget, df: pd.DataFrame) -> None:
        original_init(self, parent, df)
        self._test_style = FrameMarginStyle()
        self._test_style.setParent(self)
        self.setStyle(self._test_style)

    monkeypatch.setattr(CornerView, "__init__", init_with_style)
    widget = QtDataFrameWidget(None, pd.DataFrame({"value": [1]}, index=["row_1"]))
    qtbot.addWidget(widget)
    widget.resize(640, 320)
    widget.show()
    qtbot.wait(10)

    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()
    assert widget.cornerView.x() == widget.indexHeader.x()
    assert widget.cornerView.y() == widget.columnHeader.y()


def test_dataframe_headers_fill_larger_grid_cells(qtbot: QtBot) -> None:
    """Keep the views adjacent when the style requires a larger grid cell."""
    widget = QtDataFrameWidget(None, pd.DataFrame({"value": [1]}, index=["row_1"]))
    qtbot.addWidget(widget)
    widget.resize(640, 320)
    widget.show()
    qtbot.wait(10)
    widget.gridLayout.setColumnMinimumWidth(0, widget.indexHeader.width() + 2)
    widget.gridLayout.setRowMinimumHeight(0, widget.columnHeader.height() + 2)
    widget.gridLayout.activate()

    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()
    assert widget.cornerView.size() == widget.gridLayout.cellRect(0, 0).size()


@pytest.mark.parametrize("multi_index", [False, True])
def test_dataframe_headers_do_not_exceed_their_content(qtbot: QtBot, multi_index: bool) -> None:
    """The headers must not leave an empty band before the first data row and column."""
    df = pd.DataFrame(np.ones((4, 4)))
    if multi_index:
        df.index = pd.MultiIndex.from_product([["a", "b"], [1, 2]])
        df.columns = pd.MultiIndex.from_product([["x", "y"], ["p", "q"]])
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.resize(640, 320)
    widget.show()
    qtbot.wait(10)

    # styles can add a couple of pixels for the frame
    assert widget.indexHeader.width() <= widget.indexHeader.header_extent() + 2
    assert widget.columnHeader.height() <= widget.columnHeader.header_extent() + 2
    assert widget.cornerView.width() == widget.indexHeader.width()
    assert widget.cornerView.height() == widget.columnHeader.height()


@pytest.mark.parametrize("layout_margin", [0, 2])
def test_qt_dataframe_widget_renders_pandas_dataframe_and_keeps_headers_aligned(qtbot, layout_margin: int) -> None:
    df = pd.DataFrame(
        {
            "alpha": [1.23456, np.nan],
            "beta": ["x", "y"],
        },
        index=pd.Index(["row_1", "row_2"]),
    )

    widget = QtDataFrameWidget(None, df)
    widget.gridLayout.setContentsMargins(layout_margin, layout_margin, layout_margin, layout_margin)
    qtbot.addWidget(widget)
    widget.resize(640, 320)
    widget.show()
    qtbot.wait(10)

    model = widget.dataView.model()
    assert model.rowCount() == 2
    assert model.columnCount() == 2
    assert model.data(model.index(0, 0)) == "1.2346"
    assert model.data(model.index(1, 0)) == ""
    assert model.data(model.index(1, 0), role=Qt.ItemDataRole.ToolTipRole) == "NaN"

    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()
    assert widget.cornerView.width() == widget.indexHeader.width()
    assert widget.cornerView.height() == widget.columnHeader.height()


def test_qt_dataframe_widget_keeps_range_index_compact(qtbot):
    widget = QtDataFrameWidget(None, pd.DataFrame({"mz": [692.5625, 701.5610]}))
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    assert widget.indexHeader.width() < widget.dataView.columnWidth(0)


def test_qt_dataframe_widget_supports_column_display_formatters(qtbot):
    df = pd.DataFrame(
        {
            "p_value": [5.0e-12, 0.012345],
            "score": [1.23456, 2.34567],
        },
    )

    widget = QtDataFrameWidget(None, df, column_formatters={"p_value": "{:.3e}"})
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    model = widget.dataView.model()
    assert model.data(model.index(0, 0)) == "5.000e-12"
    assert model.data(model.index(0, 1)) == "1.2346"
    assert model.data(model.index(0, 0), role=Qt.ItemDataRole.ToolTipRole) == "5e-12"
    assert widget.dataView.source_model.df.loc[0, "p_value"] == 5.0e-12


def test_qt_dataframe_widget_preserves_formatters_on_set_data(qtbot):
    widget = QtDataFrameWidget(None, pd.DataFrame({"p_value": [0.1]}), column_formatters={"p_value": "{:.2e}"})
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_data(pd.DataFrame({"p_value": [4.2e-8]}))
    qtbot.wait(10)

    model = widget.dataView.model()
    assert model.data(model.index(0, 0)) == "4.20e-08"


def test_qt_dataframe_widget_allows_formatters_before_columns_exist(qtbot):
    widget = QtDataFrameWidget(None, None, column_formatters={"p_value": "{:.2e}"})
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    assert widget.dataView.model().columnCount() == 0

    widget.set_data(pd.DataFrame({"p_value": [4.2e-8], "score": [1.23456]}))
    qtbot.wait(10)

    model = widget.dataView.model()
    assert model.data(model.index(0, 0)) == "4.20e-08"
    assert model.data(model.index(0, 1)) == "1.2346"


def test_qt_dataframe_widget_handles_pandas_multiindex(qtbot):
    columns = pd.MultiIndex.from_tuples(
        [("A", "x"), ("A", "y"), ("B", "z")],
        names=["upper", "lower"],
    )
    index = pd.MultiIndex.from_tuples(
        [("g1", 1), ("g1", 2), ("g2", 1)],
        names=["group", "n"],
    )
    df = pd.DataFrame([[1, 2, 3], [4, 5, 6], [7, 8, 9]], index=index, columns=columns)

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    assert widget.columnHeader.model().rowCount() == 2
    assert widget.indexHeader.model().columnCount() == 2
    assert widget.columnHeader.model().headerData(0, Qt.Orientation.Vertical, Qt.ItemDataRole.DisplayRole) == "upper"
    assert widget.indexHeader.model().headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole) == "group"
    assert widget.columnHeader.columnSpan(0, 0) == 2
    assert widget.indexHeader.rowSpan(0, 0) == 2


def test_qt_dataframe_widget_accepts_polars_dataframe(qtbot):
    pl = pytest.importorskip("polars")

    df = pl.DataFrame(
        {
            "alpha": [1, 2],
            "beta": ["x", "y"],
        },
    )

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    expected = pd.DataFrame(
        {
            "alpha": [1, 2],
            "beta": ["x", "y"],
        },
    )

    assert widget.dataView.model().rowCount() == 2
    assert widget.dataView.model().columnCount() == 2
    assert widget.dataView.model().data(widget.dataView.model().index(0, 1)) == "x"
    pdt.assert_frame_equal(widget.dataView.model().dataFrame(), expected)


def test_qt_dataframe_widget_realigns_when_switching_single_to_multi_index(qtbot):
    pl = pytest.importorskip("polars")

    widget = QtDataFrameWidget(None, pl.DataFrame({"alpha": [1, 2], "beta": ["x", "y"]}))
    qtbot.addWidget(widget)
    widget.resize(800, 480)
    widget.show()
    qtbot.wait(10)

    columns = pd.MultiIndex.from_tuples([("A", "x"), ("A", "y")], names=["group", "field"])
    index = pd.MultiIndex.from_tuples([("r1", 1), ("r1", 2)], names=["sample", "rep"])
    widget.set_data(pd.DataFrame([[1, 2], [3, 4]], index=index, columns=columns))
    qtbot.wait(10)

    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()
    assert widget.cornerView.width() == widget.indexHeader.width()
    assert widget.cornerView.height() == widget.columnHeader.height()
    assert widget.columnHeader.model().rowCount() == 2
    assert widget.indexHeader.model().columnCount() == 2


def test_qt_dataframe_widget_realigns_when_switching_multi_to_single_index(qtbot):
    columns = pd.MultiIndex.from_tuples([("A", "x"), ("A", "y")], names=["group", "field"])
    index = pd.MultiIndex.from_tuples([("r1", 1), ("r1", 2)], names=["sample", "rep"])
    widget = QtDataFrameWidget(None, pd.DataFrame([[1, 2], [3, 4]], index=index, columns=columns))
    qtbot.addWidget(widget)
    widget.resize(800, 480)
    widget.show()
    qtbot.wait(10)

    widget.set_data(pd.DataFrame({"alpha": [1, 2], "beta": ["x", "y"]}))
    qtbot.wait(10)

    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()
    assert widget.cornerView.width() == widget.indexHeader.width()
    assert widget.cornerView.height() == widget.columnHeader.height()
    assert widget.columnHeader.model().rowCount() == 1
    assert widget.indexHeader.model().columnCount() == 1


def test_qt_dataframe_widget_keeps_last_column_aligned_at_max_horizontal_scroll(qtbot):
    df = pd.DataFrame({f"col_{index}": np.arange(5) + index for index in range(12)})

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.resize(360, 220)
    widget.show()
    qtbot.wait(50)

    scrollbar = widget.dataView.horizontalScrollBar()
    scrollbar.setValue(scrollbar.maximum())
    qtbot.wait(10)

    last_column = widget.dataView.model().columnCount() - 1
    data_rect = widget.dataView.visualRect(widget.dataView.model().index(0, last_column))
    header_rect = widget.columnHeader.visualRect(widget.columnHeader.model().index(0, last_column))

    assert abs(data_rect.left() - header_rect.left()) <= 1
    assert data_rect.width() == header_rect.width()


def test_qt_dataframe_widget_sorts_rows_and_can_clear_sorting(qtbot):
    df = pd.DataFrame({"b": [2, 1, 3], "a": [20, 10, 30]}, index=["r2", "r1", "r3"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.toggle_sort(0)
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "r1"
    assert widget.dataView.model().data(widget.dataView.model().index(0, 0)) == "1"
    assert widget.columnHeader.model().data(widget.columnHeader.model().index(0, 0)) == "b ▲"

    widget.toggle_sort(0)
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "r3"
    assert widget.dataView.model().data(widget.dataView.model().index(0, 0)) == "3"
    assert widget.columnHeader.model().data(widget.columnHeader.model().index(0, 0)) == "b ▼"

    widget.toggle_sort(0)
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "r2"
    assert widget.dataView.model().data(widget.dataView.model().index(0, 0)) == "2"
    assert widget.columnHeader.model().data(widget.columnHeader.model().index(0, 0)) == "b"


def test_qt_dataframe_widget_filters_numeric_ranges_and_blanks(qtbot):
    df = pd.DataFrame({"value": [1.0, 5.0, np.nan, 9.0], "name": ["a", "b", "c", "d"]}, index=list("wxyz"))

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_numeric_filter(0, minimum=2.0, maximum=6.0, include_blanks=False)
    assert widget.dataView.model().rowCount() == 1
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "x"

    widget.set_numeric_filter(0, minimum=2.0, maximum=6.0, include_blanks=True)
    assert widget.dataView.model().rowCount() == 2
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(1, 0)) == "y"


def test_qt_dataframe_widget_filters_strings_with_current_values(qtbot):
    df = pd.DataFrame(
        {
            "team": ["red", "red", "blue", None],
            "city": ["london", "paris", "paris", "rome"],
        },
        index=["r1", "r2", "r3", "r4"],
    )

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_value_filter(1, {"paris"}, include_blanks=False)
    assert widget.proxyModel().distinct_values_for_column(0) == ["blue", "red"]

    widget.set_value_filter(0, {"red"}, include_blanks=False)
    assert widget.dataView.model().rowCount() == 1
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "r2"


def test_qt_dataframe_widget_can_clear_all_filters(qtbot):
    df = pd.DataFrame(
        {
            "team": ["red", "red", "blue", None],
            "city": ["london", "paris", "paris", "rome"],
        },
        index=["r1", "r2", "r3", "r4"],
    )

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_value_filter(1, {"paris"}, include_blanks=False)
    widget.set_value_filter(0, {"red"}, include_blanks=False)
    assert widget.dataView.model().rowCount() == 1

    widget.clear_filters()

    assert widget.dataView.model().rowCount() == 4
    assert not widget.proxyModel().is_column_filtered(0)
    assert not widget.proxyModel().is_column_filtered(1)


def test_qt_dataframe_widget_clears_requested_filter_column(qtbot):
    df = pd.DataFrame(
        {
            "team": ["red", "red", "blue", None],
            "city": ["london", "paris", "paris", "rome"],
        },
        index=["r1", "r2", "r3", "r4"],
    )

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_value_filter(0, {"red"}, include_blanks=False)
    widget.set_value_filter(1, {"paris"}, include_blanks=False)

    widget.clear_filter(0)

    assert not widget.proxyModel().is_column_filtered(0)
    assert widget.proxyModel().is_column_filtered(1)
    assert widget.visible_rows() == [1, 2]


def test_qt_dataframe_widget_large_sort_and_filter_smoke(qtbot):
    row_count = 20_000
    source_rows = np.arange(row_count)
    values = source_rows[::-1]
    groups = np.where(source_rows % 4 == 0, "keep", "drop")
    df = pd.DataFrame({"value": values, "group": groups}, index=[f"row_{row}" for row in source_rows])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.toggle_sort(0)

    expected_sorted = np.argsort(values, kind="mergesort")
    assert widget.visible_rows()[:10] == expected_sorted[:10].tolist()
    assert widget.dataView.model().rowCount() == row_count

    widget.set_value_filter(1, {"keep"}, include_blanks=False)

    expected_string_rows = np.flatnonzero(groups == "keep")
    expected_string_rows = expected_string_rows[np.argsort(values[expected_string_rows], kind="mergesort")]
    assert widget.dataView.model().rowCount() == len(expected_string_rows)
    assert widget.visible_rows()[:10] == expected_string_rows[:10].tolist()

    widget.clear_filters()
    widget.set_numeric_filter(0, minimum=100, maximum=199, include_blanks=False)

    expected_numeric_rows = np.flatnonzero((values >= 100) & (values <= 199))
    expected_numeric_rows = expected_numeric_rows[np.argsort(values[expected_numeric_rows], kind="mergesort")]
    assert widget.dataView.model().rowCount() == len(expected_numeric_rows)
    assert widget.visible_rows() == expected_numeric_rows.tolist()


def test_qt_dataframe_widget_sort_and_filter_reuse_header_models(qtbot):
    df = pd.DataFrame({"value": [2, 1, 3], "group": ["drop", "keep", "keep"]}, index=["r2", "r1", "r3"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    column_header_model = widget.columnHeader.model()
    index_header_model = widget.indexHeader.model()
    corner_model = widget.cornerView.model()

    widget.toggle_sort(0)
    widget.set_value_filter(1, {"keep"}, include_blanks=False)

    assert widget.columnHeader.model() is column_header_model
    assert widget.indexHeader.model() is index_header_model
    assert widget.cornerView.model() is corner_model
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(0, 0)) == "r1"


def test_qt_dataframe_widget_hides_and_restores_columns(qtbot):
    df = pd.DataFrame({"alpha": [1, 2], "beta": [3, 4], "gamma": [5, 6]})

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_column_visible(1, False)
    assert widget.visible_columns() == [0, 2]
    assert widget.dataView.model().columnCount() == 2
    assert widget.columnHeader.model().data(widget.columnHeader.model().index(0, 1)) == "gamma"

    widget.set_column_visible(1, True)
    assert widget.visible_columns() == [0, 1, 2]
    assert widget.dataView.model().columnCount() == 3


def test_qt_dataframe_widget_hides_and_restores_rows(qtbot):
    df = pd.DataFrame({"alpha": [1, 2, 3], "beta": [4, 5, 6]}, index=["r1", "r2", "r3"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_row_visible(1, False)
    assert widget.visible_rows() == [0, 2]
    assert widget.dataView.model().rowCount() == 2
    assert widget.indexHeader.model().data(widget.indexHeader.model().index(1, 0)) == "r3"

    widget.set_row_visible(1, True)
    assert widget.visible_rows() == [0, 1, 2]
    assert widget.dataView.model().rowCount() == 3


def test_qt_dataframe_widget_keeps_last_visible_column(qtbot):
    df = pd.DataFrame({"alpha": [1, 2]})

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_column_visible(0, False)
    assert widget.visible_columns() == [0]


def test_qt_dataframe_widget_keeps_last_visible_row(qtbot):
    df = pd.DataFrame({"alpha": [1, 2]}, index=["r1", "r2"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.set_row_visible(0, False)
    widget.set_row_visible(1, False)
    assert widget.visible_rows() == [1]


def test_qt_dataframe_widget_resets_proxy_state_on_set_data(qtbot):
    df = pd.DataFrame({"alpha": [2, 1], "beta": ["x", "y"]}, index=["r2", "r1"])
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.toggle_sort(0)
    widget.set_value_filter(1, {"x"}, include_blanks=False)
    widget.set_column_visible(1, False)

    widget.set_data(pd.DataFrame({"left": [1, 2], "right": [3, 4]}))
    qtbot.wait(10)

    assert widget.proxyModel().sortColumn() is None
    assert widget.dataView.model().rowCount() == 2
    assert widget.visible_columns() == [0, 1]
    assert widget.dataView.x() == widget.indexHeader.x() + widget.indexHeader.width()
    assert widget.dataView.y() == widget.columnHeader.y() + widget.columnHeader.height()


def test_qt_dataframe_widget_row_mask_combines_with_filters_and_sorting(qtbot):
    df = pd.DataFrame({"score": [3, 1, 5, 4, 2], "name": list("ababa")})
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()

    widget.set_value_filter(1, ["a"])
    widget.toggle_sort(0)
    widget.set_row_visible(4, False)
    assert widget.visible_rows() == [0, 2]

    widget.set_row_mask([False, True, True, True, True])
    assert widget.visible_rows() == [2]
    widget.clear_filters()
    assert widget.visible_rows() == [1, 3, 2]
    widget.set_row_mask(np.zeros(5, dtype=bool))
    assert widget.visible_rows() == []
    widget.set_row_mask(None)
    assert widget.visible_rows() == [1, 0, 3, 2]


def test_qt_dataframe_widget_row_mask_is_checked_copied_and_dropped_with_the_data(qtbot):
    df = pd.DataFrame({"score": [3, 1, 5]})
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    with pytest.raises(ValueError, match="Row mask"):
        widget.set_row_mask([True])

    mask = np.array([True, False, True])
    widget.set_row_mask(mask)
    mask[:] = False
    with qtbot.assertNotEmitted(widget.proxy_model.modelReset):
        widget.set_row_mask([True, False, True])
    assert widget.visible_rows() == [0, 2]

    with qtbot.waitSignal(widget.evt_data_changed):
        widget.set_data(df)
    assert widget.visible_rows() == [0, 1, 2]


def test_column_visibility_dialog_lists_columns_in_bounded_view(qtbot):
    df = pd.DataFrame({f"column_{index}": [index] for index in range(40)})
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)

    dialog = ColumnVisibilityDialog(widget, widget.proxyModel())
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(10)

    assert dialog.columns_list.count() == 40
    assert dialog.checked_columns() == list(range(40))
    assert dialog.height() <= 420


def test_column_visibility_dialog_supports_checking_and_filtering(qtbot):
    df = pd.DataFrame({"alpha": [1], "beta": [2], "gamma": [3]})
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.set_column_visible(1, False)

    dialog = ColumnVisibilityDialog(widget, widget.proxyModel())
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(10)

    dialog._uncheck_all()
    assert dialog.checked_columns() == [0]

    dialog._check_all()
    assert dialog.checked_columns() == [0, 1, 2]

    dialog.visibility_filter.setCurrentText("Hidden columns")
    qtbot.wait(10)
    visible_items = [
        dialog.columns_list.item(row).text()
        for row in range(dialog.columns_list.count())
        if not dialog.columns_list.item(row).isHidden()
    ]
    assert visible_items == ["beta"]

    dialog.visibility_filter.setCurrentText("Visible columns")
    qtbot.wait(10)
    visible_items = [
        dialog.columns_list.item(row).text()
        for row in range(dialog.columns_list.count())
        if not dialog.columns_list.item(row).isHidden()
    ]
    assert visible_items == ["alpha", "gamma"]


def test_row_visibility_dialog_supports_checking_and_filtering(qtbot):
    df = pd.DataFrame({"alpha": [1, 2, 3]}, index=["r1", "r2", "r3"])
    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.set_row_visible(1, False)

    dialog = RowVisibilityDialog(widget, widget.proxyModel())
    qtbot.addWidget(dialog)
    dialog.show()
    qtbot.wait(10)

    dialog._uncheck_all()
    assert dialog.checked_rows() == [0]

    dialog._check_all()
    assert dialog.checked_rows() == [0, 1, 2]

    dialog.visibility_filter.setCurrentText("Hidden rows")
    qtbot.wait(10)
    visible_items = [
        dialog.rows_list.item(row).text()
        for row in range(dialog.rows_list.count())
        if not dialog.rows_list.item(row).isHidden()
    ]
    assert visible_items == ["r2"]

    dialog.visibility_filter.setCurrentText("Visible rows")
    qtbot.wait(10)
    visible_items = [
        dialog.rows_list.item(row).text()
        for row in range(dialog.rows_list.count())
        if not dialog.rows_list.item(row).isHidden()
    ]
    assert visible_items == ["r1", "r3"]


def test_qt_dataframe_widget_copy_selection_includes_headers_and_index(qtbot):
    df = pd.DataFrame({"alpha": [1, 2], "beta": [3, 4]}, index=["r1", "r2"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.dataView.selectRow(0)
    widget.dataView.copy_selection_to_clipboard()

    clipboard_text = QGuiApplication.clipboard().text()
    assert "alpha" in clipboard_text
    assert "beta" in clipboard_text
    assert "r1" in clipboard_text
    assert "1" in clipboard_text
    assert "3" in clipboard_text


def test_qt_dataframe_widget_copy_selected_columns_uses_visible_rows(qtbot):
    df = pd.DataFrame({"alpha": [1, 2], "beta": [3, 4]}, index=["r1", "r2"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    widget.dataView.selectColumn(1)
    widget.dataView.copy_selected_columns_to_clipboard()

    clipboard_text = QGuiApplication.clipboard().text()
    assert "beta" in clipboard_text
    assert "alpha" not in clipboard_text
    assert "r1" in clipboard_text
    assert "r2" in clipboard_text


def test_qt_dataframe_widget_drag_select_on_header_does_not_sort(qtbot):
    df = pd.DataFrame({"b": [2, 1, 3], "a": [20, 10, 30]}, index=["r2", "r1", "r3"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    first_rect = widget.columnHeader.visualRect(widget.columnHeader.model().index(0, 0))
    second_rect = widget.columnHeader.visualRect(widget.columnHeader.model().index(0, 1))
    start_pos = first_rect.center()
    end_pos = second_rect.center()

    qtbot.mousePress(widget.columnHeader.viewport(), Qt.MouseButton.LeftButton, pos=start_pos)
    qtbot.mouseMove(widget.columnHeader.viewport(), pos=end_pos)
    qtbot.mouseRelease(widget.columnHeader.viewport(), Qt.MouseButton.LeftButton, pos=end_pos)

    assert widget.proxyModel().sortColumn() is None
    assert widget.dataView.model().data(widget.dataView.model().index(0, 0)) == "2"


def test_qt_dataframe_widget_single_level_headers_do_not_create_single_cell_spans(qtbot):
    df = pd.DataFrame({"alpha": [1, 2], "beta": [3, 4]}, index=["r1", "r2"])

    widget = QtDataFrameWidget(None, df)
    qtbot.addWidget(widget)
    widget.show()
    qtbot.wait(10)

    assert widget.columnHeader.columnSpan(0, 0) == 1
    assert widget.columnHeader.columnSpan(0, 1) == 1
    assert widget.indexHeader.rowSpan(0, 0) == 1
    assert widget.indexHeader.rowSpan(1, 0) == 1


def test_dataframe_views_keep_qt_parent_method(qtbot: QtBot) -> None:
    """`parent()` used to raise because the attribute with that name replaced the Qt method."""
    widget = QtDataFrameWidget(None, pd.DataFrame({"a": [1, 2]}))
    qtbot.addWidget(widget)
    for view in (widget.dataView, widget.cornerView, widget.columnHeader, widget.indexHeader):
        assert view.parent() is view.parentWidget()
