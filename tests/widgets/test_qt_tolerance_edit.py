"""Tests for QtToleranceEdit."""

from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import Qt

from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit, ToleranceUnit

DA = ToleranceUnit("Da", default=0.01, decimals=5)


@pytest.fixture
def make_edit(qtbot):
    """Return a factory of shown widgets that record their signals."""

    def _make(units=("ppm", DA), **kwargs) -> QtToleranceEdit:
        widget = QtToleranceEdit(None, units=units, **kwargs)
        qtbot.addWidget(widget)
        widget.show()
        widget.changed = []
        widget.evt_value_changed.connect(lambda value, unit: widget.changed.append((value, unit)))
        return widget

    return _make


def _click_unit(qtbot, widget: QtToleranceEdit, unit: str) -> None:
    button = next(button for button in widget._toggle.buttonList() if button.text() == unit)
    qtbot.mouseClick(button, Qt.MouseButton.LeftButton)


def _type(qtbot, widget: QtToleranceEdit, text: str) -> None:
    widget._spin.setFocus()
    widget._spin.lineEdit().selectAll()
    qtbot.keyClicks(widget._spin, text)


# Conversion ----------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("unit", ["ppm", "Da"])
def test_methods_agree_in_both_units(make_edit, unit):
    widget = make_edit(value=5, unit="ppm", reference=800)
    widget.setUnit(unit)
    assert widget.valueIn("Da", 800) == pytest.approx(0.004)
    assert widget.valueIn("ppm", 800) == pytest.approx(5)
    assert widget.limits(800) == pytest.approx((799.996, 800.004))
    numbers = (widget.valueIn("Da", 800), widget.valueIn("ppm", np.float32(800)), *widget.limits(np.float32(800)))
    assert all(type(number) is float for number in numbers)
    values = [400, 800]
    np.testing.assert_allclose(widget.valueIn("Da", values), [0.002, 0.004] if unit == "ppm" else [0.004, 0.004])
    np.testing.assert_allclose(widget.valueIn("ppm", values), [5, 5] if unit == "ppm" else [10, 5])
    low, high = widget.limits(values)
    np.testing.assert_allclose(high - low, 2 * widget.valueIn("Da", values))


def test_value_in_unknown_unit(make_edit):
    with pytest.raises(ValueError, match="Unit must be"):
        make_edit().valueIn("mm", 800)


def test_negative_values(make_edit):
    widget = make_edit(units=("%", "mm"), value=10, reference=(-20, -10))
    assert widget.limits(-50) == pytest.approx((-55, -45))
    assert widget._hint.text() == "+/- 10 % = +/- 2 to 1 mm over -20 to -10"
    widget.setUnit("mm")
    assert widget.value() == pytest.approx(1.5)


def test_relative_tolerance_at_zero(make_edit):
    assert make_edit(units=("%",)).limits(0) == (0, 0)


# Units ---------------------------------------------------------------------------------------------------------------
def test_default_is_a_single_percentage(qtbot):
    widget = QtToleranceEdit()
    qtbot.addWidget(widget)
    assert (widget.value(), widget.unit()) == (5, "%")
    assert widget._spin.text() == "+/- 5.00 %"


def test_units_of_one_kind_convert_without_reference(make_edit):
    widget = make_edit(units=("mm", ToleranceUnit("um", factor=1e-3), "%"), value=0.2)
    assert widget._hint.text() == "+/- 0.2 mm = +/- 200 um"
    widget.setUnit("um")
    assert widget.value() == pytest.approx(200)
    assert widget.limits(10) == pytest.approx((9.8, 10.2))
    widget.setUnit("%")
    assert widget.value() == 5
    widget.setUnit("mm")
    assert widget.value() == 0.2


