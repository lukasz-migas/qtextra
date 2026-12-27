"""Toggle group."""

from __future__ import annotations

import typing as ty

from qtpy.QtCore import Signal
from qtpy.QtWidgets import QButtonGroup, QFrame, QWidget

from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.typing import OptionalCallback, QtaSizePreset


class QtToggleGroup(QFrame, QtNamesMixin):
    """Widget for a toggle group."""

    _old_value: ty.Any = None

    evt_changed = Signal(object)
    evt_index_changed = Signal(object)

    button_group: QButtonGroup
    allowed_kwargs = ()

    def __init__(
        self,
        parent: QWidget | None,
        options: list[str],
        value: str = "",
        tooltip: str = "",
        orientation: str = "horizontal",
        exclusive: bool = True,
        multiline: bool = False,
        **kwargs: ty.Any,
    ):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.Box)
        self.setLineWidth(1)
        self.setMinimumHeight(26)

        self._make_button_group(
            options=options,
            value=value,
            tooltip=tooltip,
            orientation=orientation,
            exclusive=exclusive,
            multiline=multiline,
            **kwargs,
        )

    def _make_button_group(
        self,
        options: list[str],
        value: str = "",
        tooltip: str = "",
        orientation: str = "horizontal",
        exclusive: bool = True,
        multiline: bool = False,
        **kwargs: ty.Any,
    ):
        import qtextra.helpers as hp

        layout, self.button_group = hp.make_toggle_group(
            self,
            *options,
            checked_label=value,
            tooltip=tooltip,
            func=self._on_changed,
            orientation=orientation,
            exclusive=exclusive,
            multiline=multiline,
            **kwargs,
        )
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(1)
        self.setLayout(layout)

    def _on_changed(self, _: ty.Any) -> None:
        if self._old_value != self.currentValue():
            self._old_value = self.currentValue()
            self.evt_changed.emit(self.currentValue())
            self.evt_index_changed.emit(self.currentIndex())

    def buttonList(self) -> list[QWidget]:
        """Buttons."""
        return self.button_group.buttons()

    buttons = renamed_property(buttonList)

    def optionList(self) -> list[str]:
        """Options."""
        return [button.text() for button in self.buttonList()]

    options = renamed_property(optionList)

    def checkedButtons(self) -> ty.Any:
        """Button."""
        value = []
        for button in self.button_group.buttons():
            if button.isChecked():
                value.append(button)
        return value

    checked_buttons = renamed_property(checkedButtons)

    def currentValue(self) -> str | list[str] | None:
        """Get value."""
        buttons = self.checkedButtons()
        value = [button.text() for button in buttons]
        if self.button_group.exclusive():
            return value[0] if value else None
        return value

    def _setValue(self, value: str | list[str]) -> None:
        """Set value."""
        if not isinstance(value, list):
            value = [value]
        self._old_value = None  # the last clicked value is out of date, so the next click must be reported
        for button in self.button_group.buttons():
            button.setChecked(button.text() in value)

    value = renamed_property(currentValue, _setValue, set_use="setValue(...)")

    def currentIndex(self) -> int | list[int] | None:
        """Get index."""
        options = self.optionList()
        index = None
        if isinstance(self.currentValue(), list):
            index = [options.index(v) for v in self.currentValue()]
        elif self.currentValue() is not None:
            index = options.index(self.currentValue())
        return index

    index = renamed_property(currentIndex)

    def setValue(self, value: str | list[str]) -> None:
        """Set value (Qt style)."""
        self._setValue(value)

    @classmethod
    def from_schema(
        cls: type[QtToggleGroup],
        parent: QWidget | None,
        options: list[str] | None = None,
        value: str | list[str] | None = None,
        tooltip: str = "",
        orientation: str = "horizontal",
        default: str | list[str] = "",
        description: str = "",
        items: dict[str, ty.Any] | None = None,
        func: OptionalCallback = None,
        exclusive: bool = True,
        multiline: bool = False,
        **kwargs: dict,
    ) -> QtToggleGroup:
        """From schema."""
        import qtextra.helpers as hp

        if default:
            value = default
        if value is None:
            value = default
        if description and not tooltip:
            tooltip = description
        if items and "enum" in items:
            options = items["enum"]
        if "enum" in kwargs:
            options = kwargs["enum"]
        allowed_kwargs = {}
        for kw in cls.allowed_kwargs:
            if kw in kwargs:
                allowed_kwargs[kw] = kwargs[kw]

        widget = cls(
            parent,
            options=options,
            value=value,
            tooltip=tooltip,
            orientation=orientation,
            exclusive=exclusive,
            multiline=multiline,
            **allowed_kwargs,
        )
        if func:
            [widget.evt_changed.connect(func_) for func_ in hp._validate_func(func)]
        return widget


