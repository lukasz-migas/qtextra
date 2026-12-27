"""Edit a mass tolerance in ppm or Da."""

from __future__ import annotations

import math
import typing as ty

import numpy as np
from qtpy.QtCore import Signal
from qtpy.QtWidgets import QDoubleSpinBox, QSizePolicy, QWidget

import qtextra.helpers as hp
from qtextra.widgets.qt_range_edit import _SpinBox

if ty.TYPE_CHECKING:
    import numpy.typing as npt

__all__ = ("QtToleranceEdit", "ToleranceUnit", "da_to_ppm", "ppm_to_da", "tolerance_window")

ToleranceUnit = ty.Literal["ppm", "Da"]
Reference = ty.Union[float, tuple[float, float], None]

_DEFAULTS: dict[ToleranceUnit, float] = {"ppm": 5.0, "Da": 0.01}
_DECIMALS: dict[ToleranceUnit, int] = {"ppm": 2, "Da": 5}
_HINT_DECIMALS: dict[ToleranceUnit, int] = {"ppm": 2, "Da": 4}
_MAXIMUM: dict[ToleranceUnit, float] = {"ppm": 10_000.0, "Da": 100.0}


@ty.overload
def ppm_to_da(ppm: float, mz: float) -> float: ...
@ty.overload
def ppm_to_da(ppm: float, mz: npt.ArrayLike) -> npt.NDArray[np.float64]: ...
def ppm_to_da(ppm: float, mz: ty.Any) -> ty.Any:
    """Convert a tolerance in ppm to Da at the given m/z (number or array)."""
    return ppm * _as_mz(mz) * 1e-6


@ty.overload
def da_to_ppm(da: float, mz: float) -> float: ...
@ty.overload
def da_to_ppm(da: float, mz: npt.ArrayLike) -> npt.NDArray[np.float64]: ...
def da_to_ppm(da: float, mz: ty.Any) -> ty.Any:
    """Convert a tolerance in Da to ppm at the given m/z (number or array, above zero)."""
    return da / _as_mz(mz) * 1e6


def tolerance_window(value: float, unit: ToleranceUnit, mz: ty.Any) -> tuple[ty.Any, ty.Any]:
    """Return the (low, high) m/z limits that lie ``value`` below and above ``mz`` (number or array)."""
    mz = _as_mz(mz)
    half = ppm_to_da(value, mz) if unit == "ppm" else value
    return mz - half, mz + half


def _as_mz(mz: ty.Any) -> ty.Any:
    return float(mz) if np.ndim(mz) == 0 else np.asarray(mz, dtype=np.float64)


def _n_decimals(value: float, decimals: int) -> int:
    """Return ``decimals``, or more when rounding to it would visibly change the value."""
    while decimals < 9 and abs(round(value, decimals) - value) > 0.02 * value:
        decimals += 1
    return decimals


def _format(value: float, unit: ToleranceUnit) -> str:
    text = f"{value:,.{_n_decimals(value, _HINT_DECIMALS[unit])}f}"
    return _strip_zeros(text) if unit == "ppm" else text


def _format_mz(mz: float, decimals: int = 4) -> str:
    return _strip_zeros(f"{mz:.{decimals}f}")


def _strip_zeros(text: str) -> str:
    return text.rstrip("0").rstrip(".") if "." in text else text


