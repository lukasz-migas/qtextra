"""Table view."""

from __future__ import annotations

import math
import typing as ty
from contextlib import contextmanager, suppress
from numbers import Number

import numpy as np
from koyo.typing import StrEnum
from loguru import logger
from natsort.natsort import index_natsorted, order_by_index
from qtpy.QtCore import (  # type: ignore[attr-defined]
    QAbstractTableModel,
    QModelIndex,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSortFilterProxyModel,
    Qt,
    Signal,
    Slot,
)
from qtpy.QtGui import QBrush, QColor, QKeyEvent, QPainter, QPainterPath, QPen, QPolygonF, QTextDocument, QTextOption
from qtpy.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDoubleSpinBox,
    QHeaderView,
    QMenu,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionProgressBar,
    QStyleOptionViewItem,
    QTableView,
    QToolTip,
)
from superqt.utils import ensure_main_thread

from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config import THEMES
from qtextra.helpers import get_text, make_qta_icon, qt_signals_blocked
from qtextra.utils.table_config import TableConfig
from qtextra.utils.utilities import connect
from qtextra.widgets.qt_table_colors import ColumnColorModelMixin, TableHeaderMenuMixin

TEXT_COLOR: str = "#000000"
LINK_COLOR: str = "#0000FF"
# Horizontal alignment from a TableConfig, always vertically centered so text lines up with swatches/checkboxes.
TEXT_ALIGNMENT: dict[str, Qt.AlignmentFlag] = {
    "left": Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
    "center": Qt.AlignmentFlag.AlignCenter,
    "right": Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
}

__all__ = (
    "MultiColumnMultiValueProxyModel",
    "MultiColumnSingleValueProxyModel",
    "QtCheckableItemModel",
    "QtCheckableTableView",
    "SingleColumnMultiValueProxyModel",
    "TableConfig",
)


def _make_index_getter(index: int) -> ty.Callable[[], int]:
    """Return a zero-argument callable that always yields ``index``."""

    def _get_index() -> int:
        return index

    return _get_index


