"""Compact, anchored popup for editing a single value."""

from __future__ import annotations

import typing as ty
from collections.abc import Sequence

from qtpy.QtCore import QEvent, QObject, Qt, QTimer, Signal
from qtpy.QtGui import QHideEvent, QKeyEvent, QMouseEvent, QShowEvent
from qtpy.QtWidgets import (
    QAbstractSpinBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QLineEdit,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_dialog import QtFramelessPopup

__all__ = ("QtInputPopup",)

Editor = ty.TypeVar("Editor", QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox)
Validator = ty.Callable[[ty.Any], ty.Optional[str]]


class QtInputPopup(QtFramelessPopup, ty.Generic[Editor]):
    """Edit one value beside the control that was clicked.

    Create it with :meth:`integer`, :meth:`floating`, :meth:`text` or :meth:`choice`. Enter accepts, Escape or a
    click outside cancels. The popup deletes itself when it closes.

    Parameters
    ----------
    parent : QWidget, optional
        Parent widget.
    label : str
        Prompt shown above the editor.
    editor : QSpinBox, QDoubleSpinBox, QLineEdit or QComboBox
        Editor holding the initial value.
    accept_text : str, optional
        Text of the confirmation button.
    validator : callable, optional
        Called with the current value; returns an error message, or ``None`` when the value is valid.
    """

    evt_preview = Signal(object)
    evt_accepted = Signal(object)
    evt_cancelled = Signal()

    PREVIEW_DELAY = 100
    WIDTH = 290

    def __init__(
        self,
        parent: QWidget | None,
        label: str,
        editor: Editor,
        *,
        accept_text: str = "Accept",
        validator: Validator | None = None,
    ) -> None:
        self.editor = editor
        self._label = label
        self._accept_text = accept_text
        self._validator = validator
        self._original = self._read()
        self._previewed = self._original
        self._has_previewed = False
        self._finished: ty.Any = None
        self._done = False
        super().__init__(parent, title=label)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        self.setFixedWidth(self.WIDTH)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(self.PREVIEW_DELAY)
        self._preview_timer.timeout.connect(self._emit_preview)

        if isinstance(editor, QComboBox):
            editor.view().window().installEventFilter(self)
            editor.currentIndexChanged.connect(self._on_edited)
        else:
            editor.textChanged.connect(self._on_edited)
            if isinstance(editor, (QSpinBox, QDoubleSpinBox)):
                editor.valueChanged.connect(self._on_edited)
        self._validate()

    @staticmethod
    def integer(
        parent: QWidget | None,
        label: str,
        *,
        value: int,
        minimum: int,
        maximum: int,
        step_size: int = 1,
        accept_text: str = "Accept",
        validator: Validator | None = None,
    ) -> QtInputPopup[QSpinBox]:
        """Create a bounded integer input."""
        editor = hp.make_int_spin_box(parent, value=value, minimum=minimum, maximum=maximum, step_size=step_size)
        return QtInputPopup(parent, label, editor, accept_text=accept_text, validator=validator)

    @staticmethod
    def floating(
        parent: QWidget | None,
        label: str,
        *,
        value: float,
        minimum: float,
        maximum: float,
        step_size: float = 0.01,
        n_decimals: int = 2,
        accept_text: str = "Accept",
        validator: Validator | None = None,
    ) -> QtInputPopup[QDoubleSpinBox]:
        """Create a bounded floating-point input with configurable precision."""
        editor = hp.make_double_spin_box(
            parent, value=value, minimum=minimum, maximum=maximum, step_size=step_size, n_decimals=n_decimals
        )
        return QtInputPopup(parent, label, editor, accept_text=accept_text, validator=validator)

    @staticmethod
    def text(
        parent: QWidget | None,
        label: str,
        *,
        value: str = "",
        placeholder: str = "",
        accept_text: str = "Accept",
        validator: Validator | None = None,
    ) -> QtInputPopup[QLineEdit]:
        """Create a single-line text input."""
        editor = hp.make_line_edit(parent, text=value, placeholder=placeholder)
        return QtInputPopup(parent, label, editor, accept_text=accept_text, validator=validator)

    @staticmethod
    def choice(
        parent: QWidget | None,
        label: str,
        *,
        items: Sequence[str],
        value: str | None = None,
        accept_text: str = "Accept",
        validator: Validator | None = None,
    ) -> QtInputPopup[QComboBox]:
        """Create a combobox for choosing one of the provided items."""
        editor = hp.make_combobox(parent, items=items)
        if value is not None:
            editor.setCurrentText(value)
        return QtInputPopup(parent, label, editor, accept_text=accept_text, validator=validator)

    def value(self) -> ty.Any:
        """Value in the editor; after closing, the accepted value or the original one if cancelled."""
        return self._finished[0] if self._finished else self._read()

    def make_panel(self) -> QVBoxLayout:
        """Lay out the prompt, the editor with its confirmation button and the error message."""
        label = hp.make_label(self, self._label, bold=True, wrap=True, text_format=Qt.TextFormat.PlainText)
        self.editor.setAccessibleName(self._label)
        label.setBuddy(self.editor)
        self.accept_button = hp.make_btn(self, self._accept_text, func=self.accept)
        self.accept_button.setAccessibleName(self._accept_text)
        self.accept_button.setDefault(True)
        row = hp.make_h_layout(spacing=6, margin=0)
        row.addWidget(self.editor, stretch=1)
        row.addWidget(self.accept_button)
        layout = hp.make_v_layout(label, spacing=6, margin=10)
        layout.addLayout(row)

        self.error_label = hp.make_label(
            self, "", wrap=True, object_name="error_label", text_format=Qt.TextFormat.PlainText
        )
        self.error_label.setProperty("dark", THEMES.is_dark)  # read by the stylesheet
        self.error_label.setVisible(self._validator is not None)
        layout.addWidget(self.error_label)
        return layout

    def showNear(self, widget: QWidget, position: str = "below") -> None:
        """Show the popup beside ``widget``, kept on screen.

        Parameters
        ----------
        widget : QWidget
            Control to show the popup next to.
        position : str, optional
            One of ``"below"``, ``"above"``, ``"right"`` or ``"left"``. The opposite side is used when there is
            no room.
        """
        placers = {
            "below": self.show_below_widget,
            "above": self.show_above_widget,
            "right": self.show_right_of_widget,
            "left": self.show_left_of_widget,
        }
        show = placers[position]
        self._fit_height()
        show(widget, show=False)
        self.move(hp.check_if_outside_for_widget(widget, self.pos(), self.sizeHint().expandedTo(self.size())))
        self.show()
        self.activateWindow()

    # Internals -------------------------------------------------------------------------------------------------------
    def _read(self) -> ty.Any:
        if isinstance(self.editor, QLineEdit):
            return self.editor.text()
        if isinstance(self.editor, QComboBox):
            return self.editor.currentText()
        return self.editor.value()

    def _fit_height(self) -> None:
        # adjustSize() measures wrapped text at the width of the size hint, which is not the fixed width
        self.ensurePolished()
        self.resize(self.WIDTH, self.layout().totalHeightForWidth(self.WIDTH))

    def _validate(self) -> bool:
        """Update the error message and the accept button; return whether the value can be accepted."""
        if isinstance(self.editor, QComboBox):
            valid = self.editor.currentIndex() >= 0
        else:
            valid = self.editor.hasAcceptableInput()
        message = None
        if valid and self._validator is not None:
            message = self._validator(self._read())
            valid = not message
        if self._validator is not None:
            self.error_label.setText(message or "")
            # one line is always reserved; a longer message grows the popup once and it does not shrink back
            line = self.error_label.fontMetrics().height() + 4
            needed = self.error_label.heightForWidth(self.WIDTH - 24) if message else 0
            self.error_label.setMinimumHeight(max(line, needed, self.error_label.minimumHeight()))
            self.editor.setAccessibleDescription(message or "")
            if self.isVisible():
                self._fit_height()
        self.accept_button.setEnabled(valid)
        return valid

    def _on_edited(self, *_: ty.Any) -> None:
        self._validate()
        self._preview_timer.start()

    def _emit_preview(self) -> None:
        value = self._read()
        if value == self._previewed or not self.accept_button.isEnabled():
            return
        self._previewed = value
        self._has_previewed = True
        self.evt_preview.emit(value)

    def _finish(self, accepted: bool) -> None:
        if self._done:
            return
        self._done = True
        self._preview_timer.stop()
        value = self._read() if accepted else self._original
        self._finished = (value,)
        if accepted:
            self.evt_accepted.emit(value)
            return
        if self._has_previewed:
            self.evt_preview.emit(value)
        self.evt_cancelled.emit()

    def showEvent(self, event: QShowEvent) -> None:
        """Focus the editor and select its existing text for quick replacement."""
        super().showEvent(event)
        self._fit_height()
        self.editor.setFocus(Qt.FocusReason.PopupFocusReason)
        if isinstance(self.editor, (QAbstractSpinBox, QLineEdit)):
            self.editor.selectAll()

    def hideEvent(self, event: QHideEvent) -> None:
        """Treat being hidden without a decision as a cancel."""
        super().hideEvent(event)
        if not event.spontaneous():
            self._finish(False)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Use the dialog's default button for Enter and reject on Escape."""
        QDialog.keyPressEvent(self, event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Dismiss the input when a click falls outside it and the open dropdown."""
        if (
            isinstance(self.editor, QComboBox)
            and isinstance(watched, QWidget)
            and isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonPress
        ):
            point = event.globalPosition().toPoint()
            if not (
                watched.rect().contains(watched.mapFromGlobal(point)) or self.rect().contains(self.mapFromGlobal(point))
            ):
                self.editor.hidePopup()
                self.reject()
                return True
        return super().eventFilter(watched, event)

    def accept(self) -> None:
        """Accept the value, unless it is invalid."""
        if isinstance(self.editor, QAbstractSpinBox):
            if not self.editor.hasAcceptableInput():
                return
            self.editor.interpretText()
        if not self._validate():
            return
        self._finish(True)
        super().accept()

    def reject(self) -> None:
        """Cancel and report the original value."""
        self._finish(False)
        super().reject()