class QtToleranceEdit(QWidget):
    """Edit a mass tolerance as a number and a ppm/Da switch.

    The tolerance is a half-window: 5 ppm means 5 ppm below and 5 ppm above the m/z.

    Switching the unit converts the number at the reference m/z, so the physical window stays the same. For a mass
    range the conversion is done at its middle. Without a reference there is nothing to convert with, so each unit
    keeps its own number. The value is kept in full precision and rounded for display only.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    value : float
        Initial tolerance, above zero.
    unit : ToleranceUnit
        Initial unit, ``"ppm"`` or ``"Da"``.
    reference : float | tuple[float, float] | None
        The m/z, or the (low, high) m/z range, at which ppm and Da are compared.
    units : tuple[ToleranceUnit, ...]
        Units to choose from, in display order. With a single unit the switch is hidden.
    show_window : bool
        Show a line below the number with the equivalent in the other unit.
    """

    evt_value_changed = Signal(float, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        value: float = 5.0,
        unit: ToleranceUnit = "ppm",
        reference: Reference = None,
        units: tuple[ToleranceUnit, ...] = ("ppm", "Da"),
        show_window: bool = True,
    ) -> None:
        super().__init__(parent)
        if not units or not set(units) <= set(_DEFAULTS):
            raise ValueError(f"Units must be 'ppm' and/or 'Da', got {units}.")
        self._units = tuple(units)
        self._check_unit(unit)
        self._check_value(value)
        self._unit = unit
        self._values = {**_DEFAULTS, unit: float(value)}
        # whether the number of the other unit is the converted form of the current one
        self._in_step = False
        self._reference = self._parse_reference(reference)

        self._spin = _SpinBox(self, "Mass tolerance")
        self._spin.setPrefix("+/- ")
        self._spin.valueChanged.connect(self._on_spin_changed)
        self._toggle = hp.make_toggle(self, *self._units, value=unit, tooltip="Unit of the tolerance")
        # not evt_changed: it misses a click that follows a change made from code
        self._toggle.button_group.buttonClicked.connect(self._on_unit_clicked)
        self._toggle.setVisible(len(self._units) > 1)
        self._hint = hp.make_label(self, "", object_name="tip_label", wrap=True, hide=not show_window)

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
    @property
    def value(self) -> float:
        """Half-window in the current unit, in full precision. Accepts a number that is still being typed."""
        self._spin.accept_typed()
        return self._values[self._unit]

    @property
    def unit(self) -> ToleranceUnit:
        """Current unit."""
        return self._unit

    @property
    def reference(self) -> Reference:
        """The m/z, or (low, high) m/z range, at which the units are compared."""
        return self._reference

    def set_value(self, value: float, unit: ToleranceUnit | None = None) -> None:
        """Set the tolerance, and optionally its unit, without any conversion."""
        self._check_value(value)
        unit = unit or self._unit
        self._check_unit(unit)
        value = float(value)
        if (value, unit) == (self._values[self._unit], self._unit):
            return
        self._values[unit] = value
        self._unit = unit
        self._in_step = False
        self._sync()
        self._emit()

    def set_unit(self, unit: ToleranceUnit, convert: bool = True) -> None:
        """Switch the unit.

        Parameters
        ----------
        unit : ToleranceUnit
            New unit.
        convert : bool
            Convert the number at the reference m/z. When ``False``, or without a reference, the number last used
            with the new unit comes back.
        """
        self._check_unit(unit)
        if unit == self._unit:
            return
        if convert and self._reference is not None:
            # going back to a unit reuses its number, so repeated switching does not drift
            if not self._in_step:
                function = ppm_to_da if unit == "Da" else da_to_ppm
                self._values[unit] = function(self._values[self._unit], self._reference_mz())
            self._in_step = True
        else:
            self._in_step = False
        self._unit = unit
        self._sync()
        self._emit()

    def set_reference(self, reference: Reference) -> None:
        """Set the m/z, or (low, high) m/z range, at which the units are compared. The tolerance does not change."""
        reference = self._parse_reference(reference)
        if reference != self._reference:
            self._reference = reference
            self._in_step = False
            self._update_hint()

    def as_da(self, mz: ty.Any) -> ty.Any:
        """Return the half-window in Da at ``mz`` (number or array)."""
        mz = _as_mz(mz)
        return ppm_to_da(self.value, mz) if self._unit == "ppm" else mz * 0 + self.value

    def as_ppm(self, mz: ty.Any) -> ty.Any:
        """Return the half-window in ppm at ``mz`` (number or array)."""
        mz = _as_mz(mz)
        return da_to_ppm(self.value, mz) if self._unit == "Da" else mz * 0 + self.value

    def window(self, mz: ty.Any) -> tuple[ty.Any, ty.Any]:
        """Return the (low, high) m/z limits around ``mz``: two floats, or two arrays for an array."""
        return tolerance_window(self.value, self._unit, mz)

    # Internals -------------------------------------------------------------------------------------------------------
    def _check_unit(self, unit: str) -> None:
        if unit not in self._units:
            raise ValueError(f"Unit must be one of {self._units}, got '{unit}'.")

    @staticmethod
    def _check_value(value: float) -> None:
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"The tolerance must be above zero, got {value}.")

    @staticmethod
    def _parse_reference(reference: Reference) -> Reference:
        if reference is None:
            return None
        values = [float(mz) for mz in (reference if np.ndim(reference) else (reference,))]  # type: ignore[union-attr]
        if len(values) not in (1, 2) or not all(math.isfinite(mz) and mz > 0 for mz in values):
            raise ValueError(f"The reference must be an m/z above zero or a (low, high) pair, got {reference}.")
        return values[0] if len(values) == 1 else (min(values), max(values))

    def _reference_mz(self) -> float:
        if isinstance(self._reference, tuple):
            return sum(self._reference) / 2
        return ty.cast(float, self._reference)

    def _emit(self) -> None:
        self.evt_value_changed.emit(self._values[self._unit], self._unit)

    def _sync(self) -> None:
        """Show the current value and unit."""
        value, unit = self._values[self._unit], self._unit
        decimals = _n_decimals(value, _DECIMALS[unit])
        with hp.qt_signals_blocked(self._spin):
            self._spin.setDecimals(decimals)
            self._spin.setRange(10.0**-decimals, max(value, _MAXIMUM[unit]))
            if unit == "Da":
                self._spin.setStepType(QDoubleSpinBox.StepType.AdaptiveDecimalStepType)
            else:
                self._spin.setStepType(QDoubleSpinBox.StepType.DefaultStepType)
                self._spin.setSingleStep(0.5)
            self._spin.setSuffix(f" {unit}" if len(self._units) == 1 else "")
            self._spin.setValue(value)
        self._toggle.setValue(unit)
        self._update_hint()

    def _update_hint(self) -> None:
        value, unit = self._values[self._unit], self._unit
        text = f"+/- {_format(value, unit)} {unit}"
        if self._reference is None:
            self._hint.setText(f"{text} on each side of the m/z")
            tooltip = "Half-window: the tolerance is applied below and above the m/z."
        else:
            other: ToleranceUnit = "Da" if unit == "ppm" else "ppm"
            function = ppm_to_da if other == "Da" else da_to_ppm
            if isinstance(self._reference, tuple):
                low, high = self._reference
                start, end = (_format(function(value, mz), other) for mz in (low, high))
                span = f"{_format_mz(low, 1)} to {_format_mz(high, 1)}"
                self._hint.setText(f"{text} = +/- {start} to {end} {other} over m/z {span}")
            else:
                equivalent = _format(function(value, self._reference), other)
                self._hint.setText(f"{text} = +/- {equivalent} {other} at m/z {_format_mz(self._reference)}")
            mz = self._reference_mz()
            low, high = tolerance_window(value, unit, mz)
            tooltip = f"Half-window: at m/z {_format_mz(mz)} the tolerance covers {low:.4f} to {high:.4f}."
        self._hint.setToolTip(tooltip)
        self._spin.setToolTip(tooltip)

    def _on_spin_changed(self, value: float) -> None:
        self._values[self._unit] = value
        self._in_step = False
        self._update_hint()
        self._emit()

    def _on_unit_clicked(self) -> None:
        unit = ty.cast(ToleranceUnit, self._toggle.currentValue())
        # a click does not always take the focus, so a typed number may not have been accepted yet
        self._spin.accept_typed()
        self.set_unit(unit)


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        widget = QtToleranceEdit(frame, reference=800)
        widget.evt_value_changed.connect(print)
        ha.addWidget(widget)
        frame.show()
        sys.exit(app.exec_())

    _main()
