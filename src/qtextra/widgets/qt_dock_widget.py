"""Docked widget.

This module is heavily inspired by napari's implementation which minimised size of the title bar while making it quite
visually appealing.
"""

from __future__ import annotations

from functools import reduce
from operator import ior

from qtpy.QtCore import QSize, Qt
from qtpy.QtWidgets import (
    QDockWidget,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

import qtextra.helpers as hp
from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config.events import EVENTS


class QtDockedWidget(QDockWidget, QtNamesMixin):
    """Wrap a QWidget in a QDockWidget and forward viewer events.

    Parameters
    ----------
    widget : QWidget
        `widget` that will be added as QDockWidget's main widget.
    name : str
        Name of dock widget.
    area : str
        Side of the main window to which the new dock widget will be added.
        Must be in {'left', 'right', 'top', 'bottom'}
    allowed_areas : list[str], optional
        Areas, relative to main window, that the widget is allowed dock.
        Each item in list must be in {'left', 'right', 'top', 'bottom'}
        By default, all areas are allowed.
    """

    def __init__(
        self,
        parent,
        widget: QWidget,
        *,
        name: str = "",
        area: str = "bottom",
        allowed_areas: list[str] | None = None,
    ):
        self._parent = parent
        super().__init__(name)
        self.name = name

        areas = {
            "left": Qt.DockWidgetArea.LeftDockWidgetArea,
            "right": Qt.DockWidgetArea.RightDockWidgetArea,
            "top": Qt.DockWidgetArea.TopDockWidgetArea,
            "bottom": Qt.DockWidgetArea.BottomDockWidgetArea,
        }
        if area not in areas:
            raise ValueError(f"area argument must be in {list(areas.keys())}")
        self.area = area
        self.qt_area = areas[area]

        if allowed_areas:
            if not isinstance(allowed_areas, (list, tuple)):
                raise TypeError("`allowed_areas` must be a list or tuple")
            if not all(area in areas for area in allowed_areas):
                raise ValueError(f"all allowed_areas argument must be in {list(areas.keys())}")
            allowed_areas = reduce(ior, [areas[a] for a in allowed_areas])
        else:
            allowed_areas = Qt.AllDockWidgetAreas
        self.setAllowedAreas(allowed_areas)
        self.setMinimumHeight(50)
        self.setMinimumWidth(50)
        self.setObjectName(name)

        self.setWidget(widget)
        if widget:
            widget.setParent(self)

        # Use the same titled bar when docked and when floating.
        self.title = QtCustomTitleBar(self, title=self.name)
        self.setTitleBarWidget(self.title)
        self.topLevelChanged.connect(self._update_float_button)
        EVENTS.evt_splash_msg.emit(f"Setup {name} panel...")

    def keyPressEvent(self, event):  # noqa
        # if you subclass QtViewerDockWidget and override the keyPressEvent
        # method, be sure to call super().keyPressEvent(event) at the end of
        # your method to pass uncaught key-combinations to the viewer.
        return self._parent.keyPressEvent(event)

    def _update_float_button(self, floating: bool) -> None:
        button = self.title.float_button
        action = "Dock this panel" if floating else "Float this panel"
        button.set_qta("mdi6.dock-window" if floating else "pop_out")
        button.setToolTip(action)
        button.setAccessibleName(action)

    def isVertical(self):
        """Checks where dock is in vertical position."""
        if not self.isFloating():
            par = self._parent
            if par and hasattr(par, "dockWidgetArea"):
                return par.dockWidgetArea(self) in (
                    Qt.LeftDockWidgetArea,
                    Qt.RightDockWidgetArea,
                )
        return self.size().height() > self.size().width()

    is_vertical = renamed_property(isVertical)


class QtCustomTitleBar(QLabel):
    """Dock title bar with controls to hide, float, and redock the panel.

    Parameters
    ----------
    parent : QDockWidget
        The QtViewerDockWidget to which this titlebar belongs
    title : str
        A string to put in the titlebar.
    vertical : bool
        Whether this titlebar is oriented vertically or not.
    """

    def __init__(self, parent: QDockWidget, title: str = "", vertical: bool = False) -> None:
        super().__init__(parent)
        self.setObjectName("QtCustomTitleBar")
        self.setProperty("vertical", str(vertical))
        self.vertical = vertical
        self.setToolTip("Drag to move or double-click to float")

        self.float_button = hp.make_qta_btn(
            self, "pop_out", size_preset="24px", object_name="QtTitleBarFloatButton", func=self._toggle_parent_floating
        )
        self.close_button = hp.make_qta_btn(
            self,
            "delete_shape",
            tooltip="Hide this panel",
            size_preset="24px",
            object_name="QtTitleBarCloseButton",
            func=self._toggle_parent_visibility,
        )
        self.float_button.setToolTip("Float this panel")
        self.float_button.setAccessibleName("Float this panel")
        self.close_button.setAccessibleName("Hide this panel")
        for button in (self.float_button, self.close_button):
            button.setIconSize(QSize(14, 14))
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setCursor(Qt.ArrowCursor)
        self.title = QLabel(title, self)
        self.title.setSizePolicy(QSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Maximum))

        if vertical:
            layout = QVBoxLayout()
            layout.setSpacing(4)
            layout.setContentsMargins(0, 8, 0, 8)
            layout.addWidget(self.float_button, 0, Qt.AlignmentFlag.AlignHCenter)
            layout.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignHCenter)
            layout.addStretch()
            self.title.hide()

        else:
            layout = QHBoxLayout()
            layout.setSpacing(4)
            layout.setContentsMargins(8, 2, 8, 2)
            layout.addWidget(self.float_button)
            layout.addWidget(self.close_button)
            layout.addWidget(self.title)
            layout.addStretch()

        self.setLayout(layout)
        self.setCursor(Qt.OpenHandCursor)

    def sizeHint(self) -> QSize:
        """Return a compact title bar size with room for the title font."""
        margins = self.contentsMargins()
        return self.layout().sizeHint() + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _toggle_parent_visibility(self) -> None:
        """Toggle the parent dock widget visibility."""
        parent = self.parent()
        if parent is not None:
            parent.toggleViewAction().trigger()

    def _toggle_parent_floating(self) -> None:
        """Toggle the parent dock widget floating state."""
        parent = self.parent()
        if parent is None:
            return
        if not parent.isFloating():
            parent.setFloating(True)
            return

        parent.setFloating(False)
        window = parent.parentWidget()
        if isinstance(window, QMainWindow) and window.isVisible():
            layout = window.layout()
            if layout is not None and layout.geometry().isEmpty():
                layout.activate()
                if layout.geometry().isEmpty():
                    # A drag can leave Qt's dock layout suspended. Reapply the current arrangement.
                    window.restoreState(window.saveState())
        parent.raise_()
