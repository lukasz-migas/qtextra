"""Tests for the helpers that keep previous member names working."""

from __future__ import annotations

import importlib
import inspect
import pkgutil
import typing as ty
import warnings

import pytest
from qtpy import QtCore, QtWidgets

import qtextra
from qtextra._compat import QtNamesMixin, read_value, renamed_property


class Switch(QtNamesMixin):
    """Class with one renamed property and one alias."""

    def __init__(self) -> None:
        self._state = False

    def currentState(self) -> bool:
        """Return state."""
        return self._state

    def setState(self, state: bool) -> None:
        """Set state."""
        self._state = state

    state = renamed_property(currentState, setState)

    def setItems(self) -> str:
        """Set items."""
        return "base"

    set_items = setItems


def test_renamed_property_forwards_and_warns() -> None:
    switch = Switch()
    with pytest.warns(DeprecationWarning, match=r"`Switch.state` is deprecated.*use `setState\(...\)`") as record:
        switch.state = True
    assert record[0].filename == __file__
    with pytest.warns(DeprecationWarning, match=r"`Switch.state` is deprecated.*use `currentState\(\)`") as record:
        assert switch.state is True
    assert record[0].filename == __file__


def test_new_names_do_not_warn() -> None:
    switch = Switch()
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        switch.setState(True)
        assert switch.currentState() is True
        assert read_value(switch, "state") is True
        assert read_value(switch, "missing") is None


def test_renamed_property_without_setter_is_read_only() -> None:
    class ReadOnly(QtNamesMixin):
        def itemName(self) -> str:
            return "name"

        name = renamed_property(itemName)

    with pytest.raises(AttributeError):
        ReadOnly().name = "other"


def test_subclass_overrides_previous_name() -> None:
    class Inverted(Switch):
        @property
        def state(self) -> bool:
            with pytest.warns(DeprecationWarning):
                return not super().state

        @state.setter
        def state(self, state: bool) -> None:
            self._state = not state

    switch = Inverted()
    assert switch.currentState() is True
    switch.setState(True)
    assert switch._state is False
    with pytest.warns(DeprecationWarning):
        assert switch.state is True


def test_subclass_overrides_previous_getter_only() -> None:
    class Always(Switch):
        @property
        def state(self) -> bool:
            return True

    class Child(Always):
        pass

    assert Always().currentState() is True
    assert Child().currentState() is True


def test_subclass_overrides_new_names() -> None:
    class Loud(Switch):
        def currentState(self) -> str:
            return "on" if super().currentState() else "off"

        def setState(self, state: bool) -> None:
            super().setState(not state)

    switch = Loud()
    with pytest.warns(DeprecationWarning):
        switch.state = False
    with pytest.warns(DeprecationWarning, match="Loud.state"):
        assert switch.state == "on"


def test_plain_mixin_overrides_previous_name() -> None:
    class Always:
        @property
        def state(self) -> str:
            return "mixin"

    class Combined(Always, Switch):
        pass

    assert Combined().currentState() == "mixin"


@pytest.mark.parametrize("name", ["set_items", "setItems"])
def test_subclass_overrides_one_name_of_an_alias(name: str) -> None:
    child = type("Child", (Switch,), {name: lambda self: "child"})
    grandchild = type("Grandchild", (child,), {})
    for cls in (child, grandchild):
        assert cls().set_items() == "child"
        assert cls().setItems() == "child"


def _iter_renamed() -> ty.Iterator[tuple[type, str, renamed_property]]:
    """Yield every renamed property of qtextra."""
    for info in pkgutil.walk_packages(qtextra.__path__, "qtextra."):
        if info.name.endswith("__main__") or ".games" in info.name:
            continue
        try:
            module = importlib.import_module(info.name)
        except ImportError:  # optional dependency
            continue
        for _, cls in inspect.getmembers(module, inspect.isclass):
            if cls.__module__ == info.name:
                for name, value in vars(cls).items():
                    if isinstance(value, renamed_property):
                        yield cls, name, value


# the replaced properties returned these same objects, so the new names keep the meaning of the Qt method
SAME_AS_QT = {"horizontalHeader", "verticalHeader"}


def test_every_renamed_property_has_a_qt_style_replacement() -> None:
    renamed = list(_iter_renamed())
    assert len(renamed) > 150
    problems = []
    for cls, name, value in renamed:
        for new_name in filter(None, (value.get_name, value.set_name)):
            if not callable(getattr(cls, new_name, None)):
                problems.append(f"{cls.__name__}.{new_name} replaces {name} but does not exist")
            qt_base = next((base for base in cls.__mro__ if base.__module__.startswith(("PyQt", "PySide"))), None)
            if qt_base is not None and hasattr(qt_base, new_name) and new_name not in SAME_AS_QT:
                problems.append(f"{cls.__name__}.{new_name} hides a member of {qt_base.__name__}")
    assert not problems, "\n".join(problems)


def test_properties_do_not_hide_signals() -> None:
    """A property must not replace a Qt signal, as `QtToggleButton.toggled` did."""
    signal = type(vars(QtWidgets.QAbstractButton)["toggled"])
    problems = [
        f"{cls.__name__}.{name}"
        for cls, name, _ in _iter_renamed()
        for base in cls.__mro__
        if issubclass(base, QtCore.QObject)
        and base.__module__.startswith(("PyQt", "PySide"))
        and isinstance(vars(base).get(name), signal)
    ]
    assert not problems