class WrapTextDelegate(QStyledItemDelegate):
    """Wrap text delegate."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index) -> None:
        """Paint."""
        text = index.model().data(index)
        document = QTextDocument()
        document.setTextWidth(option.rect.width())  # Set text width to cell width
        document.setDefaultFont(option.font)
        document.setHtml(str(text))

        painter.save()
        painter.translate(option.rect.topLeft())
        document.drawContents(painter)
        painter.restore()

    def sizeHint(self, option: QStyleOptionViewItem, index) -> QSize:
        """Size hint."""
        text = index.model().data(index)
        document = QTextDocument()
        document.setTextWidth(option.rect.width())  # Set text width to option's width
        document.setDefaultFont(option.font)
        document.setHtml(text)
        return QSize(document.idealWidth(), int(document.size().height() / 4.5))


class WordWrapDelegate(QStyledItemDelegate):
    """Wrap text delegate."""

    def paint(self, painter, option, index):
        painter.save()

        # draw standard background (selection etc.)
        opt = option
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        # get text
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            painter.restore()
            return

        rect = option.rect.adjusted(4, 2, -4, -2)

        # set text color depending on selection
        if option.state & QStyle.StateFlag.State_Selected:
            painter.setPen(option.palette.color(option.palette.ColorRole.HighlightedText))
        else:
            painter.setPen(option.palette.color(option.palette.ColorRole.Text))

        # enable wrapping
        text_option = QTextOption()
        text_option.setWrapMode(QTextOption.WrapMode.WordWrap)
        text_option.setAlignment(opt.displayAlignment)

        painter.drawText(rect, text, text_option)
        painter.restore()

    def sizeHint(self, option, index):
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            return super().sizeHint(option, index)

        # approximate width available
        width = option.rect.width() if option.rect.width() > 0 else 200

        metrics = option.fontMetrics
        rect = metrics.boundingRect(
            QRect(0, 0, width, 10000),
            Qt.TextFlag.TextWordWrap,
            text,
        )
        return rect.size()


class WordWrapFasterDelegate(QStyledItemDelegate):
    """Wrap text delegate."""

    def sizeHint(self, option, index):
        text = index.data(Qt.ItemDataRole.DisplayRole)
        if not text:
            return super().sizeHint(option, index)

        width = option.rect.width()
        if width <= 0:
            width = 200  # fallback

        metrics = option.fontMetrics
        rect = metrics.boundingRect(
            0,
            0,
            width,
            10000,
            Qt.TextFlag.TextWordWrap,
            text,
        )

        # small padding
        return rect.size() + QSize(8, 4)


class ColorSwatchDelegate(QStyledItemDelegate):
    """Color swatch delegate."""

    def paint(self, painter, option, index):
        """Paint."""
        painter.save()

        # draw normal item background/selection/etc
        opt = option
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget is not None else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        color = index.data(Qt.ItemDataRole.UserRole)
        if color is not None:
            color = QColor(color)
            if color.isValid():
                rect = option.rect.adjusted(6, 6, -6, -6)

                # choose a contrasting border
                if option.state & QStyle.StateFlag.State_Selected:
                    border = Qt.GlobalColor.white
                    pen_width = 2
                else:
                    border = Qt.GlobalColor.black
                    pen_width = 1

                painter.setBrush(QBrush(color))
                painter.setPen(QPen(border, pen_width))
                painter.drawRect(rect)

        painter.restore()


class ElidedTextDelegate(QStyledItemDelegate):
    """Elided text delegate."""

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        option.textElideMode = Qt.TextElideMode.ElideRight


class TruncationTooltipDelegate(QStyledItemDelegate):
    """Truncation tooltip delegate."""

    def helpEvent(self, event, view, option, index):
        if event is None or view is None:
            return False

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        rect = option.rect.adjusted(4, 0, -4, 0)
        elided = option.fontMetrics.elidedText(text, Qt.TextElideMode.ElideRight, rect.width())

        if elided != text:
            QToolTip.showText(event.globalPos(), text, view)
            return True
        return super().helpEvent(event, view, option, index)


class ProgressBarDelegate(QStyledItemDelegate):
    """Progress bar delegate."""

    def paint(self, painter, option, index):
        value = index.data(Qt.ItemDataRole.DisplayRole)
        if value is None:
            return super().paint(painter, option, index)

        try:
            value = float(value)
        except Exception:  # noqa: BLE001
            return super().paint(painter, option, index)

        progress = QStyleOptionProgressBar()
        progress.rect = option.rect.adjusted(4, 4, -4, -4)
        progress.minimum = 0
        progress.maximum = 100
        progress.progress = round(value)
        progress.text = f"{value:.0f}%"
        progress.textVisible = True

        style = option.widget.style() if option.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ProgressBar, progress, painter, option.widget)
            return None
        return None


class StarRatingDelegate(QStyledItemDelegate):
    """Star rating delegate."""

    def _star_polygon(self, cx, cy, r_outer, r_inner, n=5):
        pts = []
        for i in range(2 * n):
            angle = -math.pi / 2 + i * math.pi / n
            r = r_outer if i % 2 == 0 else r_inner
            pts.append(QPointF(cx + r * math.cos(angle), cy + r * math.sin(angle)))
        return QPolygonF(pts)

    def paint(self, painter, option, index):
        value = index.data(Qt.ItemDataRole.DisplayRole)
        try:
            rating = int(value)
        except Exception:  # noqa: BLE001
            return super().paint(painter, option, index)

        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)

        rect = option.rect.adjusted(4, 4, -4, -4)
        star_size = min(rect.height(), 16)
        spacing = 4
        total = 5

        x = rect.x()
        y = rect.center().y()

        for i in range(total):
            poly = self._star_polygon(x + star_size / 2, y, star_size / 2, star_size / 4)
            painter.setPen(QPen(Qt.GlobalColor.black, 1))
            painter.setBrush(QBrush(Qt.GlobalColor.yellow) if i < rating else QBrush(Qt.BrushStyle.NoBrush))
            painter.drawPolygon(poly)
            x += star_size + spacing

        painter.restore()
        return None


class BadgeDelegate(QStyledItemDelegate):
    """Badge delegate."""

    COLORS: ty.ClassVar[dict[str, QColor]] = {
        "ok": QColor("#2e7d32"),
        "warning": QColor("#ed6c02"),
        "error": QColor("#d32f2f"),
        "info": QColor("#0288d1"),
    }

    def paint(self, painter, option, index):
        opt = option
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else None
        if style:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)

        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "").strip()
        key = text.lower()
        color = self.COLORS.get(key, QColor("#666666"))

        painter.save()
        rect = option.rect.adjusted(6, 6, -6, -6)
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setBrush(QBrush(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(rect, 8, 8)

        painter.setPen(Qt.GlobalColor.white)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, text)
        painter.restore()


class ToggleDelegate(QStyledItemDelegate):
    """Toggle delegate."""

    def paint(self, painter, option, index):
        value = index.data(Qt.ItemDataRole.CheckStateRole)
        checked = value == Qt.CheckState.Checked

        painter.save()
        painter.setRenderHint(painter.RenderHint.Antialiasing, True)

        rect = option.rect.adjusted(8, 8, -8, -8)
        radius = rect.height() / 2

        bg = QColor("#4caf50") if checked else QColor("#9e9e9e")
        painter.setBrush(QBrush(bg))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(QRectF(rect), radius, radius)

        d = rect.height() - 4
        x = rect.right() - d - 2 if checked else rect.left() + 2
        knob = QRectF(x, rect.top() + 2, d, d)
        painter.setBrush(QBrush(Qt.GlobalColor.white))
        painter.drawEllipse(knob)

        painter.restore()


class HyperlinkDelegate(QStyledItemDelegate):
    """Hyperlink delegate."""

    def paint(self, painter, option, index):
        text = str(index.data(Qt.ItemDataRole.DisplayRole) or "")
        painter.save()

        color = (
            option.palette.color(option.palette.ColorRole.HighlightedText)
            if option.state & QStyle.StateFlag.State_Selected
            else QColor("#4dabf7")
        )
        painter.setPen(QPen(color))
        font = painter.font()
        font.setUnderline(True)
        painter.setFont(font)

        rect = option.rect.adjusted(4, 0, -4, 0)
        painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        painter.restore()


class HeatmapDelegate(QStyledItemDelegate):
    """Heatmap delegate."""

    def __init__(self, vmin=0.0, vmax=1.0, parent=None):
        super().__init__(parent)
        self.vmin = vmin
        self.vmax = vmax

    def paint(self, painter, option, index):
        value = index.data(Qt.ItemDataRole.DisplayRole)
        try:
            x = float(value)
        except Exception:  # noqa: BLE001
            return super().paint(painter, option, index)

        t = 0.0 if self.vmax <= self.vmin else (x - self.vmin) / (self.vmax - self.vmin)
        t = max(0.0, min(1.0, t))

        painter.save()
        color = QColor(255, 0, 0, int(120 * t))
        painter.fillRect(option.rect, QBrush(color))
        painter.restore()

        super().paint(painter, option, index)
        return None


class BarDelegate(QStyledItemDelegate):
    """Bar delegate."""

    def __init__(self, vmin=0.0, vmax=1.0, parent=None):
        super().__init__(parent)
        self.vmin = vmin
        self.vmax = vmax

    def paint(self, painter, option, index):
        value = index.data(Qt.ItemDataRole.DisplayRole)
        try:
            x = float(value)
        except Exception:  # noqa: BLE001
            return super().paint(painter, option, index)

        t = 0.0 if self.vmax <= self.vmin else (x - self.vmin) / (self.vmax - self.vmin)
        t = max(0.0, min(1.0, t))

        painter.save()
        bar_rect = option.rect.adjusted(4, 6, -4, -6)
        bar_rect.setWidth(int(bar_rect.width() * t))
        painter.fillRect(bar_rect, QBrush(QColor(100, 180, 255, 140)))
        painter.restore()

        super().paint(painter, option, index)
        return None


class SparklineDelegate(QStyledItemDelegate):
    """Sparkline delegate."""

    def paint(self, painter, option, index):
        values = index.data(Qt.ItemDataRole.UserRole)
        if values is None:
            return super().paint(painter, option, index)

        arr = np.asarray(values, dtype=float)
        if arr.size < 2 or not np.isfinite(arr).any():
            return super().paint(painter, option, index)

        painter.save()
        rect = option.rect.adjusted(4, 4, -4, -4)

        finite = np.isfinite(arr)
        arr = arr.copy()
        arr[~finite] = np.nan
        ymin = np.nanmin(arr)
        ymax = np.nanmax(arr)
        if ymax == ymin:
            ymax = ymin + 1.0

        xs = np.linspace(rect.left(), rect.right(), arr.size)
        ys = rect.bottom() - (arr - ymin) / (ymax - ymin) * rect.height()

        path = QPainterPath()
        started = False
        for x, y, ok in zip(xs, ys, np.isfinite(arr)):
            if not ok:
                started = False
                continue
            p = QPointF(float(x), float(y))
            if not started:
                path.moveTo(p)
                started = True
            else:
                path.lineTo(p)

        painter.setRenderHint(painter.RenderHint.Antialiasing, True)
        painter.setPen(QPen(option.palette.color(option.palette.Text), 1.5))
        painter.drawPath(path)
        painter.restore()
        return None


class ComboBoxDelegate(QStyledItemDelegate):
    """ComboBox delegate."""

    def __init__(self, items, parent=None):
        super().__init__(parent)
        self.items = list(items)

    def createEditor(self, parent, option, index):
        editor = QComboBox(parent)
        editor.addItems(self.items)
        return editor

    def setEditorData(self, editor, index):
        value = str(index.data(Qt.ItemDataRole.EditRole) or index.data(Qt.ItemDataRole.DisplayRole) or "")
        i = editor.findText(value)
        if i >= 0:
            editor.setCurrentIndex(i)

    def setModelData(self, editor, model, index):
        model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)


class DoubleSpinBoxDelegate(QStyledItemDelegate):
    """DoubleSpinBox delegate."""

    def __init__(self, minimum=0.0, maximum=1.0, step=0.1, decimals=3, parent=None):
        super().__init__(parent)
        self.minimum = minimum
        self.maximum = maximum
        self.step = step
        self.decimals = decimals

    def createEditor(self, parent, option, index):
        editor = QDoubleSpinBox(parent)
        editor.setRange(self.minimum, self.maximum)
        editor.setSingleStep(self.step)
        editor.setDecimals(self.decimals)
        return editor

    def setEditorData(self, editor, index):
        value = index.data(Qt.ItemDataRole.EditRole) or index.data(Qt.ItemDataRole.DisplayRole) or 0
        editor.setValue(float(value))

    def setModelData(self, editor, model, index):
        model.setData(index, editor.value(), Qt.ItemDataRole.EditRole)


class MultiFilterMode(StrEnum):
    """Multi filter mode."""

    OR = "OR"
    AND = "AND"


class FilterProxyModelBase(QSortFilterProxyModel, QtNamesMixin):
    """Base class for filters."""

    compare_func: ty.Callable[[ty.Iterable[bool]], bool]
    is_multi_or: bool
    sourceModel: ty.Callable[[], QtCheckableItemModel]

    evt_filtered = Signal()

    def __init__(self, *args: ty.Any, mode: MultiFilterMode = MultiFilterMode.AND, **kwargs: ty.Any):
        QSortFilterProxyModel.__init__(self, *args, **kwargs)
        self._multi_filter_mode = mode
        self.setMultiFilterMode(mode)

    def multiFilterMode(self) -> MultiFilterMode:
        """Return multi filter mode."""
        return self._multi_filter_mode

    def setMultiFilterMode(self, value: MultiFilterMode) -> None:
        """Set multi filter mode."""
        self._multi_filter_mode = value
        self.is_multi_or = self.multiFilterMode() == MultiFilterMode.OR
        self.compare_func = any if self.is_multi_or else all

    multi_filter_mode = renamed_property(multiFilterMode, setMultiFilterMode)

    def sort(self, column: int, order: Qt.SortOrder | None = None) -> None:
        """Sort table."""
        source_model = self.sourceModel()
        if source_model.no_sort_columns and column in source_model.no_sort_columns:
            return
        source_model.sort(column, order)

    def setFilterByColumn(self, *args: ty.Any) -> None:
        """Set filter by column."""
        raise NotImplementedError("Must implement method")

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """Filter rows."""
        raise NotImplementedError("Must implement method")

    def _update_row_filter(self, update_func: ty.Callable[[], None]) -> None:
        """Refresh row filtering using the Qt 6.10+ begin/end filter change API when available."""
        begin_filter_change = getattr(self, "beginFilterChange", None)
        end_filter_change = getattr(self, "endFilterChange", None)
        if begin_filter_change is not None and end_filter_change is not None:
            begin_filter_change()
            update_func()
            direction = getattr(type(self), "Direction", None)
            if direction is not None and hasattr(direction, "Rows"):
                end_filter_change(direction.Rows)
            else:
                end_filter_change()
            return

        update_func()
        invalidate_rows_filter = getattr(self, "invalidateRowsFilter", None)
        if invalidate_rows_filter is not None:
            invalidate_rows_filter()
            return
        self.invalidateFilter()

    def find_visible_rows(self) -> tuple[list[int], list[int]]:
        """Find visible rows."""
        visible_rows = []
        hidden_rows = []
        source_model = self.sourceModel()
        for row in range(source_model.rowCount()):
            source_index = source_model.index(row, 0)
            proxy_index = self.mapFromSource(source_index)
            if proxy_index.isValid():
                visible_rows.append(row)
            else:
                hidden_rows.append(row)
        return visible_rows, hidden_rows


class MultiColumnSingleValueProxyModel(FilterProxyModelBase):
    """Proxy model to filter by."""

    def __init__(self, *args: ty.Any, mode: MultiFilterMode = MultiFilterMode.AND, **kwargs: ty.Any):
        super().__init__(*args, mode=mode, **kwargs)
        self.filters_by_text: dict[int, str] = {}
        self.filters_by_state: dict[int, Qt.CheckState] = {}

    def setFilterByColumn(self, text: str, column: int) -> None:
        """Set filter by column."""

        def update_filter() -> None:
            if not text:
                self.filters_by_text.pop(column, None)
            else:
                self.filters_by_text[column] = str(text).lower()

        self._update_row_filter(update_filter)
        self.evt_filtered.emit()

    def setFilterByState(self, value: bool | None, column: int) -> None:
        """Set filter by value."""

        def update_filter() -> None:
            if value is None:
                self.filters_by_state.pop(column, None)
                return
            self.filters_by_state[column] = Qt.CheckState.Checked if value else Qt.CheckState.Unchecked

        self._update_row_filter(update_filter)
        self.evt_filtered.emit()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """Filter rows."""
        if not self.filters_by_text and not self.filters_by_state:
            return True

        results: list[bool] = []
        for column, state in self.filters_by_state.items():
            index = self.sourceModel().index(source_row, column, source_parent)
            if index.isValid():
                value = self.sourceModel().data(index, Qt.ItemDataRole.CheckStateRole)
                results.append(value == state)

        for column, text in self.filters_by_text.items():
            value = ""
            index = self.sourceModel().index(source_row, column, source_parent)
            if index.isValid():
                value = self.sourceModel().data(index, Qt.ItemDataRole.DisplayRole)
                if not value:
                    return True
            results.append(text in str(value).lower())
        return self.compare_func(results)


class MultiColumnMultiValueProxyModel(FilterProxyModelBase):
    """Proxy model to filter by."""

    def __init__(
        self,
        *args: ty.Any,
        mode: MultiFilterMode = MultiFilterMode.AND,
        column_mode: MultiFilterMode = MultiFilterMode.OR,
        **kwargs: ty.Any,
    ):
        super().__init__(*args, mode=mode, **kwargs)
        self.column_mode = column_mode
        # self.column_compare_func = any if column_mode == MultiFilterMode.OR else all
        self.filters_by_text: dict[int, list[str]] = {}
        self.column_compare_funcs: dict[int, ty.Callable[[ty.Iterable[bool]], bool]] = {}

    def column_compare_func(self, column: int) -> ty.Callable:
        """Return instance of callable for specific column."""
        if column in self.column_compare_funcs:
            return self.column_compare_funcs[column]
        return any if self.column_mode == MultiFilterMode.OR else all

    def setFilterByColumn(self, filters: list[str], column: int, column_mode: MultiFilterMode | None = None) -> None:
        """Set filter by column."""

        def update_filter() -> None:
            if not filters:
                if column in self.filters_by_text:
                    del self.filters_by_text[column]
                if column in self.column_compare_funcs:
                    del self.column_compare_funcs[column]
            normalized_filters = filters if isinstance(filters, list) else [filters]
            if normalized_filters:
                self.filters_by_text[column] = [filt.lower() for filt in normalized_filters]
                if column_mode:
                    self.column_compare_funcs[column] = any if column_mode == MultiFilterMode.OR else all

        self._update_row_filter(update_filter)
        self.evt_filtered.emit()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """Filter rows."""
        if not self.filters_by_text:
            return True
        results: list[bool] = []
        for column, _texts in self.filters_by_text.items():
            value = ""
            index = self.sourceModel().index(source_row, column, source_parent)
            if index.isValid():
                value = self.sourceModel().data(index, Qt.ItemDataRole.DisplayRole)
                if not value:
                    return True
            results.append(self.column_compare_func(column)(text in value.lower() for text in _texts))
        return self.compare_func(results)


class SingleColumnMultiValueProxyModel(FilterProxyModelBase):
    """Proxy model to filter by."""

    def __init__(self, *args: ty.Any, column: int, mode: MultiFilterMode = MultiFilterMode.AND, **kwargs: ty.Any):
        super().__init__(*args, mode=mode, **kwargs)
        self.column = column
        self.filters: list[str] = []

    def setFilterByColumn(self, filters: list[str], column: int | None = None) -> None:
        """Set filter by column."""

        def update_filter() -> None:
            if column is not None:
                self.column = column
            normalized_filters = filters if isinstance(filters, list) else [filters]
            self.filters = [filt.lower() for filt in normalized_filters]

        self._update_row_filter(update_filter)
        self.evt_filtered.emit()

    def filterAcceptsRow(self, source_row: int, source_parent: QModelIndex) -> bool:
        """Filter rows."""
        if not self.filters:
            return True
        # if not source_parent.isValid():
        #     return True

        results: list[bool] = []
        for text in self.filters:
            value = ""
            index = self.sourceModel().index(source_row, self.column, source_parent)
            if index.isValid():
                value = self.sourceModel().data(index, Qt.ItemDataRole.DisplayRole)
                if not value:
                    return True
            results.append(text in value.lower())
        return self.compare_func(results)


class QtCheckableItemModel(ColumnColorModelMixin, QAbstractTableModel, QtNamesMixin):
    """Checkable item model."""

    # sorting reorders rows in-place, so cached column colors must follow
    _COLOR_INVALIDATE_ON_LAYOUT = True

    evt_checked = Signal(int, bool)
    evt_value_checked = Signal(int, int, bool)

    table_proxy: MultiColumnSingleValueProxyModel | SingleColumnMultiValueProxyModel | None = None

    def __init__(
        self,
        parent: QtCheckableTableView,
        data: list[list],
        header: list[str] | None = None,
        no_sort_columns: list[int] | None = None,
        hidden_columns: list[int] | None = None,
        color_columns: list[int] | None = None,
        html_columns: list[int] | None = None,
        icon_columns: list[int] | None = None,
        checkable_columns: list[int] | None = None,
        text_alignment: Qt.AlignmentFlag | None = None,
    ):
        QAbstractTableModel.__init__(self, parent)
        self._table: list[list[ty.Any]] = data
        self.state = None
        self.original_index = list(range(len(self._table)))
        self.header = header or []
        self.no_sort_columns = no_sort_columns or []
        self.hidden_columns = hidden_columns or []
        self.color_columns = color_columns or []
        self.html_columns = html_columns or []
        self.icon_columns = icon_columns or []
        self.checkable_columns = checkable_columns or []
        self.text_alignment = text_alignment or Qt.AlignmentFlag.AlignCenter
        # optional per-column header tooltips and display format strings (e.g. "{:.4f}")
        self.header_tooltips: list[str] = []
        self.formatters: dict[int, str] = {}
        self._sort_index_by_initial: dict[int, int] = {}
        self._sort_key_cache: dict[int, list[ty.Any]] = {}
        self._sort_strategy_cache: dict[int, str] = {}
        self._rebuild_sort_lookup()
        self._init_column_colors()

    def _color_values(self, column: int) -> list[ty.Any]:
        """Return the values of a column in the current row order."""
        return [row[column] for row in self._table]

    def _resolve_color_column(self, column: int | str) -> int:
        """Resolve a header label or column index to a column index."""
        if isinstance(column, str):
            if column not in self.header:
                raise KeyError(f"Column {column!r} not found in the table header.")
            return self.header.index(column)
        return int(column)

    def can_color_column(self, column: int) -> bool:
        """Return whether a column can be colored (color swatch and icon columns cannot)."""
        return super().can_color_column(column) and column not in self.color_columns and column not in self.icon_columns

    def _rebuild_sort_lookup(self) -> None:
        """Build a lookup from initial row index to current sorted position."""
        self._sort_index_by_initial = {
            initial_row: sorted_row for sorted_row, initial_row in enumerate(self.original_index)
        }

    def _clear_sort_cache(self, column: int | None = None) -> None:
        """Clear cached sort metadata."""
        if column is None:
            self._sort_key_cache.clear()
            self._sort_strategy_cache.clear()
            return
        self._sort_key_cache.pop(column, None)
        self._sort_strategy_cache.pop(column, None)

    def _reorder_sort_cache(self, new_index: list[int], descending: bool) -> None:
        """Keep cached sort keys aligned with the current row order."""
        for column, keys in list(self._sort_key_cache.items()):
            reordered = order_by_index(keys, new_index)
            if descending:
                reordered.reverse()
            self._sort_key_cache[column] = reordered

    def _sort_strategy(self, column: int) -> str:
        """Infer the cheapest safe sort strategy for a column."""
        cached = self._sort_strategy_cache.get(column)
        if cached is not None:
            return cached

        values = [row[column] for row in self._table]
        non_null = [value for value in values if value is not None]
        if not non_null:
            strategy = "text"
        elif all(isinstance(value, Number) and not isinstance(value, complex) for value in non_null):
            strategy = "numeric"
        elif all(isinstance(value, str) for value in non_null):
            strategy = "natural" if any(any(ch.isdigit() for ch in value) for value in non_null) else "text"
        else:
            strategy = "natural"

        self._sort_strategy_cache[column] = strategy
        return strategy

    def _normalized_sort_key(self, value: ty.Any, strategy: str) -> ty.Any:
        """Build a comparable key for cached non-natural sorting."""
        if strategy == "numeric":
            return (value is None, 0.0 if value is None else float(value))
        return (value is None, "" if value is None else str(value).casefold())

    def _sort_keys(self, column: int) -> tuple[str, list[ty.Any] | None]:
        """Return cached sort keys for the given column when applicable."""
        strategy = self._sort_strategy(column)
        if strategy == "natural":
            return strategy, None

        keys = self._sort_key_cache.get(column)
        if keys is None:
            keys = [self._normalized_sort_key(row[column], strategy) for row in self._table]
            self._sort_key_cache[column] = keys
        return strategy, keys

    def _iter_target_rows(self) -> list[int]:
        """Return source-model row indices affected by bulk row actions."""
        if self.table_proxy:
            return self.table_proxy.find_visible_rows()[0]
        return list(range(self.rowCount()))

    def _set_all_rows_checked(self, state: bool) -> None:
        """Set the first checkable column for all targeted rows with a single model notification."""
        rows = self._iter_target_rows()
        if not rows:
            self.evt_checked.emit(-1, state)
            return

        changed_rows = []
        for row in rows:
            if self._table[row][0] != state:
                self._table[row][0] = state
                changed_rows.append(row)

        self._clear_sort_cache(0)
        if changed_rows:
            top_left = self.createIndex(min(changed_rows), 0)
            bottom_right = self.createIndex(max(changed_rows), 0)
            self.dataChanged.emit(top_left, bottom_right, [Qt.ItemDataRole.CheckStateRole])
        self.evt_checked.emit(-1, state)

    def flags(self, index):
        """Return flags."""
        fl = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        column = index.column()
        if column == 0 or column in self.checkable_columns:
            fl |= Qt.ItemFlag.ItemIsUserCheckable
        else:
            fl |= Qt.ItemFlag.ItemIsEditable
        return fl

    def checkedCount(self) -> int:
        """Return of checked elements."""
        return [row[0] for row in self._table].count(True)

    n_checked = renamed_property(checkedCount)

    def uncheckedCount(self) -> int:
        """Return count of unchecked elements."""
        return [row[0] for row in self._table].count(False)

    n_unchecked = renamed_property(uncheckedCount)

    def rowCount(self, parent: QModelIndex | None = None, **kwargs: ty.Any) -> int:
        """Return number of rows."""
        return len(self._table) if self._table else 0

    def columnCount(self, parent: QModelIndex | None = None, **kwargs: ty.Any) -> int:
        """Return number of columns."""
        if self._table:
            return len(self._table[0])
        return len(self.header)

    def removeRow(self, row: int, parent: QModelIndex | None = None) -> bool:
        """Remove row."""
        if parent is None:
            parent = QModelIndex()
        self.beginRemoveRows(parent, row, row)
        self._table.pop(row)
        self.original_index.pop(row)
        self.endRemoveRows()
        self._clear_sort_cache()
        self._rebuild_sort_lookup()
        return True

    def data(self, index: QModelIndex, role: Qt.ItemDataRole | None = None) -> ty.Any:
        """Parse data."""
        if not index.isValid():
            return None

        row = index.row()
        column = index.column()
        is_color = column in self.color_columns

        # provide actual swatch color to delegate
        if role == Qt.ItemDataRole.UserRole and is_color:
            color = self._table[row][column]
            if isinstance(color, str) and "#" in color:
                return QColor(color)
            if isinstance(color, np.ndarray):
                return QColor(*(255 * color).astype(int))
            if isinstance(color, QColor):
                return color
            return None

        # background color
        if role == Qt.ItemDataRole.BackgroundRole:
            brush = self._color_brush(row, column, role)
            return QBrush() if brush is None else brush
        # text color
        if role == Qt.ItemDataRole.ForegroundRole:
            brush = self._color_brush(row, column, role)
            if brush is not None:
                return brush
            if is_color:
                return QBrush()  # no text in swatch cells anyway
            if column in self.html_columns:
                return QBrush(QColor(LINK_COLOR))
            return QBrush(QColor(TEXT_COLOR))
        # value
        if role == Qt.ItemDataRole.DisplayRole:
            if column not in self.icon_columns and column not in self.checkable_columns and not is_color:
                value = self._table[row][column]
                formatter = self.formatters.get(column)
                if formatter and value is not None and value != "":
                    with suppress(TypeError, ValueError):
                        return formatter.format(value)
                return value
        # alignment
        elif role == Qt.ItemDataRole.TextAlignmentRole:
            return self.text_alignment
        # check state
        elif role == Qt.ItemDataRole.CheckStateRole and column in self.checkable_columns:
            return Qt.CheckState.Checked if self._table[row][column] else Qt.CheckState.Unchecked
        # icon state
        elif role == Qt.ItemDataRole.DecorationRole and column in self.icon_columns:
            value = self._table[row][column]
            return make_qta_icon(value)
        return None

    def headerData(self, col: int, orientation: Qt.Orientation, role: Qt.ItemDataRole | None = None) -> str | None:
        """Get header data."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.header[col]
        if (
            orientation == Qt.Orientation.Horizontal
            and role == Qt.ItemDataRole.ToolTipRole
            and col < len(self.header_tooltips)
            and self.header_tooltips[col]
        ):
            return self.header_tooltips[col]
        return None

    def sort(self, column: int, order: Qt.SortOrder | None = None) -> None:
        """Sort table."""
        if self.no_sort_columns and column in self.no_sort_columns:
            return
        if self.rowCount() <= 1:
            return

        # emit signal about upcoming change
        self.layoutAboutToBeChanged.emit()

        strategy, sort_keys = self._sort_keys(column)
        if strategy == "natural":
            column_values = [row[column] for row in self._table]
            new_index = index_natsorted(column_values)
        else:
            assert sort_keys is not None
            new_index = sorted(range(len(sort_keys)), key=sort_keys.__getitem__)

        # sort
        self._table = order_by_index(self._table, new_index)
        self.original_index = order_by_index(self.original_index, new_index)
        descending = order == Qt.SortOrder.DescendingOrder
        self._reorder_sort_cache(new_index, descending)

        if descending:
            self._table.reverse()
            self.original_index.reverse()
        self._rebuild_sort_lookup()

        # indicate that change to data has been made
        self.layoutChanged.emit()

    def setData(self, index: QModelIndex, value: ty.Any, role=Qt.ItemDataRole.EditRole) -> bool:
        """Set data in the model."""
        row = index.row()
        column = index.column()

        if role == Qt.ItemDataRole.CheckStateRole:
            old_value = self._table[row][column]
            value = bool(value)
            change = old_value != value
        else:
            old_value = index.data()
            change = np.any(old_value != value) if isinstance(old_value, np.ndarray) else old_value != value

        self._table[row][column] = value
        if change:
            self._clear_sort_cache(column)
            self.dataChanged.emit(index, index)
            if column == 0:
                self.evt_checked.emit(row, value)
            elif column in self.checkable_columns:
                self.evt_value_checked.emit(row, column, value)
            return True
        return False

    def update_value(self, row: int, column: int, value: ty.Any, role=Qt.ItemDataRole.EditRole) -> None:
        """Update value."""
        index = self.createIndex(row, column)

        # setup role
        if column == 0 or column in self.checkable_columns:
            role = Qt.ItemDataRole.CheckStateRole

        if index.isValid():
            self.setData(index, value, role=role)

    def update_values(self, row, column_value) -> None:
        """Update values."""
        for column, value in column_value.items():
            self.update_value(row, column, value)

    def update_row(self, row: int, value: ty.Any) -> None:
        """Update row."""
        if len(value) != len(self.header):
            raise ValueError("Cannot update row as length of the values does not match header length")

        for column in range(len(self.header)):
            index = self.createIndex(row, column)
            if index.isValid():
                self.setData(index, value[column])

    def update_column(self, col, values, match_to_sort: bool = True) -> None:
        """Update column."""
        if col >= self.columnCount():
            raise ValueError("Cannot update column as its outside of the boundaries")

        if len(values) > self.rowCount():
            raise ValueError("Cannot update column as the length of the values does not match the number of rows")

        for row, value in enumerate(values):
            if match_to_sort:
                row = self.get_sort_index(row)
            index = self.createIndex(row, col)
            if index.isValid():
                self.setData(index, value)

    def toggle_all_rows(self) -> None:
        """Check all rows in the table."""
        if self.state is None:
            self.state = self.checkedCount() == self.rowCount()
        self.state = not self.state
        self._set_all_rows_checked(self.state)

    def check_all_rows(self) -> None:
        """Check all rows in the table."""
        self.state = True
        self._set_all_rows_checked(True)

    def uncheck_all_rows(self) -> None:
        """Uncheck all rows."""
        self.state = False
        self._set_all_rows_checked(False)

    def get_all_checked(self) -> list[int]:
        """Get all checked items."""
        return self._get_all_state(True)

    def get_all_unchecked(self) -> list[int]:
        """Get all unchecked items."""
        return self._get_all_state(False)

    def _get_all_state(self, state: bool) -> list[int]:
        """Get all checked items."""
        checked = []
        for i, row in enumerate(self._table):
            if row[0] is state:
                checked.append(i)
        return checked

    def roleNames(self):
        """Return role names."""
        roles = QAbstractTableModel.roleNames(self)
        roles[hash("Checked")] = Qt.ItemDataRole.CheckStateRole
        return roles

    def reset(self):
        """Reset model."""
        self.beginResetModel()
        self.endResetModel()

    def get_initial_index(self, row: int) -> int:
        """Get the index of the initial array, regardless of whether it was sorted."""
        return self.original_index[row]

    def get_initial_indices(self, index: list) -> list:
        """Get a list of all initial indices."""
        return [self.get_initial_index(row) for row in index]

    def get_sort_index(self, row: int) -> int:
        """Get the index inside the sorted array as matched from the not-sorted array."""
        return self._sort_index_by_initial[row]

    def get_sort_indices(self, index: list) -> list:
        """Get list of all sort indices."""
        return [self.get_sort_index(row) for row in index]

    def get_data(self) -> list[list]:
        """Get data from model."""
        return self._table

    def get_row_id(self, col_id: int, value: str) -> int:
        """Find value index."""
        for row_id, row in enumerate(self._table):
            if row[col_id] == value:
                return row_id
        return -1

    def get_row_id_for_values(self, *column_and_values: ty.Tuple[int, ty.Union[str, int, float]]) -> int:
        """Find first row where all (col_id, value) pairs match. Returns -1 if not found."""
        for row_id, row in enumerate(self._table):
            if all(row[col_id] == value for col_id, value in column_and_values):
                return row_id
        return -1

    @ensure_main_thread
    def add_data(self, data: list) -> None:
        """Add data."""
        self._table.extend(data)
        self.original_index = list(range(len(self._table)))
        self._clear_sort_cache()
        self._rebuild_sort_lookup()
        # indicate that change to data has been made
        self.layoutAboutToBeChanged.emit()
        self.layoutChanged.emit()

    @ensure_main_thread
    def reset_data(self) -> None:
        """Reset data."""
        self._table.clear()
        self.original_index.clear()
        self._clear_sort_cache()
        self._rebuild_sort_lookup()
        self.layoutAboutToBeChanged.emit()
        self.layoutChanged.emit()

    def data_changed(self) -> None:
        """Emit an event when there has been change to the model."""
        self.layoutChanged.emit()