class QtQtaToggleGroup(QtToggleGroup):
    """Widget for icon toggle group."""

    allowed_kwargs = ("checked_options", "size_preset")

    def _make_button_group(
        self,
        options: list[str],
        value: str = "",
        tooltip: str = "",
        orientation: str = "horizontal",
        exclusive: bool = True,
        multiline: bool = False,
        checked_options: list[str] | None = None,
        size_preset: QtaSizePreset = "24px",
        **kwargs: ty.Any,
    ):
        import qtextra.helpers as hp

        layout, self.button_group = hp.make_icon_toggle_group(
            self,
            *options,
            checked_qta_icon=checked_options,
            value=value,
            tooltip=tooltip,
            func=self._on_changed,
            orientation=orientation,
            exclusive=exclusive,
            size_preset=size_preset,
            **kwargs,
        )
        self.setMinimumHeight(32)
        layout.setContentsMargins(3, 3, 3, 3)
        layout.setSpacing(2)
        if hasattr(layout, "addStretch"):
            layout.addStretch(1)
        self.setLayout(layout)

    def optionList(self) -> list[str]:
        """Options."""
        return [button.icon_text for button in self.buttonList()]

    options = renamed_property(optionList)

    def checkedButtons(self) -> ty.Any:
        """Button."""
        value = []
        for button in self.button_group.buttons():
            if button.isChecked():
                value.append(button)
        return value

    checked_buttons = renamed_property(checkedButtons)

    def currentValue(self) -> str | list[str] | None:
        """Get value."""
        buttons = self.checkedButtons()
        value = [button.icon_text for button in buttons]
        if self.button_group.exclusive():
            return value[0] if value else None
        return value

    def _setValue(self, value: str | list[str]) -> None:
        """Set value."""
        if not isinstance(value, list):
            value = [value]
        self._old_value = None  # the last clicked value is out of date, so the next click must be reported
        for button in self.button_group.buttons():
            button.setChecked(button.icon_text in value)

    value = renamed_property(currentValue, _setValue, set_use="setValue(...)")


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.utils.dev import qframe

    app, frame, ha = qframe(False)
    frame.setLayout(ha)

    wdg = QtToggleGroup.from_schema(None, [str(i) for i in range(15)], "1", func=print)
    ha.addWidget(wdg)

    wdg = QtToggleGroup.from_schema(None, [str(i) for i in range(15)], ["1", "5"], exclusive=False, func=print)
    ha.addWidget(wdg)

    wdg = QtToggleGroup.from_schema(
        None,
        [str(i) for i in range(15)],
        ["1", "5"],
        exclusive=False,
        func=print,
        orientation="flow",
    )
    ha.addWidget(wdg)

    wdg = QtToggleGroup.from_schema(None, [str(i) for i in range(15)], "1", func=print)
    wdg.setObjectName("error")
    ha.addWidget(wdg)

    wdg = QtToggleGroup.from_schema(None, [str(i) for i in range(15)], "1", func=print)
    wdg.setObjectName("warning")
    ha.addWidget(wdg)

    wdg = QtQtaToggleGroup.from_schema(
        None,
        ["thumbs_up", "thumbs_down"],
        value="thumbs_down",
        func=print,
    )
    wdg.setObjectName("warning")
    ha.addWidget(wdg)

    wdg = QtQtaToggleGroup.from_schema(
        None,
        ["top_left", "top_middle", "top_right", "bottom_left", "bottom_middle", "bottom_right"],
        value="top_left",
        size_preset="40px",
        func=print,
    )
    ha.addWidget(wdg)

    frame.show()
    sys.exit(app.exec_())
