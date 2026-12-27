"""Spin boxes that leave enough room for the buttons the theme puts on both sides of the number."""

from __future__ import annotations

import typing as ty

from qtpy.QtCore import QRect, QSize
from qtpy.QtWidgets import QAbstractSpinBox, QDoubleSpinBox, QSpinBox, QStyle, QStyleOptionSpinBox

if ty.TYPE_CHECKING:
    _Base = QAbstractSpinBox
else:
    _Base = object


class _SideButtonMixin(_Base):
    """Size hints that count both buttons. Qt style sheets only reserve room for the up button."""

    def _with_down_button(self, hint: QSize) -> QSize:
        """Add the width of the down button if it sits on the left side of the number."""
        option = QStyleOptionSpinBox()
        self.initStyleOption(option)
        option.rect = QRect(0, 0, hint.width(), hint.height())

        def _rect(sub_control: QStyle.SubControl) -> QRect:
            return self.style().subControlRect(QStyle.ComplexControl.CC_SpinBox, option, sub_control, self)

        down, field = _rect(QStyle.SubControl.SC_SpinBoxDown), _rect(QStyle.SubControl.SC_SpinBoxEditField)
        if down.isValid() and down.right() < field.left():
            return hint + QSize(down.width(), 0)
        return hint

    def sizeHint(self) -> QSize:
        """Size hint."""
        return self._with_down_button(super().sizeHint())

    def minimumSizeHint(self) -> QSize:
        """Minimum size hint."""
        return self._with_down_button(super().minimumSizeHint())


class QtSpinBox(_SideButtonMixin, QSpinBox):
    """Integer spin box that is wide enough for its number."""


class QtDoubleSpinBox(_SideButtonMixin, QDoubleSpinBox):
    """Floating point spin box that is wide enough for its number."""
