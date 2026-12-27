"""Edit a tolerance in relative or absolute units, e.g. % or mm."""

from __future__ import annotations

import math
import typing as ty
from dataclasses import dataclass

import numpy as np
from qtpy.QtCore import Signal
from qtpy.QtWidgets import QDoubleSpinBox, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.widgets.qt_range_edit import _SpinBox

__all__ = ("QtToleranceEdit", "ToleranceUnit")

Reference = ty.Union[float, tuple[float, float], None]


@dataclass(frozen=True)
class ToleranceUnit:
    """Unit of a tolerance.

    Parameters
    ----------
    name : str
        Text shown to the user, e.g. ``"mm"``.
    factor : float
        Size of one unit. For a relative unit this is a fraction of the value, e.g. 0.01 for %. For an absolute unit it
        is in the unit of the values themselves, e.g. 0.001 for um when the values are in mm.
    relative : bool
        Whether the tolerance grows with the value it applies to.
    default : float
        Number shown before another one is set.
    decimals : int
        Number of decimals to edit. More are shown when a value needs them.
    maximum : float
        Largest number that can be typed.
    """

    name: str
    factor: float = 1.0
    relative: bool = False
    default: float = 1.0
    decimals: int = 3
    maximum: float = 10_000.0


_BUILTIN = {
    "%": ToleranceUnit("%", 1e-2, relative=True, default=5.0, decimals=2, maximum=100.0),
    "ppm": ToleranceUnit("ppm", 1e-6, relative=True, default=5.0, decimals=2),
}


def _as_float(value: ty.Any) -> ty.Any:
    return float(value) if np.ndim(value) == 0 else np.asarray(value, dtype=np.float64)


def _size(unit: ToleranceUnit, at: ty.Any) -> ty.Any:
    """Return the size of one unit at a value (number or array), in the unit of that value."""
    return unit.factor * abs(at) if unit.relative else unit.factor


def _n_decimals(value: float, decimals: int) -> int:
    """Return ``decimals``, or more when rounding to it would visibly change the value."""
    while decimals < 9 and abs(round(value, decimals) - value) > 0.02 * value:
        decimals += 1
    return decimals


def _format(value: float, digits: int = 4, scale: float | None = None) -> str:
    """Format a number with as many decimals as ``scale``, by default the number itself, needs for ``digits`` digits."""
    decimals = max(0, digits - 1 - math.floor(math.log10(abs(scale or value))))
    text = f"{value:.{decimals}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


