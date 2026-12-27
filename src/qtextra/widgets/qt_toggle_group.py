"""Toggle group."""

from __future__ import annotations

import typing as ty

from qtpy.QtCore import Signal
from qtpy.QtWidgets import QButtonGroup, QFrame, QWidget

from qtextra.typing import OptionalCallback, QtaSizePreset


class QtToggleGroup(QFrame):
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
        if self._old_value != self.value:
            self._old_value = self.value
            self.evt_changed.emit(self.value)
            self.evt_index_changed.emit(self.index)

    @property
    def buttons(self) -> list[QWidget]:
        """Buttons."""
        return self.button_group.buttons()

    @property
    def options(self) -> list[str]:
        """Options."""
        return [button.text() for button in self.buttons]

    @property
    def checked_buttons(self) -> ty.Any:
        """Button."""
        value = []
        for button in self.button_group.buttons():
            if button.isChecked():
                value.append(button)
        return value

    @property
    def value(self) -> str | list[str] | None:
        """Get value."""
        buttons = self.checked_buttons
        value = [button.text() for button in buttons]
        if self.button_group.exclusive():
            return value[0] if value else None
        return value

    @value.setter
    def value(self, value: str | list[str]) -> None:
        """Set value."""
        if not isinstance(value, list):
            value = [value]
        self._old_value = None  # the last clicked value is out of date, so the next click must be reported
        for button in self.button_group.buttons():
            button.setChecked(button.text() in value)

    @property
    def index(self) -> int | list[int] | None:
        """Get index."""
        options = self.options
        index = None
        if isinstance(self.value, list):
            index = [options.index(v) for v in self.value]
        elif self.value is not None:
            index = options.index(self.value)
        return index

    def setValue(self, value: str | list[str]) -> None:
        """Set value (Qt style)."""
        self.value = value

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

    @property
    def options(self) -> list[str]:
        """Options."""
        return [button.icon_text for button in self.buttons]

    @property
    def checked_buttons(self) -> ty.Any:
        """Button."""
        value = []
        for button in self.button_group.buttons():
            if button.isChecked():
                value.append(button)
        return value

    @property
    def value(self) -> str | list[str] | None:
        """Get value."""
        buttons = self.checked_buttons
        value = [button.icon_text for button in buttons]
        if self.button_group.exclusive():
            return value[0] if value else None
        return value

    @value.setter
    def value(self, value: str | list[str]) -> None:
        """Set value."""
        if not isinstance(value, list):
            value = [value]
        self._old_value = None  # the last clicked value is out of date, so the next click must be reported
        for button in self.button_group.buttons():
            button.setChecked(button.icon_text in value)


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
