"""Tests for QtCheckableTableView and TableConfig."""

from __future__ import annotations

import typing as ty

import pytest
from qtpy.QtCore import QEvent, Qt
from qtpy.QtGui import QKeyEvent
from qtpy.QtWidgets import QTableView

from qtextra.utils.table_config import TableConfig
from qtextra.widgets.qt_table_view_check import (
    ColorSwatchDelegate,
    MultiColumnSingleValueProxyModel,
    QtCheckableItemModel,
    QtCheckableTableView,
)
from qtextra.widgets.qt_table_view_sort_check import QtProxySortCheckableTableView

if ty.TYPE_CHECKING:
    from pytestqt.qtbot import QtBot

# ── fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def table(qtbot) -> QtCheckableTableView:
    w = QtCheckableTableView(None)
    qtbot.addWidget(w)
    return w


@pytest.fixture
def populated_table(qtbot) -> QtCheckableTableView:
    """Table with 2 columns (Name, Value) sorted ascending by Name."""
    from qtpy.QtCore import Qt

    w = QtCheckableTableView(None)
    qtbot.addWidget(w)
    config = TableConfig().add("Name", "name").add("Value", "value")
    w.setup_model_from_config(config)
    w.add_data([["Alice", 1], ["Bob", 2], ["Carol", 3]])
    # ensure deterministic ascending order for tests
    w.model().sort(0, Qt.SortOrder.AscendingOrder)
    return w


# ── TableConfig ───────────────────────────────────────────────────────────────


class TestTableConfig:
    def test_add_columns(self):
        cfg = TableConfig().add("Col A", "a").add("Col B", "b")
        assert cfg.n_columns == 2
        assert cfg.header == ["Col A", "Col B"]

    def test_find_col_id_by_name(self):
        cfg = TableConfig().add("Alpha", "alpha").add("Beta", "beta")
        assert cfg.find_col_id("Alpha") == 0
        assert cfg.find_col_id("alpha") == 0  # also matches by tag
        assert cfg.find_col_id("Beta") == 1
        assert cfg.find_col_id("missing") == -1

    def test_get_column(self):
        cfg = TableConfig().add("X", "x_tag")
        col = cfg.get_column(0)
        assert col is not None
        assert col["name"] == "X"
        assert col["tag"] == "x_tag"

    def test_hidden_columns(self):
        cfg = TableConfig().add("Visible", "v").add("Hidden", "h", hidden=True)
        assert cfg.hidden_columns == [1]

    def test_update_attribute_by_name(self):
        cfg = TableConfig().add("MyCol", "my_tag")
        cfg.update_attribute("MyCol", "width", 200)
        assert cfg.get_column(0)["width"] == 200

    def test_update_attribute_by_tag(self):
        cfg = TableConfig().add("MyCol", "my_tag")
        cfg.update_attribute("my_tag", "width", 150)
        assert cfg.get_column(0)["width"] == 150

    def test_update_attribute_unknown_name_does_nothing(self):
        cfg = TableConfig().add("MyCol", "my_tag")
        cfg.update_attribute("nonexistent", "width", 999)
        assert cfg.get_column(0)["width"] == 0  # default

    def test_resizable_stored_correctly(self):
        cfg = TableConfig().add("Col", "c", resizable=True)
        col = cfg.get_column(0)
        assert "resizable" in col
        assert col["resizable"] is True

    def test_color_columns(self):
        cfg = TableConfig().add("Color", "color", is_color=True)
        assert 0 in cfg.color_columns

    def test_no_sort_columns(self):
        cfg = TableConfig().add("Static", "s", no_sort=True)
        assert 0 in cfg.no_sort_columns

    def test_bool_dtype_sets_sizing_to_contents(self):
        cfg = TableConfig().add("Flag", "flag", dtype="bool")
        assert cfg.get_column(0)["sizing"] == "contents"

    def test_icon_columns(self):
        cfg = TableConfig().add("Icon", "icon", dtype="icon")
        assert 0 in cfg.icon_columns

    def test_column_iter(self):
        cfg = TableConfig().add("A", "a").add("B", "b")
        pairs = list(cfg.column_iter())
        assert len(pairs) == 2
        assert pairs[0][0] == 0
        assert pairs[1][0] == 1

    def test_get_selected_columns(self):
        cfg = TableConfig().add("Sel", "s", selectable=True).add("NoSel", "n", selectable=False)
        assert cfg.get_selected_columns() == [0]

    def test_get_selectable_columns(self):
        cfg = TableConfig().add("A", "a", selectable=True).add("B", "b", selectable=False)
        assert cfg.get_selectable_columns() == [0]

    def test_to_columns_excludes_check(self):
        cfg = TableConfig().add("", "check").add("Name", "name")
        assert cfg.to_columns(include_check=False) == ["Name"]
        assert cfg.to_columns(include_check=True) == ["", "Name"]


