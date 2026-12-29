"""Various helpers to make making of UI elements easier."""

from __future__ import annotations

import typing as ty
import warnings
from contextlib import contextmanager, suppress
from enum import Enum, EnumMeta
from functools import partial
from numbers import Integral, Real
from pathlib import Path

import numpy as np
import qtawesome as qta
import qtpy.QtWidgets as Qw
from koyo.decorators import renamed_parameter
from koyo.system import IS_MAC, IS_WIN
from koyo.typing import PathLike
from loguru import logger
from qtpy.QtCore import (
    QEasingCurve,
    QObject,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRegularExpression,
    QSize,
    Qt,
    QTimer,
    QUrl,
    Signal,
)
from qtpy.QtGui import (
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QGuiApplication,
    QIcon,
    QImage,
    QMovie,
    QPixmap,
    QRegularExpressionValidator,
    QValidator,
)
from superqt import QElidingLabel, QEnumComboBox, QLabeledDoubleSlider, QLabeledSlider

from qtextra.typing import Callback, Connectable, GifOption, IconType, Orientation, QtaSizePreset

if ty.TYPE_CHECKING:
    from qtextra.utils.presets import PresetStore
    from qtextra.utils.recent import RecentPaths
    from qtextra.utils.table_config import TableConfig
    from qtextra.widgets.qt_action import QtQtaAction
    from qtextra.widgets.qt_button import QtActivePushButton, QtPushButton, QtRichTextButton
    from qtextra.widgets.qt_button_clipboard import QtCopyToClipboardButton
    from qtextra.widgets.qt_button_color import QtColorSwatch
    from qtextra.widgets.qt_button_icon import (
        QtImagePushButton,
        QtLabelledToolbarPushButton,
        QtLockButton,
        QtThemeGalleryButton,
        QtToolbarPushButton,
    )
    from qtextra.widgets.qt_button_progress import QtActiveProgressBarButton
    from qtextra.widgets.qt_button_tool import QtToolButton
    from qtextra.widgets.qt_collapsible import QtCheckCollapsible
    from qtextra.widgets.qt_combobox_search import QtSearchableComboBox
    from qtextra.widgets.qt_combobox_theme import QtThemeComboBox
    from qtextra.widgets.qt_empty_state import QtEmptyState
    from qtextra.widgets.qt_filter_builder import QtFilterBuilder
    from qtextra.widgets.qt_input_popup import QtInputPopup
    from qtextra.widgets.qt_label_click import QtClickableLabel, QtClickLabel
    from qtextra.widgets.qt_label_elide import QtElidingLabel
    from qtextra.widgets.qt_label_icon import QtIconLabel, QtQtaLabel, QtQtaTooltipLabel
    from qtextra.widgets.qt_label_scroll import QtScrollableLabel
    from qtextra.widgets.qt_layout_flow import QtFlowLayout
    from qtextra.widgets.qt_list_toolbar import QtListToolbar
    from qtextra.widgets.qt_list_widget import QtListScrollWidget, QtListWidget
    from qtextra.widgets.qt_notification_badge import BadgeMode, BadgeSize, BadgeState, QtNotificationBadge
    from qtextra.widgets.qt_overlay import QtOverlayDismissMessage
    from qtextra.widgets.qt_path_edit import PathMode, QtPathEdit
    from qtextra.widgets.qt_playback_bar import Labels, QtPlaybackBar
    from qtextra.widgets.qt_preset_bar import PresetMode, QtPresetBar
    from qtextra.widgets.qt_progress_eta import QtLabeledProgressBar
    from qtextra.widgets.qt_range_edit import QtRangeEdit
    from qtextra.widgets.qt_recent_list import QtRecentList
    from qtextra.widgets.qt_review_bar import QtReviewBar, ReviewItem, ReviewLabel
    from qtextra.widgets.qt_run_bar import QtRunBar
    from qtextra.widgets.qt_select_multi import QtMultiIconSelect, QtMultiSelect
    from qtextra.widgets.qt_separator import QtHorzLine, QtHorzLineWithText, QtVertLine
    from qtextra.widgets.qt_shortcut_sheet import ShortcutSheetController
    from qtextra.widgets.qt_splitter import QtTextSplitter
    from qtextra.widgets.qt_theme_gallery import QtThemeGallery
    from qtextra.widgets.qt_theme_swatch_card import QtThemeSwatchCard
    from qtextra.widgets.qt_toggle_group import QtToggleGroup
    from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit, Reference, ToleranceUnit


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------


