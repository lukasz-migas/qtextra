"""Small, paint-only card that previews the general look of a theme."""

from __future__ import annotations

import typing as ty

from qtpy.QtCore import QEvent, QRectF, QSize, Qt, Signal
from qtpy.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPainterPath, QPaintEvent, QPen
from qtpy.QtWidgets import QSizePolicy, QWidget

from qtextra._compat import QtNamesMixin, renamed_property
from qtextra.config import THEMES

SwatchCardStyle = ty.Literal["stripes", "window", "chips", "pill"]

SWATCH_CARD_STYLES: tuple[str, ...] = ("stripes", "window", "chips", "pill")
SWATCH_CARD_SIZES: dict[str, tuple[int, int]] = {
    "stripes": (180, 96),
    "window": (180, 112),
    "chips": (180, 96),
    "pill": (180, 30),
}
COLOR_KEYS = (
    "background",
    "foreground",
    "primary",
    "secondary",
    "highlight",
    "current",
    "text",
    "success",
    "warning",
    "error",
    "info",
)
# the main role colors - status colors are left out as they look alike across themes
CORE_KEYS = ("foreground", "primary", "highlight", "secondary", "current")
STRIPE_KEYS = ("background", *CORE_KEYS)
CHIP_KEYS = CORE_KEYS
PILL_KEYS = CORE_KEYS[1:]  # foreground is barely visible against the pill background
DOT_KEYS = ("success", "warning", "error", "info")


def theme_title(theme_name: str) -> str:
    """Return display name of a theme, e.g. 'solarized_light' -> 'Solarized Light'."""
    return theme_name.replace("_", " ").title()


def theme_swatch_colors(theme_name: str) -> dict[str, QColor]:
    """Return the theme colors used by the swatch painters."""
    theme = THEMES.themes[theme_name]
    return {key: QColor(*getattr(theme, key).as_rgb_tuple()[:3]) for key in COLOR_KEYS}


def paint_theme_swatch(
    painter: QPainter,
    rect: QRectF,
    style: str,
    colors: dict[str, QColor],
    title: str,
    font: QFont,
    selected: bool = False,
    hover: bool = False,
) -> None:
    """Paint a theme swatch in the given style inside rect.

    Parameters
    ----------
    painter : QPainter
        Active painter.
    rect : QRectF
        Area to paint into.
    style : str
        One of `SWATCH_CARD_STYLES`.
    colors : dict[str, QColor]
        Theme colors, see `theme_swatch_colors`.
    title : str
        Text drawn on top of the swatch.
    font : QFont
        Base font - size and weight are adjusted per style.
    selected, hover : bool
        Draw the selected (accent) or hover outline.
    """
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    radius = rect.height() / 2 if style == "pill" else 8
    clip = QPainterPath()
    clip.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setClipPath(clip)
    _PAINTERS[style](painter, rect, colors, title, font)
    painter.restore()

    if selected:
        pen = QPen(colors["secondary"], 2.5)
    elif hover:
        pen = QPen(colors["highlight"].lighter(140), 1.5)
    else:
        pen = QPen(QColor(128, 128, 128, 90), 1)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRoundedRect(rect, radius, radius)
    painter.restore()


def _draw_title(painter: QPainter, rect: QRectF, title: str, color: QColor, font: QFont, point_size: int) -> None:
    """Draw the elided title, left-aligned and vertically centered in rect."""
    font = QFont(font)
    font.setPointSize(point_size)
    font.setBold(True)
    text = QFontMetrics(font).elidedText(title, Qt.TextElideMode.ElideRight, max(int(rect.width()), 0))
    painter.setFont(font)
    painter.setPen(color)
    painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)


def _paint_stripes(painter: QPainter, rect: QRectF, colors: dict[str, QColor], title: str, font: QFont) -> None:
    """Palette columns with the name on a band at the bottom."""
    width = rect.width() / len(STRIPE_KEYS)
    for i, key in enumerate(STRIPE_KEYS):
        painter.fillRect(QRectF(rect.left() + i * width, rect.top(), width + 1, rect.height()), colors[key])
    band = QRectF(rect.left(), rect.bottom() - 26, rect.width(), 26)
    band_color = QColor(colors["background"])
    band_color.setAlpha(215)
    painter.fillRect(band, band_color)
    _draw_title(painter, band.adjusted(8, 0, -8, 0), title, colors["text"], font, 11)