class QtCheckableTableView(TableHeaderMenuMixin, QTableView, QtNamesMixin):
    """Checkbox table.

    Right-clicking a column header opens a menu to sort, filter (when a ``MultiColumnSingleValueProxyModel`` is
    attached) and color the column.
    """

    model: ty.Callable[[], QtCheckableItemModel]

    # events
    # triggered whenever item is checked/unchecked. It returns the index and check state when its triggered.
    # It behaves slightly differently when user clicks on the header and -1 is emitted rather than actual index
    evt_checked = Signal(int, bool)
    evt_value_checked = Signal(int, int, bool)
    # keyboard event
    evt_keypress = Signal(QKeyEvent)
    # value changed
    evt_changed = Signal()
    evt_double_clicked = Signal(int)
    evt_reset = Signal()

    def __init__(
        self,
        *args: ty.Any,
        config: TableConfig | None = None,
        enable_all_check: bool = True,
        double_click_to_check: bool = False,
        sortable: bool = True,
        checkable: bool = False,
        drag: bool = False,
        selection: QAbstractItemView.SelectionMode = QAbstractItemView.SelectionMode.ExtendedSelection,
        **kwargs: ty.Any,
    ):
        super().__init__(*args, **kwargs)

        # setup config
        self._config = config
        self._header_columns = None
        self._is_init = False
        self.enable_all_check = enable_all_check
        self.checkable = checkable

        self._double_click_to_check = double_click_to_check
        self._sortable = sortable
        self._drag = drag
        self._selection = selection

        # register events
        self.doubleClicked.connect(self._emit_double_clicked_row)
        self.clicked.connect(self.on_table_clicked)
        if self._sortable:
            self.horizontalHeader().sectionClicked.connect(self.sortByColumn)
        if self._double_click_to_check:
            self.doubleClicked.connect(self._on_check_row)
        self._init_header_menu()
        if isinstance(self._config, TableConfig):
            self.init_from_config()
        connect(THEMES.evt_theme_changed, self._update_color_theme, state=True)
        self._update_color_theme()
        self.setCornerButtonEnabled(False)

    def closeEvent(self, event) -> None:
        """Close event."""
        connect(THEMES.evt_theme_changed, self._update_color_theme, state=False)
        return super().closeEvent(event)

    def activate_word_wrap(self) -> None:
        """Set word wrap."""
        self.setWordWrap(True)
        self.setItemDelegate(WrapTextDelegate())  # Use the custom delegate

    def resize_wrapped_rows(self) -> None:
        """Resize wrapped rows."""
        # This is a simplistic approach to dynamically calculate row height.
        # You might need a more sophisticated calculation based on your content.
        for row in range(self.model().rowCount()):
            new_height = 0
            for column in range(self.model().columnCount()):
                index = self.model().index(row, column)
                height = self.itemDelegate().sizeHint(QStyleOptionViewItem(), index).height()
                new_height = max(new_height, height)
            self.setRowHeight(row, new_height)

    @Slot()
    def _update_color_theme(self):
        """Update global color theme."""
        global TEXT_COLOR, LINK_COLOR
        TEXT_COLOR = THEMES.get_theme_color()
        LINK_COLOR = THEMES.get_hex_color("highlight")
        with suppress(RuntimeError):
            self.update(QModelIndex())

    def _on_check_row(self, evt: QModelIndex) -> None:
        """Event triggers check/uncheck of row."""
        # the index is of the model set on the view, which can be a proxy that hides or reorders rows
        view_model = evt.model()
        row_id = view_model.mapToSource(evt).row() if hasattr(view_model, "mapToSource") else evt.row()
        model = self.model()
        model.update_value(row_id, 0, not bool(model.get_data()[row_id][0]))

    def rowCount(self) -> int:
        """Return the number of rows in the table."""
        return self.row_count()

    n_rows = renamed_property(rowCount)

    def columnCount(self) -> int:
        """Return the number of columns in the table."""
        return self.column_count()

    n_cols = renamed_property(columnCount)

    def column_count(self) -> int:
        """Return the number columns."""
        return self.model().columnCount(self) if self.model() else 0

    def row_count(self) -> int:
        """Return the number of rows."""
        return self.model().rowCount(self) if self.model() else 0

    def row_visible_count(self) -> int:
        """Return the number of rows that are actually visible."""
        model = self.model()
        if model:
            if hasattr(model, "table_proxy"):
                return model.table_proxy.rowCount()
            return model.rowCount()
        return 0

    header = renamed_property(lambda self: self.horizontalHeader(), use="horizontalHeader()")
    index = renamed_property(lambda self: self.verticalHeader(), use="verticalHeader()")

    def model(self) -> QtCheckableItemModel:
        """Return instance of model."""
        model: QtCheckableItemModel = super().model()
        if hasattr(model, "sourceModel"):
            return model.sourceModel()
        return model

    def is_proxy(self) -> bool:
        """Return True if model is a proxy model."""
        return isinstance(super().model(), MultiColumnSingleValueProxyModel)

    def proxy_or_model(self) -> QtCheckableItemModel | MultiColumnSingleValueProxyModel:
        """Return instance of model."""
        model: QtCheckableItemModel = super().model()
        if isinstance(model, MultiColumnSingleValueProxyModel):
            return model
        return model

    def on_table_clicked(self, index: QModelIndex | None = None) -> None:
        """Imitate row selection."""
        if index is None:
            index = QModelIndex()
        if not index.isValid():
            return
        row = index.row()
        self.selectRow(row)

    def init(self) -> None:
        """Initialize table to ensure correct visuals."""
        sizing = {
            "stretch": QHeaderView.ResizeMode.Stretch,
            "fixed": QHeaderView.ResizeMode.Fixed,
            "contents": QHeaderView.ResizeMode.ResizeToContents,
        }
        # Get hook for the header
        config: TableConfig | None = self._config
        n_cols = self.column_count()
        header = self.horizontalHeader()
        # 25 px is the optimal size for checkbox
        header.setMinimumSectionSize(25)

        resizable = []
        for column_id in range(n_cols):
            column_metadata = None
            if config:
                column_metadata = config.get(column_id)
                if not column_metadata:
                    continue
                sizing_ = column_metadata["sizing"]
                mode = sizing.get(
                    sizing_,
                    QHeaderView.ResizeMode.Stretch if column_id else QHeaderView.ResizeMode.Fixed,
                )
            else:
                # The first column should always be a QCheckbox
                mode = QHeaderView.ResizeMode.Fixed if column_id == 0 else QHeaderView.ResizeMode.Stretch
            header.setSectionResizeMode(column_id, mode)
            if config and column_metadata is not None:
                if mode == QHeaderView.ResizeMode.Fixed:
                    header.resizeSection(column_id, config.get_width(column_id))
                elif mode == QHeaderView.ResizeMode.Stretch and column_metadata["resizable"]:
                    resizable.append(column_id)

        # set column width for the first column (checkbox)
        self.setColumnWidth(0, 25)
        # disable editing
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        # enable sorting
        self.setSortingEnabled(self._sortable)
        # disable drag
        self.setDragEnabled(self._drag)
        if self._drag:
            self.setDropIndicatorShown(True)
        # set selection mode
        self.setSelectionMode(self._selection)

        # hide columns
        model = self.model()
        for n_col in model.hidden_columns:
            self.setColumnHidden(n_col, True)

        self._is_init = True
        for col in resizable:
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Interactive)
        delegate = ColorSwatchDelegate(self)
        for column_id in model.color_columns:
            self.setItemDelegateForColumn(column_id, delegate)
        model.data_changed()

    def set_column_resize_mode(self, index: int, mode: QHeaderView.ResizeMode = QHeaderView.ResizeMode.Stretch):
        """Set column resize mode."""
        if self._is_init:
            self.horizontalHeader().setSectionResizeMode(index, mode)

    def on_check(self, row: int, value: bool) -> None:
        """Check."""
        self.evt_checked.emit(row, value)

    def tableConfig(self) -> TableConfig | None:
        """Return the column configuration (None if the table was set up without one)."""
        return self._config

    def _setTableConfig(self, config: TableConfig | None) -> None:
        """Store the column configuration without rebuilding the table (use `set_config` to apply it)."""
        self._config = config

    config = renamed_property(tableConfig, _setTableConfig, set_use="set_config(...)` or `__init__(config=...)")

    def set_config(self, config: TableConfig) -> None:
        """Replace the column configuration and rebuild the table.

        All rows are removed (`evt_reset` is emitted), so data has to be added again afterwards. The source model is
        re-created: connections to `model()` or `selectionModel()` signals have to be made again, and subclasses that
        install their own source model get a plain `QtCheckableItemModel`. A proxy model set on the view (e.g. a
        filter proxy) is kept and attached to the new source model. The previous model and selection model are deleted.
        """
        view_model = super().model()
        proxy = view_model if hasattr(view_model, "sourceModel") else None
        stale: list[ty.Any] = [self.model(), self.selectionModel()]
        # per-column delegates belong to the view and would keep painting the old color columns
        for column in self._config.color_columns if self._config else []:
            stale.append(self.itemDelegateForColumn(column))
            self.setItemDelegateForColumn(column, None)

        self._config = config
        self.init_from_config()
        if proxy is not None:
            model = self.model()
            stale.append(self.selectionModel())
            proxy.setSourceModel(model)
            model.table_proxy = proxy
            self.setModel(proxy)
            self.init()  # re-apply column settings for the proxy
        current = {id(self.model()), id(self.selectionModel()), id(proxy)}
        current |= {id(self.itemDelegateForColumn(column)) for column in config.color_columns}
        for obj in stale:
            if obj is not None and id(obj) not in current and obj.parent() is self:
                obj.deleteLater()
        self.evt_reset.emit()

    def init_from_config(self) -> None:
        """Initialize based on config."""
        self.set_data(
            data=[],
            header=self._config.header,
            no_sort_columns=self._config.no_sort_columns,
            hidden_columns=self._config.hidden_columns,
            html_columns=self._config.html_columns,
            icon_columns=self._config.icon_columns,
            color_columns=self._config.color_columns,
            checkable_columns=self._config.checkable_columns,
            text_alignment=TEXT_ALIGNMENT[self._config.text_alignment],
        )
        self._apply_config_display(self._config)

    def _apply_config_display(self, config: TableConfig) -> None:
        """Copy header tooltips and display formatters from the config to the current model."""
        model = self.model()
        if isinstance(model, QtCheckableItemModel):
            model.header_tooltips = config.tooltips
            model.formatters = config.formatters

    def set_model(self, model: QtCheckableItemModel) -> None:
        """Set model."""
        if self._config:
            model.icon_columns = self._config.icon_columns
            model.color_columns = self._config.color_columns
            model.html_columns = self._config.html_columns
            model.no_sort_columns = self._config.no_sort_columns
            model.hidden_columns = self._config.hidden_columns
            model.checkable_columns = self._config.checkable_columns
            model.text_alignment = TEXT_ALIGNMENT[self._config.text_alignment]
            model.header_tooltips = self._config.tooltips
            model.formatters = self._config.formatters
        self.setModel(model)

    def setup_model_from_config(self, config: TableConfig):
        """Setup model from config."""
        self.setup_model(
            header=config.header,
            no_sort_columns=config.no_sort_columns,
            hidden_columns=config.hidden_columns,
            html_columns=config.html_columns,
            icon_columns=config.icon_columns,
            color_columns=config.color_columns,
            checkable_columns=config.checkable_columns,
            text_alignment=TEXT_ALIGNMENT[config.text_alignment],
        )
        self._apply_config_display(config)

    def setup_model(
        self,
        header: list[str],
        no_sort_columns: list[int] | None = None,
        hidden_columns: list[int] | None = None,
        html_columns: list[int] | None = None,
        icon_columns: list[int] | None = None,
        color_columns: list[int] | None = None,
        checkable_columns: list[int] | None = None,
        text_alignment: Qt.AlignmentFlag | None = None,
    ) -> None:
        """Setup model in the table."""
        self.set_data(
            data=[],
            header=header,
            no_sort_columns=no_sort_columns,
            hidden_columns=hidden_columns,
            html_columns=html_columns,
            icon_columns=icon_columns,
            color_columns=color_columns,
            checkable_columns=checkable_columns,
            text_alignment=text_alignment,
        )

    def reset_data(self) -> None:
        """Clear table."""
        model = self.model()
        if hasattr(model, "reset_data"):
            model.reset_data()
        self.evt_reset.emit()

    def set_data(
        self,
        data: list,
        header: list[str],
        no_sort_columns: list[int] | None = None,
        hidden_columns: list[int] | None = None,
        html_columns: list[int] | None = None,
        icon_columns: list[int] | None = None,
        color_columns: list[int] | None = None,
        checkable_columns: list[int] | None = None,
        text_alignment: Qt.AlignmentFlag | None = None,
        checkable: bool | str = "auto",
    ) -> None:
        """Set data."""
        self._header_columns = header
        checkable = header[0] == "" if checkable == "auto" and header else checkable
        self._validate_data(data, len(header))
        model = QtCheckableItemModel(
            self,
            data=data,
            header=header,
            no_sort_columns=no_sort_columns or [],
            hidden_columns=hidden_columns or [],
            color_columns=color_columns or [],
            html_columns=html_columns or [],
            icon_columns=icon_columns or [],
            checkable_columns=checkable_columns or [],
            text_alignment=text_alignment,
        )
        self.checkable = bool(checkable)
        model.evt_checked.connect(self.evt_checked.emit)
        model.evt_value_checked.connect(self.evt_value_checked.emit)
        self.set_model(model)
        self.init()

    def add_row(self, data: list) -> None:
        """ADd row to the data."""
        self.add_data([data])

    def append_data(self, data: list) -> None:
        """Append data."""
        self.add_data(data)

    def add_data(self, data: list[list]) -> None:
        """Add data."""
        n_items = self.rowCount()
        self._validate_data(data)
        self.model().add_data(data)
        if n_items == 0:
            self.init()

    def _validate_data(self, data: list, n_cols: int | None = None) -> None:
        """Validate data."""
        if n_cols is None:
            n_cols = len(self._header_columns) if self._header_columns is not None else self.columnCount()
        for _data in data:
            if len(_data) != n_cols:
                logger.warning("Data is of incorrect size")

    def get_data(self) -> list[list]:
        """Get data from model.

        This returns the native data that is stored in the model.
        """
        return self.model().get_data()

    def get_all_checked(self) -> list[int]:
        """Get all checked."""
        return self.model().get_all_checked()

    def get_all_shown(self) -> list[int]:
        """Get all checked."""
        model = self.model()
        proxy = model.table_proxy
        if proxy:
            return proxy.find_visible_rows()[0]
        shown = []
        for index in range(model.rowCount()):
            if not self.isRowHidden(index):
                shown.append(index)
        return shown

    def get_all_unchecked(self) -> list[int]:
        """Get all unchecked.

        Returns
        -------
        list of ints
            List of all rows that are currently unchecked.
        """
        return self.model().get_all_unchecked()

    def toggle_all_rows(self) -> None:
        """Uncheck all values."""
        self.model().toggle_all_rows()

    def check_all_rows(self) -> None:
        """Uncheck all values."""
        self.model().check_all_rows()

    def uncheck_all_rows(self) -> None:
        """Uncheck all values."""
        self.model().uncheck_all_rows()

    def get_initial_index(self, indices: list) -> list[int]:
        """Get initial index."""
        return self.model().get_initial_indices(indices)

    def get_row_id(self, col_id: int, value: ty.Any) -> int:
        """Get the id of a value."""
        return self.model().get_row_id(col_id, value)

    def get_row_id_for_values(self, *column_and_values: ty.Tuple[int, ty.Any]) -> int:
        """Get the id of a value."""
        return self.model().get_row_id_for_values(*column_and_values)

    def get_col_data(self, col_id: int) -> list[ty.Any]:
        """Get data from model."""
        data = self.model().get_data()
        if col_id < self.columnCount():
            data = [row[col_id] for row in data]
        return data

    def get_row_data(self, row_id: int) -> list:
        """Get data from model."""
        data = self.model().get_data()
        if row_id < self.rowCount():
            data = data[row_id]
        return data

    def is_checked(self, row_id: int) -> bool:
        """Get check state of value."""
        value = self.get_value(0, row_id)
        if value == "":
            return False
        return bool(value)

    def get_value(self, col_id: int, row_id: int) -> ty.Any:
        """Get data from model."""
        data = self.model().get_data()
        if row_id < self.rowCount() and col_id < self.columnCount():
            data = data[row_id][col_id]
        return data

    def set_value(self, col_id: int, row_id: int, value: ty.Any) -> None:
        """Set value in the data model."""
        self.model().update_value(row_id, col_id, value)

    def select_row(self, row: int, match_to_sort: bool = True) -> None:
        """Select row."""
        if match_to_sort:
            row = self.model().get_sort_index(row)
        self.selectRow(row)

    def update_value(self, row: int, col: int, value: ty.Any, match_to_sort: bool = True) -> None:
        """Update value in the model."""
        if match_to_sort:
            row = self.model().get_sort_index(row)
        self.model().update_value(row, col, value)

    def remove_row(self, row_id: int) -> None:
        """Remove row from the model."""
        self.model().removeRow(row_id)

    def remove_rows(self, rows: list[int]) -> None:
        """Remove rows from the model."""
        rows = sorted(rows, reverse=True)
        for row in rows:
            self.remove_row(row)

    def update_row(self, row: int, value: list, match_to_sort: bool = True) -> None:
        """Update entire row."""
        if match_to_sort:
            row = self.model().get_sort_index(row)
        self.model().update_row(row, value)

    @contextmanager
    def block_model(self) -> ty.Generator[None, None, None]:
        """Block model signals."""
        with qt_signals_blocked(self.model(), block_signals=True):
            yield
        self.model().reset()

    def update_column(self, col: int, values: list, match_to_sort: bool = True, block_signals: bool = False) -> None:
        """Update entire row."""
        assert len(values) == self.rowCount(), (
            f"Tried to set incorrect number of rows. Expected {self.rowCount()} - got {len(values)}"
        )
        model = self.model()
        with qt_signals_blocked(model, block_signals=block_signals):
            model.update_column(col, values, match_to_sort)

    def update_values(
        self,
        row: int,
        column_value: dict[int, str | int | float | bool],
        match_to_sort: bool = True,
    ) -> None:
        """Update multiple columns for a particular row."""
        if match_to_sort:
            row = self.model().get_sort_index(row)
        self.model().update_values(row, column_value)

    # The methods below read and write the source model directly, so that rows hidden by a filter are included and no
    # row index has to be converted between sorted, inserted and visible order.
    def checkedValues(self, col_id: int) -> list[ty.Any]:
        """Return the values of one column for all checked rows, in the order of `get_all_checked`."""
        data = self.model().get_data()
        return [data[row][col_id] for row in self.model().get_all_checked()]

    def setCheckedWhere(
        self,
        col_id: int,
        values: ty.Collection[ty.Any],
        *,
        uncheck_others: bool = True,
        block_signals: bool = True,
    ) -> None:
        """Check the rows whose value in a column is in `values`.

        Parameters
        ----------
        col_id : int
            Column to compare with `values`.
        values : Collection
            Values of the rows to check. Use a set for large tables.
        uncheck_others : bool
            Uncheck all other rows. If False, their check state is left alone.
        block_signals : bool
            Do not emit any model signals (`evt_checked` included). A filter on the check state is then not updated.
        """
        model = self.model()
        with qt_signals_blocked(model, block_signals=block_signals):
            for row, row_data in enumerate(model.get_data()):
                checked = row_data[col_id] in values
                if checked or uncheck_others:
                    model.update_value(row, 0, checked)
        # the view is not told about the changes when signals are blocked
        self.viewport().update()

    def updateRowWhere(self, key_col: int, key: ty.Any, column_value: dict[int, ty.Any]) -> bool:
        """Update cells (column: value) of the first row whose `key_col` equals `key`. Return False if there is none."""
        model = self.model()
        row = model.get_row_id(key_col, key)
        if row == -1:
            return False
        model.update_values(row, column_value)
        return True

    def sort_by_column(self, column: int, direction: ty.Union[Qt.SortOrder, str] = "ascending") -> None:
        """Sort table by column."""
        if isinstance(direction, str):
            direction = Qt.SortOrder.AscendingOrder if direction == "ascending" else Qt.SortOrder.DescendingOrder
        self.model().sort(column, direction)

    def find_index_of(self, col_id: int, value: ty.Any) -> int:
        """Find index of value. Return -1 if not found."""
        col_data = self.get_col_data(col_id)
        try:
            return col_data.index(value)
        except ValueError:
            return -1

    def find_indices_of(self, col_id: int, value: ty.Any) -> list[int]:
        """Find index of value. Return -1 if not found."""
        col_data = self.get_col_data(col_id)
        return [i for i, x in enumerate(col_data) if x == value]

    def find_index_of_value_with_indices(self, col_id: int, value: ty.Any, indices: list[int]) -> int:
        """Find index of value. Return -1 if not found."""
        col_data = self.get_col_data(col_id)
        for i in indices:
            if col_data[i] == value:
                return i
        return -1

    def sortByColumn(self, index: int, order: Qt.SortOrder | None = None) -> None:
        """Sort by column, using the order shown in the header when `order` is not given."""
        if index == 0 and self.checkable:
            self.horizontalHeader().setSortIndicatorShown(False)
            if self.enable_all_check:
                self.model().toggle_all_rows()
            return None
        self.horizontalHeader().setSortIndicatorShown(True)
        if order is None:
            order = self.horizontalHeader().sortIndicatorOrder()
        return QTableView.sortByColumn(self, index, order)

    def _can_sort_column(self, column: int) -> bool:
        """Return whether the header menu offers sorting of a column."""
        model = self.model()
        if not self._sortable or model is None or (column == 0 and self.checkable):
            return False
        return column not in model.no_sort_columns

    def _sort_column(self, column: int, order: Qt.SortOrder) -> None:
        """Sort by a column in the given order."""
        self.horizontalHeader().setSortIndicatorShown(True)
        QTableView.sortByColumn(self, column, order)

    def _add_filter_actions(self, menu: QMenu, column: int) -> bool:
        """Add filter actions when a ``MultiColumnSingleValueProxyModel`` is attached."""
        proxy = QTableView.model(self)
        model = self.model()
        if not isinstance(proxy, MultiColumnSingleValueProxyModel) or model is None:
            return False
        label = self._column_label(column)
        if column in model.checkable_columns or (column == 0 and self.checkable):
            action = menu.addAction("Show checked only")
            action.triggered.connect(lambda _checked=False: proxy.setFilterByState(True, column))
            action = menu.addAction("Show unchecked only")
            action.triggered.connect(lambda _checked=False: proxy.setFilterByState(False, column))
            is_active = column in proxy.filters_by_state
        else:
            action = menu.addAction(f"Filter {label}...")
            action.triggered.connect(lambda _checked=False: self._open_text_filter(proxy, column, label))
            is_active = column in proxy.filters_by_text
        action = menu.addAction("Clear filter")
        action.setEnabled(is_active)
        action.triggered.connect(lambda _checked=False: self._clear_column_filter(proxy, column))
        return True

    def _open_text_filter(self, proxy: MultiColumnSingleValueProxyModel, column: int, label: str) -> None:
        """Ask for text and show only rows whose column contains it."""
        text = get_text(self, f"Show rows where '{label}' contains:", "Filter", proxy.filters_by_text.get(column, ""))
        if text is not None:
            proxy.setFilterByColumn(text, column)

    @staticmethod
    def _clear_column_filter(proxy: MultiColumnSingleValueProxyModel, column: int) -> None:
        """Clear the text and check-state filters of a column."""
        if column in proxy.filters_by_state:
            proxy.setFilterByState(None, column)
        if column in proxy.filters_by_text:
            proxy.setFilterByColumn("", column)

    def _emit_double_clicked_row(self, index: QModelIndex) -> None:
        """Forward the double-clicked row index via the legacy signal."""
        self.evt_double_clicked.emit(index.row())

    def keyPressEvent(self, event):
        """Process key event press."""
        super().keyPressEvent(event)
        row = self.currentIndex().row()
        self.selectRow(row)
        event.row = _make_index_getter(row)  # make row retrieval a function so its compatible with other methods
        self.evt_keypress.emit(event)

    #         # take into account change of order
    #         idx = self.model().get_initial_index(row) if row >= 0 else -1
    #         self.keyPressSignal.emit(idx)

    def create_index(self, row: int = 0, column: int = 0) -> QModelIndex:
        """Create index."""
        return self.model().createIndex(row, column)


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.utils.dev import qframe

    app, frame, ha = qframe(False)
    frame.setMinimumSize(900, 500)

    config = (
        TableConfig()
        .add("", "check", dtype="bool")
        .add("Name", "name")
        .add("City", "city")
        .add("Score", "score")
        .add("Active", "active", dtype="bool", checkable=True)
        .add("Color", "color", dtype="str", is_color=True)
    )
    table = QtCheckableTableView(frame, config=config, enable_all_check=True)
    # table.setup_model_from_config(config)
    table.add_data(
        [
            [True, "Alice", "Berlin", 92, True, "#ff00ff"],
            [False, "Bob", "Paris", 78, False, "#00ffff"],
            [True, "Carol", "Berlin", 85, True, "#ff0000"],
            [False, "Dave", "London", 60, False, "#ff0000"],
            [True, "Eve", "Tokyo", 99, True, "#00ff0f"],
        ],
    )
    ha.addWidget(table)

    frame.show()
    sys.exit(app.exec())
