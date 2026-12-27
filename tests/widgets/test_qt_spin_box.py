"""Tests for spin boxes."""

import pytest
from qtpy.QtWidgets import QAbstractSpinBox, QApplication, QDoubleSpinBox

import qtextra.helpers as hp
from qtextra.config import THEMES


def _make_long(kind: str) -> QAbstractSpinBox:
    if kind == "int":
        return hp.make_int_spin_box(None, 0, 10**9, value=10**9, suffix=" Da")
    return hp.make_double_spin_box(None, -123456.789, 123456.789, value=-123456.789, n_decimals=3)


@pytest.mark.parametrize("kind", ["int", "double"])
def test_long_number_is_not_clipped(qtbot, kind):
    spin = _make_long(kind)
    qtbot.addWidget(spin)
    THEMES.apply(spin)
    spin.resize(spin.sizeHint())
    spin.show()
    QApplication.processEvents()

    field = spin.lineEdit()
    assert field.fontMetrics().horizontalAdvance(field.text()) < field.width()


def test_native_size_hint_is_unchanged(qtbot):
    spin = hp.make_double_spin_box(None)
    qtbot.addWidget(spin)

    assert spin.sizeHint() == QDoubleSpinBox.sizeHint(spin)
    assert spin.minimumSizeHint() == QDoubleSpinBox.minimumSizeHint(spin)