def _paint_window(painter: QPainter, rect: QRectF, colors: dict[str, QColor], title: str, font: QFont) -> None:
    """Miniature app window - title bar, status dots, sidebar, text lines and buttons."""
    painter.fillRect(rect, colors["background"])
    bar = QRectF(rect.left(), rect.top(), rect.width(), 22)
    painter.fillRect(bar, colors["foreground"])
    dots_width = len(DOT_KEYS) * 11 + 6
    _draw_title(painter, bar.adjusted(8, 0, -dots_width - 4, 0), title, colors["text"], font, 10)

    painter.setPen(Qt.PenStyle.NoPen)
    for i, key in enumerate(reversed(DOT_KEYS)):
        painter.setBrush(colors[key])
        painter.drawEllipse(QRectF(bar.right() - 14 - i * 11, bar.center().y() - 3.5, 7, 7))

    side = QRectF(rect.left(), bar.bottom(), 34, rect.bottom() - bar.bottom())
    is_dark = colors["background"].lightness() < 128
    painter.fillRect(side, colors["foreground"].darker(115) if is_dark else colors["foreground"])
    painter.setBrush(colors["current"])
    painter.drawRoundedRect(QRectF(side.left() + 7, side.top() + 10, 20, 6), 3, 3)
    painter.setBrush(colors["primary"])
    for i in range(2):
        painter.drawRoundedRect(QRectF(side.left() + 7, side.top() + 24 + i * 12, 20, 6), 3, 3)

    left = side.right() + 10
    text_color = QColor(colors["text"])
    for i, fraction in enumerate((0.75, 0.55, 0.65)):
        text_color.setAlpha(200 if i == 0 else 110)
        painter.setBrush(text_color)
        line = QRectF(left, side.top() + 10 + i * 11, (rect.right() - left - 10) * fraction, 5)
        painter.drawRoundedRect(line, 2.5, 2.5)

    button_width = min(52.0, (rect.right() - left - 16) / 2)
    button_y = rect.bottom() - 26
    painter.setBrush(colors["secondary"])
    painter.drawRoundedRect(QRectF(left, button_y, button_width, 16), 4, 4)
    painter.setBrush(colors["primary"])
    painter.drawRoundedRect(QRectF(left + button_width + 6, button_y, button_width, 16), 4, 4)


def _paint_chips(painter: QPainter, rect: QRectF, colors: dict[str, QColor], title: str, font: QFont) -> None:
    """Theme background with the name on top and a row of accent chips."""
    painter.fillRect(rect, colors["background"])
    _draw_title(
        painter, QRectF(rect.left() + 10, rect.top() + 6, rect.width() - 20, 24), title, colors["text"], font, 12
    )
    gap = 6
    size = (rect.width() - 20 - gap * (len(CHIP_KEYS) - 1)) / len(CHIP_KEYS)
    height = min(size * 1.4, rect.height() - 46)
    painter.setPen(Qt.PenStyle.NoPen)
    for i, key in enumerate(CHIP_KEYS):
        painter.setBrush(colors[key])
        chip = QRectF(rect.left() + 10 + i * (size + gap), rect.bottom() - 10 - height, size, height)
        painter.drawRoundedRect(chip, 5, 5)


def _paint_pill(painter: QPainter, rect: QRectF, colors: dict[str, QColor], title: str, font: QFont) -> None:
    """Single line - name on the background with overlapping color dots on the right."""
    painter.fillRect(rect, colors["background"])
    diameter = rect.height() - 12
    step = diameter - 4
    painter.setPen(Qt.PenStyle.NoPen)
    for i, key in enumerate(reversed(PILL_KEYS)):
        painter.setBrush(colors[key])
        painter.drawEllipse(QRectF(rect.right() - 10 - diameter - i * step, rect.top() + 6, diameter, diameter))
    dots_width = diameter + (len(PILL_KEYS) - 1) * step + 16
    _draw_title(painter, rect.adjusted(12, 0, -dots_width, 0), title, colors["text"], font, 10)


