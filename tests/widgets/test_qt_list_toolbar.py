"""Tests for the toolbar of list widgets."""

from __future__ import annotations

from dataclasses import dataclass

import pytest
from qtpy.QtCore import Qt
from qtpy.QtWidgets import QDialog

import qtextra.helpers as hp
from qtextra.widgets.qt_list_toolbar import QtListToolbar
from qtextra.widgets.qt_list_widget import QtListItem, QtListScrollWidget, QtListWidget

Checked = Qt.CheckState.Checked
Unchecked = Qt.CheckState.Unchecked
Partial = Qt.CheckState.PartiallyChecked


@dataclass
class Model:
    name: str
    size: int | None = 0

    @property
    def unique_id(self) -> str:
        return self.name


class Row(QtListItem):
    def __init__(self, item, parent=None):
        super().__init__(parent)
        self.item = item
        self.checkbox = hp.make_checkbox(self, "", expand=False, func=self.set_state)
        self.name_label = hp.make_label(self, self.itemModel().name)
        hp.make_h_layout(self.checkbox, self.name_label, parent=self)


class RowList(QtListWidget):
    def _make_widget(self, item):
        return Row(item, self)

    @staticmethod
    def _get_search_terms(item_model):
        return [item_model.name]


class RowScroll(QtListScrollWidget):
    def _make_widget(self, item_model):
        return Row(item_model, self.widget())

    def _check_existing(self, item_model):
        return item_model.unique_id in self.widgets

    @staticmethod
    def _get_search_terms(item_model):
        return [item_model.name]


class NoTermsList(QtListWidget):
    """List that does not say how to search its rows."""

    def _make_widget(self, item):
        return Row(item, self)


MODELS = (("beta", 3), ("alpha", 1), ("gamma", 2), ("alto", 5))


def fill(widget, models=MODELS):
    for name, size in models:
        widget.append_item(Model(name, size))
    return widget


@pytest.fixture(params=[RowList, RowScroll])
def rows(request, qtbot):
    widget = request.param()
    qtbot.addWidget(widget)
    return fill(widget)


@pytest.fixture
def toolbar(rows, qtbot):
    widget = QtListToolbar(None, rows)
    qtbot.addWidget(widget)
    return widget


def names(rows):
    return [widget.itemModel().name for widget in rows.all_widget_iter()]


def shown(rows):
    return {widget.itemModel().name for widget in rows.widget_iter()}


def row(rows, name):
    return next(widget for widget in rows.all_widget_iter() if widget.itemModel().name == name)


def record(signal):
    seen = []
    signal.connect(seen.append)
    return seen


def test_without_list(qtbot):
    toolbar = QtListToolbar()
    qtbot.addWidget(toolbar)
    toolbar.set_all_checked(True)
    toolbar.set_filter_text("a")
    toolbar.set_sort_options({"Name": lambda m: m.name})
    toolbar.sort_by("Name")
    assert toolbar.count_label.text() == "No rows"
    assert not toolbar.check_all.isEnabled()
    assert toolbar.checked_models() == []


def test_user_toggle_updates_count(toolbar, rows, qtbot):
    seen = record(toolbar.evt_selection_changed)
    assert toolbar.count_label.text() == "0 of 4 selected"
    row(rows, "alpha").checkbox.click()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "1 of 4 selected")
    assert toolbar.check_all.checkState() == Partial
    row(rows, "alpha").checkbox.click()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "0 of 4 selected")
    assert toolbar.check_all.checkState() == Unchecked
    assert seen == [1, 0]


def test_added_row_is_followed(toolbar, rows, qtbot):
    rows.append_item(Model("new", 9))
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "0 of 5 selected")
    row(rows, "new").checkbox.click()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "1 of 5 selected")


def test_remove_and_clear(toolbar, rows, qtbot):
    toolbar.set_all_checked(True)
    seen = record(toolbar.evt_selection_changed)
    rows.remove_by_item_model(row(rows, "alpha").itemModel())
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "3 of 3 selected")
    assert toolbar.check_all.checkState() == Checked
    rows.reset_data()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "No rows")
    assert toolbar.check_all.checkState() == Unchecked
    assert not toolbar.check_all.isEnabled()
    assert seen == [3, 0]


def test_plain_qt_clear_is_noticed(qtbot):
    rows = RowList()
    qtbot.addWidget(rows)
    toolbar = QtListToolbar(None, fill(rows))
    qtbot.addWidget(toolbar)
    rows.clear()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "No rows")


