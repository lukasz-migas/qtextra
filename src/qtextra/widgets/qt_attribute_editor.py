"""Spreadsheet-style editor for per-sample attributes (groups, tags, metadata).

Rows are samples and columns are attributes. Categorical values are shown as coloured chips, tags (yes/no
attributes) as a single chip, numbers right-aligned and dates as text. A side palette shows the current
attribute's values; clicking one applies it to the selected rows. Edits are tracked until the owner saves them:
the widget never reads or writes files itself, it emits ``evt_save_requested`` with the changes.

The state lives in :class:`qtextra.utils.sample_attributes.SampleAttributeStore`.
"""

from __future__ import annotations

import re
import typing as ty
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path

from qtpy.QtCore import (
    QAbstractTableModel,
    QDate,
    QEvent,
    QLocale,
    QModelIndex,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from qtpy.QtGui import QColor, QDoubleValidator, QFont, QFontMetrics, QKeySequence, QMouseEvent, QPainter, QPen
from qtpy.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QComboBox,
    QDateEdit,
    QFrame,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QSplitter,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QToolTip,
    QWidget,
)

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.utils.sample_attributes import (
    ID_COLUMNS,
    AttributeInfo,
    ImportPlan,
    Kind,
    SampleAttributeStore,
    Value,
    plan_import,
    read_table,
    write_table,
)
from qtextra.widgets.qt_dialog import QtDialog
from qtextra.widgets.qt_value_bar import QtValueBarGroup, ValueBarItem

__all__ = ("QtSampleAttributeEditor",)

KIND_LABEL: dict[str, str] = {
    "categorical": "CATEGORY",
    "number": "NUMBER",
    "date": "DATE",
    "tag": "TAG",
    "text": "TEXT",
}
TABLE_FILTER = "Delimited text (*.csv *.tsv *.txt);;CSV (*.csv);;TSV (*.tsv);;Text (*.txt)"
NAME_COLUMN = "\x00sample"  # sentinel key of the sample-name column
ADD_COLUMN = "\x00add"  # sentinel key of the trailing "+" column
KEY_ROLE = Qt.ItemDataRole.UserRole + 1
KIND_ROLE = Qt.ItemDataRole.UserRole + 2
RAW_ROLE = Qt.ItemDataRole.UserRole + 3
DIRTY_ROLE = Qt.ItemDataRole.UserRole + 4
ERROR_ROLE = Qt.ItemDataRole.UserRole + 5
READONLY_ROLE = Qt.ItemDataRole.UserRole + 6


# ---------------------------------------------------------------------------------------------------------------------
# Colours and painting helpers
# ---------------------------------------------------------------------------------------------------------------------
def _theme(name: str) -> QColor:
    return THEMES.get_qt_color(name)


def _blend(a: QColor, b: QColor, t: float) -> QColor:
    return QColor(
        int(a.red() + (b.red() - a.red()) * t),
        int(a.green() + (b.green() - a.green()) * t),
        int(a.blue() + (b.blue() - a.blue()) * t),
    )


def _muted() -> QColor:
    return _blend(_theme("text"), _theme("background"), 0.45)


def _with_alpha(color: QColor | str, alpha: float) -> QColor:
    out = QColor(color)
    out.setAlphaF(alpha)
    return out


def _natural_key(text: str) -> list[tuple[int, int | str]]:
    """Sort key that orders 'Kidney 2' before 'Kidney 19' and ignores case."""
    return [(0, int(part)) if part.isdecimal() else (1, part) for part in re.split(r"(\d+)", text.casefold()) if part]


def _number_validator(editor: QLineEdit) -> QDoubleValidator:
    validator = QDoubleValidator(editor)
    locale = QLocale.c()
    locale.setNumberOptions(QLocale.NumberOption.RejectGroupSeparator)
    validator.setLocale(locale)
    return validator


def _format_value(value: Value | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:g}"
    return str(value)


def _value_labels(values: list[Value]) -> list[str]:
    labels = [_format_value(value) for value in values]
    return labels if len(set(labels)) == len(labels) else [repr(value) for value in values]


def draw_chip(painter: QPainter, rect: QRect, text: str, color: str, font: QFont, left: int = 6) -> QRectF:
    """Draw a rounded chip with a coloured dot, left-aligned inside ``rect``."""
    fm = QFontMetrics(font)
    height = min(rect.height() - 8, fm.height() + 6)
    width = min(fm.horizontalAdvance(text) + 32, rect.width() - left - 4)
    chip = QRectF(rect.left() + left, rect.center().y() - height / 2 + 0.5, width, height)
    painter.setPen(QPen(_with_alpha(color, 0.85), 1))
    painter.setBrush(_with_alpha(color, 0.22))
    painter.drawRoundedRect(chip, height / 2, height / 2)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(color))
    painter.drawEllipse(QRectF(chip.left() + 7, chip.center().y() - 3.5, 7, 7))
    painter.setPen(_theme("text"))
    painter.setFont(font)
    text_rect = chip.adjusted(18, 0, -8, 0)
    elided = fm.elidedText(text, Qt.TextElideMode.ElideRight, int(text_rect.width()))
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter, elided)
    return chip


# ---------------------------------------------------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------------------------------------------------
class SampleAttributeTableModel(QAbstractTableModel):
    """Table model over a :class:`SampleAttributeStore`.

    Columns are the sample name, the visible attributes and a trailing "+" column.
    """

    evt_changed = Signal()

    def __init__(self, store: SampleAttributeStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.show_hidden = False
        self.failed: dict[str, str] = {}
        self.sample_label = "Sample"
        self.display_label = "Display name"
        self._columns: list[str] = []
        self._infos: dict[str, AttributeInfo] = {}
        self._build_columns()

    # Structure -----------------------------------------------------------------------------------------------------
    def _build_columns(self) -> None:
        infos = self.store.attributes()
        self._infos = {info.key: info for info in infos}
        keys = [info.key for info in infos if self.show_hidden or not info.hidden]
        self._columns = [NAME_COLUMN, *keys, ADD_COLUMN]

    def refresh(self, structure: bool = False) -> None:
        """Notify views after the store changed. ``structure`` rebuilds the columns."""
        if structure or self._needs_rebuild():
            self.beginResetModel()
            self._build_columns()
            self.endResetModel()
        else:
            self._infos = {info.key: info for info in self.store.attributes()}
            if self.rowCount() and self.columnCount():
                self.dataChanged.emit(self.index(0, 0), self.index(self.rowCount() - 1, self.columnCount() - 1))
            self.headerDataChanged.emit(Qt.Orientation.Horizontal, 0, self.columnCount() - 1)
        self.evt_changed.emit()

    def _needs_rebuild(self) -> bool:
        keys = [info.key for info in self.store.attributes() if self.show_hidden or not info.hidden]
        return [NAME_COLUMN, *keys, ADD_COLUMN] != self._columns or self.rowCount() != len(self.store.samples)

    def key_at(self, column: int) -> str | None:
        """Key shown in ``column`` (or a sentinel), ``None`` when out of range."""
        return self._columns[column] if 0 <= column < len(self._columns) else None

    def info(self, key: str | None) -> AttributeInfo | None:
        """Attribute info for ``key``."""
        return self._infos.get(key) if key else None

    def column_of(self, key: str) -> int:
        """Column showing ``key``, or -1."""
        return self._columns.index(key) if key in self._columns else -1

    def attribute_keys(self) -> list[str]:
        """Visible attribute keys in column order."""
        return [k for k in self._columns if k not in (NAME_COLUMN, ADD_COLUMN)]

    def title_of(self, key: str) -> str:
        """Human readable column title."""
        if key == NAME_COLUMN:
            return self.sample_label
        if key == self.store.display_key:
            return self.display_label
        return key

    # Qt API --------------------------------------------------------------------------------------------------------
    def rowCount(self, parent: QModelIndex | None = None) -> int:
        """Number of samples."""
        return 0 if parent is not None and parent.isValid() else len(self.store.samples)

    def columnCount(self, parent: QModelIndex | None = None) -> int:
        """Number of columns."""
        return 0 if parent is not None and parent.isValid() else len(self._columns)

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        """Item flags."""
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        info = self.info(self.key_at(index.column()))
        if info and not info.readonly and info.kind != "tag":
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole) -> ty.Any:
        """Item data."""
        if not index.isValid():
            return None
        key = self.key_at(index.column())
        if key is None or key == ADD_COLUMN:
            return ADD_COLUMN if role == KEY_ROLE else None
        sample = self.store.samples[index.row()]
        if key == NAME_COLUMN:
            if role in (Qt.ItemDataRole.DisplayRole, RAW_ROLE):
                return sample
            if role == KEY_ROLE:
                return NAME_COLUMN
            if role == DIRTY_ROLE:
                return self.store.is_sample_dirty(sample)
            if role == ERROR_ROLE:
                return self.failed.get(sample)
            if role == Qt.ItemDataRole.ToolTipRole:
                if sample in self.failed:
                    return f"Not saved: {self.failed[sample]}"
                if self.store.is_sample_dirty(sample):
                    return "Has unsaved changes"
            return None
        info = self.info(key)
        raw = self.store.get(sample, key)
        if role == Qt.ItemDataRole.DisplayRole:
            return _format_value(raw)
        if role == Qt.ItemDataRole.EditRole:
            return raw
        if role == RAW_ROLE:
            return raw
        if role == KEY_ROLE:
            return key
        if role == KIND_ROLE:
            return info.kind if info else "categorical"
        if role == READONLY_ROLE:
            return bool(info and info.readonly)
        if role == DIRTY_ROLE:
            return self.store.is_cell_dirty(sample, key)
        if role == Qt.ItemDataRole.ToolTipRole and self.store.is_cell_dirty(sample, key):
            old = self.store.original[sample].get(key)
            return f"Unsaved change - was: {_format_value(old) or '(not set)'}"
        return None

    def setData(self, index: QModelIndex, value: ty.Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        """Set a single cell (``None`` or empty clears it)."""
        key = self.key_at(index.column())
        if not index.isValid() or key in (None, NAME_COLUMN, ADD_COLUMN):
            return False
        changed = self.store.set_cells([(self.store.samples[index.row()], key, value)])
        if changed:
            self.refresh()
        return bool(changed)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole) -> ty.Any:
        """Header data."""
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            key = self.key_at(section)
            return "+" if key == ADD_COLUMN else self.title_of(key) if key else None
        return None


