"""Gallery of theme swatch cards - clicking a card activates the theme."""

from __future__ import annotations

from qtpy.QtCore import Signal
from qtpy.QtWidgets import QGridLayout, QWidget

from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config import THEMES
from qtextra.widgets.qt_layout_flow import QtFlowLayout
from qtextra.widgets.qt_theme_swatch_card import QtThemeSwatchCard, SwatchCardStyle, _check_style


class QtThemeGallery(QWidget, QtNamesMixin):
    """Shows every available theme as a `QtThemeSwatchCard`, in a wrapping layout or a fixed grid.

    The active theme is drawn as selected and the gallery follows `THEMES` - newly added themes appear and the
    selection tracks theme changes made elsewhere.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    style : {"stripes", "window", "chips", "pill"}
        Style of the cards; change later with `set_card_style`.
    auto_connect : bool
        If True, clicking a card activates the theme (`THEMES.theme = name`). Otherwise only
        `evt_theme_selected` is emitted and the caller decides what to do.
    spacing : int
        Space between cards.
    columns : int | None
        Number of columns of a fixed grid. If None, cards wrap to the available width.
    """

    evt_theme_selected = Signal(str)

    def __init__(
        self,
        parent: QWidget | None = None,
        style: SwatchCardStyle = "window",
        auto_connect: bool = True,
        spacing: int = 8,
        columns: int | None = None,
    ):
        super().__init__(parent)
        _check_style(style)
        self._style = style
        self.auto_connect = auto_connect
        self.cards: dict[str, QtThemeSwatchCard] = {}
        self.columns = columns
        self._layout: QtFlowLayout | QGridLayout
        if columns is None:
            self._layout = QtFlowLayout(self)
            # the flow layout ignores setSpacing() and falls back to the (platform dependent) style spacing
            self._layout.setHorizontalSpacing(spacing)
            self._layout.setVerticalSpacing(spacing)
        else:
            self._layout = QGridLayout(self)
            self._layout.setContentsMargins(0, 0, 0, 0)
            self._layout.setSpacing(spacing)
        self.populate()
        THEMES.evt_theme_added.connect(self.populate)
        THEMES.evt_theme_changed.connect(self._sync_selection)

    def cardStyle(self) -> str:
        """Style of the cards."""
        return self._style

    card_style = renamed_property(cardStyle)

    def set_card_style(self, style: SwatchCardStyle) -> None:
        """Change the style of every card."""
        _check_style(style)
        self._style = style
        for card in self.cards.values():
            card.set_card_style(style)
        self._layout.invalidate()

    def populate(self) -> None:
        """(Re)create a card for every available theme."""
        for card in self.cards.values():
            self._layout.removeWidget(card)
            card.deleteLater()
        self.cards.clear()
        for index, name in enumerate(THEMES.available_themes()):
            card = QtThemeSwatchCard(self, name, style=self._style, selected=name == THEMES.theme)  # type: ignore[arg-type]
            card.evt_clicked.connect(self._on_card_clicked)
            if isinstance(self._layout, QGridLayout):
                self._layout.addWidget(card, *divmod(index, self.columns))  # type: ignore[arg-type]
            else:
                self._layout.addWidget(card)
            self.cards[name] = card

    def refresh(self) -> None:
        """Re-read the colors of every card, e.g. after a theme was edited."""
        for card in self.cards.values():
            card.refresh()

    def _sync_selection(self) -> None:
        for name, card in self.cards.items():
            card.set_selected(name == THEMES.theme)

    def _on_card_clicked(self, theme_name: str) -> None:
        self.evt_theme_selected.emit(theme_name)
        if self.auto_connect and THEMES.theme != theme_name:
            THEMES.theme = theme_name


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.helpers import make_combobox, make_scroll_area, make_v_layout
    from qtextra.utils.dev import qframe
    from qtextra.widgets.qt_theme_swatch_card import SWATCH_CARD_STYLES

    app, frame, ha = qframe(False)
    frame.setLayout(ha)
    frame.setMinimumSize(640, 480)
    gallery = QtThemeGallery(frame)
    gallery.evt_theme_selected.connect(lambda name: THEMES.apply(frame))
    style = make_combobox(frame, SWATCH_CARD_STYLES, value=gallery.cardStyle())
    style.currentTextChanged.connect(gallery.set_card_style)
    inner, scroll = make_scroll_area(frame)
    inner.setLayout(make_v_layout(gallery, stretch_after=True))
    ha.addWidget(style)
    ha.addWidget(scroll, stretch=1)
    frame.show()
    sys.exit(app.exec_())