# ── QtCheckableItemModel ──────────────────────────────────────────────────────


class TestModel:
    def test_row_col_count(self):
        model = QtCheckableItemModel(None, data=[["a", "b"], ["c", "d"]], header=["C1", "C2"])
        assert model.rowCount() == 2
        assert model.columnCount() == 2

    def test_empty_model(self):
        model = QtCheckableItemModel(None, data=[], header=[])
        assert model.rowCount() == 0
        assert model.columnCount() == 0

    def test_empty_model_uses_header_count(self):
        model = QtCheckableItemModel(None, data=[], header=["A", "B", "C"])
        assert model.rowCount() == 0
        assert model.columnCount() == 3

    def test_add_data(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("A", "a").add("B", "b")
        w.setup_model_from_config(cfg)
        w.model().add_data([["x", "y"]])
        assert w.model().rowCount() == 1

    def test_reset_data(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("A", "a")
        w.setup_model_from_config(cfg)
        w.add_data([["x"], ["y"]])
        w.reset_data()
        assert w.rowCount() == 0

    def test_remove_row(self, qtbot):
        from qtpy.QtCore import Qt

        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("A", "a")
        w.setup_model_from_config(cfg)
        w.add_data([["x"], ["y"], ["z"]])
        # sort ascending so order is predictable: x=0, y=1, z=2
        w.model().sort(0, Qt.SortOrder.AscendingOrder)
        w.remove_row(1)  # remove "y"
        assert w.rowCount() == 2
        assert set(w.get_col_data(0)) == {"x", "z"}

    def test_get_row_id(self, qtbot, populated_table):
        # After ascending sort: Alice=0, Bob=1, Carol=2
        alice_idx = populated_table.get_row_id(0, "Alice")
        bob_idx = populated_table.get_row_id(0, "Bob")
        carol_idx = populated_table.get_row_id(0, "Carol")
        assert alice_idx < bob_idx < carol_idx
        assert populated_table.get_row_id(0, "Nobody") == -1

    def test_get_row_id_for_values(self, qtbot, populated_table):
        # After ascending sort: Alice=row0, Bob=row1, Carol=row2
        col_data = populated_table.get_col_data(0)
        col_data.index("Alice")
        carol_row = col_data.index("Carol")
        bob_row = col_data.index("Bob")

        assert populated_table.model().get_row_id_for_values((0, "Bob")) == bob_row
        assert populated_table.model().get_row_id_for_values((0, "Carol"), (1, 3)) == carol_row
        assert populated_table.model().get_row_id_for_values((0, "Alice"), (1, 99)) == -1

    def test_sort(self, qtbot, populated_table):
        from qtpy.QtCore import Qt

        populated_table.model().sort(0, Qt.SortOrder.DescendingOrder)
        assert populated_table.get_col_data(0) == ["Carol", "Bob", "Alice"]

    def test_sort_by_column_accepts_order(self, qtbot, populated_table):
        """`sortByColumn(column, order)` used to raise."""
        from qtpy.QtCore import Qt

        populated_table.sortByColumn(0, Qt.SortOrder.DescendingOrder)
        assert populated_table.get_col_data(0) == ["Carol", "Bob", "Alice"]
        populated_table.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        assert populated_table.get_col_data(0) == ["Alice", "Bob", "Carol"]

    def test_sort_reflects_updated_numeric_values(self, qtbot):
        from qtpy.QtCore import Qt

        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name").add("Value", "value")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice", 30], ["Bob", 10], ["Carol", 20]])

        w.model().sort(1, Qt.SortOrder.AscendingOrder)
        assert w.get_col_data(0) == ["Bob", "Carol", "Alice"]

        w.update_value(2, 1, 5, match_to_sort=False)
        w.model().sort(1, Qt.SortOrder.AscendingOrder)
        assert w.get_col_data(0) == ["Alice", "Bob", "Carol"]

    def test_n_checked_unchecked(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("", "check").add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([[True, "Alice"], [False, "Bob"], [True, "Carol"]])
        assert w.model().checkedCount() == 2
        assert w.model().uncheckedCount() == 1

    def test_check_uncheck_all(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("", "check").add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([[False, "Alice"], [False, "Bob"]])
        w.check_all_rows()
        assert w.get_all_checked() == [0, 1]
        w.uncheck_all_rows()
        assert w.get_all_unchecked() == [0, 1]

    def test_check_all_emits_single_data_changed_signal(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("", "check").add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([[False, "Alice"], [False, "Bob"], [False, "Carol"]])

        calls = []
        w.model().dataChanged.connect(lambda *args: calls.append(args))

        w.check_all_rows()

        assert w.get_all_checked() == [0, 1, 2]
        assert len(calls) == 1

    def test_set_data_checkstate_no_change_returns_false(self):
        from qtpy.QtCore import Qt

        model = QtCheckableItemModel(None, data=[[True, "Alice"]], header=["", "Name"], checkable_columns=[0])
        index = model.index(0, 0)

        assert model.setData(index, True, Qt.ItemDataRole.CheckStateRole) is False


# ── QtCheckableTableView ──────────────────────────────────────────────────────


class TestTableView:
    def test_init_empty(self, table):
        assert table.rowCount() == 0
        assert table.columnCount() == 0

    def test_constructor_config_applies_left_alignment(self, qtbot):
        from qtpy.QtCore import Qt

        cfg = TableConfig(text_alignment="left").add("Name", "name").add("Value", "value")
        w = QtCheckableTableView(None, config=cfg)
        qtbot.addWidget(w)
        w.add_data([["Alice", 1]])

        index = w.model().index(0, 0)
        assert w.model().data(index, Qt.ItemDataRole.TextAlignmentRole) == (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
        )

    def test_config_header_tooltips_and_formatters(self, qtbot):
        from qtpy.QtCore import Qt

        cfg = TableConfig().add("Name", "name", tooltip="Display name").add("Value", "value", formatter="{:+.2f}")
        w = QtCheckableTableView(None, config=cfg)
        qtbot.addWidget(w)
        w.add_data([["A", 1.234], ["B", None], ["C", -10.0]])
        model = w.model()

        assert model.headerData(0, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == "Display name"
        assert model.headerData(1, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) is None
        rows = {row[0]: index for index, row in enumerate(model.get_data())}
        assert model.data(model.index(rows["A"], 1), Qt.ItemDataRole.DisplayRole) == "+1.23"
        assert model.data(model.index(rows["B"], 1), Qt.ItemDataRole.DisplayRole) is None
        # sorting still uses the raw numeric values
        model.sort(1, Qt.SortOrder.AscendingOrder)
        assert [row[0] for row in model.get_data()] == ["C", "A", "B"]

    def test_set_config_rebuilds_columns(self, qtbot: QtBot) -> None:
        cfg = TableConfig().add("", "check", "bool", 25).add("Name", "name")
        w = QtCheckableTableView(None, config=cfg)
        qtbot.addWidget(w)
        w.add_data([[True, "A"]])
        assert w.tableConfig() is cfg

        new = TableConfig().add("", "check", "bool", 25).add("Name", "name").add("Value", "value", tooltip="Tip")
        with qtbot.waitSignal(w.evt_reset):
            w.set_config(new)
        assert w.tableConfig() is new
        assert w.rowCount() == 0
        assert w.columnCount() == 3
        w.add_data([[False, "B", 2]])
        assert w.get_value(new.value, 0) == 2
        assert w.model().headerData(2, Qt.Orientation.Horizontal, Qt.ItemDataRole.ToolTipRole) == "Tip"

    def test_set_config_deletes_old_model(self, qtbot: QtBot) -> None:
        w = QtCheckableTableView(None, config=TableConfig().add("Name", "name"))
        qtbot.addWidget(w)
        destroyed: list[str] = []
        w.model().destroyed.connect(lambda: destroyed.append("model"))
        w.selectionModel().destroyed.connect(lambda: destroyed.append("selection"))
        w.set_config(TableConfig().add("Name", "name"))
        qtbot.waitUntil(lambda: len(destroyed) == 2)
        assert sorted(destroyed) == ["model", "selection"]
        assert w.model() is not None

    def test_set_config_resets_color_delegates(self, qtbot: QtBot) -> None:
        cfg = TableConfig().add("Name", "name").add("Color", "color", "color", is_color=True)
        w = QtCheckableTableView(None, config=cfg)
        qtbot.addWidget(w)
        w.add_data([["A", "#ff0000"]])
        assert isinstance(w.itemDelegateForColumn(1), ColorSwatchDelegate)
        w.set_config(TableConfig().add("Name", "name").add("Value", "value", "float"))
        w.add_data([["A", 1.0]])
        assert not isinstance(w.itemDelegateForColumn(1), ColorSwatchDelegate)

    def test_set_config_keeps_proxy(self, qtbot: QtBot) -> None:
        w = QtCheckableTableView(None, config=TableConfig().add("Name", "name"))
        qtbot.addWidget(w)
        proxy = MultiColumnSingleValueProxyModel(w)
        proxy.setSourceModel(w.model())
        w.model().table_proxy = proxy
        w.setModel(proxy)

        w.set_config(TableConfig().add("Name", "name").add("Value", "value"))
        assert QTableView.model(w) is proxy  # the view still shows the proxy
        assert proxy.sourceModel() is w.model()
        assert w.model().table_proxy is proxy
        w.add_data([["Alice", 1], ["Bob", 2]])
        proxy.setFilterByColumn("Bob", 0)
        assert proxy.rowCount() == 1
        assert w.row_visible_count() == 1

    def test_config_can_be_assigned_by_subclasses(self, qtbot: QtBot) -> None:
        class Table(QtCheckableTableView):
            def __init__(self, config: TableConfig) -> None:
                with pytest.warns(DeprecationWarning, match="Table.config"):
                    self.config = config  # set before the base class initializes the table
                super().__init__(None, config=config)

        cfg = TableConfig().add("Name", "name")
        w = Table(cfg)
        qtbot.addWidget(w)
        assert w.tableConfig() is cfg
        assert w.columnCount() == 1

    def test_setup_model_from_config_preserves_color_and_checkable_columns(self, qtbot):
        cfg = (
            TableConfig(text_alignment="left")
            .add("", "check", dtype="bool")
            .add("Name", "name")
            .add("Active", "active", dtype="bool", checkable=True)
            .add("Color", "color", is_color=True)
        )
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        w.setup_model_from_config(cfg)

        assert w.model().checkable_columns == [0, 2]
        assert w.model().color_columns == [3]

    def test_setup_and_add_rows(self, table):
        cfg = TableConfig().add("Test", "test").add("Test2", "test2")
        table.setup_model_from_config(cfg)
        table.add_row(["Test", "Test2"])
        assert table.columnCount() == 2
        assert table.rowCount() == 1
        table.add_data([["Test", "Test2"]])
        assert table.rowCount() == 2

    def test_get_value(self, table):
        cfg = TableConfig().add("Test", "test").add("Test2", "test2")
        table.setup_model_from_config(cfg)
        table.add_row(["Hello", "World"])
        assert table.get_value(0, 0) == "Hello"
        assert table.get_value(1, 0) == "World"

    def test_get_col_data(self, populated_table):
        # ascending sort: Alice < Bob < Carol
        assert populated_table.get_col_data(0) == ["Alice", "Bob", "Carol"]

    def test_get_row_data(self, populated_table):
        # first row after ascending sort is Alice
        row = populated_table.get_row_data(0)
        assert row[0] == "Alice"
        assert row[1] == 1

    def test_get_col_data_boundary(self, populated_table):
        # n_cols == 2, index 2 is out of bounds — should return raw list, not crash
        result = populated_table.get_col_data(2)
        assert isinstance(result, list)

    def test_set_value(self, populated_table):
        # Column 0 is always checkable (bool); use column 1 for string/int values
        populated_table.set_value(1, 0, 99)
        assert populated_table.get_value(1, 0) == 99

    def test_update_column(self, populated_table):
        populated_table.update_column(1, [10, 20, 30])
        assert populated_table.get_col_data(1) == [10, 20, 30]

    def test_get_sort_index_after_sort(self, qtbot):
        from qtpy.QtCore import Qt

        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name").add("Value", "value")
        w.setup_model_from_config(cfg)
        w.add_data([["Bob", 1], ["Alice", 2], ["Carol", 3]])
        w.model().sort(0, Qt.SortOrder.AscendingOrder)

        assert w.model().get_sort_index(0) == 1
        assert w.model().get_sort_index(1) == 0
        assert w.model().get_sort_index(2) == 2

    def test_find_index_of(self, populated_table):
        bob_idx = populated_table.find_index_of(0, "Bob")
        assert bob_idx >= 0
        assert populated_table.find_index_of(0, "Nobody") == -1

    def test_find_indices_of(self, populated_table):
        populated_table.add_data([["Alice", 4]])
        indices = populated_table.find_indices_of(0, "Alice")
        assert len(indices) == 2

    def test_remove_rows(self, populated_table):
        # ascending order: Alice=0, Bob=1, Carol=2 — remove first and last
        populated_table.remove_rows([0, 2])
        assert populated_table.rowCount() == 1
        assert populated_table.get_value(0, 0) == "Bob"

    def test_update_values(self, populated_table):
        # col 0 is always checkable — update col 1 (Value) for non-bool test
        populated_table.update_values(0, {1: 99}, match_to_sort=False)
        assert populated_table.get_value(1, 0) == 99

    def test_get_data(self, populated_table):
        data = populated_table.get_data()
        assert len(data) == 3
        names = {row[0] for row in data}
        assert names == {"Alice", "Bob", "Carol"}

    def test_double_click_signal_emits_row(self, populated_table):
        seen = []
        populated_table.evt_double_clicked.connect(seen.append)

        populated_table.doubleClicked.emit(populated_table.model().index(1, 1))

        assert seen == [1]

    def test_key_press_emits_event_with_row_callable(self, populated_table):
        seen = []
        populated_table.evt_keypress.connect(seen.append)
        populated_table.setCurrentIndex(populated_table.model().index(2, 1))

        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_A, Qt.KeyboardModifier.NoModifier)
        populated_table.keyPressEvent(event)

        assert len(seen) == 1
        assert callable(seen[0].row)
        assert seen[0].row() == 2


# ── Rows found by value ───────────────────────────────────────────────────────


class TestRowsByValue:
    """Rows found by the value of a column, in insertion order and after sorting from the header."""

    @staticmethod
    def _make_table(qtbot: QtBot, sort: bool = False) -> QtCheckableTableView:
        config = TableConfig()
        # the first rows added to a table are sorted by its first column, unless that column cannot be sorted
        config.add("", "check", dtype="bool", no_sort=True).add("Name", "name").add("Key", "key", hidden=True)
        w = QtCheckableTableView(None, config=config)
        qtbot.addWidget(w)
        w.add_data([[True, "Carol", 3], [False, "Alice", 1], [True, "Bob", 2]])
        if sort:
            w.sortByColumn(1, Qt.SortOrder.AscendingOrder)
            assert w.get_col_data(1) == ["Alice", "Bob", "Carol"]
        return w

    def test_checked_values(self, qtbot: QtBot) -> None:
        assert self._make_table(qtbot).checkedValues(2) == [3, 2]
        assert self._make_table(qtbot, sort=True).checkedValues(2) == [2, 3]

    @pytest.mark.parametrize("table_class", [QtCheckableTableView, QtProxySortCheckableTableView])
    def test_double_click_checks_clicked_row(self, qtbot: QtBot, table_class: type[QtCheckableTableView]) -> None:
        """The double-clicked row is toggled, also after sorting from the header."""
        config = TableConfig().add("", "check", dtype="bool", no_sort=True).add("Name", "name")
        w = table_class(None, config=config, double_click_to_check=True)
        qtbot.addWidget(w)
        w.add_data([[False, "Carol"], [False, "Alice"], [False, "Bob"]])
        w.doubleClicked.emit(QTableView.model(w).index(0, 1))
        assert w.checkedValues(1) == ["Carol"]

        w.sortByColumn(1, Qt.SortOrder.AscendingOrder)
        w.doubleClicked.emit(QTableView.model(w).index(0, 1))
        assert sorted(w.checkedValues(1)) == ["Alice", "Carol"]
        w.doubleClicked.emit(QTableView.model(w).index(2, 1))
        assert w.checkedValues(1) == ["Alice"]

    def test_double_click_checks_clicked_row_when_filtered(self, qtbot: QtBot) -> None:
        """The double-clicked row is toggled, also when a filter hides the rows before it."""
        config = TableConfig().add("", "check", dtype="bool", no_sort=True).add("Name", "name")
        w = QtCheckableTableView(None, config=config, double_click_to_check=True)
        qtbot.addWidget(w)
        w.add_data([[False, "Alice"], [False, "Bob"], [False, "Carol"]])
        proxy = MultiColumnSingleValueProxyModel(w)
        proxy.setSourceModel(w.model())
        w.model().table_proxy = proxy
        w.setModel(proxy)
        seen: list[tuple[int, bool]] = []
        w.evt_checked.connect(lambda row, state: seen.append((row, state)))

        proxy.setFilterByColumn("Bob", 1)
        assert proxy.rowCount() == 1
        w.doubleClicked.emit(proxy.index(0, 1))

        assert w.checkedValues(1) == ["Bob"]
        assert seen == [(1, True)]

    @pytest.mark.parametrize("sort", [False, True])
    def test_set_checked_where(self, qtbot: QtBot, sort: bool) -> None:
        w = self._make_table(qtbot, sort)
        w.setCheckedWhere(2, {1, 3, 99})
        assert sorted(w.checkedValues(1)) == ["Alice", "Carol"]
        w.setCheckedWhere(2, {2}, uncheck_others=False)
        assert sorted(w.checkedValues(1)) == ["Alice", "Bob", "Carol"]
        w.setCheckedWhere(2, set(), uncheck_others=False)
        assert len(w.checkedValues(1)) == 3
        w.setCheckedWhere(2, set())
        assert w.checkedValues(1) == []

    def test_set_checked_where_signals(self, qtbot: QtBot) -> None:
        w = self._make_table(qtbot)
        seen: list[tuple[int, bool]] = []
        w.evt_checked.connect(lambda row, state: seen.append((row, state)))
        w.setCheckedWhere(2, {1})
        assert seen == []
        assert not w.model().signalsBlocked()
        # only rows that change are reported
        w.setCheckedWhere(2, {1, 2}, block_signals=False)
        assert seen == [(2, True)]

    @pytest.mark.parametrize("sort", [False, True])
    def test_update_row_where(self, qtbot: QtBot, sort: bool) -> None:
        w = self._make_table(qtbot, sort)
        assert w.updateRowWhere(2, 1, {0: True, 1: "Alicia"})
        assert sorted(w.get_data(), key=lambda row: row[2]) == [
            [True, "Alicia", 1],
            [True, "Bob", 2],
            [True, "Carol", 3],
        ]

    def test_update_row_where_no_match(self, qtbot: QtBot) -> None:
        w = self._make_table(qtbot)
        before = [list(row) for row in w.get_data()]
        assert not w.updateRowWhere(2, 99, {1: "Nobody"})
        assert w.get_data() == before

    def test_filtered_rows_are_included(self, qtbot: QtBot) -> None:
        w = self._make_table(qtbot, sort=True)
        proxy = MultiColumnSingleValueProxyModel(w)
        proxy.setSourceModel(w.model())
        w.model().table_proxy = proxy
        w.setModel(proxy)
        proxy.setFilterByColumn("carol", 1)
        assert w.row_visible_count() == 1

        assert w.checkedValues(1) == ["Bob", "Carol"]
        w.setCheckedWhere(1, {"Alice"})
        assert w.checkedValues(1) == ["Alice"]
        assert w.updateRowWhere(1, "Bob", {2: 20})
        assert w.get_col_data(2) == [1, 20, 3]

    def test_empty_table(self, qtbot: QtBot) -> None:
        w = self._make_table(qtbot)
        w.reset_data()
        assert w.checkedValues(2) == []
        w.setCheckedWhere(2, {1})
        assert not w.updateRowWhere(2, 1, {1: "Alice"})
        assert w.get_data() == []


# ── Filter proxy models ────────────────────────────────────────────────────────


class TestFilterProxy:
    @staticmethod
    def _make_proxy_table(qtbot) -> tuple[QtCheckableTableView, TableConfig, MultiColumnSingleValueProxyModel]:
        cfg = TableConfig().add("Name", "name").add("Pixels", "pixels")
        w = QtCheckableTableView(None, config=cfg, sortable=True)
        qtbot.addWidget(w)
        proxy = MultiColumnSingleValueProxyModel(w)
        proxy.setSourceModel(w.model())
        w.model().table_proxy = proxy
        w.setModel(proxy)
        w.add_data([["Large", 100], ["Small", 2], ["Medium", 9]])
        return w, cfg, proxy

    def test_filter_uses_begin_end_filter_change_when_available(self, qtbot, monkeypatch):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name").add("City", "city")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice", "Berlin"], ["Bob", "Paris"]])

        proxy = MultiColumnSingleValueProxyModel()
        proxy.setSourceModel(w.model())

        calls: list[object] = []

        class _Direction:
            Rows = "rows"

        monkeypatch.setattr(
            MultiColumnSingleValueProxyModel,
            "beginFilterChange",
            lambda self: calls.append("begin"),
            raising=False,
        )
        monkeypatch.setattr(
            MultiColumnSingleValueProxyModel,
            "endFilterChange",
            lambda self, direction=None: calls.append(("end", direction)),
            raising=False,
        )
        monkeypatch.setattr(MultiColumnSingleValueProxyModel, "Direction", _Direction, raising=False)

        proxy.setFilterByColumn("berlin", 1)

        assert calls == ["begin", ("end", "rows")]
        assert proxy.rowCount() == 1

    def test_filter_single_value(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name").add("City", "city")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice", "Berlin"], ["Bob", "Paris"], ["Carol", "Berlin"]])

        proxy = MultiColumnSingleValueProxyModel()
        proxy.setSourceModel(w.model())
        proxy.setFilterByColumn("berlin", 1)
        assert proxy.rowCount() == 2

    def test_filter_cleared_when_empty_string(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice"], ["Bob"]])

        proxy = MultiColumnSingleValueProxyModel()
        proxy.setSourceModel(w.model())
        proxy.setFilterByColumn("alice", 0)
        assert proxy.rowCount() == 1
        proxy.setFilterByColumn("", 0)
        assert proxy.rowCount() == 2

    def test_filter_state_none_does_not_add_unchecked_filter(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("", "check", dtype="bool").add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([[True, "Alice"], [False, "Bob"]])

        proxy = MultiColumnSingleValueProxyModel()
        proxy.setSourceModel(w.model())
        proxy.setFilterByState(None, 0)

        assert proxy.rowCount() == 2
        assert 0 not in proxy.filters_by_state

    def test_filter_no_spurious_readd_on_empty(self, qtbot):
        """Regression: clearing a filter must not re-add an empty string entry."""
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice"], ["Bob"]])

        proxy = MultiColumnSingleValueProxyModel()
        proxy.setSourceModel(w.model())
        proxy.setFilterByColumn("alice", 0)
        proxy.setFilterByColumn("", 0)
        # After clearing, dict must not contain the column key
        assert 0 not in proxy.filters_by_text

    def test_proxy_sort_updates_source_and_visible_order(self, qtbot):
        w, cfg, proxy = self._make_proxy_table(qtbot)

        proxy.sort(cfg.pixels, Qt.SortOrder.AscendingOrder)

        assert [proxy.index(row, cfg.pixels).data() for row in range(proxy.rowCount())] == [2, 9, 100]
        assert w.get_col_data(cfg.pixels) == [2, 9, 100]
        assert w.model().get_data() == [["Small", 2], ["Medium", 9], ["Large", 100]]

    def test_proxy_sort_and_table_sort_by_column_share_order(self, qtbot):
        w, cfg, proxy = self._make_proxy_table(qtbot)

        proxy.sort(cfg.name, Qt.SortOrder.DescendingOrder)
        w.sort_by_column(cfg.pixels, "ascending")

        assert [proxy.index(row, cfg.pixels).data() for row in range(proxy.rowCount())] == [2, 9, 100]
        assert w.get_col_data(cfg.name) == ["Small", "Medium", "Large"]

    def test_proxy_header_sort_and_table_helpers_share_order(self, qtbot):
        w, cfg, proxy = self._make_proxy_table(qtbot)

        w.horizontalHeader().setSortIndicator(cfg.pixels, Qt.SortOrder.DescendingOrder)
        w.sortByColumn(cfg.pixels)

        assert [proxy.index(row, cfg.pixels).data() for row in range(proxy.rowCount())] == [100, 9, 2]
        assert w.get_col_data(cfg.pixels) == [100, 9, 2]

    def test_update_column_raises_when_index_equals_column_count(self, qtbot):
        w = QtCheckableTableView(None)
        qtbot.addWidget(w)
        cfg = TableConfig().add("Name", "name").add("Value", "value")
        w.setup_model_from_config(cfg)
        w.add_data([["Alice", 1], ["Bob", 2]])

        with pytest.raises(ValueError, match="outside of the boundaries"):
            w.model().update_column(2, [10, 20])