class SampleFilterProxy(QSortFilterProxyModel):
    """Row filtering (search and per-attribute value filters) and type-aware sorting."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.search = ""
        self.value_filters: dict[str, set[tuple[type, Value]]] = {}
        self.setSortRole(RAW_ROLE)

    def source(self) -> SampleAttributeTableModel:
        """Source model."""
        return ty.cast(SampleAttributeTableModel, self.sourceModel())

    def filterAcceptsRow(self, row: int, parent: QModelIndex) -> bool:
        """Apply value filters and search terms."""
        store = self.source().store
        if row >= len(store.samples):
            return False
        sample = store.samples[row]
        tags = store.values[sample]
        for key, allowed in self.value_filters.items():
            value = tags.get(key)
            if value is None or (type(value), value) not in allowed:
                return False
        if not self.search:
            return True
        words = [sample, *map(_format_value, tags.values()), *(k for k, v in tags.items() if v is True)]
        haystack = " ".join(words).casefold()
        return all(term in haystack for term in self.search.casefold().split())

    def lessThan(self, left: QModelIndex, right: QModelIndex) -> bool:
        """Numbers sort numerically, text ignoring case, empty cells always last."""
        a, b = left.data(RAW_ROLE), right.data(RAW_ROLE)
        if a is None or b is None:
            if self.sortOrder() == Qt.SortOrder.AscendingOrder:
                return a is not None and b is None
            return a is None and b is not None
        a_is_number = isinstance(a, (int, float)) and not isinstance(a, bool)
        b_is_number = isinstance(b, (int, float)) and not isinstance(b, bool)
        if a_is_number != b_is_number:
            return a_is_number
        if a_is_number:
            return a < b
        return _natural_key(str(a)) < _natural_key(str(b))


# ---------------------------------------------------------------------------------------------------------------------
# Delegate and header
# ---------------------------------------------------------------------------------------------------------------------
class SampleAttributeDelegate(QStyledItemDelegate):
    """Paints chips, tags, numbers and the unsaved / failed markers; provides typed editors."""

    def __init__(self, store: SampleAttributeStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        """Paint a cell."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = option.rect
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hovered = bool(option.state & QStyle.StateFlag.State_MouseOver)
        if selected:
            painter.fillRect(rect, _with_alpha(_theme("highlight"), 0.22))
            if index.column() == 0:
                painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), _theme("highlight"))
        elif hovered:
            painter.fillRect(rect, _with_alpha(_theme("highlight"), 0.10))
        key = index.data(KEY_ROLE)
        if key == ADD_COLUMN or key is None:
            painter.restore()
            return
        kind, raw = index.data(KIND_ROLE), index.data(RAW_ROLE)
        dirty = bool(index.data(DIRTY_ROLE))
        font = QFont(option.font)
        if dirty and key != NAME_COLUMN:
            painter.fillRect(rect, _with_alpha(_theme("warning"), 0.12))
            painter.fillRect(QRect(rect.left(), rect.top() + 3, 2, rect.height() - 6), _theme("warning"))

        if key == NAME_COLUMN:
            self._paint_name(painter, rect, font, str(raw), dirty, index.data(ERROR_ROLE))
        elif raw is None or (kind == "tag" and raw is False):
            if kind == "tag" and hovered and not index.data(READONLY_ROLE):
                painter.setPen(QPen(_muted(), 1, Qt.PenStyle.DashLine))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QRectF(rect.left() + 10, rect.center().y() - 5, 10, 10))
        elif kind == "categorical" and key != self.store.display_key:
            draw_chip(painter, rect, _format_value(raw), self.store.color_for(raw), font)
        elif kind == "tag":
            draw_chip(painter, rect, key, self.store.color_for(key), font)
        elif kind == "number":
            font.setStyleHint(QFont.StyleHint.Monospace)
            font.setFamily("Menlo")
            painter.setFont(font)
            painter.setPen(_theme("text"))
            align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight
            painter.drawText(rect.adjusted(6, 0, -12, 0), align, _format_value(raw))
        else:
            painter.setPen(_muted() if kind == "date" or index.data(READONLY_ROLE) else _theme("text"))
            text = QFontMetrics(font).elidedText(_format_value(raw), Qt.TextElideMode.ElideRight, rect.width() - 16)
            painter.drawText(rect.adjusted(10, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, text)
        painter.restore()

    @staticmethod
    def _paint_name(painter: QPainter, rect: QRect, font: QFont, text: str, dirty: bool, error: str | None) -> None:
        marker = QRectF(rect.left() + 10, rect.center().y() - 4, 8, 8)
        if error:
            badge = marker.adjusted(-2, -2, 2, 2)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_theme("error"))
            painter.drawEllipse(badge)
            small = QFont(font)
            small.setBold(True)
            small.setPointSizeF(max(6.0, font.pointSizeF() * 0.8))
            painter.setFont(small)
            painter.setPen(QColor("white"))
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "!")
        elif dirty:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_theme("warning"))
            painter.drawEllipse(marker)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(_theme("text"))
        elided = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideMiddle, rect.width() - 32)
        painter.drawText(rect.adjusted(26, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter, elided)

    def editorEvent(self, event: QEvent, model: ty.Any, option: QStyleOptionViewItem, index: QModelIndex) -> bool:
        """Toggle tags with a plain left click."""
        if (
            index.data(KIND_ROLE) == "tag"
            and not index.data(READONLY_ROLE)
            and isinstance(event, QMouseEvent)
            and event.type() == QEvent.Type.MouseButtonRelease
            and event.button() == Qt.MouseButton.LeftButton
            and event.modifiers() == Qt.KeyboardModifier.NoModifier
        ):
            model.setData(index, None if index.data(RAW_ROLE) is True else True)
            return True
        return super().editorEvent(event, model, option, index)

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: QModelIndex) -> QWidget:
        """Typed editor for a cell."""
        kind, key = index.data(KIND_ROLE), index.data(KEY_ROLE)
        if kind == "categorical" and key != self.store.display_key:
            combo = QComboBox(parent)
            combo.setEditable(True)
            combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            combo.addItems([_format_value(v) for v in self.store.unique_values(key)])
            return combo
        if kind == "date":
            editor = QDateEdit(parent)
            editor.setCalendarPopup(True)
            editor.setDisplayFormat("yyyy-MM-dd")
            return editor
        editor = QLineEdit(parent)
        if kind == "number":
            editor.setValidator(_number_validator(editor))
        return editor

    def setEditorData(self, editor: QWidget, index: QModelIndex) -> None:
        """Load the cell value into the editor."""
        raw = index.data(RAW_ROLE)
        if isinstance(editor, QComboBox):
            editor.setCurrentText(_format_value(raw))
        elif isinstance(editor, QDateEdit):
            date = QDate.fromString(str(raw), Qt.DateFormat.ISODate) if raw else QDate.currentDate()
            editor.setDate(date)
        elif isinstance(editor, QLineEdit):
            editor.setText(str(raw) if isinstance(raw, float) else _format_value(raw))

    def setModelData(self, editor: QWidget, model: ty.Any, index: QModelIndex) -> None:
        """Write the editor value back."""
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText())
        elif isinstance(editor, QDateEdit):
            model.setData(index, editor.date().toString(Qt.DateFormat.ISODate))
        elif isinstance(editor, QLineEdit):
            model.setData(index, editor.text())


