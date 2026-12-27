"""Placeholder panel for empty, loading, filtered-out and failed content."""

from __future__ import annotations

import typing as ty
from contextlib import suppress
from typing import NamedTuple

import qtawesome
from qtpy.compat import isalive
from qtpy.QtCore import QEvent, QObject, QSize, Qt, Signal
from qtpy.QtGui import QColor, QResizeEvent, QShowEvent
from qtpy.QtWidgets import (
    QAbstractItemView,
    QBoxLayout,
    QLabel,
    QLayout,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

import qtextra.helpers as hp
from qtextra.assets import get_icon
from qtextra.config import THEMES
from qtextra.widgets.qt_active_overlay import QtActiveOverlay
from qtextra.widgets.qt_dialog import QtFramelessPopup

__all__ = ("QtEmptyState",)

Action = tuple[str, ty.Callable[[], object]]


class _Content(NamedTuple):
    title: str = ""
    hint: str = ""
    icon: str = ""
    actions: tuple[Action, ...] = ()
    details: str = ""


def _actions(*actions: Action | None) -> tuple[Action, ...]:
    return tuple(action for action in actions if action is not None)


def _icon_color(state: str) -> str:
    if state == "error":
        return THEMES.get_hex_color("error")
    if state == "no_matches":
        return THEMES.get_hex_color("warning")
    text, background = THEMES.get_qt_color("text"), THEMES.get_qt_color("background")
    return QColor(
        (text.red() + background.red()) // 2,
        (text.green() + background.green()) // 2,
        (text.blue() + background.blue()) // 2,
    ).name()


class _DetailsPopup(QtFramelessPopup):
    """Selectable error details with a copy button."""

    def __init__(self, parent: QWidget, title: str, details: str) -> None:
        self._heading = title
        self._details = details
        super().__init__(parent, title="Error details")

    def make_panel(self) -> QVBoxLayout:
        """Lay out the details text and its buttons."""
        label = hp.make_label(self, self._heading, bold=True, wrap=True, text_format=Qt.TextFormat.PlainText)
        self.text_edit = hp.make_text_edit(self, read_only=True)
        self.text_edit.setPlainText(self._details)
        self.text_edit.setAccessibleName("Error details")
        self.text_edit.setTabChangesFocus(True)
        self.copy_button = hp.make_btn(self, "Copy", func=self.copy)
        self.copy_button.setAccessibleName("Copy")
        close_button = hp.make_btn(self, "Close", func=self.reject)
        close_button.setAccessibleName("Close")
        buttons = hp.make_h_layout(spacing=6, margin=0)
        buttons.addStretch(1)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(close_button)
        layout = hp.make_v_layout(label, spacing=8, margin=10)
        layout.addWidget(self.text_edit, stretch=1)
        layout.addLayout(buttons)
        self.resize(440, 240)
        return layout

    def copy(self) -> None:
        """Copy the details to the clipboard."""
        hp.copy_text_to_clipboard(self._details)
        self.copy_button.setText("Copied")


class QtEmptyState(QWidget):
    """Panel shown in place of an empty table, list or plot.

    The ``state`` is one of ``"hidden"``, ``"empty"``, ``"loading"``, ``"no_matches"`` or ``"error"``. The widget
    hides itself in the ``"hidden"`` state. Use it as a normal widget, or cover another widget with :meth:`attach`.

    Parameters
    ----------
    parent : QWidget, optional
        Parent widget.
    """

    evt_state_changed = Signal(str)

    MAX_TEXT_WIDTH = 360
    ICON_SIZE = 40

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._state = "hidden"
        self._requested = "hidden"
        self._auto = False
        self._target: QWidget | None = None
        self._model: ty.Any = None
        self._popup: _DetailsPopup | None = None
        self._contents: dict[str, _Content] = {"empty": _Content("Nothing to show yet", icon="mdi6.inbox-outline")}

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoMousePropagation, True)
        self.setAutoFillBackground(True)

        self._column = QWidget(self)
        self._icon = QLabel(self._column)
        self._icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._spinner = QtActiveOverlay(n_dots=4, size=8, spacing=16, parent=self._column)
        self._spinner.setFixedSize(60, 12)
        self._spinner.setAccessibleName("Loading")
        self._title = self._make_text_label("empty_state_title")
        self._hint = self._make_text_label("empty_state_hint")

        self._buttons = [
            hp.make_btn(self._column, "", func=lambda *_, i=i: self._run_action(i), object_name=name)
            for i, name in enumerate(("empty_state_primary", "empty_state_secondary"))
        ]
        self._details_button = hp.make_btn(
            self._column, "Details", func=self.show_details, object_name="empty_state_secondary"
        )
        self._details_button.setAccessibleName("Details")

        self._button_row = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self._button_row.setSpacing(6)
        self._button_row.setContentsMargins(0, 4, 0, 0)
        self._button_row.addStretch(1)
        for button in (*self._buttons, self._details_button):
            self._button_row.addWidget(button)
        self._button_row.addStretch(1)

        column = hp.make_v_layout(spacing=6, margin=0, parent=self._column)
        column.addWidget(self._icon)
        column.addWidget(self._spinner, alignment=Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._title)
        column.addWidget(self._hint)
        column.addLayout(self._button_row)

        outer = hp.make_v_layout(spacing=0, margin=0, parent=self)
        outer.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        outer.addWidget(self._column, alignment=Qt.AlignmentFlag.AlignCenter)

        THEMES.evt_theme_changed.connect(self._update_icon)
        self.hide()

    def _make_text_label(self, object_name: str) -> QLabel:
        return hp.make_label(
            self._column,
            "",
            wrap=True,
            alignment=Qt.AlignmentFlag.AlignCenter,
            object_name=object_name,
            text_format=Qt.TextFormat.PlainText,
        )

    @classmethod
    def attach(cls, target: QWidget, *, auto: bool = False) -> QtEmptyState:
        """Create a panel that covers ``target`` and is deleted with it.

        Parameters
        ----------
        target : QWidget
            Widget to cover. A ``QSplitter`` is not supported because it would treat the panel as a new pane.
        auto : bool, optional
            For item views only: show the empty state while the model has no rows.
        """
        if isinstance(target, QSplitter):
            raise TypeError("Attach to a widget inside the splitter, not to the splitter itself.")
        if auto and not isinstance(target, QAbstractItemView):
            raise TypeError("auto=True needs a QAbstractItemView target.")
        self = cls(target)
        self._target = target
        self._auto = auto
        target.installEventFilter(self)
        self.setGeometry(target.rect())
        self.refresh()
        return self

    @property
    def state(self) -> str:
        """Current state."""
        return self._state

    def set_empty(
        self,
        title: str,
        hint: str = "",
        icon: str = "mdi6.inbox-outline",
        action: Action | None = None,
        secondary_action: Action | None = None,
    ) -> None:
        """Show that there is no content yet. In auto mode this configures what an empty view shows."""
        self._set("empty", _Content(title, hint, icon, _actions(action, secondary_action)))

    def set_loading(self, title: str = "Loading...", hint: str = "") -> None:
        """Show an animated indicator while content is being produced."""
        self._set("loading", _Content(title, hint))

    def set_no_matches(
        self,
        title: str = "No matches",
        hint: str = "Try a different search or clear the filters.",
        action: Action | None = None,
        secondary_action: Action | None = None,
        icon: str = "mdi6.filter-off-outline",
    ) -> None:
        """Show that a search or filter removed every item.

        In auto mode, call this after the filter is applied: it is dropped as soon as the view has rows.
        """
        self._set("no_matches", _Content(title, hint, icon, _actions(action, secondary_action)))

    def set_error(
        self,
        title: str,
        hint: str = "",
        details: str = "",
        action: Action | None = None,
        secondary_action: Action | None = None,
        icon: str = "mdi6.alert-circle-outline",
    ) -> None:
        """Show a failure. ``details`` (e.g. a traceback) opens from a "Details" button."""
        self._set("error", _Content(title, hint, icon, _actions(action, secondary_action), details))

    def clear(self) -> None:
        """Hide the panel. In auto mode, go back to following the row count."""
        self._requested = "hidden"
        self._update_state()

    def refresh(self) -> None:
        """Re-read the view's model. Call this after ``setModel`` on an auto-attached view."""
        if self._auto:
            model = self._target.model()
            if model is not self._model:
                self._connect_model(False)
                self._model = model
                self._connect_model(True)
        self._update_state()

    def show_details(self) -> QWidget | None:
        """Open the error details popup and return it, or ``None`` when there are no details."""
        content = self._contents.get(self._state)
        if content is None or not content.details:
            return None
        self._popup = _DetailsPopup(self, content.title, content.details)
        self._popup.show_below_widget(self._details_button)
        return self._popup

    # Internals -------------------------------------------------------------------------------------------------------
    def _connect_model(self, state: bool) -> None:
        if self._model is None:
            return
        for name in ("rowsInserted", "rowsRemoved", "modelReset", "layoutChanged"):
            with suppress(TypeError, RuntimeError):
                signal = getattr(self._model, name)
                (signal.connect if state else signal.disconnect)(self._on_model_changed)

    def _on_model_changed(self, *_: ty.Any) -> None:
        # a list, table or tree widget owns its model, which still emits while the view is being deleted
        if isalive(self) and isalive(self._target):  # type: ignore[no-untyped-call]
            self._update_state()

    def _set(self, state: str, content: _Content) -> None:
        self._contents[state] = content
        self._requested = state
        self._update_state(changed_content=state)

    def _update_state(self, changed_content: str = "") -> None:
        state = self._requested
        if self._auto and state not in ("loading", "error"):
            model = self._target.model()
            if model is not None and model.rowCount(self._target.rootIndex()) > 0:
                state = self._requested = "hidden"
            elif state != "no_matches":
                state = "empty"
        previous, self._state = self._state, state
        if state == previous and state != changed_content:
            return
        self._render()
        if state != previous:
            self.evt_state_changed.emit(state)

    def _render(self) -> None:
        if self._popup is not None:
            with suppress(RuntimeError):
                self._popup.close()
            self._popup = None
        if self._state == "hidden":
            self.hide()
            self.setAccessibleName("")
            self.setAccessibleDescription("")
            return

        content = self._contents[self._state]
        self._title.setText(content.title)
        self._hint.setText(content.hint)
        self.setAccessibleName(content.title)
        self.setAccessibleDescription(content.hint)
        for i, button in enumerate(self._buttons):
            label = content.actions[i][0] if i < len(content.actions) else ""
            button.setText(label)
            button.setAccessibleName(label)
            button.setVisible(bool(label))
        self._details_button.setVisible(bool(content.details))
        self._update_icon()
        self._relayout()

        if self.parentWidget() is None:
            # Showing a parentless widget would open a window; only lift the hide() so a layout can show it.
            self.setAttribute(Qt.WidgetAttribute.WA_WState_ExplicitShowHide, False)
        else:
            self.show()
            if self._target is not None:
                self.raise_()

    def _update_icon(self, *_: ty.Any) -> None:
        content = self._contents.get(self._state)
        if content is None or not content.icon:
            return
        name, kwargs = get_icon(content.icon)
        icon = qtawesome.icon(name, **{**kwargs, "color": _icon_color(self._state)})
        self._icon.setPixmap(icon.pixmap(QSize(self.ICON_SIZE, self.ICON_SIZE)))

    def _run_action(self, index: int) -> None:
        content = self._contents.get(self._state)
        if content is not None and index < len(content.actions):
            content.actions[index][1]()

    def _relayout(self) -> None:
        """Fit the content to the panel: wrap the text, then drop the icon and the hint when too short."""
        if self._state == "hidden":
            return
        content = self._contents[self._state]
        margin = 8 if min(self.width(), self.height()) < 240 else 24
        width = max(1, min(self.MAX_TEXT_WIDTH, self.width() - 2 * margin))
        self._column.setFixedWidth(width)

        buttons = [button for button in (*self._buttons, self._details_button) if not button.isHidden()]
        button_heights = []
        row_width = 6 * len(buttons)
        for button in buttons:
            button.ensurePolished()
            button.setWordWrap(False)
            natural = button.sizeHint().width() + 24
            wrap = natural > width
            button.setWordWrap(wrap)
            button.setMinimumWidth(min(natural, width))
            button.setMaximumWidth(width if wrap else 16777215)
            button_heights.append((button.heightForWidth(width) if wrap else button.sizeHint().height()) + 6)
            row_width += button.minimumWidth()
        stacked = row_width > width
        self._button_row.setDirection(QBoxLayout.Direction.TopToBottom if stacked else QBoxLayout.Direction.LeftToRight)
        for button in buttons:
            self._button_row.setAlignment(button, Qt.AlignmentFlag.AlignHCenter if stacked else Qt.AlignmentFlag(0))

        heights = []
        for label in (self._title, self._hint):
            label.ensurePolished()
            heights.append(label.heightForWidth(width) + 6 if label.text() else 0)
        if buttons:
            heights.append((sum(button_heights) if stacked else max(button_heights)) + 4)
        loading = self._state == "loading"
        if loading:
            heights.append(self._spinner.height() + 6)
        available = self.height() - 8
        show_icon = bool(content.icon) and sum(heights) + self.ICON_SIZE + 6 <= available
        show_hint = bool(content.hint) and sum(heights) <= available

        self._icon.setVisible(show_icon)
        self._spinner.setVisible(loading)
        self._title.setVisible(bool(content.title))
        self._hint.setVisible(show_hint)
        self.setToolTip("" if show_hint else content.hint)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Keep covering the target."""
        if watched is self._target and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.setGeometry(self._target.rect())
            if self._state != "hidden":
                self.raise_()
        return False

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Refit the content."""
        super().resizeEvent(event)
        self._relayout()

    def showEvent(self, event: QShowEvent) -> None:
        """Refit the content once styles are applied."""
        super().showEvent(event)
        self._relayout()

    def changeEvent(self, event: QEvent) -> None:
        """Refit the content when the style or font changes."""
        super().changeEvent(event)
        if event.type() in (QEvent.Type.StyleChange, QEvent.Type.FontChange) and hasattr(self, "_button_row"):
            self._relayout()

    def sizeHint(self) -> QSize:
        """Preferred size."""
        return QSize(360, 240)

    def minimumSizeHint(self) -> QSize:
        """Smallest size that stays readable."""
        return QSize(160, 100)