def test_check_all_click_cycle(toolbar, rows):
    seen = record(toolbar.evt_selection_changed)
    toolbar.check_all.click()
    assert toolbar.n_checked == 4
    assert toolbar.check_all.checkState() == Checked
    toolbar.check_all.click()
    assert toolbar.n_checked == 0
    assert toolbar.check_all.checkState() == Unchecked
    # a partial selection is completed first
    row(rows, "beta").set_state(True)
    toolbar.refresh()
    assert toolbar.check_all.checkState() == Partial
    toolbar.check_all.click()
    assert toolbar.n_checked == 4
    assert seen == [4, 0, 1, 4]


def test_check_all_emits_once_after_events(toolbar, qtbot):
    seen = record(toolbar.evt_selection_changed)
    toolbar.set_all_checked(True)
    toolbar.set_all_checked(True)
    qtbot.wait(20)
    assert seen == [4]


def test_check_all_only_touches_shown_rows(toolbar, rows):
    toolbar.set_filter_text("AL")
    assert shown(rows) == {"alpha", "alto"}
    assert toolbar.count_label.text() == "0 selected, 2 of 4 shown"
    toolbar.check_all.click()
    assert {m.name for m in toolbar.checked_models()} == {"alpha", "alto"}
    assert toolbar.check_all.checkState() == Checked

    toolbar.set_filter_text("alto")
    assert toolbar.count_label.text() == "2 selected (1 hidden), 1 of 4 shown"
    assert "hidden by the search" in toolbar.count_label.toolTip()
    toolbar.check_all.click()
    assert [m.name for m in toolbar.checked_models()] == ["alpha"]
    toolbar.set_filter_text("")
    assert toolbar.count_label.text() == "1 of 4 selected"


def test_search_is_debounced(toolbar, rows, qtbot):
    seen = record(toolbar.evt_filter_changed)
    qtbot.keyClicks(toolbar.search_edit, "alp")
    assert seen == []
    assert len(shown(rows)) == 4
    qtbot.waitUntil(lambda: seen == ["alp"])
    assert shown(rows) == {"alpha"}
    assert toolbar.filter_text == "alp"


def test_escape_clears_and_enter_applies(qtbot):
    dialog = QDialog()
    qtbot.addWidget(dialog)
    rows = fill(RowList(dialog))
    toolbar = QtListToolbar(dialog, rows)
    hp.make_v_layout(toolbar, rows, parent=dialog)
    dialog.show()
    seen = record(toolbar.evt_filter_changed)
    qtbot.keyClicks(toolbar.search_edit, "beta")
    qtbot.keyClick(toolbar.search_edit, Qt.Key.Key_Return)
    assert seen == ["beta"]
    qtbot.keyClick(toolbar.search_edit, Qt.Key.Key_Escape)
    assert seen == ["beta", ""]
    assert toolbar.search_edit.text() == ""
    assert len(shown(rows)) == 4
    assert dialog.isVisible()
    # nothing left to clear, so Escape works as usual
    qtbot.keyClick(toolbar.search_edit, Qt.Key.Key_Escape)
    assert not dialog.isVisible()


def test_filter_applies_to_new_rows(toolbar, rows, qtbot):
    toolbar.set_filter_text("al")
    rows.append_item(Model("zeta"))
    rows.append_item(Model("algae"))
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "0 selected, 3 of 6 shown")
    assert shown(rows) == {"alpha", "alto", "algae"}


def test_search_by_name_without_search_terms(qtbot):
    rows = NoTermsList()
    qtbot.addWidget(rows)
    toolbar = QtListToolbar(None, fill(rows))
    qtbot.addWidget(toolbar)
    toolbar.set_filter_text("gam")
    assert shown(rows) == {"gamma"}


def test_scroll_list_layout_after_filter(qtbot):
    rows = RowScroll()
    qtbot.addWidget(rows)
    toolbar = QtListToolbar(None, fill(rows, [(f"r{i}", i) for i in range(60)]))
    qtbot.addWidget(toolbar)
    rows.resize(200, 200)
    rows.show()
    full = rows.widget().height()
    toolbar.set_filter_text("r5")
    qtbot.waitUntil(lambda: rows.widget().height() < full / 2)
    tops = [widget.y() for widget in rows.widget_iter()]
    assert tops == sorted(set(tops))
    toolbar.set_filter_text("")
    qtbot.waitUntil(lambda: rows.widget().height() == full)