class SampleAttributeHeader(QHeaderView):
    """Two-line header (name and type) with sort arrow, current-attribute underline and warning/filter badges."""

    SORT_ZONE = 20

    def __init__(self, model: SampleAttributeTableModel, proxy: SampleFilterProxy, parent: QWidget | None = None):
        super().__init__(Qt.Orientation.Horizontal, parent)
        self.model_ = model
        self.proxy = proxy
        self.current_key: str | None = None
        self.sort_key: str | None = None
        self.sort_order = Qt.SortOrder.AscendingOrder
        self.hover_section = -1
        self.setMouseTracking(True)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setMinimumHeight(46)
        self.setStretchLastSection(False)
        self.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)

    def paintSection(self, painter: QPainter, rect: QRect, logical: int) -> None:
        """Paint one header section."""
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.fillRect(rect, _blend(_theme("background"), _theme("text"), 0.04))
        painter.setPen(_with_alpha(_theme("text"), 0.1))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        key = self.model_.key_at(logical)
        font = QFont(self.font())
        if key is None or key == ADD_COLUMN:
            font.setPointSizeF(font.pointSizeF() * 1.4)
            painter.setFont(font)
            painter.setPen(_with_alpha(_theme("text"), 0.9 if logical == self.hover_section else 0.5))
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, "+")
            painter.restore()
            return
        info = self.model_.info(key)
        if key == self.current_key:
            painter.fillRect(QRect(rect.left() + 4, rect.bottom() - 2, rect.width() - 8, 3), _theme("highlight"))
        title_font = QFont(font)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(_theme("text"))
        top = rect.adjusted(10, 6, -(self.SORT_ZONE + 20), -rect.height() // 2)
        title = QFontMetrics(title_font).elidedText(self.model_.title_of(key), Qt.TextElideMode.ElideRight, top.width())
        painter.drawText(top, Qt.AlignmentFlag.AlignBottom, title)
        if info is not None:
            small = QFont(font)
            small.setPointSizeF(max(6.0, small.pointSizeF() * 0.78))
            small.setLetterSpacing(QFont.SpacingType.PercentageSpacing, 108)
            painter.setFont(small)
            painter.setPen(_muted())
            subtitle = "" if key == self.model_.store.display_key else KIND_LABEL[info.kind]
            if info.readonly:
                subtitle = f"{subtitle}  READ-ONLY".strip()
            painter.drawText(rect.adjusted(10, rect.height() // 2 + 2, -6, -4), Qt.AlignmentFlag.AlignTop, subtitle)

        is_sorted = key == self.sort_key
        if is_sorted or logical == self.hover_section:
            color = _theme("highlight") if is_sorted else _with_alpha(_theme("text"), 0.35)
            zone = QRectF(rect.right() - self.SORT_ZONE, rect.top(), self.SORT_ZONE - 4, rect.height())
            self._draw_sort_arrow(painter, zone, color, self.sort_order if is_sorted else None)
        badge = QRectF(rect.right() - self.SORT_ZONE - 16, rect.center().y() - 7, 14, 14)
        if info is not None and self.model_.store.issues(key):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_theme("warning"))
            painter.drawEllipse(badge)
            painter.setPen(QColor("black"))
            painter.setFont(title_font)
            painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, "!")
        elif key in self.proxy.value_filters:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_theme("highlight"))
            painter.drawEllipse(badge.adjusted(3, 3, -3, -3))
        painter.restore()

    @staticmethod
    def _draw_sort_arrow(painter: QPainter, zone: QRectF, color: QColor, order: Qt.SortOrder | None) -> None:
        cx, cy = zone.center().x(), zone.center().y()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if order in (None, Qt.SortOrder.AscendingOrder):
            painter.drawPolygon([QPointF(cx - 4, cy - 2), QPointF(cx + 4, cy - 2), QPointF(cx, cy - 7)])
        if order in (None, Qt.SortOrder.DescendingOrder):
            painter.drawPolygon([QPointF(cx - 4, cy + 2), QPointF(cx + 4, cy + 2), QPointF(cx, cy + 7)])

    def tooltip_for(self, logical: int) -> str:
        """Tooltip text for a section."""
        key = self.model_.key_at(logical)
        if key is None or key == ADD_COLUMN:
            return "Add a new attribute"
        if key == NAME_COLUMN:
            return f"{self.model_.sample_label} (read-only)<br><i>Click to sort</i>"
        info = self.model_.info(key)
        store = self.model_.store
        kind = KIND_LABEL[info.kind].lower() if info else ""
        count = (
            sum(n for value, n in store.value_counts(key) if value is True)
            if info and info.kind == "tag"
            else store.count_set(key)
        )
        lines = [
            f"<b>{self.model_.title_of(key)}</b> - {kind}",
            f"Set on {count} of {len(store.samples)}",
        ]
        if info and info.readonly:
            lines.append("Read-only")
        warn = _theme("warning").name()
        for issue in store.issues(key):
            lines.append(f"<span style='color:{warn}'><b>Warning:</b> {issue.message}</span>")
        if key in self.proxy.value_filters:
            allowed = self.proxy.value_filters[key]
            values = [value for value, _ in store.value_counts(key)]
            identities = {(type(value), value) for value in values}
            values.extend(value for _, value in allowed - identities)
            shown = ", ".join(
                sorted(
                    label
                    for value, label in zip(values, _value_labels(values), strict=True)
                    if (type(value), value) in allowed
                )
            )
            lines.append(f"Filtered to: {shown}")
        lines.append("<i>Click to select and sort (ascending, descending, off) - right-click for more</i>")
        return "<br>".join(lines)

    def viewportEvent(self, event: QEvent) -> bool:
        """Show rich tooltips and track hover."""
        if event.type() == QEvent.Type.ToolTip:
            logical = self.logicalIndexAt(event.pos())
            if logical >= 0:
                QToolTip.showText(event.globalPos(), self.tooltip_for(logical), self)
            return True
        if event.type() == QEvent.Type.Leave:
            self.hover_section = -1
            self.viewport().update()
        return super().viewportEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        """Track hovered section."""
        logical = self.logicalIndexAt(event.position().toPoint())
        if logical != self.hover_section:
            self.hover_section = logical
            self.viewport().update()
        super().mouseMoveEvent(event)


