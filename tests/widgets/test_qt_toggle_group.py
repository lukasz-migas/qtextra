"""Tests for the toggle group widget."""

import pytest

from qtextra.widgets.qt_toggle_group import QtQtaToggleGroup, QtToggleGroup


@pytest.fixture
def toggle_group(qtbot):
    widget = QtToggleGroup(None, options=["Alpha", "Beta", "Gamma"], value="Beta")
    qtbot.addWidget(widget)
    return widget


def test_qt_toggle_group_initial_state(toggle_group):
    assert toggle_group.optionList() == ["Alpha", "Beta", "Gamma"]
    assert toggle_group.currentValue() == "Beta"
    assert toggle_group.currentIndex() == 1
    assert [button.text() for button in toggle_group.checkedButtons()] == ["Beta"]


def test_qt_toggle_group_value_setter_and_signals(toggle_group):
    values = []
    indices = []
    toggle_group.evt_changed.connect(values.append)
    toggle_group.evt_index_changed.connect(indices.append)

    toggle_group.setValue("Gamma")
    assert toggle_group.currentValue() == "Gamma"
    assert toggle_group.currentIndex() == 2

    toggle_group.buttonList()[2].click()

    assert values == ["Gamma"]
    assert indices == [2]


def test_qt_toggle_group_non_exclusive_mode(qtbot):
    widget = QtToggleGroup(None, options=["Alpha", "Beta", "Gamma"], value=["Alpha"], exclusive=False)
    qtbot.addWidget(widget)

    assert widget.currentValue() == ["Alpha"]
    assert widget.currentIndex() == [0]

    widget.setValue(["Alpha", "Gamma"])
    assert widget.currentValue() == ["Alpha", "Gamma"]
    assert widget.currentIndex() == [0, 2]


def test_qt_toggle_group_invalid_value_preserves_existing_selection(toggle_group):
    toggle_group.setValue("Missing")

    assert toggle_group.currentValue() == "Beta"
    assert toggle_group.currentIndex() == 1
    assert [button.text() for button in toggle_group.checkedButtons()] == ["Beta"]


def test_qt_toggle_group_non_exclusive_invalid_values_are_ignored(qtbot):
    widget = QtToggleGroup(None, options=["Alpha", "Beta", "Gamma"], value=["Alpha"], exclusive=False)
    qtbot.addWidget(widget)

    widget.setValue(["Missing", "Gamma"])

    assert widget.currentValue() == ["Gamma"]
    assert widget.currentIndex() == [2]


def test_qt_toggle_group_from_schema_uses_defaults_and_enum(qtbot):
    seen = []
    widget = QtToggleGroup.from_schema(
        None,
        options=["Unused"],
        items={"enum": ["One", "Two"]},
        default="Two",
        description="Toggle help",
        func=seen.append,
    )
    qtbot.addWidget(widget)

    assert widget.optionList() == ["One", "Two"]
    assert widget.currentValue() == "Two"
    assert widget.toolTip() == ""

    widget.buttonList()[0].click()
    assert seen == ["One"]


def test_qt_toggle_group_from_schema_applies_description_as_button_tooltip(qtbot):
    widget = QtToggleGroup.from_schema(None, options=["One", "Two"], description="Toggle help")
    qtbot.addWidget(widget)

    assert [button.toolTip() for button in widget.buttonList()] == ["Toggle help", "Toggle help"]


@pytest.mark.parametrize("multiline", [False, True])
def test_qt_toggle_group_multiline_wraps_labels(qtbot, multiline):
    from qtpy.QtWidgets import QSizePolicy

    widget = QtToggleGroup(
        None, options=["Robust default", "Best accuracy"], value="Robust default", multiline=multiline
    )
    qtbot.addWidget(widget)
    for button in widget.buttonList():
        assert button._label.wordWrap() is multiline
        # wrapped buttons must be allowed to grow taller, otherwise the extra lines are clipped
        expected = QSizePolicy.Policy.Minimum if multiline else QSizePolicy.Policy.Fixed
        assert button.sizePolicy().verticalPolicy() == expected


def test_qt_toggle_group_multiline_grows_when_narrow(qtbot):
    widget = QtToggleGroup(None, options=["Trends (PCA)", "Clusters (k-means)"], value="Trends (PCA)", multiline=True)
    qtbot.addWidget(widget)
    widget.show()
    assert widget.hasHeightForWidth()
    assert widget.heightForWidth(100) > widget.heightForWidth(400)


def test_qt_toggle_group_click_after_setting_value_is_reported(toggle_group):
    values = []
    toggle_group.evt_changed.connect(values.append)

    toggle_group.buttonList()[0].click()
    toggle_group.setValue("Gamma")
    toggle_group.buttonList()[0].click()

    assert values == ["Alpha", "Alpha"]


def test_qt_qta_toggle_group_click_after_setting_value_is_reported(qtbot):
    widget = QtQtaToggleGroup(None, options=["thumbs_up", "thumbs_down"], value="thumbs_down")
    qtbot.addWidget(widget)
    values = []
    widget.evt_changed.connect(values.append)

    widget.buttonList()[0].click()
    widget.setValue("thumbs_down")
    widget.buttonList()[0].click()

    assert values == ["thumbs_up", "thumbs_up"]


def test_qt_qta_toggle_group_set_value(qtbot):
    """Setting the value used to select nothing because icon buttons have no text."""
    widget = QtQtaToggleGroup(None, options=["success", "error"], value="success")
    qtbot.addWidget(widget)
    widget.setValue("error")
    assert widget.currentValue() == "error"
    with pytest.warns(DeprecationWarning, match="setValue"):
        widget.value = "success"
    assert widget.currentValue() == "success"
    assert widget.currentIndex() == 0
