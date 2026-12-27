"""Combobox listing the available themes as color pills."""

from __future__ import annotations

from qtpy.QtCore import QModelIndex, QRectF, QSize, Qt, Signal
from qtpy.QtGui import QPainter, QPaintEvent
from qtpy.QtWidgets import QComboBox, QStyle, QStyledItemDelegate, QStyleOptionViewItem, QWidget

import qtextra.helpers as hp
from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config import THEMES
from qtextra.widgets._qt_combobox import _draw_chevron
from qtextra.widgets.qt_theme_swatch_card import SWATCH_CARD_SIZES, paint_theme_swatch, theme_swatch_colors, theme_title

PILL_HEIGHT = SWATCH_CARD_SIZES["pill"][1]
CHEVRON_WIDTH = 18


class _ThemePillDelegate(QStyledItemDelegate):
    """Paint each popup item as a theme pill."""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        theme_name = index.data(Qt.ItemDataRole.UserRole)
        if theme_name not in THEMES.themes:
            super().paint(painter, option, index)
            return
        rect = QRectF(option.rect).adjusted(3, 2, -3, -2)
        paint_theme_swatch(
            painter,
            rect,
            "pill",
            theme_swatch_colors(theme_name),
            theme_title(theme_name),
            option.font,
            selected=bool(option.state & QStyle.StateFlag.State_Selected),
            hover=bool(option.state & QStyle.StateFlag.State_MouseOver),
        )

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        return QSize(SWATCH_CARD_SIZES["pill"][0], PILL_HEIGHT + 4)


class QtThemeComboBox(QComboBox, QtNamesMixin):
    """Combobox showing every available theme as a color pill.

    The list follows `THEMES` - newly added themes appear and the current item tracks the active theme.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    auto_connect : bool
        If True, choosing a theme activates it (`THEMES.theme = name`). Otherwise only `evt_theme_selected`
        is emitted and the caller decides what to do.
    """

    evt_theme_selected = Signal(str)

    def __init__(self, parent: QWidget | None = None, auto_connect: bool = True):
        super().__init__(parent)
        self.auto_connect = auto_connect
        self.setItemDelegate(_ThemePillDelegate(self))
        self.setMinimumHeight(PILL_HEIGHT)
        self.populate()
        self.currentIndexChanged.connect(self._on_index_changed)
        THEMES.evt_theme_added.connect(self.populate)
        THEMES.evt_theme_changed.connect(self._sync_from_themes)

    def themeName(self) -> str:
        """Name of the theme currently shown."""
        return self.currentData(Qt.ItemDataRole.UserRole) or ""

    theme_name = renamed_property(themeName)

    def set_theme_name(self, theme_name: str) -> None:
        """Show theme without emitting any signals."""
        index = self.findData(theme_name, Qt.ItemDataRole.UserRole)
        if index >= 0:
            with hp.qt_signals_blocked(self):
                self.setCurrentIndex(index)
            self.update()

    def populate(self) -> None:
        """(Re)fill the list with all available themes, keeping the active theme selected."""
        with hp.qt_signals_blocked(self):
            self.clear()
            for name in THEMES.available_themes():
                self.addItem(theme_title(name), name)
        self.set_theme_name(THEMES.theme)

    def _sync_from_themes(self) -> None:
        self.set_theme_name(THEMES.theme)

    def _on_index_changed(self, _index: int) -> None:
        theme_name = self.themeName()
        if not theme_name:
            return
        self.evt_theme_selected.emit(theme_name)
        if self.auto_connect and THEMES.theme != theme_name:
            THEMES.theme = theme_name

    def sizeHint(self) -> QSize:
        """Width of a pill plus the dropdown chevron."""
        return QSize(SWATCH_CARD_SIZES["pill"][0] + CHEVRON_WIDTH, PILL_HEIGHT)

    def minimumSizeHint(self) -> QSize:
        """Allow shrinking - the title is elided."""
        return QSize(120, PILL_HEIGHT)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the current theme as a pill followed by a chevron."""
        theme_name = self.themeName()
        if theme_name not in THEMES.themes:
            super().paintEvent(event)
            return
        painter = QPainter(self)
        rect = QRectF(self.rect()).adjusted(1, 1, -CHEVRON_WIDTH, -1)
        paint_theme_swatch(
            painter,
            rect,
            "pill",
            theme_swatch_colors(theme_name),
            theme_title(theme_name),
            self.font(),
            hover=self.underMouse() or self.hasFocus(),
        )
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        _draw_chevron(painter, rect.right() + CHEVRON_WIDTH / 2, rect.center().y(), close=not self.view().isVisible())


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.utils.dev import qframe

    app, frame, ha = qframe(False)
    frame.setLayout(ha)
    combo = QtThemeComboBox(frame)
    combo.evt_theme_selected.connect(print)
    ha.addWidget(combo)
    ha.addStretch(1)
    frame.show()
    sys.exit(app.exec_())