# ---------------------------------------------------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------------------------------------------------
class SampleAttributePalette(QFrame):
    """Side panel for the current attribute: values (click to apply), issues and quick actions."""

    evt_apply = Signal(object)  # value; None clears
    evt_merge = Signal(str, str)  # source, target
    evt_color_changed = Signal(str, str)

    def __init__(self, store: SampleAttributeStore, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.key: str | None = None
        self.title_text = ""
        self.n_selected = 0
        self._merge: tuple[str, str] | None = None
        self.setMinimumWidth(240)
        self.setMaximumWidth(360)

        self.title = hp.make_label(self, "", bold=True, font_size=13, elide_mode=Qt.TextElideMode.ElideRight)
        self.kind = hp.make_label(self, "", font_size=9)
        self.summary = hp.make_label(self, "", wrap=True)

        self.issue_card = QFrame(self)
        self.issue_card.setObjectName("sample_attribute_issue_card")
        self.issue_text = hp.make_label(self.issue_card, "", wrap=True)
        self.issue_btn = hp.make_btn(self.issue_card, "Merge", func=self._on_merge)
        hp.make_v_layout(self.issue_text, self.issue_btn, spacing=6, margin=(10, 8, 10, 8), parent=self.issue_card)
        self.issue_card.hide()

        self.hint = hp.make_label(self, "", wrap=True)
        self.values = QtValueBarGroup(self)
        self.values.evt_clicked.connect(self._on_value_clicked)
        self.values.evt_color_changed.connect(self._on_color_changed)
        values_widget, self.values_scroll = hp.make_scroll_area(self, horizontal=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.values_scroll.setFrameShape(QFrame.Shape.NoFrame)
        hp.make_v_layout(self.values, spacing=0, margin=0, parent=values_widget)

        self.value_edit = hp.make_line_edit(
            self, placeholder="New value - Enter to apply", func_enter=self._on_value_entered
        )
        self._number_validator = _number_validator(self.value_edit)
        self.date_edit = QDateEdit(self)
        self.date_edit.setCalendarPopup(True)
        self.date_edit.setDisplayFormat("yyyy-MM-dd")
        self.date_edit.setDate(QDate.currentDate())
        self.date_btn = hp.make_btn(self, "Apply", func=self._on_date_apply)
        self.date_row = QWidget(self)
        hp.make_h_layout(self.date_edit, self.date_btn, stretch_id=(0,), spacing=4, margin=0, parent=self.date_row)
        self.tag_btn = hp.make_btn(self, "Tag selected", func=lambda: self.evt_apply.emit(True))
        self.clear_btn = hp.make_btn(self, "Clear selected", func=lambda: self.evt_apply.emit(None))

        hp.make_v_layout(
            hp.make_h_layout(self.title, self.kind, stretch_id=(0,), spacing=8),
            self.summary,
            self.issue_card,
            hp.make_h_line(self, thin=True),
            self.hint,
            self.values_scroll,
            self.value_edit,
            self.date_row,
            self.tag_btn,
            self.clear_btn,
            stretch_id=(5,),
            spacing=8,
            margin=(12, 12, 12, 12),
            parent=self,
        )
        self.rebuild()

    # Public --------------------------------------------------------------------------------------------------------
    def set_key(self, key: str | None, title: str = "") -> None:
        """Show ``key``."""
        self.key = key
        self.title_text = title or (key or "")
        self.rebuild()

    def set_selection_count(self, n: int) -> None:
        """Update how many rows are selected."""
        self.n_selected = n
        self._update_enabled()

    def rebuild(self) -> None:
        """Refresh everything from the store."""
        key = self.key
        if key is None or key not in self.store.all_keys():
            self.title.setText("No attribute")
            self.kind.setText("")
            self.summary.setText("Click a column header, or add an attribute with '+'.")
            self.issue_card.hide()
            self.values.clear()
            self._update_enabled()
            return
        kind = self.store.kind_of(key)
        readonly = self.store.is_readonly(key)
        self.title.setText(self.title_text)
        self.kind.setText(f"<span style='color:{_muted().name()}'>{KIND_LABEL[kind]}</span>")
        counts = self.store.value_counts(key)
        total = len(self.store.samples)
        n_set = sum(n for value, n in counts if kind != "tag" or value is True)
        summary = f"{n_set} of {total} set"
        if kind == "number" and counts:
            numbers: list[tuple[float, int]] = []
            for value, count in counts:
                try:
                    number = float(value)
                except (ValueError, OverflowError):
                    continue
                numbers.append((number, count))
            if numbers:
                mean = sum(number * count for number, count in numbers) / sum(count for _, count in numbers)
                summary += f"<br><span style='color:{_muted().name()}'>min {min(numbers)[0]:g} - max {max(numbers)[0]:g} - mean {mean:.3g}</span>"
        elif kind == "date" and counts:
            dates = sorted(str(v) for v, _ in counts)
            summary += f"<br><span style='color:{_muted().name()}'>{dates[0]} to {dates[-1]}</span>"
        elif kind in ("categorical", "text"):
            summary += f" - {len(counts)} value(s) - {total - n_set} empty"
        self.summary.setText(summary)
        self._update_issues(key)

        if kind == "tag":
            items = [ValueBarItem(True, key, self.store.color_for(key), n_set)]
        elif kind in ("categorical", "text") and key != self.store.display_key:
            labels = _value_labels([value for value, _ in counts])
            items = [
                ValueBarItem(value, label, self.store.color_for(value), n)
                for (value, n), label in zip(counts, labels, strict=True)
            ]
        else:
            items = []
        self.values.color_editable = kind in ("categorical", "tag")
        self.values.clickable = not readonly
        self.values.set_items(items, total=total)
        # the (possibly empty) list always stays in the layout: it owns the stretch that keeps the rest packed

        self.value_edit.setVisible(kind in ("categorical", "text", "number"))
        self.value_edit.setValidator(self._number_validator if kind == "number" else None)
        self.value_edit.setPlaceholderText(
            "Set value - Enter to apply"
            if kind == "number" or key == self.store.display_key
            else "New value - Enter to apply"
        )
        self.date_row.setVisible(kind == "date")
        self.tag_btn.setVisible(kind == "tag")
        self._update_enabled()

    # Internals -----------------------------------------------------------------------------------------------------
    def _update_enabled(self) -> None:
        editable = self.key is not None and self.key in self.store.all_keys() and not self.store.is_readonly(self.key)
        enabled = editable and self.n_selected > 0
        if self.key is None or self.key not in self.store.all_keys():
            self.hint.setText("")
        elif not editable:
            self.hint.setText("This attribute is read-only.")
        else:
            action = "click a value" if len(self.values) else "enter a value below"
            if self.n_selected:
                self.hint.setText(f"{action.capitalize()} to apply it to <b>{self.n_selected}</b> selected row(s).")
            else:
                self.hint.setText(f"Select rows in the table, then {action} to apply it.")
        # the value list stays enabled so colours can be changed without a selection
        for widget in (self.value_edit, self.date_row, self.tag_btn, self.clear_btn):
            widget.setEnabled(enabled)

    def _update_issues(self, key: str) -> None:
        issues = self.store.issues(key)
        self.issue_card.setVisible(bool(issues))
        self._merge = None
        if not issues:
            return
        issue = issues[0]
        warn = _theme("warning")
        self.issue_card.setStyleSheet(
            f"#sample_attribute_issue_card {{ border: 1px solid {warn.name()}; border-radius: 8px;"
            f" background: {_with_alpha(warn, 0.12).name(QColor.NameFormat.HexArgb)}; }}"
        )
        self.issue_text.setText(f"<b style='color:{warn.name()}'>Warning</b><br>{issue.message}")
        if issue.source and issue.target:
            self._merge = (issue.source, issue.target)
            self.issue_btn.setText(f"Merge '{issue.source}' into '{issue.target}'")
        self.issue_btn.setVisible(self._merge is not None)

    def _on_merge(self) -> None:
        if self._merge:
            self.evt_merge.emit(*self._merge)

    def _on_value_clicked(self, value: Value) -> None:
        self.evt_apply.emit(value)

    def _on_value_entered(self) -> None:
        text = self.value_edit.text().strip()
        if text:
            self.evt_apply.emit(text)
            self.value_edit.clear()

    def _on_date_apply(self) -> None:
        self.evt_apply.emit(self.date_edit.date().toString(Qt.DateFormat.ISODate))

    def _on_color_changed(self, value: Value, color: str) -> None:
        name = self.key if value is True and self.key else str(value)
        self.store.colors[name] = color
        self.evt_color_changed.emit(name, color)


# ---------------------------------------------------------------------------------------------------------------------
# Import dialog
# ---------------------------------------------------------------------------------------------------------------------
class SampleAttributeImportDialog(QtDialog):
    """Preview of a table import: which rows matched, which columns to import and every change."""

    def __init__(self, parent: QWidget | None, plan: ImportPlan, path: str | Path, sample_label: str = "sample"):
        self.plan = plan
        self.path = Path(path)
        self.sample_label = sample_label
        super().__init__(parent, title="Import attributes")
        self.setMinimumSize(720, 520)
        self._update_preview()

    def make_panel(self) -> ty.Any:
        """Build the dialog."""
        plan = self.plan
        info = f"<b>{self.path.name}</b> - matched {len(plan.matched)} row(s) by '{plan.id_column}'"
        if plan.unmatched:
            listed = ", ".join(plan.unmatched[:10]) + (" ..." if len(plan.unmatched) > 10 else "")
            info += f"<br><span style='color:{_theme('warning').name()}'>{len(plan.unmatched)} row(s) did not match any {self.sample_label}: {listed}</span>"
        if plan.ambiguous:
            listed = ", ".join(plan.ambiguous[:10]) + (" ..." if len(plan.ambiguous) > 10 else "")
            info += (
                f"<br>{len(plan.ambiguous)} row(s) matched multiple {self.sample_label}s and will be skipped: {listed}"
            )
        if plan.invalid:
            info += f"<br><span style='color:{_theme('warning').name()}'>{len(plan.invalid)} cell(s) are not valid for their column and will be skipped.</span>"
        self.info_label = hp.make_label(self, info, wrap=True)

        self.columns = QListWidget(self)
        self.columns.setMaximumWidth(220)
        counts: dict[str, int] = {}
        for _, key, _, _ in plan.changes:
            counts[key] = counts.get(key, 0) + 1
        for key in plan.columns:
            item = QListWidgetItem(f"{key}  ({KIND_LABEL[plan.kinds[key]].lower()}, {counts.get(key, 0)} change(s))")
            item.setData(Qt.ItemDataRole.UserRole, key)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked if counts.get(key) else Qt.CheckState.Unchecked)
            self.columns.addItem(item)
        self.columns.itemChanged.connect(self._update_preview)

        self.preview = QTableWidget(0, 4, self)
        self.preview.setHorizontalHeaderLabels([self.sample_label.title(), "Attribute", "Current", "New"])
        self.preview.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.preview.verticalHeader().hide()
        self.preview.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)

        self.ok_btn = hp.make_btn(self, "Apply", func=self.accept)
        self.cancel_btn = hp.make_btn(self, "Cancel", func=self.reject)
        return hp.make_v_layout(
            self.info_label,
            hp.make_h_layout(
                hp.make_v_layout(hp.make_label(self, "Columns", bold=True), self.columns, stretch_id=(1,)),
                hp.make_v_layout(hp.make_label(self, "Changes", bold=True), self.preview, stretch_id=(1,)),
                stretch_id=(1,),
            ),
            hp.make_tip_label(
                self, "Changes are applied to the editor only - nothing is written until you save.", alignment=None
            ),
            hp.make_h_layout(self.ok_btn, self.cancel_btn, stretch_before=True),
            stretch_id=(1,),
        )

    def selected_columns(self) -> list[str]:
        """Columns ticked for import."""
        return [
            self.columns.item(i).data(Qt.ItemDataRole.UserRole)
            for i in range(self.columns.count())
            if self.columns.item(i).checkState() == Qt.CheckState.Checked
        ]

    def _update_preview(self, *_: ty.Any) -> None:
        keep = set(self.selected_columns())
        rows = [c for c in self.plan.changes if c[1] in keep]
        self.preview.setRowCount(len(rows))
        for i, (sample, key, old, new) in enumerate(rows):
            for j, text in enumerate((sample, key, _format_value(old) or "(not set)", _format_value(new))):
                self.preview.setItem(i, j, QTableWidgetItem(text))
        self.ok_btn.setText(f"Apply {len(rows)} change(s)")
        self.ok_btn.setEnabled(bool(rows))


