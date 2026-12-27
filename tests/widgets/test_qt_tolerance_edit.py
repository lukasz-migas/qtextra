"""Tests for QtToleranceEdit."""

from __future__ import annotations

import numpy as np
import pytest
from qtpy.QtCore import Qt

from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit, da_to_ppm, ppm_to_da, tolerance_window


@pytest.fixture
def make_edit(qtbot):
    """Return a factory of shown widgets that record their signals."""

    def _make(**kwargs) -> QtToleranceEdit:
        widget = QtToleranceEdit(None, **kwargs)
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
def test_conversion_functions():
    assert ppm_to_da(5, 800) == pytest.approx(0.004)
    assert da_to_ppm(0.004, 800) == pytest.approx(5)
    assert tolerance_window(5, "ppm", 800) == pytest.approx((799.996, 800.004))
    assert tolerance_window(0.01, "Da", 800) == pytest.approx((799.99, 800.01))
    assert type(ppm_to_da(5, np.float32(800))) is float


def test_conversion_functions_accept_arrays():
    mzs = np.array([100, 1_000])
    np.testing.assert_allclose(ppm_to_da(10, mzs), [0.001, 0.01])
    np.testing.assert_allclose(da_to_ppm(0.001, [100, 1_000]), [10, 1])
    low, high = tolerance_window(0.5, "Da", mzs)
    np.testing.assert_allclose(low, [99.5, 999.5])
    np.testing.assert_allclose(high, [100.5, 1_000.5])


@pytest.mark.parametrize("unit", ["ppm", "Da"])
def test_methods_agree_in_both_units(make_edit, unit):
    widget = make_edit(value=5, unit="ppm", reference=800)
    widget.setUnit(unit)
    assert widget.asDa(800) == pytest.approx(0.004)
    assert widget.asPpm(800) == pytest.approx(5)
    assert widget.mzWindow(800) == pytest.approx((799.996, 800.004))
    assert all(type(value) is float for value in (widget.asDa(800), widget.asPpm(800), *widget.mzWindow(800)))
    mzs = np.array([800.0, 800.0])
    for result in (widget.asDa(mzs), widget.asPpm(mzs), *widget.mzWindow(mzs)):
        assert result.shape == (2,)


# Units ---------------------------------------------------------------------------------------------------------------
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


@pytest.mark.parametrize("kwargs", [{"unit": "mDa"}, {"units": ()}, {"units": ("ppm", "mDa")}, {"value": 0}])
def test_invalid_arguments(qtbot, kwargs):
    with pytest.raises(ValueError):
        QtToleranceEdit(None, **kwargs)


@pytest.mark.parametrize("reference", [0, -5, np.nan, (0, 100), (1, 2, 3)])
def test_invalid_reference(make_edit, reference):
    with pytest.raises(ValueError, match="reference"):
        make_edit().setReference(reference)


# Hint ----------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("kwargs", "text"),
    [
        ({"reference": 800}, "+/- 5 ppm = +/- 0.0040 Da at m/z 800"),
        ({"reference": (100, 2_000)}, "+/- 5 ppm = +/- 0.0005 to 0.0100 Da over m/z 100 to 2000"),
        ({"reference": 800, "value": 0.01, "unit": "Da"}, "+/- 0.0100 Da = +/- 12.5 ppm at m/z 800"),
        ({"reference": 100, "value": 0.1}, "+/- 0.1 ppm = +/- 0.00001 Da at m/z 100"),
        ({}, "+/- 5 ppm on each side of the m/z"),
    ],
)
def test_hint(make_edit, kwargs, text):
    assert make_edit(**kwargs)._hint.text() == text


def test_set_reference_updates_hint_only(make_edit):
    widget = make_edit()
    widget.setReference(1_000)
    assert widget._hint.text().endswith("0.0050 Da at m/z 1000")
    assert "999.9950 to 1000.0050" in widget._hint.toolTip()
    assert widget.changed == []
    assert widget.value() == 5


def test_hint_can_be_hidden(make_edit):
    assert not make_edit(show_window=False)._hint.isVisible()


def test_qt_window_is_not_hidden(make_edit):
    widget = make_edit()
    assert widget.window() is widget