def make_form_layout(
    *widgets: tuple,
    stretch_after: bool = False,
    margin: int | tuple[int, int, int, int] | None = None,
    parent: Qw.QWidget | None = None,
    spacing: int | None = None,
    label_alignment: Qt.AlignmentFlag | None = None,
) -> Qw.QFormLayout:
    """Make form layout."""
    layout = Qw.QFormLayout(parent)
    style_form_layout(layout)
    layout.setFieldGrowthPolicy(Qw.QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
    layout.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
    layout.setFormAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
    layout.setRowWrapPolicy(Qw.QFormLayout.RowWrapPolicy.DontWrapRows)
    if margin is not None:
        if isinstance(margin, int):
            margin = (margin, margin, margin, margin)
        layout.setContentsMargins(*margin)
    for widget_ in widgets:
        layout.addRow(*widget_)
    if stretch_after:
        layout.addRow(make_spacer_widget())
    if spacing is not None:
        layout.setSpacing(spacing)
    if label_alignment is not None:
        layout.setLabelAlignment(label_alignment)
    return layout


def find_row_for_widget(layout: Qw.QFormLayout, widget: Qw.QWidget) -> int | None:
    """Find row for widget in form layout."""
    for row in range(layout.rowCount()):
        item = layout.itemAt(row, Qw.QFormLayout.ItemRole.FieldRole)
        if item == widget:
            return row
        if item and item.widget() == widget:
            return row
        item = layout.itemAt(row, Qw.QFormLayout.ItemRole.LabelRole)
        if item and item.widget() == widget:
            return row
    return None


def find_row_for_label_in_form_layout(layout: Qw.QFormLayout, label: str) -> int | None:
    """Find index at which label is located in form layout."""
    for row in range(layout.rowCount()):
        item = layout.itemAt(row, Qw.QFormLayout.ItemRole.LabelRole)
        if item and item.widget().text() == label:
            return row
    return None


def remove_widget_in_form_layout(layout: Qw.QFormLayout, label: str):
    """Replace widget in form layout."""
    row = find_row_for_label_in_form_layout(layout, label)
    if row is not None:
        label_item = layout.itemAt(row, Qw.QFormLayout.ItemRole.LabelRole)
        label_widget = label_item.widget()  # type: ignore[union-attr]
        field_item = layout.itemAt(row, Qw.QFormLayout.ItemRole.FieldRole)
        field_widget = field_item.widget()  # type: ignore[union-attr]
        if field_widget is None:
            field_widget = field_item.layout()
        layout.removeItem(label_item)
        layout.removeItem(field_item)
        layout.removeRow(row)
        return row, label_widget, field_widget
    return None, None, None


def insert_widget_in_form_layout(
    layout: Qw.QFormLayout,
    row: int,
    label: Qw.QWidget,
    widget_or_layout: ty.Union[Qw.QWidget, Qw.QLayout],
) -> None:
    """Insert widget in form layout."""
    layout.insertRow(row, label, widget_or_layout)


def remove_from_layout(layout: Qw.QVBoxLayout | Qw.QHBoxLayout, index: int) -> None:
    """Remove a row (widget or sub-layout) at the given index from a QVBoxLayout."""
    item = layout.itemAt(index)
    if item is None:
        return

    # an item is a widget
    if item.widget() is not None:
        item.widget().deleteLater()
    # an item is a sub-layout — delete all its children first
    elif item.layout() is not None:
        sub = item.layout()
        while sub.count():
            child = sub.takeAt(0)
            if child.widget():
                child.widget().deleteLater()
    layout.removeItem(item)


def update_label_in_layout(layout: Qw.QVBoxLayout, index: int, label: str) -> None:
    """Update label in QVBoxLayout."""
    item = layout.itemAt(index)
    if item and item.widget() and isinstance(item.widget(), Qw.QLabel):
        item.widget().setText(label)
    elif item and item.layout():
        update_label_in_layout(item.layout(), 0, label)


def make_hbox_layout(
    widget: Qw.QWidget | None = None,
    spacing: int = 0,
    content_margins: tuple[int, int, int, int] | None = None,
) -> Qw.QHBoxLayout:
    """Make a horizontal box layout."""
    warnings.warn("`make_hbox_layout` is deprecated, use `make_h_layout` instead.", DeprecationWarning, stacklevel=2)
    return make_h_layout(spacing=spacing, margin=content_margins, parent=widget)


def make_h_layout(
    *widgets: ty.Union[Qw.QWidget, Qw.QSpacerItem, Qw.QLayout],
    stretch_id: int | tuple[int, ...] | None = None,
    stretch_ratio: int | tuple[int, ...] = 1,
    spacing: int | None = None,
    margin: int | tuple[int, int, int, int] | None = None,
    alignment: Qt.AlignmentFlag | None = None,
    widget_alignment: Qt.AlignmentFlag | dict[int, Qt.AlignmentFlag] | None = None,
    stretch_before: bool = False,
    stretch_after: bool = False,
    parent: Qw.QWidget | None = None,
) -> Qw.QHBoxLayout:
    """Make horizontal layout."""
    layout = Qw.QHBoxLayout(parent)
    if spacing is not None:
        layout.setSpacing(spacing)
    if margin is not None:
        if isinstance(margin, int):
            margin = (margin, margin, margin, margin)
        layout.setContentsMargins(*margin)
    return _set_in_layout(
        *widgets,
        layout=layout,
        stretch_id=stretch_id,
        stretch_ratio=stretch_ratio,
        alignment=alignment,
        widget_alignment=widget_alignment,
        stretch_before=stretch_before,
        stretch_after=stretch_after,
    )


def make_vbox_layout(
    widget: Qw.QWidget | None = None,
    spacing: int = 0,
    content_margins: tuple[int, int, int, int] | None = None,
) -> Qw.QVBoxLayout:
    """Make a vertical box layout."""
    warnings.warn("`make_vbox_layout` is deprecated, use `make_v_layout` instead.", DeprecationWarning, stacklevel=2)
    return make_v_layout(spacing=spacing, margin=content_margins, parent=widget)


def make_v_layout(
    *widgets: ty.Union[Qw.QWidget, Qw.QSpacerItem, Qw.QLayout],
    stretch_id: int | tuple[int, ...] | None = None,
    stretch_ratio: int | tuple[int, ...] = 1,
    spacing: int | None = None,
    margin: int | tuple[int, int, int, int] | None = None,
    alignment: Qt.AlignmentFlag | None = None,
    stretch_before: bool = False,
    stretch_after: bool = False,
    widget_alignment: Qt.AlignmentFlag | dict[int, Qt.AlignmentFlag] | None = None,
    parent: Qw.QWidget | None = None,
) -> Qw.QVBoxLayout:
    """Make vertical layout."""
    layout = Qw.QVBoxLayout(parent)
    if spacing is not None:
        layout.setSpacing(spacing)
    if margin is not None:
        if isinstance(margin, int):
            margin = (margin, margin, margin, margin)
        layout.setContentsMargins(*margin)
    return _set_in_layout(
        *widgets,
        layout=layout,
        stretch_id=stretch_id,
        stretch_ratio=stretch_ratio,
        alignment=alignment,
        stretch_before=stretch_before,
        stretch_after=stretch_after,
        widget_alignment=widget_alignment,
    )


def make_grid_layout(
    spacing: int | None = None,
    margin: int | tuple[int, int, int, int] | None = None,
    parent: Qw.QWidget | None = None,
    column_to_stretch: int | dict[int, int] | None = None,
) -> Qw.QGridLayout:
    """Make grid layout."""
    layout = Qw.QGridLayout(parent)
    if spacing is not None:
        layout.setSpacing(spacing)
    if margin is not None:
        if isinstance(margin, int):
            margin = (margin, margin, margin, margin)
        layout.setContentsMargins(*margin)
    if column_to_stretch is not None:
        if isinstance(column_to_stretch, int):
            column_to_stretch = {column_to_stretch: 1}
        for column, stretch in column_to_stretch.items():
            layout.setColumnStretch(column, stretch)
    return layout


def make_flow_layout(
    *widgets: ty.Union[Qw.QWidget, Qw.QSpacerItem, Qw.QLayout],
    stretch_id: int | tuple[int, ...] | None = None,
    spacing: int | None = None,
    margin: int | tuple[int, int, int, int] | None = None,
    alignment: Qt.AlignmentFlag | None = None,
    stretch_before: bool = False,
    stretch_after: bool = False,
    parent: Qw.QWidget | None = None,
    vertical_spacing: int | None = None,
    horizontal_spacing: int | None = None,
) -> Qw.QHBoxLayout:
    """Make horizontal layout."""
    from qtextra.widgets.qt_layout_flow import QtFlowLayout

    layout = QtFlowLayout(parent, spacing=0, margin=margin)
    if vertical_spacing is not None:
        layout.setVerticalSpacing(vertical_spacing)
    if horizontal_spacing is not None:
        layout.setHorizontalSpacing(horizontal_spacing)
    return _set_in_layout(
        *widgets,
        layout=layout,
        stretch_id=stretch_id,
        alignment=alignment,
        stretch_before=stretch_before,
        stretch_after=stretch_after,
    )


def make_animated_flow_layout(
    *widgets: ty.Union[Qw.QWidget, Qw.QSpacerItem, Qw.QLayout],
    stretch_id: int | tuple[int, ...] | None = None,
    spacing: int | None = None,
    margin: int | tuple[int, int, int, int] | None = None,
    alignment: Qt.AlignmentFlag | None = None,
    stretch_before: bool = False,
    stretch_after: bool = False,
    parent: Qw.QWidget | None = None,
    use_animation: bool = False,
) -> Qw.QHBoxLayout:
    """Make horizontal layout."""
    from qtextra.widgets.qt_layout_flow import QtAnimatedFlowLayout

    layout = QtAnimatedFlowLayout(parent, use_animation=use_animation, tight=True)
    if spacing is not None:
        layout.setSpacing(spacing)
    if margin is not None:
        if isinstance(margin, int):
            margin = (margin, margin, margin, margin)
        layout.setContentsMargins(*margin)
    return _set_in_layout(
        *widgets,
        layout=layout,
        stretch_id=stretch_id,
        alignment=alignment,
        stretch_before=stretch_before,
        stretch_after=stretch_after,
    )


def _set_in_layout(
    *widgets: ty.Union[Qw.QWidget, Qw.QSpacerItem, Qw.QLayout],
    layout: Qw.QVBoxLayout | Qw.QHBoxLayout,
    stretch_id: int | tuple[int, ...],
    stretch_ratio: int | tuple[int, ...] = 1,
    alignment: Qt.AlignmentFlag | None = None,
    stretch_before: bool = False,
    stretch_after: bool = False,
    widget_alignment: Qt.AlignmentFlag | dict[int, Qt.AlignmentFlag] | None = None,
) -> Qw.QVBoxLayout | Qw.QHBoxLayout:
    if stretch_before:
        layout.addStretch(True)
    for i, widget in enumerate(widgets):
        if isinstance(widget, Qw.QLayout):
            layout.addLayout(widget)
        elif isinstance(widget, Qw.QSpacerItem):
            layout.addSpacerItem(widget)
        elif isinstance(widget, Qw.QWidget):
            if widget_alignment:
                widget_alignment_ = (
                    widget_alignment.get(i, None) if isinstance(widget_alignment, dict) else widget_alignment
                )
                if widget_alignment_:
                    layout.addWidget(widget, alignment=widget_alignment_)
                else:
                    layout.addWidget(widget)
            else:
                layout.addWidget(widget)
        else:
            raise TypeError(
                f"Unsupported item at index {i} for {type(layout).__name__}: "
                f"{type(widget).__name__}. Expected QWidget, QSpacerItem, or QLayout.",
            )
    if stretch_id is not None:
        if isinstance(stretch_id, int):
            stretch_id = (stretch_id,)
        if isinstance(stretch_ratio, int):
            stretch_ratio = (stretch_ratio,) * len(stretch_id)
        assert len(stretch_id) == len(stretch_ratio), "Stretch id and ratio must have same length"
        stretch_ratio = list(stretch_ratio)
        for index, st_id in enumerate(stretch_id):
            layout.setStretch(st_id, stretch_ratio[index])
    if alignment:
        layout.setAlignment(alignment)
    if stretch_after:
        layout.addStretch(True)
    return layout


def set_layout_margin(layout: Qw.QLayout, margin: int) -> None:
    """Set layout margin."""
    if hasattr(layout, "setMargin"):
        layout.setMargin(margin)


# Misc functions
def make_shortcut_str(sequence: str) -> str:
    """Make a shortcut string."""
    from qtpy.QtGui import QKeySequence

    return QKeySequence(sequence).toString(QKeySequence.SequenceFormat.NativeText)


def get_key(key: str) -> str:
    """Get keyboard key."""
    from koyo.system import IS_WIN

    key = key.lower()
    if key in ["ctrl", "control"]:
        return "Ctrl" if IS_WIN else "⌘"
    if key == "shift":
        return "Shift" if IS_WIN else "⇧"
    if key == "alt":
        return "Alt" if IS_WIN else "⌥"
    if key == "cmd":
        return "Cmd" if IS_WIN else "⌘"
    return key.capitalize()


def set_from_schema(
    widget: Qw.QWidget,
    schema: dict[str, ty.Any],
    block_signals: bool = True,
    **_kwargs: ty.Any,
) -> None:
    """Set certain values on the model."""
    with qt_signals_blocked(widget, block_signals=block_signals):
        if "description" in schema:
            widget.setToolTip(schema["description"])


def set_tooltip(widget: Qw.QWidget, tooltip: str):
    """Set tooltip on specified widget."""
    widget.setToolTip(tooltip)


def set_properties(widget: Qw.QWidget, properties: dict[str, ty.Any] | None) -> None:
    """Set properties on widget."""
    if properties:
        for key, value in properties.items():
            widget.setProperty(key, value)
        polish_widget(widget)


def set_font(widget: Qw.QWidget, font_size: int = 7, font_weight: int = 50, bold: bool = False):
    """Set font on a widget."""
    font = QFont()
    font.setPointSize(font_size if IS_WIN else font_size + 2)
    font.setWeight(QFont.Weight(font_weight))
    font.setBold(bold)
    widget.setFont(font)


def set_bold(widget: Qw.QWidget, bold: bool = True) -> Qw.QWidget:
    """Set text on widget as bold."""
    font = widget.font()
    font.setBold(bold)
    widget.setFont(font)
    return widget


def update_widget_style(widget: Qw.QWidget, object_name: str):
    """Update widget style by forcing its re-polish."""
    widget.setObjectName(object_name)
    widget.style().polish(widget)


def update_widgets_style(*widget: Qw.QWidget, object_name: str):
    """Update widget style by forcing its re-polish."""
    for widget_ in widget:
        widget_.setObjectName(object_name)
        widget_.style().polish(widget_)


def update_property(widget: Qw.QWidget, prop: str, value: ty.Any) -> None:
    """Update properties of widget to update style."""
    widget.setProperty(prop, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def polish_widget(*widget: Qw.QWidget):
    """Update widget style."""
    for widget_ in widget:
        widget_.style().unpolish(widget_)
        widget_.style().polish(widget_)


def get_font(font_size: int, font_weight: int = QFont.Weight.Normal) -> QFont:
    """Get font."""
    font = QFont(QFont().defaultFamily())
    font.setWeight(font_weight)
    font.setPointSize(font_size if IS_WIN else font_size + 2)
    return font


def set_sizer_policy(
    widget: Qw.QWidget,
    min_size: QSize | tuple[int, int] | None = None,
    max_size: QSize | tuple[int, int] | None = None,
    h_stretch: bool = False,
    v_stretch: bool = False,
) -> None:
    """Set the size policy and optional min/max size of a widget."""
    size_policy = Qw.QSizePolicy(Qw.QSizePolicy.Policy.Minimum, Qw.QSizePolicy.Policy.Preferred)
    size_policy.setHorizontalStretch(h_stretch)
    size_policy.setVerticalStretch(v_stretch)
    size_policy.setHeightForWidth(widget.sizePolicy().hasHeightForWidth())
    widget.setSizePolicy(size_policy)
    if min_size is not None:
        widget.setMinimumSize(QSize(*min_size) if isinstance(min_size, tuple) else min_size)
    if max_size is not None:
        widget.setMaximumSize(QSize(*max_size) if isinstance(max_size, tuple) else max_size)


def set_expanding_sizer_policy(
    widget: Qw.QWidget,
    horz: bool = False,
    vert: bool = False,
    expanding: Qw.QSizePolicy.Policy = Qw.QSizePolicy.Policy.MinimumExpanding,
    not_expanding: Qw.QSizePolicy.Policy = Qw.QSizePolicy.Policy.Preferred,
    h_stretch: bool = False,
    v_stretch: bool = False,
):
    """Set expanding policy."""
    size_policy = Qw.QSizePolicy(not_expanding if not horz else expanding, not_expanding if not vert else expanding)
    widget.setSizePolicy(size_policy)
    size_policy.setHorizontalStretch(h_stretch)
    size_policy.setVerticalStretch(v_stretch)


def set_retain_hidden_size_policy(widget: Qw.QWidget) -> None:
    """Set hidden policy."""
    policy = widget.sizePolicy()
    policy.setRetainSizeWhenHidden(True)
    widget.setSizePolicy(policy)


def set_menu_on_bitmap_btn(widget: Qw.QPushButton, menu: Qw.QMenu) -> None:
    """Set menu on bitmap button."""
    widget.setMenu(menu)
    if IS_MAC:
        widget.setMinimumSize(QSize(55, 32))
    else:
        widget.setStyleSheet("QPushButton::menu-indicator { image: none; width : 0px; left:}")


def _validate_func(func: ty.Union[ty.Callable, ty.Sequence[ty.Callable]]) -> ty.Sequence[ty.Callable]:
    if callable(func):
        func = [func]
    return [func for func in func if callable(func)]


def hyper(link: Path | str, value: str | Path | None = None, prefix: str = "goto") -> str:
    """Parse into a hyperlink."""
    if value is None:
        value = link
    if isinstance(link, Path):
        return f"<a href='{link.resolve().as_uri()}'>{value}</a>"
    if prefix:
        return f"<a href='{prefix}:{link}'>{value}</a>"
    return f"<a href='{link}'>{value}</a>"


def set_regex_validator(widget: Qw.QWidget, pattern: str) -> None:
    """Set regex validator on widget."""
    if not hasattr(widget, "setValidator"):
        return
    widget.setValidator(QRegularExpressionValidator(QRegularExpression(pattern)))


def is_valid(widget: Qw.QWidget) -> bool:
    """Is valid."""
    if widget is None:
        return False
    try:
        if hasattr(widget, "x"):
            widget.x()
        else:
            repr(widget)
    except RuntimeError:
        return False
    return True


def clear_if_invalid(widget: Qw.QWidget) -> Qw.QWidget | None:
    """Clear widget if invalid."""
    if not is_valid(widget):
        return None
    return widget


def close_widget(widget: Qw.QWidget):
    """Close widget."""
    if widget is not None:
        with suppress(Exception):
            widget.close()
        with suppress(Exception):
            widget.setParent(None)
        with suppress(Exception):
            widget.deleteLater()


# ---------------------------------------------------------------------------
# Timer
# ---------------------------------------------------------------------------


def call_later(parent: Qw.QWidget | None, func: ty.Callable, delay: int) -> None:
    """Call a function once, after a delay, unless the parent is destroyed first.

    Parameters
    ----------
    parent : QWidget | None
        Owner of the call. The call is dropped when the parent is destroyed before the delay elapses, so the function
        never runs against a deleted widget. With ``None`` the call always runs.
    func : Callable
        Function to call.
    delay : int
        Delay in milliseconds.
    """
    if parent is None:
        QTimer.singleShot(int(delay), func)
        return
    timer = QTimer(parent)
    timer.setSingleShot(True)
    timer.timeout.connect(func)
    timer.timeout.connect(timer.deleteLater)
    timer.start(int(delay))


run_delayed = call_later


def make_periodic_timer(parent: Qw.QWidget, func: ty.Callable, delay: int, start: bool = True) -> QTimer:
    """Create periodic timer."""
    timer = QTimer(parent)
    timer.timeout.connect(func)
    timer.setInterval(delay)
    if start:
        timer.start()
    return timer


# ---------------------------------------------------------------------------
# QProcess
# ---------------------------------------------------------------------------


def run_process(
    program: str,
    arguments: list[str],
    detached: bool = True,
    func_stdout: ty.Callable | None = None,
    func_error: ty.Callable | None = None,
    **kwargs: ty.Any,
) -> None:
    """Execute the process."""
    from qtpy.QtCore import QProcess

    stdout_func = kwargs.pop("stdout_func", None)
    if stdout_func:
        warnings.warn("`stdout_func` is deprecated, use `func_stdout` instead.", DeprecationWarning, stacklevel=2)
        func_stdout = stdout_func
    error_func = kwargs.pop("error_func", None)
    if error_func:
        warnings.warn("`error_func` is deprecated, use `func_error` instead.", DeprecationWarning, stacklevel=2)
        func_error = error_func

    process = QProcess()
    process.setProgram(program)
    if IS_WIN and hasattr(process, "setNativeArguments"):
        process.setNativeArguments(" ".join(arguments))
    else:
        process.setArguments(arguments)
    if detached:
        if func_stdout:

            def _forward_stdout() -> None:
                func_stdout(process.readAllStandardOutput().data().decode())

            process.readyReadStandardOutput.connect(_forward_stdout)
        if func_error:

            def _forward_stderr() -> None:
                func_error(process.readAllStandardError().data().decode())

            process.readyReadStandardError.connect(_forward_stderr)
            [process.errorOccurred.connect(func_error_) for func_error_ in _validate_func(func_error)]
        process.startDetached()
    else:
        process.start()


def get_orientation(orientation: Orientation | Qt.Orientation) -> Qt.Orientation:
    """Get Qt orientation."""
    if isinstance(orientation, str):
        orientation = Qt.Orientation.Horizontal if orientation.lower() == "horizontal" else Qt.Orientation.Vertical
    return orientation


# ---------------------------------------------------------------------------
# ComboBox
# ---------------------------------------------------------------------------


def combobox_setter(
    widget: Qw.QComboBox,
    clear: bool = True,
    items: ty.Sequence[str] | None = None,
    find_item: str | None = None,
    set_item: str | None = None,
) -> None:
    """Combobox setter that blocks any signals."""
    with qt_signals_blocked(widget):
        if clear:
            widget.clear()
        if items:
            widget.addItems(items)

        if not items and set_item:
            set_item = None
        if find_item:
            v = widget.findText(find_item)
            if v == -1:
                widget.insertItem(0, find_item)
        if set_item:
            widget.setCurrentText(set_item)


def get_combobox_data_name_map(combobox: Qw.QComboBox) -> dict[ty.Any, str]:
    """Return mapping of data to name for combobox."""
    return {combobox.itemData(index): combobox.itemText(index) for index in range(combobox.count())}


def check_if_combobox_needs_update(combobox: Qw.QComboBox, new_data: dict[ty.Any, str]) -> bool:
    """Check whether model data is equivalent to new data."""
    existing_data = get_combobox_data_name_map(combobox)
    return new_data != existing_data


def increment_combobox(
    combobox: Qw.QComboBox,
    direction: int,
    reset_signal: Signal | None = None,
    skip: list[int] | None = None,
    skipped: bool = False,
) -> int:
    """Increment combobox."""
    idx = combobox.currentIndex()
    count = combobox.count()
    idx += direction
    if direction == 0 and hasattr(reset_signal, "emit"):
        reset_signal.emit()
    if idx >= count:
        idx = 0
    if idx < 0:
        idx = count - 1
    if skip is not None and idx in skip and not skipped:
        with qt_signals_blocked(combobox):
            combobox.setCurrentIndex(idx)
        increment_combobox(combobox, direction, reset_signal, skip, skipped=len(skip) > count)
    else:
        combobox.setCurrentIndex(idx)
    return combobox.currentIndex()


def get_options_from_combobox(widget: Qw.QComboBox) -> list[str]:
    """Return list of options from combobox."""
    return [widget.itemText(index) for index in range(widget.count())]


def set_combobox_data(
    widget: Qw.QComboBox,
    data: ty.Union[dict, ty.OrderedDict, Enum],
    current_item: str | None = None,
    block_signals: bool = True,
    clear: bool = True,
    inverse: bool = False,
):
    """Set data/value on combobox."""
    if not isinstance(data, (dict, ty.OrderedDict)):
        data = {m: m.value for m in data}

    with qt_signals_blocked(widget, block_signals=block_signals):
        if clear:
            widget.clear()
        for index, (item, text) in enumerate(data.items()):
            if inverse:
                item, text = text, item
            if not isinstance(text, (type(None), str)):
                text = item.value
            widget.addItem(text, item)

            if current_item is not None and (current_item in (item, text)):
                widget.setCurrentIndex(index)


def set_combobox_text_data(
    widget: Qw.QComboBox,
    data: ty.Union[list[str], dict[str, ty.Any]],
    current_item: str | None = None,
    clear: bool = False,
):
    """Set data/value on combobox."""
    if clear:
        widget.clear()
    if isinstance(data, ty.List):
        data = {m: m for m in data}
    for index, (text, item) in enumerate(data.items()):
        widget.addItem(str(text), item)
        if current_item is not None and (current_item in (item, text)):
            widget.setCurrentIndex(index)
    # set_index = widget.findText(current_item)
    # if set_index is None:
    #     set_index = widget.findData(current_item)
    # if set_index is not None:
    #     widget.setCurrentIndex(set_index)


def update_combo_or_multi(
    combos: list[Qw.QComboBox | QtMultiSelect],
    options: list[str] | dict[str, str | ty.Any],
    options_with_none: list[str] | dict[str, str | ty.Any] | None = None,
    clear: bool = False,
) -> None:
    """Update combo or multi."""
    from qtextra.widgets.qt_select_multi import QtMultiSelect

    for combo_or_multi in combos:
        with qt_signals_blocked(combo_or_multi):
            if isinstance(combo_or_multi, QtMultiSelect):
                current = combo_or_multi.get_checked()
                if clear:
                    combo_or_multi.clear()
                combo_or_multi.set_options(options, current)
            else:
                current = combo_or_multi.currentText()
                if current not in options and "None" in current:
                    current = "None"
                if clear:
                    combo_or_multi.clear()
                set_combobox_text_data(combo_or_multi, options_with_none or options, current)


def set_combobox_current_index(widget: Qw.QComboBox, current_data: ty.Any) -> None:
    """Set current index on combobox."""
    for index in range(widget.count()):
        if widget.itemData(index) == current_data:
            widget.setCurrentIndex(index)
            break


# ---------------------------------------------------------------------------
# List
# ---------------------------------------------------------------------------


def set_checkable_items(
    widget: Qw.QListWidget,
    items: ty.Iterable[str | tuple[str, ty.Any]],
    *,
    checked: bool = True,
    keep_state: bool = False,
) -> None:
    """Replace the contents of a list with checkable items.

    Parameters
    ----------
    widget : QListWidget
        List to fill.
    items : Iterable
        Text of each item, or tuple of text and user data.
    checked : bool
        Check state of the items.
    keep_state : bool
        Items that were already in the list keep their check state, so `checked` only applies to new ones. Items are
        matched by user data (which must be hashable), or by text if they have none.
    """
    states: dict[ty.Any, bool] = {}
    if keep_state:
        for index in range(widget.count()):
            item = widget.item(index)
            data = item.data(Qt.ItemDataRole.UserRole)
            states[item.text() if data is None else data] = item.checkState() == Qt.CheckState.Checked

    widget.clear()
    for entry in items:
        text, data = (entry, None) if isinstance(entry, str) else entry
        item = Qw.QListWidgetItem(text)
        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        if data is not None:
            item.setData(Qt.ItemDataRole.UserRole, data)
        is_checked = states.get(text if data is None else data, checked)
        item.setCheckState(Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked)
        widget.addItem(item)


def get_checked_items(widget: Qw.QListWidget, *, data: bool = False) -> list[ty.Any]:
    """Return the text (or the user data if `data` is True) of all checked items, in list order."""
    items = [widget.item(index) for index in range(widget.count())]
    return [
        item.data(Qt.ItemDataRole.UserRole) if data else item.text()
        for item in items
        if item.checkState() == Qt.CheckState.Checked
    ]


def set_items_checked(widget: Qw.QListWidget, checked: bool | ty.Collection[ty.Any], *, data: bool = False) -> None:
    """Check all items (True), none (False), or only those whose text is in a collection.

    If `data` is True, the collection is compared with the user data of the items instead of their text. `itemChanged`
    is emitted for every item that changes, use `qt_signals_blocked` to prevent it.
    """
    for index in range(widget.count()):
        item = widget.item(index)
        if isinstance(checked, bool):
            is_checked = checked
        else:
            is_checked = (item.data(Qt.ItemDataRole.UserRole) if data else item.text()) in checked
        item.setCheckState(Qt.CheckState.Checked if is_checked else Qt.CheckState.Unchecked)


# ---------------------------------------------------------------------------
# Table
# ---------------------------------------------------------------------------


def make_table(
    parent: Qw.QWidget,
    table_config: TableConfig,
    elide: Qt.TextElideMode = Qt.TextElideMode.ElideNone,
) -> Qw.QTableWidget:
    """Make table."""
    # get columns
    column_names = table_config.to_columns()
    # crete table
    table = Qw.QTableWidget(parent)
    table.setColumnCount(len(column_names))
    table.setHorizontalHeaderLabels(column_names)
    table.setCornerButtonEnabled(False)
    table.setTextElideMode(elide)

    # set column width
    header = table.horizontalHeader()
    for column_index, column in table_config.column_iter():
        header.setSectionResizeMode(column_index, get_table_stretch(column["sizing"]))
        if column["hidden"]:
            header.setSectionHidden(column_index, column["hidden"])
    return table


def clear_table(table: Qw.QTableWidget) -> None:
    """Clear table."""
    while table.rowCount() > 0:
        table.removeRow(0)


def get_table_stretch(sizing: str) -> Qw.QHeaderView.ResizeMode:
    """Get table stretch."""
    if sizing == "stretch":
        return Qw.QHeaderView.ResizeMode.Stretch
    if sizing == "fixed":
        return Qw.QHeaderView.ResizeMode.Fixed
    if sizing == "contents":
        return Qw.QHeaderView.ResizeMode.ResizeToContents
    return Qw.QHeaderView.ResizeMode.Interactive


def find_in_table(table: Qw.QTableWidget, column: int, text: str) -> int | None:
    """Find text in table."""
    for row in range(table.rowCount()):
        item = table.item(row, column)
        if item is not None and item.text() == text:
            return row
    return None


def select_columns(parent: Qw.QWidget | None, table: Qw.QTableWidget, table_config: TableConfig) -> None:
    """Select which columns in the table should be shown/hidden."""
    from qtextra.widgets.qt_list_select import QtListSelectPopup

    def _update_visible_columns() -> None:
        for name in popup.selection_list.get_unchecked():
            update_table_column(table, table_config, name, True)
        for name in popup.selection_list.get_checked():
            update_table_column(table, table_config, name, False)

    columns = table_config.get_selected_columns()
    hidden = [table.isColumnHidden(col_id) for col_id in columns]

    popup = QtListSelectPopup(
        parent,
        text="Select columns that should be visible in the table.",
        hint="Click outside the popup to close the window.",
    )
    for i, index in enumerate(columns):
        column = table_config.get_column(index)
        popup.selection_list.add_item(column["name"], check=not hidden[i])
    popup.selection_list.evt_selection_changed.connect(_update_visible_columns)
    popup.setMinimumHeight(min(400, len(columns) * 25))
    popup.show()


def update_table_column(table: Qw.QTableWidget, table_config: TableConfig, name: str, check: bool) -> None:
    """Update table column visibility."""
    column = table_config.get_column(name)
    if column:
        index = table_config.find_col_id(column["tag"])
        column["hidden"] = check
        table.setColumnHidden(index, check)


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------


def make_color_icon(color_name: str, size: int = 12) -> QIcon:
    """Make color icon."""
    pixmap = QPixmap(size, size)
    pixmap.fill(QColor(color_name))
    return QIcon(pixmap)


def make_label(
    parent: Qw.QWidget | None,
    text: str = "",
    enable_url: bool = False,
    alignment: Qt.AlignmentFlag | None = None,
    wrap: bool = False,
    object_name: str = "",
    bold: bool = False,
    font_size: int | None = None,
    tooltip: str | None = None,
    selectable: bool = False,
    visible: bool = True,
    hide: bool = False,
    disabled: bool = False,
    func_activated: Callback | None = None,
    func_clicked: Callback | None = None,
    elide_mode: Qt.TextElideMode = Qt.TextElideMode.ElideNone,
    text_format: Qt.TextFormat = Qt.TextFormat.AutoText,
    vertical: bool = False,
    min_width: int = 0,
    **kwargs: ty.Any,
) -> QtClickLabel:
    """Make QLabel element."""
    from qtextra.widgets.qt_label_click import QtClickLabel
    from qtextra.widgets.qt_label_vertical import QtVerticalLabel

    tooltip = kwargs.get("description", tooltip)
    text = kwargs.get("default", text)

    if vertical:
        widget = QtVerticalLabel(parent)
        func_clicked = None
    else:
        widget = QtClickLabel(parent)

    activated_func = kwargs.pop("activated_func", None)
    if activated_func:
        warnings.warn("`activated_func` is deprecated, use `func_activated` instead.", DeprecationWarning, stacklevel=2)
        func_activated = activated_func
    click_func = kwargs.pop("click_func", None)
    if click_func:
        warnings.warn("`click_func` is deprecated, use `func_clicked` instead.", DeprecationWarning, stacklevel=2)
        func_clicked = click_func

    widget.setText(text)
    widget.setObjectName(object_name)
    widget.setTextFormat(text_format)
    if enable_url:
        widget.setTextFormat(Qt.TextFormat.RichText)
        widget.setTextInteractionFlags(widget.textInteractionFlags() | Qt.TextInteractionFlag.TextBrowserInteraction)
        if not func_activated:
            widget.setOpenExternalLinks(True)
    if alignment is not None:
        widget.setAlignment(alignment)
    if bold:
        set_bold(widget, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    if font_size:
        set_font(widget, font_size=font_size, bold=bold)
    if selectable:
        widget.setTextInteractionFlags(widget.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse)
    if func_activated:
        [widget.linkActivated.connect(func) for func in _validate_func(func_activated)]
    if func_clicked:
        [widget.evt_clicked.connect(func) for func in _validate_func(func_clicked)]
    if disabled:
        widget.setProperty("disabled", True)
    if hasattr(widget, "setElideMode"):
        widget.setElideMode(elide_mode)
    widget.setWordWrap(wrap)
    widget.setVisible(visible)
    if min_width > 0:
        widget.setMinimumWidth(min_width)
    if hide:
        widget.hide()
    return widget


def make_hint_label(
    parent: Qw.QWidget,
    text: str,
    alignment: Qt.AlignmentFlag | None = None,
    wrap: bool = False,
    visible: bool = True,
) -> Qw.QLabel:
    """Make hint label."""
    return make_label(
        parent,
        text,
        alignment=alignment,
        object_name="hint_label",
        enable_url=True,
        wrap=wrap,
        visible=visible,
    )


def make_tip_label(
    parent: Qw.QWidget,
    text: str,
    alignment: Qt.AlignmentFlag | None = Qt.AlignmentFlag.AlignHCenter,
    wrap: bool = True,
    visible: bool = True,
):
    """Make tip label."""
    return make_label(
        parent,
        text,
        alignment=alignment,
        object_name="tip_label",
        enable_url=True,
        wrap=wrap,
        visible=visible,
    )


def make_tooltip_label(
    parent: Qw.QWidget | None,
    icon_name: IconType,
    tooltip: str,
    xxsmall: bool = False,
    xsmall: bool = False,
    small: bool = False,
    normal: bool = False,
    average: bool = False,
    medium: bool = False,
    large: bool = False,
    xlarge: bool = False,
    xxlarge: bool = False,
    size_preset: QtaSizePreset | None = None,
    retain_size: bool = False,
    hide: bool = False,
    disabled: bool = False,
    **kwargs: ty.Any,
):
    """Create Qta icon with immediate tooltip."""
    from qtextra.widgets.qt_label_icon import QtQtaTooltipLabel

    widget = QtQtaTooltipLabel(parent=parent)
    widget.set_qta(icon_name, **kwargs)
    resolved_size_preset = _resolve_qta_size_preset(
        size_preset=size_preset,
        flags=[
            ("xxsmall", xxsmall),
            ("xsmall", xsmall),
            ("small", small),
            ("normal", normal),
            ("average", average),
            ("medium", medium),
            ("large", large),
            ("xlarge", xlarge),
            ("xxlarge", xxlarge),
        ],
        caller_name="make_tooltip_label",
    )
    if resolved_size_preset is not None:
        widget.set_qta_size_preset(resolved_size_preset)
    widget.setToolTip(tooltip)
    if retain_size:
        set_retain_hidden_size_policy(widget)
    if disabled:
        disable_widgets(widget, disabled=disabled)
    if hide:
        widget.hide()
    return widget


def make_warning_label(
    parent: Qw.QWidget | None,
    tooltip: str,
    icon_name: IconType = "warning",
    **kwargs: ty.Any,
) -> QtQtaTooltipLabel:
    """Create Qta icon with immediate tooltip."""
    return make_tooltip_label(parent, icon_name, tooltip, **kwargs)


def make_help_label(
    parent: Qw.QWidget | None,
    tooltip: str,
    icon_name: IconType = "help",
    **kwargs: ty.Any,
) -> QtQtaTooltipLabel:
    """Create Qta icon with immediate tooltip."""
    return make_tooltip_label(parent, icon_name, tooltip, **kwargs)


def make_info_label(
    parent: Qw.QWidget | None,
    tooltip: str,
    icon_name: IconType = "info",
    **kwargs: ty.Any,
) -> QtQtaTooltipLabel:
    """Create Qta icon with immediate tooltip."""
    return make_tooltip_label(parent, icon_name, tooltip, **kwargs)


def make_scrollable_label(
    parent: Qw.QWidget | None,
    text: str = "",
    enable_url: bool = False,
    alignment: Qt.AlignmentFlag | None = None,
    wrap: bool = False,
    object_name: str = "",
    bold: bool = False,
    font_size: int | None = None,
    tooltip: str | None = None,
    selectable: bool = False,
    visible: bool = True,
    func_activated: Callback | None = None,
    **kwargs: ty.Any,
) -> QtScrollableLabel:
    """Make QLabel element."""
    from qtextra.widgets.qt_label_scroll import QtScrollableLabel

    activated_func = kwargs.pop("activated_func", None)
    if activated_func:
        warnings.warn("`activated_func` is deprecated, use `func_activated` instead.", DeprecationWarning, stacklevel=2)
        func_activated = activated_func

    widget = QtScrollableLabel(parent, text=text, wrap=wrap)
    widget.setObjectName(object_name)
    widget.label.setObjectName(object_name)
    if enable_url:
        widget.label.setTextFormat(Qt.TextFormat.RichText)
        widget.label.setTextInteractionFlags(
            widget.label.textInteractionFlags() | Qt.TextInteractionFlag.TextBrowserInteraction,
        )
        widget.label.setOpenExternalLinks(True)
    if alignment is not None:
        widget.label.setAlignment(alignment)
    if bold:
        set_bold(widget.label, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    if font_size:
        set_font(widget.label, font_size=font_size, bold=bold)
    if selectable:
        widget.label.setTextInteractionFlags(
            widget.label.textInteractionFlags() | Qt.TextInteractionFlag.TextSelectableByMouse,
        )
    if func_activated:
        [widget.label.linkActivated.connect(func) for func in _validate_func(func_activated)]
    widget.setVisible(visible)
    return widget


def make_click_label(
    parent: Qw.QWidget | None,
    text: str = "",
    func: Callback | None = None,
    bold: bool = False,
    elide: Qt.TextElideMode = Qt.TextElideMode.ElideNone,
    alignment: Qt.AlignmentFlag | None = None,
    tooltip: str = "",
) -> QtClickableLabel:
    """Make clickable label."""
    from qtextra.widgets.qt_label_click import QtClickableLabel

    widget = QtClickableLabel(text, parent)
    widget.setElideMode(elide)
    if bold:
        set_bold(widget, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    if alignment is not None:
        widget.setAlignment(alignment)
    if func:
        [widget.evt_clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def _resolve_qta_size_preset(
    *,
    size_preset: QtaSizePreset | None,
    flags: list[tuple[str, bool]],
    caller_name: str,
) -> QtaSizePreset | None:
    """Resolve deprecated boolean qta size flags to a single preset."""
    selected = [name for name, enabled in flags if enabled]
    if size_preset is not None:
        if selected:
            warnings.warn(
                f"Legacy qta size flags in `{caller_name}` are deprecated and ignored when `size_preset` is set.",
                DeprecationWarning,
                stacklevel=3,
            )
        return size_preset
    if not selected:
        return None
    warnings.warn(
        f'Legacy qta size flags in `{caller_name}` are deprecated, use `size_preset="{selected[0]}"` instead.',
        DeprecationWarning,
        stacklevel=3,
    )
    return ty.cast(QtaSizePreset, selected[0])


def make_qta_label(
    parent: Qw.QWidget | None,
    icon_name: IconType,
    alignment: Qt.AlignmentFlag | None = None,
    tooltip: str | None = None,
    xxsmall: bool = False,
    xsmall: bool = False,
    small: bool = False,
    normal: bool = False,
    average: bool = False,
    medium: bool = False,
    large: bool = False,
    xlarge: bool = False,
    xxlarge: bool = False,
    size_preset: QtaSizePreset | None = None,
    retain_size: bool = False,
    hover: bool = False,
    hide: bool = False,
    disabled: bool = False,
    **kwargs: ty.Any,
) -> QtQtaLabel:
    """Make QLabel element."""
    from qtextra.widgets.qt_label_icon import QtQtaLabel, QtQtaTooltipLabel

    widget = QtQtaTooltipLabel(parent=parent) if hover else QtQtaLabel(parent=parent)
    widget.set_qta(icon_name, **kwargs)
    resolved_size_preset = _resolve_qta_size_preset(
        size_preset=size_preset,
        flags=[
            ("xxsmall", xxsmall),
            ("xsmall", xsmall),
            ("small", small),
            ("normal", normal),
            ("average", average),
            ("medium", medium),
            ("large", large),
            ("xlarge", xlarge),
            ("xxlarge", xxlarge),
        ],
        caller_name="make_qta_label",
    )
    if resolved_size_preset is not None:
        widget.set_qta_size_preset(resolved_size_preset)
    if alignment is not None:
        widget.setAlignment(alignment)
    if tooltip:
        widget.setToolTip(tooltip)
    if retain_size:
        set_retain_hidden_size_policy(widget)
    if hide:
        widget.setVisible(False)
    if disabled:
        disable_widgets(widget, disabled=disabled)
    return widget


def make_eliding_label(
    parent: Qw.QWidget | None,
    text: str,
    enable_url: bool = False,
    alignment: Qt.AlignmentFlag | None = None,
    wrap: bool = False,
    object_name: str = "",
    bold: bool = False,
    tooltip: str | None = None,
    elide: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle,
    font_size: int | None = None,
) -> QtElidingLabel:
    """Make single-line QLabel with automatic eliding."""
    from qtextra.widgets.qt_label_elide import QtElidingLabel

    widget = QtElidingLabel(parent=parent, elide=elide)
    widget.setElideMode(elide)
    widget.setText(text)
    widget.setObjectName(object_name)
    if enable_url:
        widget.setTextFormat(Qt.TextFormat.RichText)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        widget.setOpenExternalLinks(True)
    if alignment is not None:
        widget.setAlignment(alignment)
    if font_size:
        set_font(widget, font_size=font_size, bold=bold)
    if bold:
        set_bold(widget, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    widget.setWordWrap(wrap)
    return widget


def make_eliding_label2(
    parent: Qw.QWidget | None,
    text: str = "",
    enable_url: bool = False,
    alignment: Qt.AlignmentFlag | None = None,
    wrap: bool = False,
    object_name: str = "",
    bold: bool = False,
    tooltip: str | None = None,
    elide: Qt.TextElideMode = Qt.TextElideMode.ElideMiddle,
    font_size: int | None = None,
) -> QElidingLabel:
    """Make single-line QLabel with automatic eliding."""
    widget = QElidingLabel(parent=parent)  # , elide=elide)
    widget.setElideMode(elide)
    widget.setText(text)
    widget.setObjectName(object_name)
    if enable_url:
        widget.setTextFormat(Qt.TextFormat.RichText)
        widget.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        widget.setOpenExternalLinks(True)
    if alignment is not None:
        widget.setAlignment(alignment)
    if font_size:
        set_font(widget, font_size=font_size, bold=bold)
    if bold:
        set_bold(widget, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    widget.setWordWrap(wrap)
    return widget


def make_url_btn(
    parent: Qw.QWidget,
    xxsmall: bool = False,
    xsmall: bool = False,
    small: bool = True,
    normal: bool = False,
    average: bool = False,
    medium: bool = False,
    large: bool = False,
    xlarge: bool = False,
    xxlarge: bool = False,
    func: Callback | None = None,
    tooltip: str = "Click here to find out more...",
) -> QtImagePushButton:
    """Make Qta button that looks like an URL."""
    flags = (
        ("xxsmall", xxsmall),
        ("xsmall", xsmall),
        ("small", small),
        ("normal", normal),
        ("average", average),
        ("medium", medium),
        ("large", large),
        ("xlarge", xlarge),
        ("xxlarge", xxlarge),
    )
    size_preset = next((name for name, enabled in flags if enabled), None)
    return make_qta_btn(
        parent,
        "help",
        size_preset=ty.cast(QtaSizePreset, size_preset),
        func=func,
        tooltip=tooltip,
    )


def make_line_edit(
    parent: Qw.QWidget | None,
    text: str = "",
    tooltip: str | None = None,
    placeholder: str = "",
    bold: bool = False,
    font_size: int | None = None,
    object_name: str = "",
    func: Callback | None = None,
    func_enter: Callback | None = None,
    func_changed: Callback | None = None,
    func_clear: Callback | None = None,
    default: str = "",
    disabled: bool = False,
    validator: QValidator | None = None,
    hide: bool = False,
    regex: str | None = None,
    prefix_icon: str | None = None,
    suffix_icon: str | None = None,
    **_kwargs: ty.Any,
) -> Qw.QLineEdit:
    """Make QLineEdit."""
    if default:
        text = default
    widget = Qw.QLineEdit(parent)
    widget.setText(text)
    widget.setClearButtonEnabled(not disabled)
    disable_widgets(widget, disabled=disabled, min_opacity=0.95)
    widget.setPlaceholderText(placeholder)
    widget.setHidden(hide)
    if regex:
        set_regex_validator(widget, regex)
    if font_size:
        set_font(widget, font_size=font_size, bold=bold)
    if bold:
        set_bold(widget, bold)
    if tooltip:
        widget.setToolTip(tooltip)
    if object_name:
        widget.setObjectName(object_name)
    if validator:
        widget.setValidator(validator)
    if prefix_icon:
        action = widget.addAction(make_qta_icon(prefix_icon), Qw.QLineEdit.ActionPosition.LeadingPosition)
        # action.setEnabled(False)
    if suffix_icon:
        action = widget.addAction(make_qta_icon(suffix_icon), Qw.QLineEdit.ActionPosition.TrailingPosition)
        # action.setEnabled(False)
    if func:
        [widget.editingFinished.connect(func_) for func_ in _validate_func(func)]
    if func_enter:
        [widget.returnPressed.connect(func_) for func_ in _validate_func(func_enter)]
    if func_changed:
        [widget.textChanged.connect(func_) for func_ in _validate_func(func_changed)]
    if func_clear:
        action = widget.findChild(Qw.QAction)
        if action:
            widget.hide_action = action
            [action.triggered.connect(func_) for func_ in _validate_func(func_clear)]
    return widget


def make_text_edit(
    parent: Qw.QWidget | None,
    text: str = "",
    tooltip: str | None = None,
    placeholder: str = "",
    func_changed: Callback | None = None,
    func_clear: Callback | None = None,
    read_only: bool = False,
    max_height: int | None = None,
) -> Qw.QTextEdit:
    """Make QTextEdit - a multiline version of QLineEdit."""
    widget = Qw.QTextEdit(parent)
    widget.setReadOnly(read_only)
    widget.setText(text)
    if max_height:
        widget.setMaximumHeight(max_height)
    if tooltip:
        widget.setToolTip(tooltip)
    if func_clear:
        action = widget.findChild(Qw.QAction)
        if action:
            widget.hide_action = action
            [action.triggered.connect(func_) for func_ in _validate_func(func_clear)]
    if func_changed:
        [widget.textChanged.connect(func_) for func_ in _validate_func(func_changed)]
    widget.setPlaceholderText(placeholder)
    return widget


def make_combobox(
    parent: Qw.QWidget | None,
    items: ty.Sequence[str] | None = None,
    tooltip: str | None = None,
    enum: list[str] | None = None,
    options: list[str] | None = None,
    value: str | None = None,
    default: str | None = None,
    func: Callback | None = None,
    func_index: Callback | None = None,
    expand: bool = True,
    object_name: str | None = None,
    data: dict | None = None,
    klass: Qw.QWidget | Qw.QComboBox = Qw.QComboBox,
    **kwargs: ty.Any,
) -> Qw.QComboBox:
    """Make QComboBox."""
    if enum is not None:
        items = enum
    if value is None:
        value = default
    if options is not None:
        items = options
    widget = klass(parent)
    if items:
        widget.addItems(items)
    if object_name:
        widget.setObjectName(object_name)
    if value and not data:
        widget.setCurrentText(value)
    tooltip = kwargs.get("description", tooltip)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if data:
        set_combobox_data(widget, data, value)
    if func:
        [widget.currentTextChanged.connect(func_) for func_ in _validate_func(func)]
    if func_index:
        [widget.currentIndexChanged.connect(func_) for func_ in _validate_func(func_index)]
    return widget


def make_eliding_combobox(
    parent: Qw.QWidget | None,
    items: ty.Sequence[str] | None = None,
    tooltip: str | None = None,
    enum: list[str] | None = None,
    options: list[str] | None = None,
    value: str | None = None,
    default: str | None = None,
    func: Callback | None = None,
    expand: bool = True,
    object_name: str | None = None,
    data: dict | None = None,
    **kwargs: ty.Any,
) -> Qw.QComboBox:
    """Make QComboBox."""
    from qtextra.widgets.qt_combobox_elide import QtElideComboBox

    if enum is not None:
        items = enum
    if value is None:
        value = default
    if options is not None:
        items = options
    widget = QtElideComboBox(parent)
    if items:
        widget.addItems(items)
    if object_name:
        widget.setObjectName(object_name)
    if value and not data:
        widget.setCurrentText(value)
    tooltip = kwargs.get("description", tooltip)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if data:
        set_combobox_data(widget, data, value)
    if func:
        [widget.currentTextChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_enum_combobox(
    *,
    parent: Qw.QWidget | None,
    enum_class: EnumMeta,
    current_enum: Enum,
    callback: ty.Callable[[], ty.Any] | ty.Callable[[Enum], ty.Any],
) -> QEnumComboBox:
    """Create an enum combobox widget."""
    combo = QEnumComboBox(parent, enum_class=enum_class)
    combo.setCurrentEnum(current_enum)
    combo.currentEnumChanged.connect(callback)
    return combo


def make_checkable_combobox(
    parent: Qw.QWidget | None,
    items: ty.Sequence[str] | None = None,
    tooltip: str | None = None,
    enum: list[str] | None = None,
    options: list[str] | None = None,
    value: str | None = None,
    default: str | None = None,
    func: Callback | None = None,
    expand: bool = True,
    data: dict | None = None,
    **kwargs: ty.Any,
) -> Qw.QComboBox:
    """Make QComboBox."""
    from qtextra.widgets.qt_combobox_check import QtCheckableComboBox

    if enum is not None:
        items = enum
    if options is not None:
        items = options
    if value is None:
        value = default
    widget = QtCheckableComboBox(parent)
    if items:
        widget.addItems(items)
    if value and not data:
        widget.setCurrentText(value)
    tooltip = kwargs.get("description", tooltip)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if data:
        set_combobox_data(widget, data, value)
    if func:
        [widget.currentTextChanged.connect(func_) for func_ in _validate_func(func)]
        [widget.evt_checked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_searchable_combobox(
    parent: Qw.QWidget | None,
    items: ty.Sequence[str] | None = None,
    tooltip: str | None = None,
    func: Callback | None = None,
    func_index: Callback | None = None,
    enum: list[str] | None = None,
    options: list[str] | None = None,
    value: str | None = None,
    default: str | None = None,
    expand: bool = True,
    object_name: str | None = None,
    hide: bool = False,
    data=None,
    **kwargs: ty.Any,
) -> QtSearchableComboBox:
    """Make QComboBox."""
    from qtextra.widgets.qt_combobox_search import QtSearchableComboBox

    if enum is not None:
        items = enum
    if options is not None:
        items = options
    if value is None:
        value = default
    widget = QtSearchableComboBox(parent)
    widget.setHidden(hide)
    if items:
        widget.addItems(items)
    if object_name:
        widget.setObjectName(object_name)
    if value and not data:
        widget.setCurrentText(value)
    tooltip = kwargs.get("description", tooltip)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if data:
        set_combobox_data(widget, data, value)
    if func:
        [widget.currentTextChanged.connect(func_) for func_ in _validate_func(func)]
    if func_index:
        [widget.currentIndexChanged.connect(func_) for func_ in _validate_func(func_index)]
    return widget


def make_multi_select(
    parent: Qw.QWidget,
    description: str = "",
    options: list[str] | None = None,
    value: str = "",
    default: str = "",
    placeholder: str = "Select...",
    func: ty.Callable | ty.Sequence[ty.Callable] | None = None,
    func_changed: ty.Callable | ty.Sequence[ty.Callable] | None = None,
    items: dict[str, ty.Any] | None = None,
    show_btn: bool = True,
    **kwargs: ty.Any,
) -> QtMultiSelect:
    """Make multi select."""
    from qtextra.widgets.qt_select_multi import QtMultiSelect

    return QtMultiSelect.from_schema(
        parent,
        description=description,
        options=options,
        value=value,
        default=default,
        placeholder=placeholder,
        func=func,
        func_changed=func_changed,
        items=items,
        show_btn=show_btn,
        **kwargs,
    )


def make_multi_icon_select(
    parent: Qw.QWidget,
    description: str = "",
    options: list[tuple[str, str]] | None = None,
    value: str | list[str] | None = None,
    default: str | list[str] | None = None,
    placeholder: str = "Select...",
    func: ty.Callable | ty.Sequence[ty.Callable] | None = None,
    func_changed: ty.Callable | ty.Sequence[ty.Callable] | None = None,
    items: dict[str, ty.Any] | None = None,
    allow_multiple: bool = True,
    icon_size: tuple[int, int] = (24, 24),
    **kwargs: ty.Any,
) -> QtMultiIconSelect:
    """Make an icon-based multi-select widget."""
    from qtextra.widgets.qt_select_multi import QtMultiIconSelect

    return QtMultiIconSelect.from_schema(
        parent,
        description=description,
        options=options,
        value=value,
        default=default,
        placeholder=placeholder,
        func=func,
        func_changed=func_changed,
        items=items,
        allow_multiple=allow_multiple,
        icon_size=icon_size,
        **kwargs,
    )


def make_icon(path: str) -> QIcon:
    """Make an icon."""
    icon = QIcon()
    icon.addPixmap(QPixmap(path), QIcon.Mode.Normal, QIcon.State.Off)
    return icon


def make_qta_icon(name: str, color: str | None = None, **kwargs: ty.Any) -> QIcon:
    """Make QTA label."""
    from qtextra.assets import get_icon
    from qtextra.config import THEMES

    name, kwargs_ = get_icon(name)
    kwargs.update(kwargs_)
    if color is None:
        color = THEMES.get_hex_color("icon")
    qta_icon = qta.icon(name, color=color, **kwargs)
    qta_icon.icon_name = name
    return qta_icon


def tree_iter(tree: Qw.QTreeWidget) -> ty.Generator[tuple[int, Qw.QTreeWidgetItem], None, None]:
    """Iterate over tree."""
    for i in range(tree.topLevelItemCount()):
        item = tree.topLevelItem(i)
        yield i, item
        for j in range(item.childCount()):
            child = item.child(j)
            yield j, child


def make_svg_label(parent: Qw.QWidget | None, object_name: str, tooltip: str | None = None) -> QtIconLabel:
    """Make icon label."""
    widget = QtIconLabel(parent=parent, object_name=object_name)
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def make_btn(
    parent: Qw.QWidget | None,
    text: str,
    tooltip: str | None = None,
    flat: bool = False,
    checkable: bool = False,
    check: bool = False,
    func: Callback | None = None,
    func_right_click: Callback | None = None,
    func_menu: Callback | None = None,
    font_size: int | None = None,
    bold: bool = False,
    object_name: str = "",
    properties: dict[str, ty.Any] | None = None,
    hide: bool = False,
    wrap: bool = False,
    retain_size: bool = False,
    disabled: bool = False,
    **kwargs,
) -> QtPushButton:
    """Make button."""
    from qtextra.widgets.qt_button import QtPushButton

    if func_right_click is not None:
        func_menu = func_right_click
    if "disable" in kwargs:
        warnings.warn("`disable` is deprecated, use `disabled` instead.", DeprecationWarning, stacklevel=2)
        disabled = kwargs.pop("disable")

    widget = QtPushButton(parent=parent)
    widget.setWordWrap(wrap)
    widget.setText(text)
    widget.setCheckable(checkable)
    widget.setChecked(check)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if font_size:
        set_font(widget, font_size=font_size)
    if bold:
        set_bold(widget, bold)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    if func_menu:
        [widget.connect_to_right_click(func_) for func_ in _validate_func(func_menu)]
    if object_name:
        widget.setObjectName(object_name)
    if disabled:
        disable_widgets(widget, disabled=disabled)
    if hide:
        widget.hide()
    if retain_size:
        set_retain_hidden_size_policy(widget)
    set_properties(widget, properties)
    return widget


def make_tool_btn(
    parent: Qw.QWidget | None,
    text: str,
    tooltip: str | None = None,
    flat: bool = False,
    func: Callback | None = None,
    font_size: int | None = None,
) -> QtPushButton:
    """Make button."""
    from qtextra.widgets.qt_button_tool import QtToolButton

    widget = QtToolButton(parent=parent)
    widget.setText(text)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if font_size:
        set_font(widget, font_size=font_size)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_rich_btn(
    parent: Qw.QWidget | None,
    text: str,
    tooltip: str | None = None,
    flat: bool = False,
    checkable: bool = False,
    check: bool = False,
    func: Callback | None = None,
) -> QtRichTextButton:
    """Make button."""
    from qtextra.widgets.qt_button import QtRichTextButton

    widget = QtRichTextButton(parent, text)
    widget.setCheckable(checkable)
    widget.setChecked(check)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_active_btn(
    parent: Qw.QWidget | None,
    text: str,
    which: str | GifOption = "infinity",
    tooltip: str | None = None,
    flat: bool = False,
    func: Callback | None = None,
) -> QtActivePushButton:
    """Make button with activity indicator."""
    from qtextra.widgets.qt_button import QtActivePushButton

    widget = QtActivePushButton(parent=parent, which=which)
    widget.setParent(parent)
    widget.setText(text)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_active_progress_btn(
    parent: Qw.QWidget | None,
    text: str,
    tooltip: str | None = None,
    func: Callback | None = None,
    func_cancel: Callback | None = None,
    **kwargs: ty.Any,
) -> QtActiveProgressBarButton:
    """Make button with activity indicator."""
    from qtextra.widgets.qt_button_progress import QtActiveProgressBarButton

    cancel_func = kwargs.pop("cancel_func", None)
    if cancel_func:
        warnings.warn("`cancel_func` is deprecated, use `func_cancel` instead.", DeprecationWarning, stacklevel=2)
        func_cancel = cancel_func

    widget = QtActiveProgressBarButton(parent=parent)
    widget.setParent(parent)
    widget.setText(text)
    if tooltip:
        widget.setToolTip(tooltip)
    if func:
        [widget.evt_clicked.connect(func_) for func_ in _validate_func(func)]
    if func_cancel:
        [widget.evt_cancel.connect(func_) for func_ in _validate_func(func_cancel)]
    return widget


def make_qta_btn(
    parent: Qw.QWidget | None,
    icon_name: IconType,
    tooltip: str | None = None,
    flat: bool = False,
    checkable: bool = False,
    xxsmall: bool = False,
    xsmall: bool = False,
    small: bool = False,
    normal: bool = False,
    average: bool = False,
    medium: bool = False,
    large: bool = False,
    xlarge: bool = False,
    xxlarge: bool = False,
    size_preset: QtaSizePreset | None = None,
    size: tuple[int, int] | None = None,
    func: Callback | None = None,
    object_name: str = "",
    retain_size: bool = False,
    checked: bool = False,
    func_menu: ty.Callable | None = None,
    checked_icon_name: IconType = "",
    properties: dict[str, ty.Any] | None = None,
    label: str = "",
    standout: bool = False,
    is_menu: bool = False,
    hide: bool = False,
    disabled: bool = False,
    **kwargs: ty.Any,
) -> QtImagePushButton:
    """Make button with qtawesome icon."""
    from qtextra.widgets.qt_button_icon import QtImagePushButton

    widget = QtImagePushButton(parent=parent)
    widget.set_qta(icon_name, **kwargs)
    resolved_size_preset = _resolve_qta_size_preset(
        size_preset=size_preset,
        flags=[
            ("xxsmall", xxsmall),
            ("xsmall", xsmall),
            ("small", small),
            ("normal", normal),
            ("average", average),
            ("medium", medium),
            ("large", large),
            ("xlarge", xlarge),
            ("xxlarge", xxlarge),
        ],
        caller_name="make_qta_btn",
    )
    if resolved_size_preset is not None:
        widget.set_qta_size_preset(resolved_size_preset)
    if tooltip:
        widget.setToolTip(tooltip)
    if size and len(size) == 2:
        widget.set_qta_size(size)
    if flat:
        widget.setFlat(flat)
        widget.setProperty("flat", True)
    if checkable:
        widget.setCheckable(checkable)
        widget.setChecked(checked)
        set_properties(widget, {"checkable": True})
    if checked_icon_name:
        widget.set_toggle_qta(icon_name, checked_icon_name, **kwargs)
    if object_name:
        widget.setObjectName(object_name)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    if func_menu:
        widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        widget.customContextMenuRequested.connect(func_menu)
        widget.menu_enabled = True
        is_menu = True
    if is_menu:
        widget.menu_enabled = is_menu
    if retain_size:
        set_retain_hidden_size_policy(widget)
    if disabled:
        disable_widgets(widget, disabled=disabled)
    if hide:
        widget.hide()
    set_properties(widget, properties)
    if label:
        widget.setText(label)
        widget.setProperty("with_text", True)
    if standout:
        widget.setProperty("standout", True)
    return widget


def make_clipboard_btn(
    parent: Qw.QWidget, text_edit: Qw.QLabel | Qw.QTextEdit, tooltip: str | None = None
) -> QtCopyToClipboardButton:
    """Make clipboard button."""
    from qtextra.widgets.qt_button_clipboard import QtCopyToClipboardButton

    widget = QtCopyToClipboardButton(parent=parent, text_edit=text_edit)
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def make_lock_btn(
    parent: Qw.QWidget | None,
    small: bool = False,
    normal: bool = False,
    medium: bool = False,
    large: bool = False,
    size_preset: QtaSizePreset | None = None,
    size: tuple[int, int] | None = None,
    func: Callback | None = None,
    tooltip: str | None = None,
    standout: bool = False,
) -> QtLockButton:
    """Make lock button."""
    from qtextra.widgets.qt_button_icon import QtLockButton

    widget = QtLockButton(parent=parent)
    widget.auto_connect()
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    resolved_size_preset = _resolve_qta_size_preset(
        size_preset=size_preset,
        flags=[
            ("small", small),
            ("normal", normal),
            ("medium", medium),
            ("large", large),
        ],
        caller_name="make_lock_btn",
    )
    if resolved_size_preset is not None:
        widget.set_qta_size_preset(resolved_size_preset)
    if size and len(size) == 2:
        widget.set_qta_size(size)
    if tooltip:
        widget.setToolTip(tooltip)
    if standout:
        widget.setProperty("standout", True)
    return widget


def make_svg_btn(
    parent: Qw.QWidget | None,
    object_name: str,
    text: str = "",
    tooltip: str | None = None,
    flat: bool = False,
    checkable: bool = False,
) -> QtImagePushButton:
    """Make button."""
    from qtextra.widgets.qt_button_icon import QtImagePushButton

    widget = QtImagePushButton(parent=parent)
    widget.setObjectName(object_name)
    widget.setText(text)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if checkable:
        widget.setCheckable(checkable)
    return widget


def make_toolbar_btn(
    parent: Qw.QWidget | None,
    name: str,
    text: str = "",
    tooltip: str | None = None,
    flat: bool = False,
    checkable: bool = False,
    xxsmall: bool = False,
    xsmall: bool = False,
    small: bool = False,
    normal: bool = False,
    average: bool = False,
    medium: bool = False,
    large: bool = False,
    xlarge: bool = False,
    xxlarge: bool = False,
    size_preset: QtaSizePreset | None = None,
    icon_kwargs: dict | None = None,
    title: str = "",
    elide: bool = True,
) -> QtToolbarPushButton | QtLabelledToolbarPushButton:
    """Make button."""
    from qtextra.widgets.qt_button_icon import QtLabelledToolbarPushButton, QtToolbarPushButton

    if icon_kwargs is None:
        icon_kwargs = {}

    widget = QtLabelledToolbarPushButton(parent=parent, elide=elide) if title else QtToolbarPushButton(parent=parent)
    widget.set_qta(name, **icon_kwargs)
    if text:
        widget.setText(text)
    if title:
        widget.set_label(title)
    resolved_size_preset = _resolve_qta_size_preset(
        size_preset=size_preset,
        flags=[
            ("xxsmall", xxsmall),
            ("xsmall", xsmall),
            ("small", small),
            ("normal", normal),
            ("average", average),
            ("medium", medium),
            ("large", large),
            ("xlarge", xlarge),
            ("xxlarge", xxlarge),
        ],
        caller_name="make_toolbar_btn",
    )
    if resolved_size_preset is not None:
        widget.set_qta_size_preset(resolved_size_preset)
    if tooltip:
        widget.setToolTip(tooltip)
    if flat:
        widget.setFlat(flat)
    if checkable:
        widget.setCheckable(checkable)
    return widget


def make_swatch(
    parent: Qw.QWidget | None,
    default: ty.Union[str, np.ndarray],
    tooltip: str = "",
    value: ty.Union[str, np.ndarray] | None = None,
    size: tuple[int, int] | None = None,
    func: Callback | None = None,
    **kwargs: ty.Any,
) -> QtColorSwatch:
    """Make color swatch."""
    from qtextra.widgets.qt_button_color import QtColorSwatch

    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    widget = QtColorSwatch(parent, initial_color=value, tooltip=tooltip)
    if size:
        widget.setFixedSize(QSize(*size))
    if func:
        [widget.evt_color_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_swatch_grid(
    parent: Qw.QWidget | None,
    colors: ty.Iterable[str],
    func: ty.Callable,
    size: tuple[int, int] = (32, 32),
    use_flow_layout: bool = False,
) -> tuple[QtFlowLayout, list[QtColorSwatch]]:
    """Make grid of swatches."""
    from koyo.utilities import chunks

    from qtextra.widgets.qt_layout_flow import QtFlowLayout

    swatches = []
    if use_flow_layout:
        layout = QtFlowLayout()  # type: ignore[assignment]
        for i, color in enumerate(colors):
            swatch = make_swatch(parent, color, value=color)
            swatch.setMinimumSize(*size)
            swatch.evt_color_changed.connect(partial(func, i))
            layout.addWidget(swatch)
            swatches.append(swatch)
    else:
        layout = Qw.QVBoxLayout()  # type: ignore[assignment]
        layout.setSpacing(4)
        global_idx = 0
        for _colors in chunks(colors, 10):
            row_layout = Qw.QHBoxLayout()
            row_layout.setSpacing(4)
            row_layout.addSpacerItem(make_h_spacer())
            for color in _colors:
                swatch = make_swatch(parent, color, value=color)
                swatch.setMinimumSize(*size)
                swatch.evt_color_changed.connect(partial(func, global_idx))
                row_layout.addWidget(swatch)
                swatches.append(swatch)
                global_idx += 1
            row_layout.addSpacerItem(make_h_spacer())
            layout.addLayout(row_layout)
    return layout, swatches


def make_theme_swatch_card(
    parent: Qw.QWidget | None,
    theme_name: str,
    style: ty.Literal["stripes", "window", "chips", "pill"] = "window",
    selected: bool = False,
    func: Callback | None = None,
) -> QtThemeSwatchCard:
    """Make a small card previewing the colors of a theme.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    theme_name : str
        Name of a registered theme.
    style : {"stripes", "window", "chips", "pill"}
        Visual style of the card.
    selected : bool
        Whether the card is drawn as selected.
    func : Callback | None
        Called with the theme name when the card is clicked.
    """
    from qtextra.widgets.qt_theme_swatch_card import QtThemeSwatchCard

    widget = QtThemeSwatchCard(parent, theme_name, style=style, selected=selected)
    if func:
        [widget.evt_clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_theme_combobox(
    parent: Qw.QWidget | None,
    auto_connect: bool = True,
    func: Callback | None = None,
) -> QtThemeComboBox:
    """Make a combobox listing all available themes as color pills.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    auto_connect : bool
        If True, choosing a theme activates it.
    func : Callback | None
        Called with the theme name when a theme is chosen.
    """
    from qtextra.widgets.qt_combobox_theme import QtThemeComboBox

    widget = QtThemeComboBox(parent, auto_connect=auto_connect)
    if func:
        [widget.evt_theme_selected.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_theme_gallery(
    parent: Qw.QWidget | None,
    style: ty.Literal["stripes", "window", "chips", "pill"] = "window",
    auto_connect: bool = True,
    spacing: int = 8,
    func: Callback | None = None,
) -> QtThemeGallery:
    """Make a gallery of theme cards - clicking a card activates the theme.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    style : {"stripes", "window", "chips", "pill"}
        Style of the cards.
    auto_connect : bool
        If True, clicking a card activates the theme.
    spacing : int
        Space between cards.
    func : Callback | None
        Called with the theme name when a card is clicked.
    """
    from qtextra.widgets.qt_theme_gallery import QtThemeGallery

    widget = QtThemeGallery(parent, style=style, auto_connect=auto_connect, spacing=spacing)
    if func:
        [widget.evt_theme_selected.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_theme_gallery_button(
    parent: Qw.QWidget | None,
    style: ty.Literal["stripes", "window", "chips", "pill"] = "window",
    columns: int = 3,
    auto_connect: bool = True,
    tooltip: str = "Select theme",
    func: Callback | None = None,
) -> QtThemeGalleryButton:
    """Make an icon button that shows a popup gallery of theme cards.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    style : {"stripes", "window", "chips", "pill"}
        Style of the cards in the popup.
    columns : int
        Number of card columns in the popup.
    auto_connect : bool
        If True, selecting a theme activates it.
    tooltip : str
        Button tooltip.
    func : Callback | None
        Called with the theme name when a theme is selected.
    """
    from qtextra.widgets.qt_button_icon import QtThemeGalleryButton

    widget = QtThemeGalleryButton(parent=parent, style=style, columns=columns, auto_connect=auto_connect)
    if tooltip:
        widget.setToolTip(tooltip)
    if func:
        [widget.evt_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def show_menu(
    menu: Qw.QMenu | None = None,
    func_menu: ty.Callable | None = None,
    position: ty.Literal["above", "below", "left", "right"] = "below",
    **kwargs: ty.Any,
) -> None:
    """Set menu on widget."""
    menu_func = kwargs.pop("menu_func", None)
    if menu_func:
        warnings.warn("`menu_func` is deprecated, use `func_menu` instead.", DeprecationWarning, stacklevel=2)
        func_menu = menu_func

    if callable(menu):
        func_menu = menu
    if menu is None and callable(func_menu):
        menu = func_menu()
    if menu:
        where_func = {
            "above": show_above_mouse,
            "below": show_below_mouse,
            "left": show_left_of_mouse,
            "right": show_right_of_mouse,
        }[position]
        where_func(menu, show=True)


def make_bitmap_tool_btn(
    parent: Qw.QWidget | None,
    icon: QIcon,
    min_size: tuple[int, int] | None = None,
    max_size: tuple[int, int] | None = None,
    tooltip: str | None = None,
) -> QtToolButton:
    """Make bitmap button."""
    from qtextra.widgets.qt_button_tool import QtToolButton

    widget = QtToolButton(parent)
    widget.setIcon(icon)
    if min_size is not None:
        widget.setMinimumSize(QSize(*min_size))
    if max_size is not None:
        widget.setMaximumSize(QSize(*max_size))
    if tooltip:
        widget.setToolTip(tooltip)
    return widget


def make_checkbox(
    parent: Qw.QWidget | None,
    text: str = "",
    tooltip: str | None = None,
    default: bool = False,
    value: bool | None = None,
    expand: bool = True,
    func: Callback | None = None,
    clicked: ty.Callable | None = None,
    tristate: bool = False,
    model: ty.Callable | None = None,
    properties: dict[str, ty.Any] | None = None,
    object_name: str = "",
    hide: bool = False,
    **kwargs: ty.Any,
) -> Qw.QCheckBox:
    """Make checkbox."""
    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    widget = (model or Qw.QCheckBox)(parent)
    widget.setText(text)
    widget.setChecked(value)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if tristate:
        widget.setTristate(tristate)
    if object_name:
        widget.setObjectName(object_name)
    if func:
        [widget.stateChanged.connect(func_) for func_ in _validate_func(func)]
    if clicked:
        widget.clicked.connect(clicked)
    widget.setHidden(hide)
    set_properties(widget, properties)
    return widget


def make_slider(
    parent: Qw.QWidget | None,
    minimum: float = 0,
    maximum: float = 100,
    step_size: float = 1,
    orientation: Orientation = "horizontal",
    tooltip: str | None = None,
    default: float = 1,
    value: float | None = None,
    expand: bool = True,
    func: Callback | None = None,
    **kwargs: ty.Any,
) -> Qw.QSlider:
    """Make slider."""
    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    orientation = get_orientation(orientation)
    widget = Qw.QSlider(parent=parent)
    widget.setRange(minimum, maximum)
    widget.setOrientation(orientation)
    widget.setPageStep(step_size)
    widget.setValue(value)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_slider_with_text(
    parent: Qw.QWidget | None,
    min_value: int = 0,
    max_value: int = 100,
    step_size: int = 1,
    value: int = 1,
    orientation: Orientation = "horizontal",
    tooltip: str | None = None,
    focus_policy: Qt.FocusPolicy = Qt.FocusPolicy.TabFocus,
    func: Callback | None = None,
) -> Qw.QSlider:
    """Make QSlider."""
    orientation = get_orientation(orientation)
    widget = QLabeledSlider(orientation, parent)
    widget.setRange(min_value, max_value)
    widget.setValue(value)
    widget.setPageStep(step_size)
    widget.setFocusPolicy(focus_policy)
    if tooltip:
        widget.setToolTip(tooltip)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_double_slider_with_text(
    parent: Qw.QWidget | None,
    min_value: float = 0,
    max_value: float = 100,
    step_size: float = 1,
    value: float = 1,
    value_range: tuple[float, float] | None = None,
    n_decimals: int = 1,
    orientation: Orientation = "horizontal",
    tooltip: str | None = None,
    focus_policy: Qt.FocusPolicy = Qt.FocusPolicy.TabFocus,
    func: Callback | None = None,
) -> Qw.QSlider:
    """Make QSlider."""
    if value_range:
        min_value, max_value = value_range
    orientation = get_orientation(orientation)
    widget = QLabeledDoubleSlider(orientation, parent)
    widget.setRange(min_value, max_value)
    widget.setDecimals(n_decimals)
    widget.setValue(value)
    widget.setPageStep(step_size)
    widget.setFocusPolicy(focus_policy)
    if tooltip:
        widget.setToolTip(tooltip)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_labelled_slider(
    parent: Qw.QWidget | None,
    minimum: float = 0,
    maximum: float = 100,
    step_size: float = 1,
    orientation: Orientation = "horizontal",
    tooltip: str | None = None,
    default: float = 1,
    value: float | None = None,
    expand: bool = True,
    func: Callback | None = None,
    **kwargs: ty.Any,
) -> QLabeledSlider:
    """Make QtLabelledSlider."""
    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    orientation = get_orientation(orientation)
    widget = QLabeledSlider(parent=parent)
    widget.setRange(minimum, maximum)
    widget.setOrientation(orientation)
    widget.setPageStep(step_size)
    widget.setValue(value)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_int_spin_box(
    parent: Qw.QWidget | None,
    minimum: int = 0,
    maximum: int = 100,
    step_size: int = 1,
    default: int = 1,
    tooltip: str | None = None,
    value: int | None = None,
    prefix: str | None = None,
    suffix: str | None = None,
    expand: bool = True,
    func: Callback | None = None,
    keyboard_tracking: bool | None = None,
    properties: dict[str, ty.Any] | None = None,
    special_value: str | None = None,
    **kwargs: ty.Any,
) -> Qw.QSpinBox:
    """Make integer spinbox."""
    from qtextra.widgets.qt_spin_box import QtSpinBox

    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    widget = QtSpinBox(parent)
    widget.setMinimum(minimum)
    widget.setMaximum(maximum)
    widget.setValue(value)
    widget.setSingleStep(step_size)
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if keyboard_tracking is not None:
        widget.setKeyboardTracking(keyboard_tracking)
    if tooltip:
        widget.setToolTip(tooltip)
    if prefix:
        widget.setPrefix(prefix)
    if suffix:
        widget.setSuffix(suffix)
    if special_value:
        widget.setSpecialValueText(special_value)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Fixed)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    set_properties(widget, properties)
    return widget


def make_double_spin_box(
    parent: Qw.QWidget | None,
    minimum: float = 0,
    maximum: float = 100,
    step_size: float = 0.01,
    default: float = 1,
    n_decimals: int = 1,
    tooltip: str | None = None,
    value: float | None = None,
    prefix: str | None = None,
    suffix: str | None = None,
    expand: bool = True,
    func: Callback | None = None,
    special_value: str | None = None,
    **kwargs: ty.Any,
) -> Qw.QDoubleSpinBox:
    """Make double spinbox."""
    from qtextra.widgets.qt_spin_box import QtDoubleSpinBox

    if value is None:
        value = default
    tooltip = kwargs.get("description", tooltip)
    widget = QtDoubleSpinBox(parent)
    widget.setDecimals(n_decimals)
    widget.setMinimum(minimum)
    widget.setMaximum(maximum)
    widget.setValue(value)
    widget.setSingleStep(step_size)
    widget.setAlignment(Qt.AlignmentFlag.AlignCenter)
    if prefix:
        widget.setPrefix(prefix)
    if suffix:
        widget.setSuffix(suffix)
    if tooltip:
        widget.setToolTip(tooltip)
    if special_value:
        widget.setSpecialValueText(special_value)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Fixed)
    if func:
        [widget.valueChanged.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_radio_btn(
    parent: Qw.QWidget | None,
    title: str,
    tooltip: str | None = None,
    expand: bool = True,
    checked: bool = False,
    func: Callback | None = None,
    **_kwargs: ty.Any,
) -> Qw.QRadioButton:
    """Make radio button."""
    widget = Qw.QRadioButton(parent)
    widget.setText(title)
    if tooltip:
        widget.setToolTip(tooltip)
    if expand:
        widget.setSizePolicy(Qw.QSizePolicy.Policy.MinimumExpanding, Qw.QSizePolicy.Policy.Minimum)
    if checked:
        widget.setChecked(checked)
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_radio_btn_group(parent: Qw.QWidget | None, radio_buttons) -> Qw.QButtonGroup:
    """Make a radio button group."""
    widget = Qw.QButtonGroup(parent)
    for btn_id, radio_btn in enumerate(radio_buttons):
        widget.addButton(radio_btn, btn_id)
    return widget


def make_toggle_group(
    parent: Qw.QWidget | None,
    *label: str,
    func: Callback | None = None,
    tooltip: str = "",
    checked_label: str | list[str] = "",
    orientation: Orientation = "horizontal",
    exclusive: bool = True,
    multiline: bool = False,
    **_kwargs: ty.Any,
) -> tuple[Qw.QHBoxLayout, Qw.QButtonGroup]:
    """Make toggle button.

    With ``multiline=True``, button labels wrap onto multiple lines when there is not enough horizontal space.
    """
    widget = Qw.QButtonGroup(parent)
    widget.setExclusive(exclusive)

    if not isinstance(checked_label, list):
        checked_label = [checked_label]

    if orientation == "flow":
        layout = make_animated_flow_layout()
    else:
        orientation = get_orientation(orientation)
        layout = make_h_layout() if orientation == Qt.Orientation.Horizontal else make_v_layout()
    layout.setSpacing(2)
    for btn_id, btn_label in enumerate(label):
        radio_btn = make_rich_btn(
            parent,
            btn_label,
            func=func,
            checkable=True,
            tooltip=tooltip,
            check=btn_label in checked_label,
        )
        if multiline:
            radio_btn.setWordWrap(True)
        widget.addButton(radio_btn, btn_id)
        layout.addWidget(radio_btn)
    return layout, widget


def make_icon_toggle_group(
    parent: Qw.QWidget | None,
    *qta_icon: str,
    func: Callback | None = None,
    tooltip: str = "",
    checked_qta_icon: list[str] | None = None,
    value: str | list[str] = "",
    orientation: Orientation = "horizontal",
    exclusive: bool = True,
    size_preset: QtaSizePreset = "24px",
    **_kwargs: ty.Any,
) -> tuple[Qw.QHBoxLayout, Qw.QButtonGroup]:
    """Make toggle button."""
    widget = Qw.QButtonGroup(parent)
    widget.setExclusive(exclusive)

    if not isinstance(value, list):
        value = [value]
    qta_icon = list(qta_icon)
    if not checked_qta_icon:
        checked_qta_icon = len(qta_icon) * [None]
    if checked_qta_icon and not len(checked_qta_icon) == len(qta_icon):
        raise ValueError("The number of of icons and checked icons must match.")

    alignment = Qt.AlignmentFlag.AlignVCenter
    if orientation == "flow":
        layout = make_animated_flow_layout()
    else:
        orientation = get_orientation(orientation)
        layout = make_h_layout() if orientation == Qt.Orientation.Horizontal else make_v_layout()
        alignment = {
            Qt.Orientation.Horizontal: Qt.AlignmentFlag.AlignVCenter,
            Qt.Orientation.Vertical: Qt.AlignmentFlag.AlignHCenter,
        }[orientation]
    layout.setSpacing(2)
    for btn_id, (icon, check_icon) in enumerate(zip(qta_icon, checked_qta_icon)):
        radio_btn = make_qta_btn(
            parent,
            icon,
            checked_icon_name=check_icon,
            func=func,
            checkable=True,
            tooltip=tooltip,
            checked=icon in value,
            size_preset=size_preset,
        )
        widget.addButton(radio_btn, btn_id)
        layout.addWidget(radio_btn, alignment=alignment)
    return layout, widget


def make_toggle(
    parent: Qw.QWidget | None,
    *label: str,
    func: Callback | None = None,
    func_index: Callback | None = None,
    tooltip: str = "",
    value: str = "",
    orientation: Orientation = "horizontal",
    **kwargs: ty.Any,
) -> QtToggleGroup:
    """Make toggle."""
    from qtextra.widgets.qt_toggle_group import QtToggleGroup

    widget = QtToggleGroup.from_schema(parent, label, tooltip=tooltip, value=value, orientation=orientation, **kwargs)
    if func:
        [widget.evt_changed.connect(func_) for func_ in _validate_func(func)]
    if func_index:
        [widget.evt_index_changed.connect(func_) for func_ in _validate_func(func_index)]
    return widget


def make_h_line_with_text(
    label_or_parent: str | Qw.QWidget,
    parent_or_label: Qw.QWidget | None = None,
    bold: bool = False,
    position: str = "center",
    **kwargs: ty.Any,
) -> QtHorzLineWithText:
    """Make a horizontal line with text."""
    from qtextra.widgets.qt_separator import QtHorzLineWithText

    if not isinstance(label_or_parent, str):
        parent = label_or_parent
        label = parent_or_label if isinstance(parent_or_label, str) else ""
    else:
        label = label_or_parent
        parent = parent_or_label if isinstance(parent_or_label, Qw.QWidget) else None
    parent = kwargs.pop("parent", parent)
    return QtHorzLineWithText(parent=parent, label=label, bold=bold, position=position, **kwargs)


def make_text_splitter(
    parent: Qw.QWidget | None,
    *widgets: Qw.QWidget | tuple[str, Qw.QWidget],
    orientation: Orientation = "vertical",
    collapsible: bool = True,
    bold: bool = False,
) -> QtTextSplitter:
    """Make splitter whose handles can show a section title, e.g. `--- Study statistics ---`.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    *widgets : QWidget | tuple[str, QWidget]
        Panels to add. Pass `(title, widget)` to put a title on the handle before (above/left of) that widget.
        The first widget cannot have a title since Qt never shows the first handle.
    orientation : {"vertical", "horizontal"}
        "vertical" stacks panels on top of each other, "horizontal" places them side-by-side.
    collapsible : bool
        Whether panels can be collapsed by dragging the handle all the way.
    bold : bool
        Whether handle titles are drawn in bold.
    """
    from qtextra.widgets.qt_splitter import QtTextSplitter

    widget = QtTextSplitter(get_orientation(orientation), parent)
    widget.setChildrenCollapsible(collapsible)
    widget.setBoldTitles(bold)
    for index, item in enumerate(widgets):
        title, panel = item if isinstance(item, tuple) else ("", item)
        if title and index == 0:
            raise ValueError("The first widget cannot have a title - the first splitter handle is never shown.")
        widget.addWidget(panel, title)
    return widget


def make_h_line(parent: Qw.QWidget | None = None, thin: bool = False, hide: bool = False) -> QtHorzLine:
    """Make a horizontal line."""
    from qtextra.widgets.qt_separator import QtHorzLine

    widget = QtHorzLine(parent)
    if thin:
        widget.setFrameShape(Qw.QFrame.HLine)
        widget.setFrameShadow(Qw.QFrame.Plain)
        widget.setObjectName("thin")
    if hide:
        widget.hide()
    return widget


def make_v_line(parent: Qw.QWidget | None = None, thin: bool = False, hide: bool = False) -> QtVertLine:
    """Make a horizontal line."""
    from qtextra.widgets.qt_separator import QtVertLine

    widget = QtVertLine(parent)
    if thin:
        widget.setObjectName("thin")
    if hide:
        widget.hide()
    return widget


def make_v_spacer(x: int = 40, y: int = 20) -> Qw.QSpacerItem:
    """Make a vertical QSpacerItem."""
    return Qw.QSpacerItem(x, y, Qw.QSizePolicy.Policy.Preferred, Qw.QSizePolicy.Policy.Expanding)


def make_h_spacer(x: int = 40, y: int = 20) -> Qw.QSpacerItem:
    """Make a horizontal QSpacerItem."""
    return Qw.QSpacerItem(x, y, Qw.QSizePolicy.Policy.Expanding, Qw.QSizePolicy.Policy.Preferred)


def make_stacked_widget(
    *widget: Qw.QWidget,
    parent: Qw.QWidget | None = None,
    index: int | None = None,
) -> Qw.QStackedWidget:
    """Make stacked widget."""
    stacked_widget = Qw.QStackedWidget(parent)
    for widget_ in widget:
        stacked_widget.addWidget(widget_)
    if index is not None:
        stacked_widget.setCurrentIndex(index)
    return stacked_widget


def make_progressbar(
    parent: Qw.QWidget | None,
    minimum: int = 0,
    maximum: int = 100,
    with_progress: bool = False,
) -> ty.Union[Qw.QProgressBar, QtLabeledProgressBar]:
    """Make progressbar."""
    if with_progress:
        from qtextra.widgets.qt_progress_eta import QtLabeledProgressBar

        widget = QtLabeledProgressBar(parent)
    else:
        widget = Qw.QProgressBar(parent)
    widget.setMinimum(minimum)
    widget.setMaximum(maximum)
    return widget


def make_advanced_collapsible(
    parent: Qw.QWidget,
    title: str = "Advanced options",
    allow_checkbox: bool = True,
    icon: IconType = "info",
    allow_icon: bool = False,
    func_icon: Callback | None = None,
    allow_warning: bool = False,
    warning_icon: IconType = "warning",
    collapsed: bool = True,
    **kwargs: ty.Any,
) -> QtCheckCollapsible:
    """Make a collapsible widget."""
    from qtextra.widgets.qt_collapsible import QtCheckCollapsible

    icon_func = kwargs.pop("icon_func", None)
    if icon_func:
        warnings.warn("`icon_func` is deprecated, use `func_icon` instead.", DeprecationWarning, stacklevel=2)
        func_icon = icon_func

    advanced_widget = QtCheckCollapsible(title, parent, icon=icon, warning_icon=warning_icon)
    advanced_widget.set_checkbox_visible(allow_checkbox)
    advanced_widget.set_icon_visible(allow_icon)
    advanced_widget.set_warning_visible(allow_warning)
    if func_icon:
        [advanced_widget.action_btn.clicked.connect(func_) for func_ in _validate_func(func_icon)]
    advanced_widget.collapse() if collapsed else advanced_widget.expand()
    return advanced_widget


def make_group_box(
    parent: Qw.QWidget | None,
    title: str,
    is_flat: bool = True,
    bold: bool = False,
    checkable: bool = False,
    value: bool = False,
    func: Callback | None = None,
) -> Qw.QGroupBox:
    """Make group box."""
    widget = Qw.QGroupBox(parent)
    widget.setFlat(is_flat)
    widget.setTitle(title)
    widget.setCheckable(checkable)
    widget.setChecked(value)
    if func:
        [widget.toggled.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_labelled_h_line(parent: Qw.QWidget | None, title: str) -> Qw.QHBoxLayout:
    """Make labelled line - similar to flat version of the group box."""
    layout = Qw.QHBoxLayout()
    layout.addWidget(make_label(parent, title), alignment=Qt.AlignmentFlag.AlignVCenter)
    layout.addWidget(make_h_line(parent), stretch=1, alignment=Qt.AlignmentFlag.AlignVCenter)
    return layout


def make_menu(
    parent: Qw.QWidget | None,
    title: str = "",
    menu: Qw.QMenu | None = None,
    func: Callback | None = None,
    func_hover: Callback | None = None,
) -> Qw.QMenu:
    """Make menu."""
    from qtextra.widgets.qt_action import _prepare_menu_icons

    widget = Qw.QMenu(parent)
    widget.setTitle(title)
    widget.aboutToShow.connect(partial(_prepare_menu_icons, widget))
    if func:
        [widget.triggered.connect(func_) for func_ in _validate_func(func)]
    if func_hover:
        [widget.hovered.connect(func_) for func_ in _validate_func(func_hover)]
    if menu:
        menu.addMenu(widget)
    return widget


_MenuT = ty.TypeVar("_MenuT", bound="Qw.QMenu | None")


def delete_menu(menu: Qw.QMenu) -> None:
    """Schedule deletion of a menu, its submenus, and the actions they hold.

    Parameters
    ----------
    menu : QMenu
        Menu that is no longer needed. It must not hold actions shared with other widgets.
    """
    for action in menu.actions():
        submenu = action.menu()
        if submenu is not None:
            delete_menu(submenu)
        else:
            action.deleteLater()
    menu.deleteLater()


def delete_menu_on_hide(menu: _MenuT) -> _MenuT:
    """Delete a menu built for a single use once it is hidden, and return the menu.

    A menu created with a parent lives as long as that parent, so a menu rebuilt on every click piles up as hidden
    windows. Deletion is deferred to the event loop, so the triggered action still runs. The actions and submenus of
    the menu are deleted with it, so do not use it for a menu that holds actions shared with other widgets.

    Parameters
    ----------
    menu : QMenu | None
        Menu about to be shown. ``None`` is returned unchanged.
    """
    if menu is not None:
        menu.aboutToHide.connect(partial(delete_menu, menu))
    return menu


def exec_dialog(dialog: Qw.QDialog) -> int:
    """Run a modal dialog, schedule its deletion, and return its result code.

    A dialog created with a parent is otherwise kept, hidden, for as long as that parent lives. Deletion is deferred
    to the event loop, so the widgets of the dialog can still be read by the caller after this function returns.

    Parameters
    ----------
    dialog : QDialog
        Dialog to run. It must not be used again once control returns to the event loop.
    """
    # `QDialog.exec` deletes a delete-on-close dialog before returning, which would make its widgets unreadable
    dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
    try:
        return dialog.exec()
    finally:
        dialog.deleteLater()


def make_menu_from_options(
    parent: Qw.QWidget,
    menu: Qw.QMenu,
    options: list[str | None],
    func: Callback | None,
) -> None:
    """Make menu of options."""
    func = _validate_func(func)
    for option in options:
        if option is None:
            menu.addSeparator()
            continue
        make_menu_item(parent, option, menu=menu, func=[partial(func_, option) for func_ in func])


def make_menu_item(
    parent: Qw.QWidget | None,
    title: str,
    shortcut: str | None = None,
    icon: str | QPixmap | None = None,
    menu: Qw.QMenu | None = None,
    status_tip: str | None = None,
    tooltip: str | None = None,
    checkable: bool = False,
    checked: bool = False,
    func: Callback | None = None,
    disabled: bool = False,
    insert: bool = False,
) -> QtQtaAction:
    """Make menu item."""
    from qtextra.widgets.qt_action import QtQtaAction

    widget = QtQtaAction(parent=parent)
    widget.setText(title)
    if shortcut is not None:
        widget.setShortcut(shortcut)
    if icon is not None:
        if isinstance(icon, str):
            widget.set_qta(icon)
        else:
            widget.setIcon(icon)
    if tooltip:
        widget.setToolTip(tooltip)
    if status_tip:
        widget.setStatusTip(status_tip)
    if checkable:
        widget.setCheckable(checkable)
        widget.setChecked(checked)
    if menu is not None:
        if insert and menu.actions():
            before = menu.actions()[0]
            menu.insertAction(before, widget)
        else:
            menu.addAction(widget)
    if func:
        [widget.triggered.connect(func_) for func_ in _validate_func(func)]
    if disabled:
        widget.setDisabled(disabled)
    return widget


def make_menu_group(parent: Qw.QWidget, *actions: Qw.QAction) -> Qw.QActionGroup:
    """Make actions group."""
    group = Qw.QActionGroup(parent)
    for action in actions:
        group.addAction(action)
    return group


def make_action(parent: Qw.QWidget, icon_name: IconType, tooltip: str, func: Callback | None = None) -> Qw.QAction:
    """Make action."""
    from qtextra.widgets.qt_action import QtQtaAction

    widget = QtQtaAction(parent)
    widget.set_qta(icon_name)
    widget.setToolTip(tooltip)
    if func:
        [widget.triggered.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_overlay_message(
    parent: Qw.QWidget | None,
    widget: Qw.QWidget,
    text: str = "",
    icon_name: IconType = "info",
    wrap: bool = True,
    dismiss_btn: bool = True,
    can_dismiss: bool = True,
    ok_btn: bool = False,
    ok_func=None,
    ok_text="OK",
) -> QtOverlayDismissMessage:
    """Add an overlay message to widget."""
    from qtextra.widgets.qt_overlay import QtOverlayDismissMessage

    _widget = QtOverlayDismissMessage(
        parent,
        text,
        icon_name,
        word_wrap=wrap,
        dismiss_btn=dismiss_btn,
        can_dismiss=can_dismiss,
        ok_btn=ok_btn,
        ok_func=ok_func,
        ok_text=ok_text,
    )
    _widget.set_widget(widget)
    return _widget


def make_notification_badge(
    parent: Qw.QWidget | None,
    widget: Qw.QWidget | None = None,
    state: BadgeState = "error",
    mode: BadgeMode = "dot",
    size: BadgeSize = "md",
    count: int | None = None,
    visible_when_zero: bool = False,
    auto_clear_on_click: bool = False,
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight,
) -> QtNotificationBadge:
    """Create a notification badge and optionally attach it to a widget."""
    from qtextra.widgets.qt_notification_badge import QtNotificationBadge

    return QtNotificationBadge(
        parent=parent,
        widget=widget,
        state=state,
        mode=mode,
        size=size,
        count=count,
        visible_when_zero=visible_when_zero,
        auto_clear_on_click=auto_clear_on_click,
        alignment=alignment,
    )


def make_run_bar(
    parent: Qw.QWidget | None,
    text: str = "Run",
    rerun_text: str = "Run again",
    shortcut: str | None = None,
    tooltip: str = "",
    func: Callback | None = None,
    func_cancel: Callback | None = None,
) -> QtRunBar:
    """Make a run button with cancel, progress and status."""
    from qtextra.widgets.qt_run_bar import QtRunBar

    widget = QtRunBar(parent=parent, text=text, rerun_text=rerun_text, shortcut=shortcut, tooltip=tooltip)
    if func:
        [widget.evt_run.connect(func_) for func_ in _validate_func(func)]
    if func_cancel:
        [widget.evt_cancel.connect(func_) for func_ in _validate_func(func_cancel)]
    return widget


def make_list_toolbar(
    parent: Qw.QWidget | None,
    list_widget: QtListWidget | QtListScrollWidget | None = None,
    search: bool = True,
    placeholder: str = "Search...",
) -> QtListToolbar:
    """Make a toolbar that selects, searches and sorts the rows of a list."""
    from qtextra.widgets.qt_list_toolbar import QtListToolbar

    return QtListToolbar(parent=parent, list_widget=list_widget, search=search, placeholder=placeholder)


def make_path_edit(
    parent: Qw.QWidget | None,
    mode: PathMode = "open_file",
    file_filter: str = "",
    multiple: bool = False,
    must_exist: bool = True,
    recent: RecentPaths | None = None,
    placeholder: str | None = None,
    required: bool = False,
    start_dir: PathLike | None = None,
    show_message: bool = True,
    func: Callback | None = None,
) -> QtPathEdit:
    """Make a row to choose a file or a folder."""
    from qtextra.widgets.qt_path_edit import QtPathEdit

    widget = QtPathEdit(
        parent=parent,
        mode=mode,
        file_filter=file_filter,
        multiple=multiple,
        must_exist=must_exist,
        recent=recent,
        placeholder=placeholder,
        required=required,
        start_dir=start_dir,
        show_message=show_message,
    )
    if func:
        [widget.evt_path_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_recent_list(
    parent: Qw.QWidget | None,
    store: RecentPaths | None = None,
    kind: str | None = None,
    func: Callback | None = None,
) -> QtRecentList:
    """Make a list of recently used files and folders."""
    from qtextra.widgets.qt_recent_list import QtRecentList

    widget = QtRecentList(parent=parent, store=store, kind=kind)
    if func:
        [widget.evt_open.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_range_edit(
    parent: Qw.QWidget | None,
    minimum: float = 0.0,
    maximum: float = 1.0,
    value: tuple[float, float] | None = None,
    decimals: int = 2,
    step: float | None = None,
    suffix: str = "",
    log: bool = False,
    show_slider: bool = True,
    func: Callback | None = None,
    func_committed: Callback | None = None,
) -> QtRangeEdit:
    """Make a (low, high) range editor.

    `func` follows every change, `func_committed` is called once the user has finished editing.
    """
    from qtextra.widgets.qt_range_edit import QtRangeEdit

    widget = QtRangeEdit(
        parent=parent,
        minimum=minimum,
        maximum=maximum,
        value=value,
        decimals=decimals,
        step=step,
        suffix=suffix,
        log=log,
        show_slider=show_slider,
    )
    if func:
        [widget.evt_value_changed.connect(func_) for func_ in _validate_func(func)]
    if func_committed:
        [widget.evt_value_committed.connect(func_) for func_ in _validate_func(func_committed)]
    return widget


def make_tolerance_edit(
    parent: Qw.QWidget | None,
    value: float | None = None,
    unit: str | None = None,
    reference: Reference = None,
    units: tuple[str | ToleranceUnit, ...] = ("%",),
    quantity: str = "",
    show_hint: bool = True,
    func: Callback | None = None,
) -> QtToleranceEdit:
    """Make a tolerance editor with a switch between `units`, e.g. `("%", "mm")`."""
    from qtextra.widgets.qt_tolerance_edit import QtToleranceEdit

    widget = QtToleranceEdit(
        parent=parent,
        value=value,
        unit=unit,
        reference=reference,
        units=units,
        quantity=quantity,
        show_hint=show_hint,
    )
    if func:
        [widget.evt_value_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_filter_builder(
    parent: Qw.QWidget | None,
    df: ty.Any = None,
    filters_path: str | Path | None = None,
    func: Callback | None = None,
) -> QtFilterBuilder:
    """Make a builder of table filters."""
    from qtextra.widgets.qt_filter_builder import QtFilterBuilder

    widget = QtFilterBuilder(parent=parent, df=df, filters_path=filters_path)
    if func:
        [widget.evt_filter_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_empty_state(
    parent: Qw.QWidget | None = None,
    target: Qw.QWidget | None = None,
    auto: bool = False,
) -> QtEmptyState:
    """Make a panel for empty, loading and error states.

    With `target`, the panel covers that widget and is deleted with it, so `parent` is ignored. `auto` needs an item
    view as the `target` and shows the empty state while its model has no rows.
    """
    from qtextra.widgets.qt_empty_state import QtEmptyState

    if target is not None:
        return QtEmptyState.attach(target, auto=auto)
    if auto:
        raise TypeError("auto=True needs a target.")
    return QtEmptyState(parent=parent)


def make_preset_bar(
    parent: Qw.QWidget | None,
    store: PresetStore,
    getter: ty.Callable[[], ty.Mapping[str, ty.Any]] | None = None,
    setter: ty.Callable[[ty.Mapping[str, ty.Any]], None] | None = None,
    preset: str | None = None,
    mode: PresetMode = "basic",
    show_mode: bool = False,
    func: Callback | None = None,
) -> QtPresetBar:
    """Make a bar to pick and save presets of parameter values."""
    from qtextra.widgets.qt_preset_bar import QtPresetBar

    widget = QtPresetBar(
        parent=parent,
        store=store,
        getter=getter,
        setter=setter,
        preset=preset,
        mode=mode,
        show_mode=show_mode,
    )
    if func:
        [widget.evt_preset_applied.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_review_bar(
    parent: Qw.QWidget | None,
    labels: ty.Sequence[ReviewLabel],
    items: ty.Iterable[ReviewItem | ty.Hashable] | None = None,
    auto_advance: bool = True,
    skip_reviewed: bool = False,
    compact: bool = False,
    func: Callback | None = None,
) -> QtReviewBar:
    """Make a bar to label items one by one. `func` is called with the item and its label."""
    from qtextra.widgets.qt_review_bar import QtReviewBar

    widget = QtReviewBar(
        parent=parent,
        labels=labels,
        items=items,
        auto_advance=auto_advance,
        skip_reviewed=skip_reviewed,
        compact=compact,
    )
    if func:
        [widget.evt_labelled.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_playback_bar(
    parent: Qw.QWidget | None,
    n_frames: int = 0,
    fps: float = 10,
    labels: Labels = None,
    func: Callback | None = None,
) -> QtPlaybackBar:
    """Make play, pause and step controls for a sequence of frames."""
    from qtextra.widgets.qt_playback_bar import QtPlaybackBar

    widget = QtPlaybackBar(parent=parent, n_frames=n_frames, fps=fps, labels=labels)
    if func:
        [widget.evt_frame_changed.connect(func_) for func_ in _validate_func(func)]
    return widget


def make_shortcut_sheet(
    window: Qw.QWidget,
    shortcut: str | None = "F1",
    entries: ty.Mapping[str, ty.Iterable[tuple[str, str]]] | None = None,
) -> ShortcutSheetController:
    """Add a sheet of keyboard shortcuts to a window.

    `entries` maps a group name to (keys, description) pairs for things without an action, e.g. mouse gestures.
    """
    from qtextra.widgets.qt_shortcut_sheet import QtShortcutSheet

    controller = QtShortcutSheet.install(window, shortcut)
    for group, group_entries in (entries or {}).items():
        controller.addEntries(group, group_entries)
    return controller


def make_input_popup(
    parent: Qw.QWidget | None,
    label: str,
    value: float | str | None,
    func: Callback | None = None,
    func_preview: Callback | None = None,
    **kwargs: ty.Any,
) -> QtInputPopup:
    """Make a popup to edit one value. Show it with `showNear`.

    With `items` in `kwargs` the popup is a choice, otherwise the type of `value` picks an integer, floating-point or
    text input. The other `kwargs` go to that constructor of `QtInputPopup`, e.g. `minimum` and `maximum`, which
    numbers require. `func` is called with the accepted value and `func_preview` while it is edited.
    """
    from qtextra.widgets.qt_input_popup import QtInputPopup

    if isinstance(value, bool):
        raise TypeError("A bool cannot be edited in an input popup, use a checkbox or toggle.")
    if "items" in kwargs:
        factory = QtInputPopup.choice
    elif isinstance(value, Integral):
        factory = QtInputPopup.integer
    elif isinstance(value, Real):
        factory = QtInputPopup.floating
    elif isinstance(value, str):
        factory = QtInputPopup.text
    else:
        raise TypeError(f"Cannot edit a value of type {type(value).__name__} without `items`.")
    widget = factory(parent, label, value=value, **kwargs)
    if func:
        [widget.evt_accepted.connect(func_) for func_ in _validate_func(func)]
    if func_preview:
        [widget.evt_preview.connect(func_) for func_ in _validate_func(func_preview)]
    return widget


def warn(parent: Qw.QWidget | None, message: str, title: str = "Warning") -> None:
    """Create a popup dialog with a warning message."""
    from qtpy.QtWidgets import QMessageBox

    dlg = QMessageBox(parent=parent)
    dlg.setIcon(QMessageBox.Icon.Warning)
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
    dlg.setWindowTitle(title)
    dlg.setText(message)
    dlg.exec()


def notification(
    parent: Qw.QWidget,
    title: str,
    message: str,
    position: ty.Literal["top", "bottom", "top_left", "top_right", "bottom_left", "bottom_right", "none"] = "top",
    is_closable: bool = False,
    duration: int = 5000,
    icon: ty.Literal["none", "debug", "info", "success", "warning", "error", "critical"] = "info",
    min_width: int = 0,
) -> None:
    """Show notification."""
    _make_notification_toast(
        parent,
        icon=icon,
        title=title,
        message=message,
        position=position,
        is_closable=is_closable,
        duration=duration,
        min_width=min_width,
    )


def _is_valid_widget(widget: Qw.QWidget | None) -> bool:
    """Return whether a Qt widget wrapper still points to a live widget."""
    if widget is None:
        return False
    try:
        widget.isVisible()
    except RuntimeError:
        return False
    return True


def _is_owned_by(widget: Qw.QWidget, owner: Qw.QWidget) -> bool:
    """Return whether a widget belongs to an owner parent chain."""
    parent = widget.parentWidget()
    while parent is not None:
        if parent is owner:
            return True
        parent = parent.parentWidget()
    return False


def _owned_top_level_dialogs(owner: Qw.QWidget) -> list[Qw.QDialog]:
    """Return visible top-level dialogs owned by a widget."""
    dialogs: list[Qw.QDialog] = []
    for widget in Qw.QApplication.topLevelWidgets():
        if not isinstance(widget, Qw.QDialog) or not widget.isVisible():
            continue
        if _is_owned_by(widget, owner):
            dialogs.append(widget)
    return dialogs


def restore_focus(window: Qw.QWidget | None, focus_widget: Qw.QWidget | None) -> None:
    """Restore window activation and widget focus after showing a popup notification."""
    if not _is_valid_widget(window):
        return

    app = Qw.QApplication.instance()
    if app is not None and app.activeWindow() is not window:
        window.activateWindow()
        window.raise_()

    if _is_valid_widget(focus_widget) and focus_widget.window() is window:
        focus_widget.setFocus(Qt.FocusReason.OtherFocusReason)


def _make_notification_toast(
    parent: Qw.QWidget,
    *,
    title: str,
    message: str,
    icon: ty.Literal["none", "debug", "info", "success", "warning", "error", "critical"] = "info",
    position: ty.Literal["top", "bottom", "top_left", "top_right", "bottom_left", "bottom_right", "none"] = "top",
    is_closable: bool = False,
    duration: int = 5000,
    min_width: int = 0,
) -> Qw.QWidget:
    """Create and show a focus-safe info toast."""
    from qtextra.widgets.qt_toast_info import QtInfoToast

    parent = get_current_parent(parent)
    app = Qw.QApplication.instance()
    focus_widget = app.focusWidget() if app is not None else None
    restore_window = parent.window()

    widget = QtInfoToast.new(
        icon=icon,
        title=title,
        content=message,
        position=position,
        is_closable=is_closable,
        duration=duration,
        parent=parent,
        min_width=min_width,
    )
    restore_focus(restore_window, focus_widget)
    QTimer.singleShot(0, partial(restore_focus, restore_window, focus_widget))
    return widget


def toast(
    parent: Qw.QWidget | None,
    title: str,
    message: str,
    func: ty.Callable | None = None,
    position: ty.Literal["top_right", "top_left", "bottom_right", "bottom_left"] = "top_right",
    icon: ty.Literal["none", "debug", "info", "success", "warning", "error", "critical"] = "none",
    duration: int = 5000,
) -> None:
    """Show notification."""
    from qtextra.widgets.qt_toast import QtToast

    if callable(func):
        func(message)
    QtToast(parent).show_message(title, message, position=position, icon=icon, duration=duration)


def toast_system(
    parent: Qw.QWidget | None,
    title: str,
    message: str,
    func: ty.Callable | None = None,
    position: ty.Literal["top_right", "top_left", "bottom_right", "bottom_left"] = "top_right",
    icon: ty.Literal["none", "debug", "info", "success", "warning", "error", "critical"] = "none",
    duration: int = 5000,
):
    """Alternative toast implementation."""
    from pyqttoast import Toast, ToastIcon, ToastPosition, ToastPreset

    from qtextra.config.theme import THEMES

    if callable(func):
        func(message)
    obj = Toast(parent)
    obj.setObjectName("Toast")
    obj.setTitle(title)
    obj.setText(message)
    obj.setDuration(duration)
    obj.setIcon(
        {
            "success": ToastIcon.SUCCESS,
            "warning": ToastIcon.WARNING,
            "error": ToastIcon.ERROR,
            "critical": ToastIcon.ERROR,
        }.get(icon, ToastIcon.INFORMATION),
    )
    obj.setShowIcon(icon != "none")
    obj.setPosition(
        {"top_right": ToastPosition.TOP_RIGHT, "top_left": ToastPosition.TOP_LEFT}.get(
            position,
            ToastPosition.BOTTOM_RIGHT,
        ),
    )
    obj.setAlwaysOnMainScreen(False)

    font = obj.getTitleFont()
    font.setPointSize(12)
    obj.setTitleFont(font)
    text = obj.getTextFont()
    text.setPointSize(10)
    obj.setTextFont(text)

    if not THEMES.is_dark:
        preset = {
            "success": ToastPreset.SUCCESS,
            "warning": ToastPreset.WARNING,
            "error": ToastPreset.ERROR,
            "critical": ToastPreset.ERROR,
        }.get(icon, ToastPreset.INFORMATION)
    else:
        preset = {
            "success": ToastPreset.SUCCESS_DARK,
            "warning": ToastPreset.WARNING_DARK,
            "error": ToastPreset.ERROR_DARK,
            "critical": ToastPreset.ERROR_DARK,
        }.get(icon, ToastPreset.INFORMATION_DARK)

    obj.applyPreset(preset)
    obj.show()
    return obj


def long_toast(
    parent: Qw.QWidget | None,
    title: str,
    message: str,
    duration: int = 10000,
    func: ty.Callable | None = None,
    position: ty.Literal["top_right", "top_left", "bottom_right", "bottom_left"] = "top_right",
    icon: ty.Literal["none", "debug", "info", "success", "warning", "error", "critical"] = "none",
):
    """Show notification."""
    from qtextra.widgets.qt_toast import QtToast

    if callable(func):
        func(message)
    QtToast(parent).show_message(title, message, duration=duration, position=position, icon=icon)


def open_filename(
    parent: Qw.QWidget | None,
    title: str = "Select file...",
    base_dir: str = "",
    file_filter: str = "*",
) -> str:
    """Get filename."""
    from qtpy.QtWidgets import QFileDialog

    filename, _ = QFileDialog.getOpenFileName(parent, title, base_dir, file_filter)
    return filename


def get_directories(parent: Qw.QWidget | None, title: str = "Select directories...", base_dir: str = "") -> list[str]:
    """Get directories."""
    from qtpy.QtWidgets import QAbstractItemView, QFileDialog, QListView, QTreeView

    file_dialog = QFileDialog(parent)
    file_dialog.setWindowTitle(title)
    file_dialog.setFileMode(QFileDialog.FileMode.Directory)
    file_dialog.setOption(QFileDialog.DontUseNativeDialog, True)
    file_view = file_dialog.findChild(QListView, "listView")

    # to make it possible to select multiple directories:
    if file_view:
        file_view.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
    f_tree_view = file_dialog.findChild(QTreeView)
    if f_tree_view:
        f_tree_view.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)

    paths = None
    if file_dialog.exec():
        paths = file_dialog.selectedFiles()
    return paths


def get_directory(
    parent: Qw.QWidget | None,
    title: str = "Select directory...",
    base_dir: PathLike | None = "",
    native: bool = True,
) -> str | None:
    """Get filename."""
    from qtpy.QtWidgets import QFileDialog

    options = QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks
    if not native:
        options = QFileDialog.ShowDirsOnly | QFileDialog.DontResolveSymlinks | QFileDialog.DontUseNativeDialog
    if base_dir is None:
        base_dir = ""

    return QFileDialog.getExistingDirectory(parent, title, str(base_dir), options=options)


def get_filename(
    parent: Qw.QWidget | None,
    title: str = "Save file...",
    base_dir: PathLike | None = "",
    file_filter: str = "*",
    base_filename: str | None = None,
    multiple: bool = False,
) -> str:
    """Get filename."""
    from qtpy.QtWidgets import QFileDialog

    if base_filename:
        base_dir = Path(base_dir) / base_filename
    if multiple:
        filename, _ = QFileDialog.getOpenFileNames(
            parent,
            title,
            str(base_dir) or "",
            file_filter,
        )
    else:
        filename, _ = QFileDialog.getOpenFileName(
            parent,
            title,
            str(base_dir) or "",
            file_filter,
        )
    return filename


def get_save_filename(
    parent: QObject | None,
    title: str = "Save file...",
    base_dir: PathLike | None = "",
    file_filter: str = "*",
    base_filename: str | None = None,
) -> str:
    """Get filename."""
    from qtpy.QtWidgets import QFileDialog

    if base_filename:
        base_dir = Path(base_dir) / base_filename
    filename, _ = QFileDialog.getSaveFileName(parent, title, str(base_dir) or "", file_filter)
    return filename


def get_filename_with_path(
    parent: Qw.QWidget | None,
    path: str,
    filename: str,
    message: str = "Please specify filename that should be used to save the data.",
    title: str = "Save file...",
    extension: str = "",
) -> str | None:
    """Get filename by asking for the filename but also combining it with path."""
    from pathlib import Path

    filename = get_text(value=filename, parent=parent, label=message, title=title)
    if filename:
        return str((Path(path) / filename).with_suffix(extension))
    return None


def get_color(
    parent: Qw.QWidget | None,
    color: str | np.ndarray | None = None,
    as_hex: bool = True,
    as_array: bool = False,
) -> np.ndarray:
    """Get color."""
    from qtpy.QtGui import QColor

    if as_array:
        as_hex = False
    if isinstance(color, str):
        color = QColor(color)
    elif isinstance(color, np.ndarray):
        color = QColor(*color.astype(int))

    # settings = get_settings()
    dlg = Qw.QColorDialog(parent)
    dlg.setCurrentColor(color)
    # for i, _color in enumerate(settings.visuals.color_scheme):
    #     dlg.setCustomColor(i, QColor(_color))
    new_color: ty.Union[str, np.ndarray] | None = None
    if dlg.exec():
        new_color = dlg.currentColor()
        if as_hex:
            new_color = new_color.name()
        if as_array:
            new_color = np.asarray([new_color.red(), new_color.green(), new_color.blue()]) / 255
    return new_color


def _get_confirm_dlg(
    parent: QObject | None,
    message: str,
    title: str = "Are you sure?",
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignLeft,
    color: bool = True,
    resizable: bool = False,
) -> bool:
    """Confirm action."""
    from qtpy.QtWidgets import QDialog

    dlg = QDialog(parent)
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)  # type: ignore[attr-defined]
    dlg.setObjectName("confirm_dialog")
    dlg.setMinimumSize(450, 300)
    dlg.setWindowTitle(title)
    layout = make_v_layout()
    layout.addWidget(make_label(dlg, message, enable_url=True, wrap=True, alignment=alignment), stretch=True)
    layout.addLayout(
        make_h_layout(
            make_btn(dlg, "Yes", func=dlg.accept, object_name="success_btn" if color else ""),
            make_btn(dlg, "No", func=dlg.reject, object_name="cancel_btn" if color else ""),
        ),
    )
    dlg.setLayout(layout)
    if not resizable:
        dlg.layout().setSizeConstraint(Qw.QLayout.SizeConstraint.SetFixedSize)
    return dlg


def confirm(
    parent: QObject | None,
    message: str,
    title: str = "Are you sure?",
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignHCenter,
    color: bool = True,
    resizable: bool = False,
) -> bool:
    """Confirm action."""
    dlg = _get_confirm_dlg(parent, message, title, alignment=alignment, color=color, resizable=resizable)
    return bool(dlg.exec())


def confirm_dont_ask_again(
    parent: QObject | None,
    message: str,
    title: str = "Are you sure?",
    config: ty.Any = None,
    attr: str = "",
    alignment: Qt.AlignmentFlag = Qt.AlignmentFlag.AlignHCenter,
    color: bool = True,
    resizable: bool = False,
) -> bool:
    """Confirm action."""
    if not config or not attr:
        func = None
        value = False
    else:

        def _update_config_flag(value: ty.Any) -> None:
            config.update(**{attr: bool(value)})

        func = _update_config_flag
        value = getattr(config, attr, False)

    dlg = _get_confirm_dlg(parent, message, title, alignment=alignment, color=color, resizable=resizable)
    layout = dlg.layout()
    layout.addWidget(make_checkbox(dlg, "Don't ask again", func=func, value=value))
    return bool(dlg.exec())


def choose(
    parent: QObject | None,
    options: dict[ty.Any, str] | list[str],
    text: str = "Please choose from available options.",
    orientation: Orientation = "vertical",
) -> ty.Any:
    """Chose from list."""
    from qtextra.widgets.qt_select_one import QtScrollablePickOption

    if isinstance(options, list):
        options = {opt: opt for opt in options}

    dlg = QtScrollablePickOption(parent, text, options, orientation=orientation)
    # the buttons of the dialog reference it, so it is not released on its own
    dlg.deleteLater()
    if dlg.exec():
        return dlg.option
    return None


def choose_from_list(
    parent: QObject | None,
    options: list[str],
    selected: list[str] | None = None,
    title: str = "Please choose from the list.",
    text: str = "",
    multiple: bool = True,
) -> list[str]:
    """Choose from list."""
    from qtextra.widgets.qt_select_multi import SelectionWidget

    dlg = SelectionWidget(parent, title=title, text=text, n_max=0 if multiple else 1)
    dlg.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    dlg.set_options(options, selected)
    if dlg.exec() == Qw.QDialog.DialogCode.Accepted:
        if not multiple and dlg.options:
            return dlg.options[0]
        return dlg.options
    return []


def choose_from_icon_list(
    parent: QObject | None,
    options: list[tuple[IconType, str]],
    selected: list[str] | None = None,
    title: str = "Please choose from the list.",
    text: str = "",
    multiple: bool = True,
    icon_size: tuple[int, int] = (24, 24),
) -> list[str] | str:
    """Choose one or more icons from a popup list."""
    from qtextra.widgets.qt_select_multi import IconSelectionWidget

    dlg = IconSelectionWidget(
        parent,
        title=title,
        text=text,
        allow_multiple=multiple,
        icon_size=icon_size,
    )
    dlg.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.Tool)
    dlg.set_options(options, selected)
    if dlg.exec() == Qw.QDialog.DialogCode.Accepted:
        if not multiple and dlg.selection:
            return dlg.selection[0]
        return dlg.selection or []
    return []


def warn_pretty(parent: Qw.QWidget | None, message: str, title: str = "Warning") -> bool:
    """Confirm action."""
    from qtpy.QtWidgets import QDialog

    dlg = QDialog(parent)
    dlg.setWindowFlags(dlg.windowFlags() | Qt.WindowType.WindowStaysOnTopHint)
    dlg.setObjectName("confirm_dialog")
    dlg.setMinimumSize(350, 200)
    dlg.setWindowTitle(title)
    layout = make_v_layout()
    layout.addWidget(make_label(dlg, message, enable_url=True, wrap=True), stretch=True)
    layout.addWidget(make_btn(dlg, "Ok", func=dlg.reject))
    dlg.setLayout(layout)
    return bool(dlg.exec())


def confirm_with_text(
    parent: Qw.QWidget,
    message: str = "Please confirm action by typing <b>confirm</b> to continue.",
    request: str = "confirm",
    title: str = "Please confirm...",
) -> bool:
    """Confirm action."""
    from qtextra.dialogs.qt_confirm import QtConfirmWithTextDialog

    if request not in message:
        if "<b>confirm</b>" not in message:
            raise ValueError(f"Request string ({request}) must be part of the message.")
        message = message.replace("<b>confirm</b>", f"<b>{request}</b>")
    dlg = QtConfirmWithTextDialog(parent, title, message, request)
    return bool(dlg.exec())


def get_text(parent: QObject | None, label: str = "New value", title: str = "Text", value: str = "") -> str | None:
    """Get text."""
    text, ok = Qw.QInputDialog.getText(parent, title, label, text=value)
    if ok:
        return text
    return None


def get_integer(
    parent: QObject | None,
    label: str = "New value",
    title: str = "Text",
    value: int = 1,
    minimum: int = 0,
    maximum: int = 100,
    step: int = 1,
) -> int | None:
    """Get text."""
    value, ok = Qw.QInputDialog.getInt(parent, title, label, value, minimum, maximum, step)
    if ok:
        return value
    return None


def get_double(
    parent: QObject | None,
    label: str = "New value",
    title: str = "Text",
    value: int = 1,
    minimum: float = 0,
    maximum: float = 100,
    n_decimals: int = 2,
    step: float = 0.01,
) -> float | None:
    """Get text."""
    value, ok = Qw.QInputDialog.getDouble(
        parent,
        title,
        label,
        value=value,
        min=minimum,
        max=maximum,
        decimals=n_decimals,
        step=step,
    )
    if ok:
        return value
    return None


@contextmanager
def qt_signals_blocked(*obj: Qw.QWidget, block_signals: bool = True) -> None:
    """Context manager to temporarily block signals from `obj`."""
    if not block_signals:
        yield
    else:
        [_obj.blockSignals(True) for _obj in obj]
        yield
        [_obj.blockSignals(False) for _obj in obj]


@contextmanager
def event_hook_removed() -> None:
    """Context manager to temporarily remove the PyQt input hook."""
    from qtpy import QtCore

    if hasattr(QtCore, "pyqtRemoveInputHook"):
        QtCore.pyqtRemoveInputHook()
    try:
        yield
    finally:
        if hasattr(QtCore, "pyqtRestoreInputHook"):
            QtCore.pyqtRestoreInputHook()


def safe_float(text: float, default: float = 0.0) -> float:
    """Convert text to float safely."""
    try:
        value = float(text)
    except (ValueError, TypeError):
        value = default
    return value


def enable_with_opacity(
    obj,
    widget_list: ty.Union[ty.Iterable[str], ty.Iterable[Qw.QWidget]],
    enabled: bool,
    min_opacity: float = 0.75 if IS_MAC else 0.5,
):
    """Enable widgets."""
    warnings.warn(
        "`enable_with_opacity` is deprecated, use `disable_widgets` instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    disable_with_opacity(obj, *widget_list, disabled=not enabled, min_opacity=min_opacity)


def disable_with_opacity(
    obj: Qw.QWidget,
    widget_list: ty.Union[ty.Iterable[str], ty.Iterable[Qw.QWidget]],
    disabled: bool,
    min_opacity: float = 0.75 if IS_MAC else 0.5,
) -> None:
    """Set enabled state on a list of widgets. If disabled, decrease opacity."""
    warnings.warn(
        "`disable_with_opacity` is deprecated, use `disable_widgets` instead.",
        DeprecationWarning,
        stacklevel=2,
    )
    disable_widgets(
        *[getattr(obj, wdg) if isinstance(wdg, str) else wdg for wdg in widget_list],
        disabled=disabled,
        min_opacity=min_opacity,
    )


def disable_widgets(*objs: Qw.QWidget, disabled: bool, min_opacity: float = 0.75 if IS_MAC else 0.5) -> None:
    """Set an enabled state on a list of widgets. If disabled, decrease opacity."""
    for wdg in objs:
        wdg.setEnabled(not disabled)
        op = None
        if disabled:
            op = Qw.QGraphicsOpacityEffect(wdg)
            op.setOpacity(min_opacity if disabled else 1.0)
        if wdg.graphicsEffect() is not None and disabled:
            wdg.graphicsEffect().setEnabled(False)
        wdg.setGraphicsEffect(op)


def hide_widgets(*objs: Qw.QWidget, hidden: bool) -> None:
    """Set enabled state on a list of widgets. If disabled, decrease opacity."""
    for wdg in objs:
        wdg.setVisible(not hidden)


def set_opacity(widget, disabled: bool, min_opacity: float = 0.75 if IS_MAC else 0.5) -> None:
    """Set opacity on object."""
    op = Qw.QGraphicsOpacityEffect(widget)
    op.setOpacity(min_opacity if disabled else 1.0)
    widget.setEnabled(not disabled)
    widget.setGraphicsEffect(op)


def make_spacer_widget(
    horz: Qw.QSizePolicy.Policy = Qw.QSizePolicy.Policy.Preferred,
    vert: Qw.QSizePolicy.Policy = Qw.QSizePolicy.Policy.Expanding,
) -> Qw.QWidget:
    """Make widget that fills space."""
    spacer = Qw.QWidget()
    spacer.setObjectName("toolbarSpacer")
    spacer.setSizePolicy(horz, vert)
    return spacer


def make_horizontal_spacer() -> Qw.QWidget:
    """Make widget that fills space."""
    return make_spacer_widget(horz=Qw.QSizePolicy.Policy.Expanding, vert=Qw.QSizePolicy.Policy.Minimum)


def make_vertical_spacer() -> Qw.QWidget:
    """Make widget that fills space."""
    return make_spacer_widget(horz=Qw.QSizePolicy.Policy.Minimum, vert=Qw.QSizePolicy.Policy.Expanding)


def add_flash_animation(
    widget: Qw.QWidget,
    duration: int = 300,
    color: np.ndarray | tuple[float, ...] = (0.5, 0.5, 0.5, 0.5),
    n_loop: int = 1,
) -> None:
    """Add flash animation to widget to highlight certain action (e.g. taking a screenshot).

    Parameters
    ----------
    widget : QWidget
        Any Qt widget.
    duration : int
        Duration of the flash animation.
    color : Array
        Color of the flash animation. By default, we use light gray.
    n_loop : int
        Number of times the animation should flash.

    """
    from koyo.color import transform_color

    remove_flash_animation(widget)

    color = transform_color(color)[0]
    color = (255 * color).astype("int")

    effect = Qw.QGraphicsColorizeEffect(widget)
    widget.setGraphicsEffect(effect)

    widget._flash_animation = QPropertyAnimation(effect, b"color")
    widget._flash_animation.setStartValue(QColor(0, 0, 0, 0))
    widget._flash_animation.setEndValue(QColor(0, 0, 0, 0))
    widget._flash_animation.setLoopCount(n_loop)

    # let's make sure to remove the animation from the widget because
    # if we don't, the widget will actually be black and white.
    widget._flash_animation.finished.connect(partial(remove_flash_animation, widget))
    widget._flash_cleanup_timer = QTimer(widget)
    widget._flash_cleanup_timer.setSingleShot(True)
    widget._flash_cleanup_timer.timeout.connect(partial(remove_flash_animation, widget))

    widget._flash_animation.setDuration(duration)
    widget._flash_animation.setKeyValueAt(0.5, QColor(*color))
    widget._flash_animation.start()
    widget._flash_cleanup_timer.start(max(duration * max(n_loop, 1) + 100, 150))


def add_highlight_animation(widget: Qw.QWidget, n_flashes: int = 3, duration: float = 250):
    """Add multiple rounds of flashes to widget."""
    remove_flash_animation(widget)

    effect = Qw.QGraphicsColorizeEffect(widget)
    widget.setGraphicsEffect(effect)

    widget._flash_animation = QPropertyAnimation(effect, b"color")
    widget._flash_animation.setStartValue(QColor(0, 0, 0, 0))
    widget._flash_animation.setEndValue(QColor(0, 0, 0, 0))
    widget._flash_animation.setLoopCount(n_flashes)

    # let's make sure to remove the animation from the widget because
    # if we don't, the widget will actually be black and white.
    widget._flash_animation.finished.connect(partial(remove_flash_animation, widget))
    widget._flash_cleanup_timer = QTimer(widget)
    widget._flash_cleanup_timer.setSingleShot(True)
    widget._flash_cleanup_timer.timeout.connect(partial(remove_flash_animation, widget))

    widget._flash_animation.setDuration(duration)
    widget._flash_animation.setKeyValueAt(0.5, QColor(255, 255, 255, 255))
    widget._flash_animation.start()
    widget._flash_cleanup_timer.start(max(int(duration * max(n_flashes, 1)) + 100, 150))


def remove_flash_animation(widget: Qw.QWidget):
    """Remove flash animation from widget.

    Parameters
    ----------
    widget : QWidget
        Any Qt widget.
    """
    widget.setGraphicsEffect(None)
    if hasattr(widget, "_flash_animation"):
        with suppress(RuntimeError):
            widget._flash_animation.stop()
        del widget._flash_animation
    if hasattr(widget, "_flash_cleanup_timer"):
        with suppress(RuntimeError):
            widget._flash_cleanup_timer.stop()
        del widget._flash_cleanup_timer


def expand_animation(
    stack: Qw.QWidget | Qw.QStackedWidget,
    start_width: int,
    end_width: int,
    duration: int = 500,
) -> None:
    """Create expand animation."""
    animation = QPropertyAnimation(stack, b"maximumWidth")
    # animation = QPropertyAnimation(stack, b"minimumWidth")
    stack._animation = animation  # type: ignore[union-attr]
    stack._animation.finished.connect(partial(remove_expand_animation, stack))  # type: ignore[union-attr]
    animation.setDuration(duration)
    animation.setLoopCount(1)
    animation.setStartValue(start_width)
    animation.setEndValue(end_width)
    animation.setEasingCurve(QEasingCurve.Type.InOutQuart)
    animation.start()


def remove_expand_animation(widget: Qw.QWidget) -> None:
    """Remove an expand animation from widget."""
    widget.setGraphicsEffect(None)
    if hasattr(widget, "_animation"):
        del widget._animation


def make_loading_gif(
    parent: Qw.QWidget | None,
    which: str | GifOption = "infinity",
    size: tuple[int, int] = (20, 20),
    retain_size: bool = True,
    hide: bool = False,
    tooltip: str = "",
) -> tuple[Qw.QLabel, QMovie]:
    """Make QMovie animation using GIF."""
    from qtextra.assets import LOADING_GIFS

    opts = ", ".join(LOADING_GIFS.keys())
    assert which.lower() in LOADING_GIFS, f"Incorrect gif selected - please select one of available options: '{opts}'"

    path = str(LOADING_GIFS[which])
    label, movie = make_gif_label(parent, path, size=size)
    if retain_size:
        set_retain_hidden_size_policy(label)
    if hide:
        label.hide()
    label.setToolTip(tooltip)
    return label, movie


def make_gif_label(
    parent: Qw.QWidget | None,
    path: str,
    size: tuple[int, int] = (20, 20),
    start: bool = True,
) -> tuple[Qw.QLabel, QMovie]:
    """Make QMovie animation and place it in the label."""
    label = Qw.QLabel("Loading...", parent=parent)
    label.setObjectName("loading_gif")
    label.setScaledContents(True)
    movie = QMovie(path)
    if size is not None:
        label.setMaximumSize(*size)
        movie.setScaledSize(QSize(*size))
    label.setMovie(movie)
    if start:
        movie.start()
    return label, movie


def make_scroll_area(
    parent: Qw.QWidget | None,
    vertical: Qt.ScrollBarPolicy = Qt.ScrollBarPolicy.ScrollBarAsNeeded,
    horizontal: Qt.ScrollBarPolicy = Qt.ScrollBarPolicy.ScrollBarAsNeeded,
) -> tuple[Qw.QWidget, Qw.QScrollArea]:
    """Make scroll area."""
    scroll = Qw.QScrollArea()
    scroll.setWidgetResizable(True)
    scroll.setVerticalScrollBarPolicy(vertical)
    scroll.setHorizontalScrollBarPolicy(horizontal)
    scroll.setSizePolicy(Qw.QSizePolicy.Policy.Expanding, Qw.QSizePolicy.Policy.Expanding)

    inner = Qw.QWidget(scroll)
    scroll.setWidget(inner)
    return inner, scroll


def fit_window_to_scroll_area(
    window: Qw.QWidget,
    scroll_area: Qw.QScrollArea,
    max_fraction: float = 0.75,
    min_width: int = 0,
    padding: tuple[int, int] = (0, 0),
) -> None:
    """Resize ``window`` so that ``scroll_area`` shows all of its content without scrolling.

    ``QScrollArea`` caps its size hint (and caches it before the stylesheet is applied), so dialogs built around one
    tend to open too small and show a scrollbar even when there is plenty of space. This resizes the window to fit the
    content instead, up to ``max_fraction`` of the available screen size, beyond which the scroll area scrolls.

    Call it once the window's layout is set up and polished, e.g. at the start of ``showEvent``. It assumes that
    ``scroll_area`` is the only widget in the window's layout that takes up extra height, otherwise the window may end up
    slightly too small.

    Parameters
    ----------
    window : QWidget
        Top-level window (e.g. dialog) that contains ``scroll_area`` in its layout.
    scroll_area : QScrollArea
        Scroll area whose content should be fully visible.
    max_fraction : float
        Largest fraction of the available screen width/height the window may occupy.
    min_width : int
        Minimum width of the window, as long as it fits on the screen.
    padding : tuple[int, int]
        Extra width and height to add to the window size, e.g. to account for margins.
    """
    content, layout = scroll_area.widget(), window.layout()
    if content is None or layout is None:
        return
    window.ensurePolished()
    parent = window.parentWidget()
    screen = (parent.window() if parent else window).screen() or Qw.QApplication.primaryScreen()
    available = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
    max_width = int(available.width() * max_fraction)
    max_height = int(available.height() * max_fraction)

    def _resize(width: int, height: int) -> None:
        window.resize(width, height)
        layout.invalidate()
        layout.activate()

    pad_width, pad_height = padding
    frame = 2 * scroll_area.frameWidth()
    scrollbar_width = scroll_area.verticalScrollBar().sizeHint().width()
    _resize(min(max(window.width(), min_width), max_width), window.height())

    # widen the window until the content fits horizontally
    extra_width = max(content.sizeHint().width() + frame - scroll_area.width(), 0)
    _resize(min(window.width() + extra_width, max_width), window.height())

    # grow or shrink the window so that the content fits vertically
    content_width = scroll_area.width() - frame + pad_width
    # height-for-width can underestimate (e.g. wrapping buttons that ignore their padding), so take the largest estimate
    content_height = max(
        content.heightForWidth(content_width) if content.hasHeightForWidth() else -1,
        content.sizeHint().height(),
        content.minimumSizeHint().height(),
    )
    if content.sizeHint().width() > content_width:
        # the content is too wide for the screen and will scroll horizontally
        content_height += scroll_area.horizontalScrollBar().sizeHint().height()
    height = window.height() + content_height + frame - scroll_area.height() + pad_height
    if height > max_height:
        # the content will scroll, so make room for the scrollbar
        height = max_height
        _resize(min(window.width() + scrollbar_width, max(max_width, window.width())), height)
    else:
        _resize(window.width(), height)


def make_gif(
    which: str | GifOption = "confirm_close",
    size: tuple[int, int] = (20, 20),
    start: bool = True,
) -> QMovie:
    """Make movie."""
    from qtextra.assets import LOADING_GIFS

    opts = ", ".join(LOADING_GIFS.keys())
    assert which.lower() in LOADING_GIFS, f"Incorrect gif selected - please select one of available options: '{opts}'"

    path = str(LOADING_GIFS[which])
    movie = QMovie(path)
    if size is not None:
        movie.setScaledSize(QSize(*size))
    if start:
        movie.start()
    return movie


def make_progress_widget(
    widget,
    tooltip: str = "Click here to cancel the task.",
    with_progress: bool = False,
    with_cancel: bool = True,
    with_layout: bool = True,
) -> tuple[Qw.QHBoxLayout | None, Qw.QWidget, Qw.QProgressBar | QtLabeledProgressBar, Qw.QPushButton | None]:
    """Create a progress widget and all other elements."""
    if with_cancel and not with_layout:
        raise ValueError("Cannot have cancel button without layout.")

    progress_widget = Qw.QWidget(widget)
    progress_widget.hide()
    progress_bar = make_progressbar(progress_widget, with_progress=with_progress)

    if with_layout:
        progress_layout = Qw.QHBoxLayout(progress_widget)
        progress_layout.addWidget(progress_bar, stretch=True, alignment=Qt.AlignmentFlag.AlignVCenter)
    else:
        progress_layout = None
    if with_cancel:
        cancel_btn = make_qta_btn(progress_widget, "cross_full", tooltip=tooltip)
        progress_layout.addWidget(cancel_btn, alignment=Qt.AlignmentFlag.AlignVCenter)
    else:
        cancel_btn = None
    return progress_layout, progress_widget, progress_bar, cancel_btn


def make_auto_update_layout(parent: Qw.QWidget, func: ty.Callable):
    """Make layout."""
    widget = make_btn(parent, "Update")
    if func:
        [widget.clicked.connect(func_) for func_ in _validate_func(func)]

    auto_update_check = make_checkbox(parent, "Auto-update")

    def _sync_auto_update_state(check: int) -> None:
        disable_widgets(widget, disabled=bool(check))

    auto_update_check.stateChanged.connect(_sync_auto_update_state)
    auto_update_check.setChecked(True)

    layout = make_h_layout(widget, auto_update_check, stretch_id=(0,))
    return widget, auto_update_check, layout


def make_line_label(parent: Qw.QWidget | None, text: str, bold: bool = False) -> Qw.QHBoxLayout:
    """Make layout with `--- TEXT ---` which looks pretty nice."""
    return make_h_layout(
        make_h_line(parent),
        make_label(parent, text, bold=bold),
        make_h_line(parent),
        stretch_id=(0, 2),
    )


def parse_link_to_link_tag(link: str, desc_text: str | None = None) -> str:
    """Parse text link to change the color so it appears more reasonably in dark theme/."""
    from qtextra.config.theme import THEMES

    if desc_text is None:
        desc_text = link

    return f"""<a href="{link}" style="color: {THEMES.get_theme_color(key="text")}">{desc_text}</a>"""


def parse_path_to_link_tag(path: str, desc_text: PathLike | None = None) -> str:
    """Parse text link to change the color, so it appears more reasonably in dark theme."""
    import pathlib

    from qtextra.config.theme import THEMES

    if desc_text is None:
        desc_text = path

    path = str(pathlib.Path(path).as_uri())
    return f"""<a href="{path}" style="color: {THEMES.get_theme_color(key="text")}">{desc_text}</a>"""


def clear_layout(layout: Qw.QLayout) -> None:
    """Clear layout."""
    if hasattr(layout, "count"):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            else:
                clear_layout(item.layout())


def collect_layout_widgets(layout: Qw.QLayout):
    """Remove widgets from layout without destroying them."""
    widgets = []

    def _collect_widgets(_layout):
        if hasattr(_layout, "count"):
            while _layout.count():
                item = _layout.takeAt(0)
                widget = item.widget()
                if widget is not None:
                    _layout.removeWidget(widget)
                    widgets.append(widget)
                else:
                    _collect_widgets(item.layout())

    _collect_widgets(layout)
    return widgets


def parse_value_to_html(desc: str, value) -> str:
    """Parse value."""
    return f"<p><strong>{desc}</strong> {value}</p>"


def parse_title_message_to_html(title: str, message: str = ""):
    """Parse title and message to HTML.

    The final text will be formatted in such a way as the title is bold and the message is in standard font, separated
    by a new line.
    """
    return f"<strong>{title}</strong><p>{message}</p>"


def get_icon_from_img(path: PathLike) -> QIcon | None:
    """Get icon
    any type.

    Parameters
    ----------
    path: str
        relative or absolute path to the image file

    Returns
    -------
    icon : QIcon
        icon obtained
    """
    if not Path(path).exists():
        return None

    icon = QIcon()
    icon.addPixmap(QPixmap(str(path)), QIcon.Mode.Normal, QIcon.State.Off)
    return icon


def disconnect_event(widget: Qw.QWidget, evt_name, func):
    """Safely disconnect event without raising RuntimeError."""
    with suppress(RuntimeError):
        getattr(widget, evt_name).disconnect(func)


def get_main_window(parent: Qw.QWidget | None = None) -> Qw.QMainWindow | None:
    """Get main window."""
    app = Qw.QApplication.instance()
    if app:
        for i in app.topLevelWidgets():
            if isinstance(i, Qw.QMainWindow):  # pragma: no cover
                return i
    return parent


def get_parent(parent: QObject | None = None) -> Qw.QWidget | None:
    """Get top level parent."""
    if parent is None:
        app = Qw.QApplication.instance()
        if app:
            for i in app.topLevelWidgets():
                if isinstance(i, Qw.QMainWindow):  # pragma: no cover
                    parent = i
                    break
    return parent


def get_current_parent(fallback: Qw.QWidget) -> Qw.QWidget:
    """
    Return the best parent for a new dialog:
    1. active modal dialog, if one exists.
    2. active window, if one exists.
    3. optional fallback, e.g. your main window.
    """
    app = Qw.QApplication.instance()
    if app is None:
        return fallback

    parent = app.activeModalWidget()
    if isinstance(parent, Qw.QWidget):
        return parent

    owner = fallback.window()
    owned_dialogs = _owned_top_level_dialogs(owner)
    parent = app.activeWindow()
    if isinstance(parent, Qw.QDialog) and parent in owned_dialogs:
        return parent
    if owned_dialogs:
        return owned_dialogs[-1]
    if isinstance(parent, Qw.QWidget):
        return parent
    return fallback


def trim_dialog_size(dlg: Qw.QWidget) -> tuple[int, int]:
    """Trim dialog size and retrieve new size."""
    win = get_parent(None)
    sh = dlg.sizeHint()
    cw, ch = sh.width(), sh.height()
    if win:
        win_size = win.sizeHint()
        mw, mh = win_size.width(), win_size.height()
        if cw > mw:
            cw = mw - 50
        if ch > mh:
            ch = mh - 50
    return cw, ch


def style_form_layout(layout: Qw.QFormLayout) -> None:
    """Override certain styles for macOS."""
    from koyo.system import IS_MAC

    if IS_MAC:
        layout.setVerticalSpacing(4)


def _popup_size(widget_to_show: Qw.QWidget) -> QSize:
    """Return the effective popup size used for placement."""
    return (
        widget_to_show.sizeHint().expandedTo(widget_to_show.minimumSizeHint()).expandedTo(widget_to_show.minimumSize())
    )


def _clamp_popup_position(pos: QPoint, sz_hint: QSize, available_geo: QRect) -> QPoint:
    """Clamp the popup position to the available screen geometry."""
    min_x = available_geo.left()
    max_x = available_geo.right() - sz_hint.width() + 1
    min_y = available_geo.top()
    max_y = available_geo.bottom() - sz_hint.height() + 1
    return QPoint(min(max(pos.x(), min_x), max_x), min(max(pos.y(), min_y), max_y))


def _place_popup_adjacent_to_rect(
    anchor_rect: QRect,
    sz_hint: QSize,
    available_geo: QRect,
    side: str,
    x_offset: int = 0,
    y_offset: int = 0,
) -> QPoint:
    """Place the popup adjacent to the anchor, flipping sides when needed."""
    centered_x = int(anchor_rect.center().x() - sz_hint.width() / 2 + x_offset)
    centered_y = int(anchor_rect.center().y() - sz_hint.height() / 2 + y_offset)

    if side == "right":
        preferred = QPoint(int(anchor_rect.right() + 1 + x_offset), centered_y)
        fallback = QPoint(int(anchor_rect.left() - sz_hint.width() - x_offset), centered_y)
        fits_preferred = preferred.x() + sz_hint.width() <= available_geo.right() + 1
        fits_fallback = fallback.x() >= available_geo.left()
    elif side == "left":
        preferred = QPoint(int(anchor_rect.left() - sz_hint.width() - x_offset), centered_y)
        fallback = QPoint(int(anchor_rect.right() + 1 + x_offset), centered_y)
        fits_preferred = preferred.x() >= available_geo.left()
        fits_fallback = fallback.x() + sz_hint.width() <= available_geo.right() + 1
    elif side == "above":
        preferred = QPoint(centered_x, int(anchor_rect.top() - sz_hint.height() - y_offset))
        fallback = QPoint(centered_x, int(anchor_rect.bottom() + 1 + y_offset))
        fits_preferred = preferred.y() >= available_geo.top()
        fits_fallback = fallback.y() + sz_hint.height() <= available_geo.bottom() + 1
    elif side == "below":
        preferred = QPoint(centered_x, int(anchor_rect.bottom() + 1 + y_offset))
        fallback = QPoint(centered_x, int(anchor_rect.top() - sz_hint.height() - y_offset))
        fits_preferred = preferred.y() + sz_hint.height() <= available_geo.bottom() + 1
        fits_fallback = fallback.y() >= available_geo.top()
    else:
        raise ValueError(f"Unsupported side: {side}")

    if fits_preferred:
        pos = preferred
    elif fits_fallback:
        pos = fallback
    else:
        pos = preferred
    return _clamp_popup_position(pos, sz_hint, available_geo)


def show_above_mouse(widget_to_show: Qw.QWidget, show: bool = True, x_offset: int = 0, y_offset: int = 0) -> None:
    """Show the popup dialog above the mouse cursor position."""
    cursor_pos = QCursor().pos()
    sz_hint = _popup_size(widget_to_show)
    screen = Qw.QApplication.screenAt(cursor_pos)
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(
        QRect(cursor_pos, QSize(1, 1)), sz_hint, available_geo, "above", x_offset, y_offset
    )
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_below_mouse(widget_to_show: Qw.QWidget, show: bool = True, x_offset: int = 0, y_offset: int = 0) -> None:
    """Show the popup dialog below the mouse cursor position."""
    cursor_pos = QCursor().pos()
    sz_hint = _popup_size(widget_to_show)
    screen = Qw.QApplication.screenAt(cursor_pos)
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(
        QRect(cursor_pos, QSize(1, 1)), sz_hint, available_geo, "below", x_offset, y_offset
    )
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_left_of_mouse(widget_to_show: Qw.QWidget, show: bool = True, x_offset: int = 0, y_offset: int = 0) -> None:
    """Show the popup dialog left of the mouse cursor position."""
    cursor_pos = QCursor().pos()
    sz_hint = _popup_size(widget_to_show)
    screen = Qw.QApplication.screenAt(cursor_pos)
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(
        QRect(cursor_pos, QSize(1, 1)), sz_hint, available_geo, "left", x_offset, y_offset
    )
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_right_of_mouse(widget_to_show: Qw.QWidget, show: bool = True, x_offset: int = 0, y_offset: int = 0) -> None:
    """Show the popup dialog to the right of the mouse cursor position."""
    cursor_pos = QCursor().pos()
    sz_hint = _popup_size(widget_to_show)
    screen = Qw.QApplication.screenAt(cursor_pos)
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(
        QRect(cursor_pos, QSize(1, 1)), sz_hint, available_geo, "right", x_offset, y_offset
    )
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_on_mouse(widget_to_show: Qw.QWidget, show: bool = True) -> None:
    """Show the popup dialog in the center of mouse cursor position."""
    pos = QCursor().pos()
    sz_hint = widget_to_show.sizeHint()
    widget_height = max(sz_hint.height(), widget_to_show.minimumHeight()) / 4
    widget_width = max(sz_hint.width(), widget_to_show.minimumWidth()) / 2
    pos -= QPoint(int(widget_width), int(widget_height))
    pos = check_if_outside_for_mouse(pos, sz_hint)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def check_if_outside_for_mouse(pos: QPoint, sz_hint: QSize) -> QPoint:
    """Show a popup dialog centered near the mouse cursor, ensuring it stays on-screen."""
    # Determine the screen at the current mouse position
    screen = Qw.QApplication.screenAt(QCursor().pos())
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    return _clamp_popup_position(pos, sz_hint, available_geo)


def show_in_center_of_screen(widget_to_show: Qw.QWidget, show: bool = True) -> None:
    """Show a popup dialog in the center of the screen."""
    screen = Qw.QApplication.screenAt(QCursor().pos())
    if not screen:
        screen = Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = QPoint(available_geo.center())
    sz_hint = widget_to_show.sizeHint()
    pos -= QPoint(int(sz_hint.width() / 2), int(sz_hint.height()))
    pos = check_if_outside_for_mouse(pos, sz_hint)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_in_center_of_widget(
    widget_to_show: Qw.QWidget,
    parent: Qw.QWidget,
    show: bool = True,
    x_offset: int = 0,
    y_offset: int = 0,
) -> None:
    """Show a popup dialog centered on the widget."""
    rect = parent.rect()
    pos = parent.mapToGlobal(QPoint(int(rect.left() + rect.width() / 2), int(rect.top() + rect.height() / 2)))
    sz_hint = _popup_size(widget_to_show)
    widget_height = sz_hint.height() / 2
    widget_width = sz_hint.width() / 2
    pos -= QPoint(int(widget_width - x_offset), int(widget_height - y_offset))
    pos = check_if_outside_for_widget(parent, pos, sz_hint)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_right_of_widget(
    widget_to_show: Qw.QWidget,
    parent: Qw.QWidget,
    show: bool = True,
    x_offset: int = 0,
    y_offset: int = 0,
) -> None:
    """Show a popup dialog to the right of the widget."""
    rect = parent.rect()
    top_left = parent.mapToGlobal(rect.topLeft())
    parent_rect = QRect(top_left, rect.size())
    sz_hint = _popup_size(widget_to_show)

    screen = parent.window().screen() if parent.window() else Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(parent_rect, sz_hint, available_geo, "right", x_offset, y_offset)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_left_of_widget(
    widget_to_show: Qw.QWidget,
    parent: Qw.QWidget,
    show: bool = True,
    x_offset: int = 0,
    y_offset: int = 0,
) -> None:
    """Show a popup dialog to the left of the widget."""
    rect = parent.rect()
    top_left = parent.mapToGlobal(rect.topLeft())
    parent_rect = QRect(top_left, rect.size())
    sz_hint = _popup_size(widget_to_show)
    screen = parent.window().screen() if parent.window() else Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(parent_rect, sz_hint, available_geo, "left", x_offset, y_offset)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_above_widget(
    widget_to_show: Qw.QWidget,
    parent: Qw.QWidget,
    show: bool = True,
    x_offset: int = 0,
    y_offset: int = 0,
) -> None:
    """Show popup dialog above the widget."""
    rect = parent.rect()
    top_left = parent.mapToGlobal(rect.topLeft())
    parent_rect = QRect(top_left, rect.size())
    sz_hint = _popup_size(widget_to_show)
    screen = parent.window().screen() if parent.window() else Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(parent_rect, sz_hint, available_geo, "above", x_offset, y_offset)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def show_below_widget(
    widget_to_show: Qw.QWidget,
    parent: Qw.QWidget,
    show: bool = True,
    x_offset: int = 0,
    y_offset: int = 0,
) -> None:
    """Show popup dialog below the widget."""
    rect = parent.rect()
    top_left = parent.mapToGlobal(rect.topLeft())
    parent_rect = QRect(top_left, rect.size())
    sz_hint = _popup_size(widget_to_show)
    screen = parent.window().screen() if parent.window() else Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    pos = _place_popup_adjacent_to_rect(parent_rect, sz_hint, available_geo, "below", x_offset, y_offset)
    widget_to_show.move(pos)
    if show:
        widget_to_show.show()


def check_if_outside_for_widget(parent: Qw.QWidget, pos: QPoint, sz_hint: QSize) -> QPoint:
    """Check if widget is outside the screen."""
    # Determine which screen the parent is on and get its available geometry
    screen = parent.window().screen() if parent.window() else Qw.QApplication.primaryScreen()
    available_geo = screen.availableGeometry()
    return _clamp_popup_position(pos, sz_hint, available_geo)


def get_current_screen() -> ty.Any:
    """Get current screen."""
    cursorPos = QCursor.pos()

    for s in Qw.QApplication.screens():
        if s.geometry().contains(cursorPos):
            return s
    return None


@renamed_parameter({"avaliable": "available"})
def get_current_screen_geometry(available: bool = True) -> QRect:
    """Get current screen geometry."""
    screen = get_current_screen() or Qw.QApplication.primaryScreen()

    # this should not happen
    if not screen:
        return QRect(0, 0, 1920, 1080)
    return screen.availableGeometry() if available else screen.geometry()


def copy_text_to_clipboard(text: str) -> None:
    """Helper function to easily copy text to clipboard while notifying the user."""
    cb = QGuiApplication.clipboard()
    cb.setText(text)  # type: ignore[union-attr]


def copy_image_to_clipboard(image: QImage) -> None:
    """Helper function to easily copy image to clipboard while notifying the user."""
    cb = QGuiApplication.clipboard()
    cb.setImage(image)  # type: ignore[union-attr]


def set_object_name(*widget: Qw.QWidget, object_name: str) -> None:
    """Set object name and polish."""
    for widget_ in widget:
        if widget_.objectName() == object_name:
            continue
        widget_.setObjectName(object_name)
        if hasattr(widget_, "polish"):
            widget_.polish()
        else:
            polish_widget(widget_)


def open_file(path: PathLike) -> None:
    """Open file using default system application."""
    path = Path(path)
    if path.exists():
        QDesktopServices.openUrl(QUrl(path.as_uri()))  # type: ignore[attr-defined]


def open_link(link: str) -> None:
    """Open URL link in the default browser."""
    QDesktopServices.openUrl(QUrl(link))  # type: ignore[attr-defined]


def show_image(widget: Qw.QLabel, path: PathLike) -> None:
    """Show image as QPixmap in a QLabel."""
    pixmap = QPixmap(str(path))
    width = widget.width()
    height = widget.height()
    pixmap = pixmap.scaled(width, height, Qt.AspectRatioMode.KeepAspectRatio)
    widget.setPixmap(pixmap)
    # widget.setScaledContents(False)


def connect(
    connectable: Connectable,
    func: ty.Callable,
    state: bool = True,
    source: str = "",
    silent: bool = False,
) -> None:
    """Function that connects/disconnects."""
    try:
        connectable_func = connectable.connect if state else connectable.disconnect
        connectable_func(func)
    except Exception as exc:  # noqa: BLE001
        if not silent:
            text = (
                f"Failed to {'' if state else 'dis'}connect function; error='{exc}'; func={func};"
                f" connectable={connectable}"
            )
            if source:
                text += f"; source={source}"
            logger.trace(text)


def add_or_remove(
    appendable: list,
    func: ty.Callable,
    state: bool = True,
    source: str = "",
    silent: bool = False,
) -> None:
    """Append or remove function from list."""
    try:
        if state:
            appendable.append(func)
        else:
            try:
                appendable.remove(func)
            except Exception:  # noqa: BLE001
                index = appendable.index(func)
                appendable.pop(index)
    except Exception as exc:  # noqa: BLE001
        if not silent:
            text = f"Failed to {'' if state else 'dis'}connect function; error='{exc}'; func={func}"
            if source:
                text += f"; source={source}"
            logger.trace(text)