# ---------------------------------------------------------------------------------------------------------------------
# Editor
# ---------------------------------------------------------------------------------------------------------------------
class QtSampleAttributeEditor(QWidget):
    """Edit attributes (groups, tags, metadata) of many samples at once.

    Parameters
    ----------
    parent
        Parent widget.
    sample_label
        Title of the sample-name column (e.g. "Dataset").
    display_key
        Optional key shown as a pinned second column titled ``display_label``.
    display_label
        Title of the display-key column.
    readonly_keys
        Keys shown but never editable.
    hidden_keys
        Read-only keys hidden unless "Show hidden keys" is ticked.
    hidden_keys_label
        Label of the checkbox that shows hidden keys.

    Signals
    -------
    evt_changed
        Values, dirty state or history changed.
    evt_save_requested(dict)
        The user clicked Save; payload is :meth:`changes`. Report successes with :meth:`mark_saved`
        and failures with :meth:`set_failed`. If the writer is cancelled, call :meth:`cancel_save`
        when it will no longer report results.
    evt_color_changed(str, str)
        A value's colour changed (value, hex colour).
    evt_current_attribute_changed(str)
        The palette switched to another attribute.
    """

    evt_changed = Signal()
    evt_save_requested = Signal(dict)
    evt_color_changed = Signal(str, str)
    evt_current_attribute_changed = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        sample_label: str = "Sample",
        display_key: str | None = None,
        display_label: str = "Display name",
        readonly_keys: Iterable[str] = (),
        hidden_keys: Iterable[str] = (),
        hidden_keys_label: str = "Show hidden keys",
    ) -> None:
        super().__init__(parent)
        self.store = SampleAttributeStore(readonly_keys=readonly_keys, hidden_keys=hidden_keys, display_key=display_key)
        self._header_actions: list[tuple[str, Callable[[str], None], Callable[[str], bool] | None]] = []
        self._last_dir = ""
        # An empty payload keeps a replaced sample's outstanding result from acknowledging new data.
        self._pending_save: dict[str, dict[str, Value | None]] = {}
        self._pending_save_kinds: dict[str, Kind] = {}

        self.model = SampleAttributeTableModel(self.store, self)
        self.model.sample_label = sample_label
        self.model.display_label = display_label
        self.proxy = SampleFilterProxy(self)
        self.proxy.setSourceModel(self.model)

        # toolbar
        self._toolbar_left = hp.make_h_layout(spacing=6, margin=0)
        self.search = hp.make_line_edit(
            self, placeholder="Search names and values...", func_changed=self._on_search, func_clear=self._on_search
        )
        self.search.setMinimumWidth(200)
        self.search.setMaximumWidth(320)
        self.show_hidden = hp.make_checkbox(self, hidden_keys_label, func=self._on_show_hidden)
        self.show_hidden.setVisible(bool(self.store.hidden_keys))
        self.undo_btn = hp.make_qta_btn(
            self, "mdi6.undo", tooltip="Undo (Ctrl+Z)", func=self.undo, size_preset="normal"
        )
        self.redo_btn = hp.make_qta_btn(
            self, "mdi6.redo", tooltip="Redo (Ctrl+Shift+Z)", func=self.redo, size_preset="normal"
        )
        self.import_btn = hp.make_qta_btn(
            self, "import", tooltip="Import from CSV / TSV / TXT...", func=self._on_import, size_preset="normal"
        )
        self.export_btn = hp.make_qta_btn(
            self, "export", tooltip="Export to CSV / TSV / TXT...", func=self._on_export, size_preset="normal"
        )
        self.revert_btn = hp.make_btn(self, "Revert", tooltip="Discard all unsaved changes", func=self.revert)
        self.save_btn = hp.make_btn(self, "Save", bold=True, tooltip="Save all changes", func=self._on_save)
        self.save_btn.setMinimumWidth(100)

        # table
        self.table = QTableView(self)
        self.table.setModel(self.proxy)
        self.header = SampleAttributeHeader(self.model, self.proxy, self.table)
        self.table.setHorizontalHeader(self.header)
        self.table.setItemDelegate(SampleAttributeDelegate(self.store, self.table))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked
            | QAbstractItemView.EditTrigger.EditKeyPressed
            | QAbstractItemView.EditTrigger.AnyKeyPressed
        )
        self.table.setShowGrid(False)
        self.table.setMouseTracking(True)
        self.table.setWordWrap(False)
        self.table.setFrameShape(QFrame.Shape.NoFrame)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(34)
        # the delegate paints the selection; stop the theme stylesheet painting a second, opaque one
        self.table.setStyleSheet(
            "QTableView { selection-background-color: transparent; }"
            "QTableView::item:selected, QTableView::item:hover { background: transparent; }"
        )
        self.header.sectionClicked.connect(self._on_header_clicked)
        self.header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.header.customContextMenuRequested.connect(self._on_header_menu)
        self.table.selectionModel().selectionChanged.connect(self._on_selection)
        self.table.selectionModel().currentChanged.connect(self._on_current_changed)

        self.palette_panel = SampleAttributePalette(self.store, self)
        self.palette_panel.evt_apply.connect(self.apply_to_selection)
        self.palette_panel.evt_merge.connect(self.merge_attributes)
        self.palette_panel.evt_color_changed.connect(self._on_color_changed)

        splitter = QSplitter(Qt.Orientation.Horizontal, self)
        splitter.addWidget(self.table)
        splitter.addWidget(self.palette_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setChildrenCollapsible(False)

        self.legend = hp.make_tip_label(self, "", alignment=Qt.AlignmentFlag.AlignLeft)
        self.status_left = hp.make_label(self, "")
        self.status_right = hp.make_label(self, "")

        hp.make_v_layout(
            hp.make_h_layout(
                self._toolbar_left,
                hp.make_h_spacer(),
                self.search,
                self.show_hidden,
                hp.make_v_line(self),
                self.undo_btn,
                self.redo_btn,
                self.import_btn,
                self.export_btn,
                hp.make_v_line(self),
                self.revert_btn,
                self.save_btn,
                stretch_id=(1,),
                spacing=6,
            ),
            splitter,
            self.legend,
            hp.make_h_layout(self.status_left, self.status_right, stretch_id=(0,)),
            stretch_id=(1,),
            spacing=8,
            margin=(6, 6, 6, 4),
            parent=self,
        )

        # keys are handled on the table itself (not with shortcuts) so cell editors keep their own copy/paste/undo
        self.table.installEventFilter(self)

        self.model.evt_changed.connect(self._on_model_changed)
        self.model.modelReset.connect(self._on_model_reset)
        THEMES.evt_theme_changed.connect(self._on_theme_changed)
        self._on_model_reset()
        self._on_model_changed()

    # Data ----------------------------------------------------------------------------------------------------------
    def set_data(self, data: Mapping[str, Mapping[str, Value]]) -> None:
        """Load ``{sample: {key: value}}``; clears unsaved changes, history, failures and filters."""
        for sample in self._pending_save:
            self._pending_save[sample] = {}
        self.model.failed.clear()
        self.proxy.value_filters.clear()
        self.store.set_data(data)
        self.model.refresh(structure=True)
        if self.current_attribute() not in self.store.all_keys():
            first = next((k for k in self.model.attribute_keys() if k != self.store.display_key), None)
            self.set_current_attribute(first)

    def data(self) -> dict[str, dict[str, Value]]:
        """Current values, including unsaved changes."""
        return self.store.data()

    def samples(self) -> list[str]:
        """Sample names in loaded order."""
        return list(self.store.samples)

    def add_samples(self, data: Mapping[str, Mapping[str, Value]]) -> list[str]:
        """Append samples, keeping unsaved edits of the others (clears undo history). Returns names added."""
        added = self.store.add_samples(data)
        if added:
            self.model.refresh(structure=True)
            if self.current_attribute() not in self.store.all_keys():
                self.set_current_attribute(next(iter(self.model.attribute_keys()), None))
        return added

    def remove_samples(self, samples: Iterable[str]) -> list[str]:
        """Remove samples and their unsaved edits (clears undo history). Returns names removed."""
        removed = self.store.remove_samples(samples)
        for sample in removed:
            self.model.failed.pop(sample, None)
            if sample in self._pending_save:
                self._pending_save[sample] = {}
        if removed:
            self.model.refresh(structure=True)
        return removed

    def changes(self) -> dict[str, dict[str, Value | None]]:
        """Unsaved changes ``{sample: {key: new value}}``; ``None`` means the key was removed."""
        return self.store.changes()

    def is_dirty(self) -> bool:
        """Whether there are unsaved changes."""
        return self.store.is_dirty

    def mark_saved(self, samples: Iterable[str] | None = None) -> None:
        """Acknowledge submitted values for these samples, or accept current values outside a save."""
        if self._pending_save:
            samples = self._pending_save if samples is None else samples
            saved = {sample: self._pending_save[sample] for sample in samples if sample in self._pending_save}
            for sample in saved:
                del self._pending_save[sample]
            self.store.mark_saved(saved, changes=saved, kinds=self._pending_save_kinds)
            if not self._pending_save:
                self._pending_save_kinds.clear()
            samples = saved
        else:
            samples = list(self.store.samples if samples is None else samples)
            self.store.mark_saved(samples)
        for sample in samples:
            self.model.failed.pop(sample, None)
        self.model.refresh()

    def set_failed(self, failed: Mapping[str, str]) -> None:
        """Mark samples whose save failed, with the reason (shown on hover)."""
        self.model.failed = {
            sample: reason
            for sample, reason in failed.items()
            if sample in self.store.values and self._pending_save.get(sample) != {}
        }
        for sample in failed:
            self._pending_save.pop(sample, None)
        if not self._pending_save:
            self._pending_save_kinds.clear()
        self.model.refresh()

    def cancel_save(self) -> None:
        """Release a cancelled save after its writer has stopped and will report no further results."""
        if self._pending_save:
            self._pending_save.clear()
            self._pending_save_kinds.clear()
            self.save_btn.setEnabled(self.store.is_dirty)

    def reload_sample(self, sample: str, tags: Mapping[str, Value]) -> None:
        """Replace a sample's saved values (e.g. changed on disk), keeping unsaved edits on top."""
        self.reload_samples({sample: tags})

    def reload_samples(self, data: Mapping[str, Mapping[str, Value]]) -> None:
        """Replace the saved values of many samples at once, keeping unsaved edits on top. Unknown names are ignored."""
        changed = False
        for sample, tags in data.items():
            if sample in self.store.values:
                self.store.reload_sample(sample, tags)
                changed = True
        if changed:
            self.model.refresh()

    def revert(self) -> None:
        """Discard all unsaved changes (undoable)."""
        if self.store.revert():
            self.model.failed.clear()
            self.model.refresh()

    def undo(self) -> None:
        """Undo the last edit."""
        if self.store.undo():
            self.model.refresh()

    def redo(self) -> None:
        """Redo the last undone edit."""
        if self.store.redo():
            self.model.refresh()

    # Colours -------------------------------------------------------------------------------------------------------
    def set_colors(self, colors: Mapping[str, str]) -> None:
        """Set value colours (``{value: hex}``); values without one get a colour automatically."""
        self.store.colors.update({str(k): v for k, v in colors.items()})
        self.store.assign_colors()
        self._on_theme_changed()

    def colors(self) -> dict[str, str]:
        """Value colours."""
        return dict(self.store.colors)

    # Attributes ----------------------------------------------------------------------------------------------------
    def current_attribute(self) -> str | None:
        """Attribute shown in the palette."""
        return self.palette_panel.key

    def set_current_attribute(self, key: str | None) -> None:
        """Show ``key`` in the palette and underline its column."""
        if key in (NAME_COLUMN, ADD_COLUMN):
            return
        changed = key != self.palette_panel.key
        self.palette_panel.set_key(key, self.model.title_of(key) if key else "")
        self.header.current_key = key
        self.header.viewport().update()
        if changed and key:
            self.evt_current_attribute_changed.emit(key)

    def add_attribute(self, key: str, kind: Kind = "categorical") -> bool:
        """Add an empty attribute."""
        if not self.store.add_attribute(key, kind):
            return False
        self.model.refresh(structure=True)
        self.set_current_attribute(key.strip())
        return True

    def rename_attribute(self, old: str, new: str) -> bool:
        """Rename an attribute (merging into ``new`` when it exists)."""
        if not self.store.rename_attribute(old, new):
            self._flash(
                f"Could not rename '{old}' to '{new}'. Check the target column type and editability.", error=True
            )
            return False
        self._replace_key(old, new.strip())
        return True

    def merge_attributes(self, source: str, target: str) -> bool:
        """Merge ``source`` into ``target``; values already set on ``target`` win."""
        return self.rename_attribute(source, target)

    def delete_attribute(self, key: str) -> bool:
        """Remove an attribute from every sample."""
        if not self.store.delete_attribute(key):
            return False
        self._replace_key(key, None)
        return True

    def rename_value(self, key: str, old: Value, new: ty.Any) -> int:
        """Replace one value of ``key`` with another (merge when it exists)."""
        changed = self.store.rename_value(key, old, new)
        if changed:
            self.model.refresh()
        return changed

    def _replace_key(self, old: str, new: str | None) -> None:
        self.proxy.value_filters.pop(old, None)
        if self.header.sort_key == old:
            self.header.sort_key = new
        self.model.refresh(structure=True)
        if self.current_attribute() == old or self.current_attribute() not in self.store.all_keys():
            self.set_current_attribute(new or next(iter(self.model.attribute_keys()), None))
        self._apply_sort()

    # Editing selection ---------------------------------------------------------------------------------------------
    def selected_samples(self) -> list[str]:
        """Selected samples in view order."""
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [self.store.samples[self.proxy.mapToSource(self.proxy.index(r, 0)).row()] for r in rows]

    def apply_to_selection(self, value: ty.Any, key: str | None = None) -> int:
        """Set ``key`` (default: current attribute) on the selected rows; ``None`` clears. Returns cells changed."""
        key = key or self.current_attribute()
        samples = self.selected_samples()
        if not key or not samples or self.store.is_readonly(key):
            return 0
        try:
            changed = self.store.set_values(samples, key, value)
        except ValueError as err:
            self._flash(str(err), error=True)
            return 0
        if changed:
            self.model.refresh()
        return changed

    def copy_selection(self) -> None:
        """Copy the selected rows (visible columns) as tab-separated text with a header line."""
        samples = self.selected_samples()
        if not samples:
            return
        keys = self.model.attribute_keys()
        lines = ["\t".join([self.model.sample_label, *(self.model.title_of(k) for k in keys)])]
        for sample in samples:
            lines.append("\t".join([sample, *(_format_value(self.store.get(sample, k)) for k in keys)]))
        QApplication.clipboard().setText("\n".join(lines))
        self._flash(f"Copied {len(samples)} row(s)")

    def paste(self, text: str | None = None) -> int:
        """Paste tab-separated text (e.g. copied from Excel) at the current cell.

        A single value fills the current column of every selected row. A block is pasted downwards and to the
        right starting at the current cell, following the visible row order. Returns cells changed.
        """
        text = QApplication.clipboard().text() if text is None else text
        block = [line.split("\t") for line in text.rstrip("\r\n").replace("\r\n", "\n").split("\n")] if text else []
        current = self.table.currentIndex()
        if not block or not current.isValid():
            return 0
        keys = self.model.attribute_keys()
        start_key = self.model.key_at(current.column())
        if start_key not in keys:
            start_key = self.current_attribute()
        if start_key not in keys:
            return 0
        start_col = keys.index(start_key)
        if len(block) == 1 and len(block[0]) == 1:
            samples = self.selected_samples() or [self._sample_at(current.row())]
            cells = [(s, start_key, block[0][0]) for s in samples]
        else:
            cells = []
            for i, row in enumerate(block):
                proxy_row = current.row() + i
                if proxy_row >= self.proxy.rowCount():
                    break
                sample = self._sample_at(proxy_row)
                for j, value in enumerate(row):
                    if start_col + j < len(keys):
                        cells.append((sample, keys[start_col + j], value))
        changed = self.store.set_cells(cells)
        if changed:
            self.model.refresh()
        skipped = len(cells) - changed
        self._flash(f"Pasted {changed} cell(s)" + (f", {skipped} unchanged or skipped" if skipped else ""))
        return changed

    def _sample_at(self, proxy_row: int) -> str:
        return self.store.samples[self.proxy.mapToSource(self.proxy.index(proxy_row, 0)).row()]

    # Import / export -----------------------------------------------------------------------------------------------
    def export_table(self, path: str | Path) -> None:
        """Write the current values (visible attributes) to a CSV / TSV / TXT file."""
        keys = self.model.attribute_keys()
        label = self.model.sample_label.lower().strip()
        header = label
        used = {key.casefold().strip() for key in keys}
        suffix = 1
        while header.casefold() in used:
            header = f"{label} (sample id {suffix})"
            suffix += 1
        write_table(path, self.store.values, keys, sample_label=header)

    def plan_import(self, path: str | Path, *, id_column: str | None = None) -> ImportPlan:
        """Preview an import using an explicit ID column or the first recognized header."""
        header, rows = read_table(path)
        if id_column is None and header:
            id_column = self._import_id_columns(header)[0]
        return plan_import(self.store, header, rows, id_column=id_column)

    def _import_id_columns(self, header: list[str]) -> list[str]:
        if not header:
            return []
        label = self.model.sample_label.casefold().strip()
        # A numbered ID header in the first position is emitted by export when the configured name is taken.
        if re.fullmatch(rf"{re.escape(label)} \(sample id \d+\)", header[0].casefold()):
            return [header[0]]
        recognized = {*ID_COLUMNS, label}
        return [name for name in header if name.casefold() in recognized] or header[:1]

    def apply_import(self, plan: ImportPlan, columns: Iterable[str] | None = None) -> int:
        """Apply an import plan (optionally only some columns) as one undo step."""
        changed = self.store.set_cells(plan.cells(columns), kinds=plan.kinds)
        if changed:
            self.model.refresh(structure=True)
        return changed

    def _on_import(self) -> None:
        path = hp.get_filename(self, "Import attributes...", base_dir=self._last_dir, file_filter=TABLE_FILTER)
        if not path:
            return
        self._last_dir = str(Path(path).parent)
        try:
            header, rows = read_table(path)
            candidates = self._import_id_columns(header)
            id_column = candidates[0] if candidates else None
            if len(set(candidates)) > 1:
                from qtpy.QtWidgets import QInputDialog

                id_column, ok = QInputDialog.getItem(
                    self, "Import attributes", "Sample ID column:", candidates, 0, False
                )
                if not ok:
                    return
            plan = plan_import(self.store, header, rows, id_column=id_column)
        except (OSError, ValueError) as err:
            self._flash(f"Could not read '{Path(path).name}': {err}", error=True)
            return
        if not plan.matched:
            self._flash(
                f"No rows in '{Path(path).name}' uniquely matched a {self.model.sample_label.lower()}", error=True
            )
            return
        dlg = SampleAttributeImportDialog(self, plan, path, sample_label=self.model.sample_label.lower())
        if dlg.exec():
            changed = self.apply_import(plan, dlg.selected_columns())
            self._flash(f"Imported {changed} change(s) - not saved yet")

    def _on_export(self) -> None:
        path = hp.get_save_filename(self, "Export attributes...", base_dir=self._last_dir, file_filter=TABLE_FILTER)
        if not path:
            return
        if not Path(path).suffix:
            path = f"{path}.csv"
        self._last_dir = str(Path(path).parent)
        try:
            self.export_table(path)
        except OSError as err:
            self._flash(f"Could not write '{Path(path).name}': {err}", error=True)
            return
        self._flash(f"Exported to {Path(path).name}")

    # Customisation hooks -------------------------------------------------------------------------------------------
    def add_toolbar_widget(self, widget: QWidget) -> None:
        """Add a widget at the left of the toolbar (e.g. a source selector)."""
        self._toolbar_left.addWidget(widget)

    def add_header_action(
        self, text: str, callback: Callable[[str], None], enabled: Callable[[str], bool] | None = None
    ) -> None:
        """Add an action to the header context menu; ``callback`` receives the attribute key."""
        self._header_actions.append((text, callback, enabled))

    # Sorting -------------------------------------------------------------------------------------------------------
    def sort_by(self, key: str | None, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        """Sort rows by an attribute (``NAME_COLUMN`` for the sample name); ``None`` restores the loaded order."""
        self.header.sort_key, self.header.sort_order = key, order
        self._apply_sort()

    def _apply_sort(self) -> None:
        key = self.header.sort_key
        column = self.model.column_of(key) if key else -1
        if key and column < 0:
            self.header.sort_key = None
        self.proxy.sort(column, self.header.sort_order)
        self.header.viewport().update()

    def _cycle_sort(self, key: str) -> None:
        if key != self.header.sort_key:
            self.sort_by(key, Qt.SortOrder.AscendingOrder)
        elif self.header.sort_order == Qt.SortOrder.AscendingOrder:
            self.sort_by(key, Qt.SortOrder.DescendingOrder)
        else:
            self.sort_by(None)

    # Events --------------------------------------------------------------------------------------------------------
    def eventFilter(self, obj: ty.Any, event: QEvent) -> bool:
        """Table keys: undo / redo, copy / paste, Delete / Backspace clears the current attribute."""
        if obj is self.table and event.type() == QEvent.Type.KeyPress:
            if event.matches(QKeySequence.StandardKey.Undo):
                self.undo()
            elif event.matches(QKeySequence.StandardKey.Redo):
                self.redo()
            elif event.matches(QKeySequence.StandardKey.Copy):
                self.copy_selection()
            elif event.matches(QKeySequence.StandardKey.Paste):
                self.paste()
            elif event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
                self.apply_to_selection(None)
            else:
                return super().eventFilter(obj, event)
            return True
        return super().eventFilter(obj, event)

    def _on_model_changed(self) -> None:
        n_cells, n_rows = self.store.dirty_cell_count(), len(self.store.dirty_samples())
        self.save_btn.setText(f"Save ({n_rows})" if n_rows else "Save")
        self.save_btn.setEnabled(bool(n_rows) and not self._pending_save)
        self.revert_btn.setEnabled(bool(n_rows))
        self.undo_btn.setEnabled(self.store.can_undo)
        self.redo_btn.setEnabled(self.store.can_redo)
        self.status_right.setText(
            f"<span style='color:{_theme('warning').name()}'>{n_cells} unsaved change(s) in {n_rows} row(s)</span>"
            if n_rows
            else ""
        )
        self._update_legend(bool(n_rows))
        self.proxy.invalidate()
        self._update_status_left()
        self.palette_panel.rebuild()
        self.header.viewport().update()
        self.evt_changed.emit()

    def _on_model_reset(self) -> None:
        for key in self.proxy.value_filters.keys() - set(self.store.all_keys()):
            del self.proxy.value_filters[key]
        for column in range(self.model.columnCount()):
            key = self.model.key_at(column)
            info = self.model.info(key)
            if key == ADD_COLUMN:
                width = 44
            elif key == NAME_COLUMN:
                width = 190
            elif info and (key == self.store.display_key or info.kind in ("categorical", "tag", "text")):
                width = 140
            else:
                width = 115
            self.table.setColumnWidth(column, width)
        self._apply_sort()
        self._on_selection()

    def _update_legend(self, dirty: bool) -> None:
        warn, err = _theme("warning").name(), _theme("error").name()
        parts = []
        if dirty:
            parts.append(
                f"<span style='color:{warn}'><b>|</b></span> tinted cells and "
                f"<span style='color:{warn}'>&#9679;</span> dots mark unsaved changes - Save writes them, "
                f"Revert discards them"
            )
        if self.model.failed:
            parts.append(
                f"<span style='color:{err}'><b>!</b></span> could not be saved - hover the name for the reason"
            )
        self.legend.setText("<br>".join(parts))
        self.legend.setVisible(bool(parts))

    def _update_status_left(self) -> None:
        shown, total = self.proxy.rowCount(), self.model.rowCount()
        text = f"{shown} of {total} shown" if shown != total else f"{total} {self.model.sample_label.lower()}(s)"
        n_selected = len(self.table.selectionModel().selectedRows())
        self.status_left.setText(text + (f" - {n_selected} selected" if n_selected else ""))

    def _flash(self, message: str, error: bool = False) -> None:
        color = _theme("error").name() if error else _muted().name()
        self.status_left.setText(f"<span style='color:{color}'>{message}</span>")
        hp.call_later(self, self._update_status_left, 4000)

    def _on_selection(self, *_: ty.Any) -> None:
        self.palette_panel.set_selection_count(len(self.table.selectionModel().selectedRows()))
        self._update_status_left()

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        if not current.isValid():
            return
        key = self.model.key_at(self.proxy.mapToSource(current).column())
        if key not in (None, NAME_COLUMN, ADD_COLUMN) and key != self.current_attribute():
            self.set_current_attribute(key)

    def _on_search(self, *_: ty.Any) -> None:
        self.proxy.search = self.search.text()
        self.proxy.invalidate()
        self._update_status_left()

    def _on_show_hidden(self, state: ty.Any) -> None:
        self.model.show_hidden = bool(state)
        self.model.refresh(structure=True)

    def _on_header_clicked(self, column: int) -> None:
        key = self.model.key_at(column)
        if key == ADD_COLUMN:
            self._on_add_attribute()
            return
        if key is None:
            return
        if key != NAME_COLUMN:
            self.set_current_attribute(key)
        self._cycle_sort(key)

    def _on_add_attribute(self) -> None:
        from qtpy.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "Add attribute", "Name:")
        name = name.strip()
        if not ok or not name:
            return
        if name in self.store.all_keys():
            self._flash(f"'{name}' already exists", error=True)
            return
        labels = ["Category", "Tag (yes/no)", "Number", "Date", "Text"]
        kinds: list[Kind] = ["categorical", "tag", "number", "date", "text"]
        choice, ok = QInputDialog.getItem(self, "Add attribute", f"Type of '{name}':", labels, 0, False)
        if ok:
            self.add_attribute(name, kinds[labels.index(choice)])

    def _on_header_menu(self, pos: QPoint) -> None:
        column = self.header.logicalIndexAt(pos)
        key = self.model.key_at(column)
        if key is None or key == ADD_COLUMN:
            return
        menu = QMenu(self)
        menu.addAction("Sort ascending", lambda: self.sort_by(key, Qt.SortOrder.AscendingOrder))
        menu.addAction("Sort descending", lambda: self.sort_by(key, Qt.SortOrder.DescendingOrder))
        if self.header.sort_key:
            menu.addAction("Clear sorting", lambda: self.sort_by(None))
        if key != NAME_COLUMN:
            self._add_filter_menu(menu, key)
            if not self.store.is_readonly(key):
                menu.addSeparator()
                for issue in self.store.issues(key):
                    if issue.source and issue.target:
                        menu.addAction(
                            f"Merge '{issue.source}' into '{issue.target}'",
                            lambda s=issue.source, t=issue.target: self.merge_attributes(s, t),
                        )
                if key != self.store.display_key:
                    menu.addAction("Rename attribute...", lambda: self._on_rename_attribute(key))
                    if self.store.kind_of(key) in ("categorical", "text") and self.store.unique_values(key):
                        menu.addAction("Rename or merge value...", lambda: self._on_rename_value(key))
                    menu.addAction("Delete attribute", lambda: self._on_delete_attribute(key))
            custom = [(t, c) for t, c, e in self._header_actions if e is None or e(key)]
            if custom:
                menu.addSeparator()
                for text, callback in custom:
                    menu.addAction(text, lambda c=callback: c(key))
        menu.exec(self.header.mapToGlobal(pos))

    def _add_filter_menu(self, menu: QMenu, key: str) -> None:
        kind = self.store.kind_of(key)
        allowed = self.proxy.value_filters.get(key)
        values = self.store.value_counts(key) if kind in ("categorical", "tag", "text") else []
        if not values and allowed is None:
            return
        sub = menu.addMenu("Filter")
        labels = _value_labels([value for value, _ in values])
        for (value, _), text in zip(values, labels, strict=True):
            action = sub.addAction(f"{key}: {text}" if kind == "tag" else text)
            action.setCheckable(True)
            action.setChecked(allowed is None or (type(value), value) in allowed)
            action.toggled.connect(lambda checked, v=value: self._toggle_filter(key, v, checked))
        if allowed is not None:
            if values:
                sub.addSeparator()
            sub.addAction("Show all", lambda: self.set_filter(key, None))

    def set_filter(self, key: str, values: Iterable[Value] | None) -> None:
        """Only show rows whose ``key`` is one of ``values``; ``None`` removes the filter."""
        if values is None:
            self.proxy.value_filters.pop(key, None)
        else:
            self.proxy.value_filters[key] = {(type(value), value) for value in values}
        self.proxy.invalidate()
        self._update_status_left()
        self.header.viewport().update()

    def _toggle_filter(self, key: str, value: Value, checked: bool) -> None:
        available = {(type(v), v) for v, _ in self.store.value_counts(key)}
        allowed = set(self.proxy.value_filters.get(key, available))
        identity = (type(value), value)
        if checked:
            allowed.add(identity)
        else:
            allowed.discard(identity)
        self.set_filter(key, None if allowed >= available else (v for _, v in allowed))

    def _on_rename_attribute(self, key: str) -> None:
        from qtpy.QtWidgets import QInputDialog

        name, ok = QInputDialog.getText(self, "Rename attribute", "New name (an existing name merges):", text=key)
        if ok and name.strip() and name.strip() != key:
            self.rename_attribute(key, name.strip())

    def _on_rename_value(self, key: str) -> None:
        from qtpy.QtWidgets import QInputDialog

        values = [value for value, _ in self.store.value_counts(key)]
        format_label = str if self.store.kind_of(key) == "categorical" else repr
        labels = [format_label(v) for v in values]
        old, ok = QInputDialog.getItem(self, "Rename value", f"Value of '{key}':", labels, 0, False)
        if not ok:
            return
        old_value = values[labels.index(old)]
        text = str(old_value)
        new, ok = QInputDialog.getText(
            self, "Rename value", f"Rename {old_value!r} to (an existing value merges):", text=text
        )
        if ok and new.strip() and new.strip() != text:
            self.rename_value(key, old_value, new.strip())

    def _on_delete_attribute(self, key: str) -> None:
        n = self.store.count_set(key)
        if n == 0 or hp.confirm(self, f"Remove '{key}' from {n} row(s)? You can undo this until you save."):
            self.delete_attribute(key)

    def _on_color_changed(self, value: str, color: str) -> None:
        self.table.viewport().update()
        self.evt_color_changed.emit(value, color)

    def _on_save(self) -> None:
        if self._pending_save:
            return
        changes = self.store.changes()
        if changes:
            self._pending_save = {sample: dict(values) for sample, values in changes.items()}
            self._pending_save_kinds = self.store.declared_kinds()
            self.save_btn.setEnabled(False)
            self.evt_save_requested.emit(changes)

    def _on_theme_changed(self) -> None:
        self.palette_panel.rebuild()
        self._update_legend(self.store.is_dirty)
        self.table.viewport().update()
        self.header.viewport().update()


if __name__ == "__main__":  # pragma: no cover

    def _main() -> None:
        import sys

        from qtextra.utils.dev import qframe

        app, frame, ha = qframe(False)
        frame.setMinimumSize(1200, 700)
        editor = QtSampleAttributeEditor(frame, sample_label="Dataset", display_key="tag", hidden_keys=("polarity",))
        editor.set_data(
            {
                "S01": {"tag": "Kidney 1", "group": "control", "age": 12, "polarity": "positive"},
                "S02": {"tag": "Kidney 2", "group": "treated", "age": 14, "outlier": True, "polarity": "positive"},
                "S03": {"tag": "Liver 1", "group": "treated", "Group": "x", "acquired": "2025-03-01"},
            }
        )
        editor.evt_save_requested.connect(lambda changes: (print(changes), editor.mark_saved()))
        ha.addWidget(editor)
        frame.show()
        sys.exit(app.exec_())

    _main()