def test_no_search_box(rows, qtbot):
    toolbar = QtListToolbar(None, rows, search=False)
    qtbot.addWidget(toolbar)
    assert toolbar.search_edit.isHidden()


def test_actions_follow_selection(toolbar, rows):
    calls = {}
    buttons = {
        requires: toolbar.add_action(
            requires.title(), "delete", lambda models, r=requires: calls.__setitem__(r, models), "Do it", requires
        )
        for requires in ("any", "checked", "single", "items")
    }

    def enabled():
        return {requires for requires, button in buttons.items() if button.isEnabled()}

    assert enabled() == {"any", "items"}
    assert buttons["checked"].toolTip() == "Do it\nSelect at least one row first."
    assert buttons["single"].toolTip() == "Do it\nSelect exactly one row first."

    row(rows, "beta").set_state(True)
    toolbar.refresh()
    assert enabled() == {"any", "checked", "single", "items"}
    assert buttons["checked"].toolTip() == "Do it"
    for button in buttons.values():
        button.click()
    assert [m.name for m in calls["checked"]] == [m.name for m in calls["single"]] == ["beta"]
    assert [m.name for m in calls["any"]] == [m.name for m in calls["items"]] == names(rows)

    toolbar.set_all_checked(True)
    assert enabled() == {"any", "checked", "items"}
    rows.reset_data()
    toolbar.refresh()
    assert enabled() == {"any"}
    assert buttons["items"].toolTip() == "Do it\nThe list is empty."


def test_action_checks_requirement_at_click(toolbar, rows):
    calls = []
    button = toolbar.add_action("Remove", "delete", calls.append)
    assert button.toolTip().startswith("Remove")
    toolbar.set_all_checked(True)
    rows.reset_data()  # the toolbar has not caught up yet
    assert button.isEnabled()
    button.click()
    assert calls == []


def test_action_can_remove_rows(toolbar, rows, qtbot):
    def remove(models):
        for model in models:
            rows.remove_by_item_model(model)

    button = toolbar.add_action("Remove", "delete", remove)
    row(rows, "alpha").set_state(True)
    row(rows, "beta").set_state(True)
    toolbar.refresh()
    button.click()
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "0 of 2 selected")
    assert not button.isEnabled()


def test_action_invalid_requires(toolbar):
    with pytest.raises(ValueError, match="requires"):
        toolbar.add_action("X", "delete", print, requires="two")


def test_sort(toolbar, rows, qtbot):
    assert toolbar.sort_btn.isHidden()
    toolbar.set_sort_options({"Name": lambda m: m.name, "Size": lambda m: m.size})
    assert not toolbar.sort_btn.isHidden()
    row(rows, "gamma").set_state(True)
    widgets = {widget.itemModel().name: widget for widget in rows.all_widget_iter()}

    toolbar.sort_by("Name")
    assert names(rows) == ["alpha", "alto", "beta", "gamma"]
    toolbar.sort_by("Size", descending=True)
    assert names(rows) == ["alto", "beta", "gamma", "alpha"]
    assert toolbar.sort_btn.toolTip() == "Sorted by Size, descending"
    assert [m.name for m in toolbar.checked_models()] == ["gamma"]

    # the row widgets survive, also after the event loop has run
    qtbot.wait(20)
    assert {widget.itemModel().name: widget for widget in rows.all_widget_iter()} == widgets

    # new rows are sorted in; rows without a key come last in both directions
    rows.append_item(Model("mid", 4))
    rows.append_item(Model("none", None))
    qtbot.waitUntil(lambda: names(rows) == ["alto", "mid", "beta", "gamma", "alpha", "none"])
    toolbar.sort_by("Size")
    assert names(rows) == ["alpha", "gamma", "beta", "mid", "alto", "none"]

    with pytest.raises(ValueError, match="sort option"):
        toolbar.sort_by("Color")


def test_sort_is_visible_on_screen(toolbar, rows):
    rows.resize(200, 400)
    rows.show()
    toolbar.set_sort_options({"Name": lambda m: m.name})
    toolbar.sort_by("Name")
    if isinstance(rows, QtListScrollWidget):
        tops = [widget.y() for widget in rows.all_widget_iter()]
    else:
        tops = [rows.visualItemRect(rows.item(i)).y() for i in range(rows.count())]
    assert tops == sorted(set(tops))