class QtToleranceEdit(QWidget):
    """Edit a tolerance as a number and a switch between units.

    The tolerance is a half-width: 5 % means 5 % below and 5 % above a value. A unit is relative to that value, such as
    % and ppm, or absolute, such as mm.

    Switching between a relative and an absolute unit converts the number at the reference, so the limits there stay
    the same. For a range the conversion is done at its middle. Without a reference there is nothing to convert with,
    so each unit keeps its own number. The value is kept in full precision and rounded for display only.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    value : float, optional
        Initial tolerance, above zero. The default is that of the unit.
    unit : str, optional
        Name of the initial unit. The default is the first of `units`.
    reference : float | tuple[float, float] | None
        The value, or the (low, high) range of values, at which the units are compared. It cannot be or contain zero,
        where a relative tolerance has no size.
    units : tuple[str | ToleranceUnit, ...]
        Units to choose from, in display order. ``"%"`` and ``"ppm"`` are relative, any other name is the unit of the
        values themselves. With a single unit the switch is hidden.
    quantity : str
        What the tolerance applies to, e.g. ``"length"``. Used in the text below the number.
    show_hint : bool
        Show a line below the number with the equivalent in the other units.
    """

    evt_value_changed = Signal(float, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        value: float | None = None,
        unit: str | None = None,
        reference: Reference = None,
        units: tuple[str | ToleranceUnit, ...] = ("%",),
        quantity: str = "",
        show_hint: bool = True,
    ) -> None:
        super().__init__(parent)
        parsed = [
            item if isinstance(item, ToleranceUnit) else _BUILTIN.get(item, ToleranceUnit(item)) for item in units
        ]
        self._units = {unit.name: unit for unit in parsed}
        if not parsed or len(self._units) != len(parsed):
            raise ValueError(f"Units must be one or more different names, got {units}.")
        self._unit = next(iter(self._units)) if unit is None else unit
        self._check_unit(self._unit)
        self._values = {name: float(unit.default) for name, unit in self._units.items()}
        if value is not None:
            self._check_value(value)
            self._values[self._unit] = float(value)
        # units whose number is the converted form of the current one
        self._in_step = {self._unit}
        self._reference = self._parse_reference(reference)
        self._quantity = quantity

        self._spin = _SpinBox(self, "Tolerance")
        self._spin.setPrefix("+/- ")
        self._spin.valueChanged.connect(self._on_spin_changed)
        self._toggle = hp.make_toggle(self, *self._units, value=self._unit, tooltip="Unit of the tolerance")
        # not evt_changed: it misses a click that follows a change made from code
        self._toggle.button_group.buttonClicked.connect(self._on_unit_clicked)
        self._toggle.setVisible(len(self._units) > 1)
        self._hint = hp.make_label(self, "", object_name="tip_label", wrap=True, hide=not show_hint)

        layout = hp.make_v_layout(
            hp.make_h_layout(self._spin, self._toggle, spacing=4, margin=0, stretch_id=0),
            self._hint,
            spacing=2,
            margin=0,
            parent=self,
        )
        layout.addStretch(1)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.setFocusProxy(self._spin)
        self._sync()

    # Public API ------------------------------------------------------------------------------------------------------
    def value(self) -> float:
        """Half-width in the current unit, in full precision. Accepts a number that is still being typed."""
        self._spin.accept_typed()
        return self._values[self._unit]

    def unit(self) -> str:
        """Name of the current unit."""
        return self._unit

    def reference(self) -> Reference:
        """The value, or (low, high) range of values, at which the units are compared."""
        return self._reference

    def setValue(self, value: float, unit: str | None = None) -> None:
        """Set the tolerance, and optionally its unit, without any conversion."""
        self._check_value(value)
        unit = self._unit if unit is None else unit
        self._check_unit(unit)
        value = float(value)
        if (value, unit) == (self._values[self._unit], self._unit):
            return
        self._values[unit] = value
        self._unit = unit
        self._in_step = {unit}
        self._sync()
        self._emit()

    def setUnit(self, unit: str, convert: bool = True) -> None:
        """Switch the unit.

        Parameters
        ----------
        unit : str
            Name of the new unit.
        convert : bool
            Convert the number. When ``False``, or when it takes a reference and there is none, the number last used
            with the new unit comes back.
        """
        self._check_unit(unit)
        if unit == self._unit:
            return
        if convert and self._can_convert(self._units[unit]):
            # going back to a unit reuses its number, so repeated switching does not drift
            if unit not in self._in_step:
                self._values[unit] = self._convert(self._units[unit], self._reference_value())
            self._in_step.add(unit)
        else:
            self._in_step = {unit}
        self._unit = unit
        self._sync()
        self._emit()

    def setReference(self, reference: Reference) -> None:
        """Set the value, or (low, high) range of values, at which the units are compared. Keeps the tolerance."""
        reference = self._parse_reference(reference)
        if reference != self._reference:
            self._reference = reference
            self._in_step = {self._unit}
            self._update_hint()

    def valueIn(self, unit: str, at: ty.Any) -> ty.Any:
        """Return the half-width in one of the units at a value (number or array, not zero for a relative unit)."""
        self._check_unit(unit)
        self._spin.accept_typed()
        at = _as_float(at)
        value = self._convert(self._units[unit], at)
        return value if np.ndim(at) == 0 else np.broadcast_to(value, at.shape).copy()

    def limits(self, at: ty.Any) -> tuple[ty.Any, ty.Any]:
        """Return the (low, high) limits around a value: two floats, or two arrays for an array."""
        at = _as_float(at)
        half = self.value() * _size(self._units[self._unit], at)
        return at - half, at + half

    # Internals -------------------------------------------------------------------------------------------------------
    def _check_unit(self, unit: str) -> None:
        if unit not in self._units:
            raise ValueError(f"Unit must be one of {tuple(self._units)}, got {unit!r}.")

    @staticmethod
    def _check_value(value: float) -> None:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"The tolerance must be above zero, got {value}.")

    @staticmethod
    def _parse_reference(reference: Reference) -> Reference:
        if reference is None:
            return None
        values = [float(value) for value in (reference if np.ndim(reference) else (reference,))]  # type: ignore[union-attr]
        low, high = min(values, default=0), max(values, default=0)
        if len(values) > 2 or not all(map(math.isfinite, values)) or low <= 0 <= high:
            raise ValueError(f"The reference must be a number or a (low, high) pair without zero, got {reference}.")
        return low if len(values) == 1 else (low, high)

    def _reference_value(self) -> float:
        """Return the value at which numbers are converted. Any value will do between units of the same kind."""
        if isinstance(self._reference, tuple):
            return sum(self._reference) / 2
        return 1.0 if self._reference is None else self._reference

    def _can_convert(self, unit: ToleranceUnit) -> bool:
        return self._reference is not None or unit.relative == self._units[self._unit].relative

    def _convert(self, unit: ToleranceUnit, at: ty.Any) -> ty.Any:
        """Return the current number in another unit."""
        current = self._units[self._unit]
        value = self._values[self._unit]
        return value if unit == current else value * _size(current, at) / _size(unit, at)

    def _emit(self) -> None:
        self.evt_value_changed.emit(self._values[self._unit], self._unit)

    def _sync(self) -> None:
        """Show the current value and unit."""
        value, unit = self._values[self._unit], self._units[self._unit]
        decimals = _n_decimals(value, unit.decimals)
        with hp.qt_signals_blocked(self._spin):
            self._spin.setDecimals(decimals)
            self._spin.setRange(10.0**-decimals, max(value, unit.maximum))
            if unit.relative:
                self._spin.setStepType(QDoubleSpinBox.StepType.DefaultStepType)
                self._spin.setSingleStep(0.5)
            else:
                self._spin.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
            self._spin.setSuffix(f" {unit.name}" if len(self._units) == 1 else "")
            self._spin.setValue(value)
        self._toggle.setValue(unit.name)
        self._update_hint()

    def _update_hint(self) -> None:
        current = self._units[self._unit]
        others = [unit for unit in self._units.values() if unit != current and self._can_convert(unit)]
        if self._reference is not None and all(unit.relative for unit in self._units.values()):
            others.append(ToleranceUnit(""))  # the size in the unit of the values, which has no name here
        ends = self._reference if isinstance(self._reference, tuple) else (self._reference_value(),)
        text = f"+/- {_format(self._values[self._unit])} {current.name}"
        for unit in others:
            numbers = dict.fromkeys(_format(self._convert(unit, end)) for end in ends)
            text += f" = +/- {' to '.join(numbers)} {unit.name}".rstrip()

        quantity = f"{self._quantity} " if self._quantity else ""
        if self._reference is None:
            tooltip = f"The tolerance is applied below and above the {self._quantity or 'value'}."
        else:
            at = self._reference_value()
            half = self._values[self._unit] * _size(current, at)
            low, high = (_format(limit, 3, scale=half) for limit in (at - half, at + half))
            tooltip = f"At {quantity}{_format(at, 7)} the tolerance covers {low} to {high}."
        if not others:
            text += f" on each side of the {self._quantity or 'value'}"
        elif len(ends) == 2:
            text += f" over {quantity}{_format(ends[0])} to {_format(ends[1])}"
        elif self._reference is not None:
            text += f" at {quantity}{_format(ends[0], 7)}"
        self._hint.setText(text)
        self._hint.setToolTip(tooltip)
        self._spin.setToolTip(tooltip)

    def _on_spin_changed(self, value: float) -> None:
        self._values[self._unit] = value
        self._in_step = {self._unit}
        self._update_hint()
        self._emit()

    def _on_unit_clicked(self) -> None:
        unit = ty.cast(str, self._toggle.currentValue())
        # a click does not always take the focus, so a typed number may not have been accepted yet
        self._spin.accept_typed()
        self.setUnit(unit)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        widget = QtToleranceEdit(frame, reference=80, units=("%", "mm"))
        widget.evt_value_changed.connect(print)
        ha.addWidget(widget)
        frame.show()
        sys.exit(app.exec_())

    _main()