def test_switching_between_three_units_does_not_drift(make_edit):
    widget = make_edit(units=("mm", ToleranceUnit("um", factor=1e-3), "%"), value=0.123456789, reference=7.7)
    for unit in ("um", "%", "mm", "%", "um", "mm") * 20:
        widget.setUnit(unit)
    assert widget.value() == 0.123456789
    widget.setUnit("%")
    widget.setValue(1)
    widget.setUnit("um")
    assert widget.value() == pytest.approx(77)
    widget.setUnit("mm")
    assert widget.value() == pytest.approx(0.077)


def test_switching_unit_converts_at_reference(make_edit, qtbot):
    widget = make_edit(value=5, reference=800)
    _click_unit(qtbot, widget, "Da")
    assert widget.unit() == "Da"
    assert widget.value() == pytest.approx(0.004)
    assert widget.changed == [(widget.value(), "Da")]
    _click_unit(qtbot, widget, "Da")
    assert len(widget.changed) == 1


def test_switching_unit_converts_at_middle_of_range(make_edit):
    widget = make_edit(value=10, reference=(2_000, 100))
    assert widget.reference() == (100, 2_000)
    widget.setUnit("Da")
    assert widget.value() == pytest.approx(10 * 1_050 * 1e-6)


@pytest.mark.parametrize("value", [5.0, 3.3333, 0.123456789])
def test_repeated_switching_does_not_drift(make_edit, value):
    widget = make_edit(value=value, reference=523.4567)
    for _ in range(50):
        widget.setUnit("Da")
        widget.setUnit("ppm")
    assert widget.value() == value


def test_switching_uses_the_full_precision(make_edit):
    widget = make_edit(value=1, reference=333.3333)
    widget.setUnit("Da")
    widget.setReference(666.6666)
    widget.setUnit("ppm")
    assert widget.value() == pytest.approx(0.5, rel=1e-12)


def test_edited_value_is_converted_again(make_edit, qtbot):
    widget = make_edit(value=5, reference=1_000)
    widget.setUnit("Da")
    _type(qtbot, widget, "0.02")
    qtbot.keyClick(widget._spin, Qt.Key.Key_Return)
    widget.setUnit("ppm")
    assert widget.value() == pytest.approx(20)


def test_units_keep_their_own_value_without_reference(make_edit):
    widget = make_edit(value=3)
    widget.setUnit("Da")
    assert widget.value() == 0.01
    widget.setValue(0.05)
    widget.setUnit("ppm")
    assert widget.value() == 3
    widget.setUnit("Da")
    assert widget.value() == 0.05


def test_set_unit_without_conversion(make_edit):
    widget = make_edit(value=5, reference=800)
    widget.setUnit("Da", convert=False)
    assert widget.value() == 0.01
    # the ppm value is not equivalent to it
    widget.setUnit("ppm")
    assert widget.value() == pytest.approx(12.5)


def test_unit_click_after_change_from_code(make_edit, qtbot):
    widget = make_edit(reference=800)
    _click_unit(qtbot, widget, "Da")
    widget.setUnit("ppm")
    _click_unit(qtbot, widget, "Da")
    assert widget.unit() == "Da"


def test_unit_click_accepts_unfinished_typing(make_edit, qtbot):
    widget = make_edit(value=5, reference=1_000)
    _type(qtbot, widget, "20")
    _click_unit(qtbot, widget, "Da")
    assert widget.unit() == "Da"
    assert widget.value() == pytest.approx(0.02)


def test_single_unit_hides_the_switch(make_edit):
    widget = make_edit(units=("ppm",))
    assert not widget._toggle.isVisible()
    assert widget._spin.text() == "+/- 5.00 ppm"
    with pytest.raises(ValueError, match="Unit must be"):
        widget.setUnit("Da")


# Values --------------------------------------------------------------------------------------------------------------
def test_set_value_emits_once(make_edit):
    widget = make_edit()
    widget.setValue(5)
    assert widget.changed == []
    widget.setValue(0.02, "Da")
    widget.setValue(0.02, "Da")
    assert widget.changed == [(0.02, "Da")]
    assert widget._toggle.currentValue() == "Da"
    assert widget._spin.value() == 0.02