def test_sort_keeps_filter_selection_and_text(qtbot):
    rows = RowList()
    qtbot.addWidget(rows)
    toolbar = QtListToolbar(None, fill(rows))
    qtbot.addWidget(toolbar)
    rows.item(0).setText("text")
    rows.select_by_index(0)
    toolbar.set_filter_text("a")
    toolbar.set_filter_text("al")
    toolbar.set_sort_options({"Name": lambda m: m.name})
    toolbar.sort_by("Name", descending=True)
    assert names(rows) == ["gamma", "beta", "alto", "alpha"]
    assert shown(rows) == {"alpha", "alto"}
    assert rows.currentItem().item_model.name == "beta"
    assert rows.currentItem().text() == "text"
    assert rows.item(0).text() == ""


def test_sort_menu(toolbar, rows):
    toolbar.set_sort_options({"Name": lambda m: m.name, "Size": lambda m: m.size})
    toolbar.sort_by("Name")
    menu = toolbar._make_sort_menu()
    actions = {action.text(): action for action in menu.actions() if action.text()}
    assert list(actions) == ["Name", "Size", "Ascending", "Descending"]
    assert [text for text, action in actions.items() if action.isChecked()] == ["Name", "Ascending"]
    actions["Descending"].trigger()
    assert names(rows) == ["gamma", "beta", "alto", "alpha"]
    actions["Size"].trigger()
    assert names(rows) == ["alto", "beta", "gamma", "alpha"]
    assert [text for text, action in actions.items() if action.isChecked()] == ["Size", "Descending"]


def test_set_list(toolbar, rows, qtbot):
    toolbar.set_filter_text("al")
    other = RowList()
    qtbot.addWidget(other)
    fill(other, [("alone", 1), ("other", 2)])
    row(other, "alone").set_state(True)
    seen = record(toolbar.evt_selection_changed)
    toolbar.set_list(other)
    assert toolbar.list_widget is other
    assert len(shown(rows)) == 4
    assert shown(other) == {"alone"}
    assert toolbar.count_label.text() == "1 selected, 1 of 2 shown"

    # the old list is not followed anymore
    row(rows, "alpha").set_state(True)
    rows.append_item(Model("alien"))
    qtbot.wait(20)
    assert seen == [1]
    assert len(shown(rows)) == 5

    toolbar.set_list(None)
    assert toolbar.count_label.text() == "No rows"
    assert seen == [1, 0]


def test_deleted_list(qtbot):
    rows = fill(RowList())
    toolbar = QtListToolbar(None, rows)
    qtbot.addWidget(toolbar)
    with qtbot.waitSignal(rows.destroyed):
        rows.deleteLater()
    toolbar.refresh()
    toolbar.set_all_checked(True)
    assert toolbar.list_widget is None
    assert toolbar.count_label.text() == "No rows"


def test_updates_are_coalesced(qtbot, monkeypatch):
    rows = RowScroll()
    qtbot.addWidget(rows)
    toolbar = QtListToolbar(None, fill(rows, [(f"row {i}", i) for i in range(200)]))
    qtbot.addWidget(toolbar)
    qtbot.waitUntil(lambda: not toolbar._sync_timer.isActive())
    calls = []
    original = toolbar._update_count
    monkeypatch.setattr(toolbar, "_update_count", lambda *args: (calls.append(args), original(*args)))
    for widget in rows.all_widget_iter():
        widget.set_state(True)
    qtbot.waitUntil(lambda: toolbar.count_label.text() == "200 of 200 selected")
    assert len(calls) == 1


def test_buttons_stay_in_place(toolbar, rows, qtbot):
    button = toolbar.add_action("Remove", "delete", print)
    toolbar.resize(600, 40)
    toolbar.show()
    x = button.x()
    toolbar.set_all_checked(True)
    qtbot.wait(1)
    assert button.x() == x


def test_keyboard_access(toolbar):
    button = toolbar.add_action("Remove", "delete", print)
    toolbar.set_sort_options({"Name": lambda m: m.name})
    for widget in (toolbar.check_all, button, toolbar.search_edit, toolbar.sort_btn):
        assert widget.focusPolicy() & Qt.FocusPolicy.TabFocus
        assert widget.accessibleName()
