"""Keep previous member names working next to the Qt-style ones."""

from __future__ import annotations

import typing as ty
import warnings
from types import FunctionType


class renamed_property(property):
    """Previous property name that forwards to Qt-style methods and warns when it is used.

    Parameters
    ----------
    fget : Callable
        Method that returns the value, e.g. `currentState`.
    fset : Callable, optional
        Method that sets the value, e.g. `setState`.
    use : str, optional
        What to read instead, when that is not simply the name of `fget`.
    set_use : str, optional
        What to call to set the value instead, when that is not simply the name of `fset`.
    """

    def __init__(
        self,
        fget: ty.Callable,
        fset: ty.Callable | None = None,
        *,
        use: str | None = None,
        set_use: str | None = None,
    ):
        super().__init__(fget, fset)
        self.old_name = ""
        self.get_name = "" if use else fget.__name__
        self.set_name = "" if fset is None else fset.__name__
        self.use, self.set_use = use, set_use

    def __set_name__(self, owner: type, name: str) -> None:
        self.old_name = name

    def __get__(self, instance: ty.Any, owner: type | None = None) -> ty.Any:
        if instance is None:
            return self
        self._warn(instance, self.use or f"{self.get_name}()")
        return super().__get__(instance, owner)

    def __set__(self, instance: ty.Any, value: ty.Any) -> None:
        if self.fset is not None:
            self._warn(instance, self.set_use or f"{self.set_name}(...)")
        super().__set__(instance, value)

    def _warn(self, instance: ty.Any, use: str) -> None:
        warnings.warn(
            f"The property `{type(instance).__name__}.{self.old_name}` is deprecated and will be removed in a future"
            f" major release, use `{use}` instead.",
            DeprecationWarning,
            stacklevel=3,
        )


def read_value(instance: ty.Any, name: str) -> ty.Any:
    """Read an attribute without a deprecation warning, or return `None` if there is no such attribute."""
    value = getattr(type(instance), name, None)
    try:
        return value.fget(instance) if isinstance(value, renamed_property) else getattr(instance, name)
    except AttributeError:
        return None


class QtNamesMixin:
    """Mixin that lets subclasses override a member by its previous or its Qt-style name.

    Aliases (`set_items = setItems`) and `renamed_property` point at the method of the class they are written in. When a
    subclass overrides only one of the two names, the other one would still use the method of the base class, so it is
    updated here.
    """

    _aliases: ty.ClassVar[dict[str, str]] = {}
    _renamed: ty.ClassVar[dict[str, renamed_property]] = {}

    def __init_subclass__(cls, **kwargs: ty.Any) -> None:
        super().__init_subclass__(**kwargs)
        aliases, renamed = {}, {}
        for base in reversed(cls.__mro__[1:]):
            aliases.update(vars(base).get("_aliases", {}))
            renamed.update(vars(base).get("_renamed", {}))
        for name, value in vars(cls).items():
            if isinstance(value, renamed_property):
                if value.get_name:
                    renamed[name] = value
            elif (
                isinstance(value, FunctionType)
                and name != value.__name__
                and _is_same_name(name, value.__name__)
                and vars(cls).get(value.__name__) is value
            ):
                aliases[name] = value.__name__
        cls._aliases, cls._renamed = aliases, renamed
        for alias, name in aliases.items():
            _sync_alias(cls, alias, name)
        for name, value in renamed.items():
            _sync_property(cls, name, value)


def _is_same_name(first: str, second: str) -> bool:
    """Check whether two names only differ in style, e.g. `set_items` and `setItems`."""
    return first.replace("_", "").lower() == second.replace("_", "").lower()


def _level(cls: type, name: str) -> int:
    """Return position in the method resolution order of the class that defines the name."""
    return next((i for i, base in enumerate(cls.__mro__) if name in vars(base)), len(cls.__mro__))


def _sync_alias(cls: type, first: str, second: str) -> None:
    """Point both names of a method at the most derived implementation."""
    first_level, second_level = _level(cls, first), _level(cls, second)
    if first_level < second_level:
        setattr(cls, second, vars(cls.__mro__[first_level])[first])
    elif second_level < first_level:
        setattr(cls, first, vars(cls.__mro__[second_level])[second])


def _sync_property(cls: type, name: str, renamed: renamed_property) -> None:
    """Point a property and the methods that replace it at the most derived implementation."""
    get_name, set_name = renamed.get_name, renamed.set_name
    level, get_level = _level(cls, name), _level(cls, get_name)
    set_level = _level(cls, set_name) if set_name else len(cls.__mro__)
    value = vars(cls.__mro__[level])[name]
    if isinstance(value, property) and not isinstance(value, renamed_property) and level < get_level:
        # subclass overrides the property, so the methods have to use it
        setattr(cls, get_name, value.fget)
        if set_name and value.fset and level < set_level:
            setattr(cls, set_name, value.fset)
    elif min(get_level, set_level) >= level:
        return
    fset = getattr(cls, set_name) if set_name else None
    synced = renamed_property(getattr(cls, get_name), fset, set_use=renamed.set_use)
    synced.old_name, synced.get_name, synced.set_name = name, get_name, set_name
    setattr(cls, name, synced)
