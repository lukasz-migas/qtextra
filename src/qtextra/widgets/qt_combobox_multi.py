"""Multi-selection widget."""

from __future__ import annotations

from qtpy.QtCore import QRectF, Qt, Signal
from qtpy.QtGui import QFontMetrics, QPainter
from qtpy.QtWidgets import QHBoxLayout, QLineEdit, QSizePolicy, QWidget

from qtextra.config import QtStyler
from qtextra.widgets._qt_combobox import _BaseButton, _draw_chevron, _MultiItemRow, _ScrollablePanel


class _MultiPanel(_ScrollablePanel):
    evt_selection_changed = Signal(list)

    def __init__(self, items: list[str], parent=None):
        super().__init__(parent)
        self._selected: set[str] = set()
        self._rows: list[_MultiItemRow] = []

        self._search = QLineEdit()
        self._search.setObjectName("combobox_search")
        self._search.setPlaceholderText("Search...")
        self._search.textChanged.connect(self._filter)
        self._outer_l.insertWidget(0, self._search)

        for text in items:
            row = _MultiItemRow(text)
            row.toggled_item.connect(self._on_toggle)
            self._inner_l.addWidget(row)
            self._rows.append(row)
        self._finalize_height()

    def _filter(self, text: str):
        """Filter visible rows by search text."""
        q = text.lower()
        for row in self._rows:
            row.setVisible(q in row._label.lower())
        self._finalize_height()

    def set_items(self, items: list[str]):
        """Replace all available items."""
        self._selected = set()
        self._rebuild_rows(items)

    def _rebuild_rows(self, items: list[str]):
        while self._rows:
            row = self._rows.pop()
            self._inner_l.removeWidget(row)
            row.deleteLater()
        for text in items:
            row = _MultiItemRow(text)
            row.toggled_item.connect(self._on_toggle)
            self._inner_l.addWidget(row)
            self._rows.append(row)
        self._finalize_height()

    def show_below(self, widget, min_width=0):
        """Show a panel below the widget, resetting the search field."""
        self._search.clear()
        self._filter("")
        super().show_below(widget, min_width)
        self._finalize_height()
        self._search.setFocus()

    def _on_toggle(self, text: str, checked: bool):
        if checked:
            self._selected.add(text)
        else:
            self._selected.discard(text)
        self.evt_selection_changed.emit(sorted(self._selected, key=self._selected_order))

    def set_selected(self, items: list[str]):
        """Replace all available items."""
        self._selected = set(items)
        for r in self._rows:
            r.set_checked(r._label in self._selected)

    def selected(self) -> list[str]:
        """Get selected rows."""
        order = [r._label for r in self._rows]
        return [x for x in order if x in self._selected]

    def _selected_order(self, label: str) -> int:
        """Return the display order for a selected label."""
        return [row._label for row in self._rows].index(label)


class _MultiBtn(_BaseButton):
    _CHIP_H_MIN = 14
    _CHIP_FONT_SCALE = 11 / 13  # chips use a slightly smaller font than the button text
    _CHIP_PAD = 6
    _CHIP_GAP = 4

    def __init__(self, placeholder: str, parent: QWidget | None = None):
        super().__init__(parent=parent)
        self._selected: list[str] = []
        self._placeholder = placeholder

    def set_selected(self, items: list[str]):
        self._selected = items
        # adjust height if chips wrap
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        self._draw_frame(p)

        if not self._selected:
            p.setFont(self.text_font())
            p.setPen(QtStyler.text_muted())
            p.drawText(
                QRectF(12, 0, self.width() - 32, self.height()),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self._placeholder,
            )
        else:
            chip_font = self.text_font(scale=self._CHIP_FONT_SCALE)
            fm = QFontMetrics(chip_font)
            # chips grow with the font but always leave a margin inside the button
            chip_h = max(min(fm.height() + 4, self.height() - 6), self._CHIP_H_MIN)
            x = 8
            y = (self.height() - chip_h) / 2
            p.setFont(chip_font)
            for i, item in enumerate(self._selected):
                tw = fm.horizontalAdvance(item)
                cw = tw + self._CHIP_PAD * 2
                if x + cw > self.width() - 28:
                    remaining = len(self._selected) - i
                    # draw +N badge
                    badge = f"+{remaining}"
                    bw = fm.horizontalAdvance(badge) + 10
                    # paint chip
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QtStyler.foreground())
                    p.drawRoundedRect(QRectF(x, y, bw, chip_h), chip_h / 2, chip_h / 2)
                    # write text
                    p.setPen(QtStyler.text())
                    p.drawText(QRectF(x, y, bw, chip_h), Qt.AlignmentFlag.AlignCenter, badge)
                    break

                # paint chip
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QtStyler.foreground())
                p.drawRoundedRect(QRectF(x, y, cw, chip_h), chip_h / 2, chip_h / 2)
                # write text
                p.setPen(QtStyler.text())
                p.drawText(QRectF(x, y, cw, chip_h), Qt.AlignmentFlag.AlignCenter, item)
                x += cw + self._CHIP_GAP
        _draw_chevron(p, self.width() - 14, self.height() / 2, close=not self._open)
        p.end()


class QtMultiSelectComboBox(QWidget):
    """Combobox allowing multiple selections, shown as chips in the button."""

    evt_selection_changed = Signal(list)

    def __init__(self, items: list[str] | None = None, placeholder: str = "Select items…", parent=None):
        super().__init__(parent)
        self._placeholder = placeholder
        self._selected: list[str] = []
        self._panel = _MultiPanel(items or [], parent=self)
        self._panel.evt_selection_changed.connect(self._on_change)
        self._panel.evt_hidden.connect(self._close_panel)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._build()

    def _build(self):
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._btn = _MultiBtn(self._placeholder)
        self._btn.clicked.connect(self._toggle)
        layout.addWidget(self._btn)

    def _toggle(self):
        if self._panel.isVisible():
            self._panel.hide()
            self._close_panel()
        else:
            self._panel.show_below(self._btn)
            self._btn.set_open(True)

    def _on_change(self, items: list[str]):
        self._selected = items
        self._btn.set_selected(items)
        self.evt_selection_changed.emit(items)

    def _close_panel(self) -> None:
        """Reset the button state when the popup closes."""
        self._btn.set_open(False)

    def selected(self) -> list[str]:
        """Return the selected items."""
        return self._panel.selected()

    def set_items(self, items: list[str]) -> None:
        """Set the selected items."""
        self._panel.set_selected([])
        self._panel.set_items(items)
        self._on_change([])

    def set_selected(self, items: list[str]):
        """Set the selected items."""
        self._panel.set_selected(items)
        self._on_change(items)

    # Alias methods to offer Qt-like interface
    addItems = set_items


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.utils.dev import qframe

    app, frame, ha = qframe(False)
    combo = QtMultiSelectComboBox(
        items=[
            "Apple",
            "Apricot",
            "Banana",
            "Blueberry",
            "Cherry",
            "Cranberry",
            "Grape",
            "Guava",
            "Kiwi",
            "Lemon",
            "Lime",
            "Mango",
            "Orange",
            "Papaya",
            "Peach",
            "Pear",
            "Pineapple",
            "Plum",
            "Strawberry",
            "Watermelon",
        ],
        placeholder="Choose fruit…",
    )

    def _print_selection(selection: list[str]) -> None:
        print(f"Multi: {selection}")

    combo.evt_selection_changed.connect(_print_selection)
    ha.addWidget(combo)
    frame.show()
    sys.exit(app.exec_())