_PAINTERS: dict[str, ty.Callable[[QPainter, QRectF, dict[str, QColor], str, QFont], None]] = {
    "stripes": _paint_stripes,
    "window": _paint_window,
    "chips": _paint_chips,
    "pill": _paint_pill,
}


def _check_style(style: str) -> None:
    if style not in SWATCH_CARD_STYLES:
        raise ValueError(f"Unknown swatch card style '{style}' - use one of {SWATCH_CARD_STYLES}")


class QtThemeSwatchCard(QWidget, QtNamesMixin):
    """Card giving the general vibe of a theme, with its name drawn on top.

    Everything is painted from the theme colors in `paintEvent` (no child widgets, no stylesheet) so many cards
    can be shown at once, e.g. in a theme picker.

    Parameters
    ----------
    parent : QWidget | None
        Parent widget.
    theme_name : str
        Name of a registered theme (see `THEMES.available_themes()`).
    style : {"stripes", "window", "chips", "pill"}
        Visual style: palette columns, miniature app window, accent chips or a single-line pill.
    selected : bool
        Whether the card is drawn as selected.
    """

    evt_clicked = Signal(str)

    def __init__(
        self,
        parent: QWidget | None,
        theme_name: str,
        style: SwatchCardStyle = "window",
        selected: bool = False,
    ):
        super().__init__(parent)
        _check_style(style)
        self._style = style
        self._selected = selected
        self._hover = False
        self._colors: dict[str, QColor] = {}
        self.theme_name = ""
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.set_theme(theme_name)

    def currentTitle(self) -> str:
        """Display name of the theme."""
        return theme_title(self.theme_name)

    title = renamed_property(currentTitle)

    def cardStyle(self) -> str:
        """Visual style of the card."""
        return self._style

    card_style = renamed_property(cardStyle)

    def set_card_style(self, style: SwatchCardStyle) -> None:
        """Change the visual style of the card."""
        _check_style(style)
        self._style = style
        self.updateGeometry()
        self.update()

    def isSelected(self) -> bool:
        """Whether the card is selected."""
        return self._selected

    selected = renamed_property(isSelected)

    def set_selected(self, selected: bool) -> None:
        """Mark the card as selected."""
        self._selected = selected
        self.update()

    def set_theme(self, theme_name: str) -> None:
        """Show another theme."""
        self.theme_name = theme_name
        self.refresh()

    def refresh(self) -> None:
        """Re-read the theme colors, e.g. after the theme was edited."""
        self._colors = theme_swatch_colors(self.theme_name)
        self.setToolTip(self.currentTitle())
        self.update()

    def sizeHint(self) -> QSize:
        """Return size hint for the current style."""
        return QSize(*SWATCH_CARD_SIZES[self._style])

    def enterEvent(self, event: QEvent) -> None:  # type: ignore[override]
        """Draw hover outline."""
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        """Remove hover outline."""
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Emit the theme name on left click."""
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.pos()):
            self.evt_clicked.emit(self.theme_name)
        super().mouseReleaseEvent(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint the card."""
        painter = QPainter(self)
        rect = QRectF(self.rect()).adjusted(2, 2, -2, -2)
        paint_theme_swatch(
            painter, rect, self._style, self._colors, self.currentTitle(), self.font(), self._selected, self._hover
        )


if __name__ == "__main__":  # pragma: no cover
    import sys

    from qtextra.helpers import make_h_layout
    from qtextra.utils.dev import qframe

    app, frame, ha = qframe(False)
    frame.setLayout(ha)
    for name in THEMES.available_themes():
        row = [QtThemeSwatchCard(frame, name, style=style) for style in SWATCH_CARD_STYLES]
        for card in row:
            card.evt_clicked.connect(print)
        ha.addLayout(make_h_layout(*row, stretch_after=True))
    frame.show()
    sys.exit(app.exec_())