def test_typing_emits_once_when_finished(make_edit, qtbot):
    widget = make_edit()
    _type(qtbot, widget, "15")
    assert widget.changed == []
    qtbot.keyClick(widget._spin, Qt.Key.Key_Return)
    assert widget.changed == [(15.0, "ppm")]


def test_value_accepts_unfinished_typing(make_edit, qtbot):
    widget = make_edit()
    _type(qtbot, widget, "15")
    assert widget.value() == 15
    assert widget.changed == [(15.0, "ppm")]


def test_typing_zero_gives_the_smallest_value(make_edit, qtbot):
    widget = make_edit()
    _type(qtbot, widget, "0")
    qtbot.keyClick(widget._spin, Qt.Key.Key_Return)
    assert widget.value() == 0.01


@pytest.mark.parametrize("value", [0, -1, np.nan, np.inf])
def test_invalid_value(make_edit, value):
    with pytest.raises(ValueError, match="above zero"):
        make_edit().setValue(value)


@pytest.mark.parametrize(("value", "shown"), [(0.0000012, 0.0000012), (250.0, 250.0)])
def test_unusual_values_are_shown_as_they_are(make_edit, value, shown):
    widget = make_edit(value=value, unit="Da")
    assert widget._spin.value() == pytest.approx(shown, rel=0.02)
    assert widget.value() == value


@pytest.mark.parametrize("kwargs", [{"unit": "mm"}, {"units": ()}, {"units": ("mm", "mm")}, {"value": 0}])
def test_invalid_arguments(qtbot, kwargs):
    with pytest.raises(ValueError):
        QtToleranceEdit(None, **kwargs)


@pytest.mark.parametrize("reference", [0, np.nan, (0, 100), (-1, 1), (1, 2, 3), ()])
def test_invalid_reference(make_edit, reference):
    with pytest.raises(ValueError, match="reference"):
        make_edit().setReference(reference)


# Hint ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("kwargs", "text"),
    [
        ({"reference": 800}, "+/- 5 ppm = +/- 0.004 Da at m/z 800"),
        ({"reference": (100, 2_000)}, "+/- 5 ppm = +/- 0.0005 to 0.01 Da over m/z 100 to 2000"),
        ({"reference": 800, "value": 0.01, "unit": "Da"}, "+/- 0.01 Da = +/- 12.5 ppm at m/z 800"),
        ({"reference": 100, "value": 0.1}, "+/- 0.1 ppm = +/- 0.00001 Da at m/z 100"),
        ({"reference": 760.5851, "units": ("ppm",)}, "+/- 5 ppm = +/- 0.003803 at m/z 760.5851"),
        ({"reference": 800, "units": ("Da",)}, "+/- 1 Da on each side of the m/z"),
        ({}, "+/- 5 ppm on each side of the m/z"),
        ({"quantity": ""}, "+/- 5 ppm on each side of the value"),
        ({"quantity": "", "reference": 800}, "+/- 5 ppm = +/- 0.004 Da at 800"),
    ],
)
def test_hint(make_edit, kwargs, text):
    assert make_edit(**{"quantity": "m/z", **kwargs})._hint.text() == text


def test_set_reference_updates_hint_only(make_edit):
    widget = make_edit(quantity="m/z")
    widget.setReference(1_000)
    assert widget._hint.text().endswith("0.005 Da at m/z 1000")
    assert "At m/z 1000 the tolerance covers 999.995 to 1000.005." in widget._hint.toolTip()
    assert widget.changed == []
    assert widget.value() == 5


def test_hint_can_be_hidden(make_edit):
    assert not make_edit(show_hint=False)._hint.isVisible()


def test_qt_window_is_not_hidden(make_edit):
    widget = make_edit()
    assert widget.window() is widget
