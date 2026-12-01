"""Theme picker widgets - theme combobox, gallery button, theme gallery and swatch cards."""

from qtpy.QtCore import Qt
from qtpy.QtWidgets import QApplication, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.dialogs.qt_theme_sample import QtCompactThemeSample
from qtextra.widgets.qt_theme_swatch_card import SWATCH_CARD_STYLES

app = QApplication([])

widget = QWidget()
widget.setWindowTitle("Theme picker")
widget.resize(820, 900)

# picking a theme in either widget sets THEMES.theme - restyle the window whenever it changes
THEMES.evt_theme_changed.connect(lambda: THEMES.apply(widget))

combo = hp.make_theme_combobox(widget, func=lambda name: print(f"combobox selected '{name}'"))
gallery_button = hp.make_theme_gallery_button(widget, func=lambda name: print(f"gallery button selected '{name}'"))
card_style = hp.make_combobox(widget, SWATCH_CARD_STYLES, value="window")

gallery = hp.make_theme_gallery(widget, style="window", func=lambda name: print(f"gallery selected '{name}'"))
card_style.currentTextChanged.connect(gallery.set_card_style)
gallery_inner, gallery_scroll = hp.make_scroll_area(widget, horizontal=Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
gallery_inner.setLayout(hp.make_v_layout(gallery, stretch_after=True))

layout = hp.make_v_layout(
    hp.make_h_layout(
        hp.make_label(widget, "Theme"),
        combo,
        gallery_button,
        hp.make_label(widget, "Card style"),
        card_style,
        stretch_id=1,
        spacing=6,
    ),
    hp.make_h_line(widget),
    hp.make_label(widget, "<b>Gallery</b> - click a card to activate the theme"),
    gallery_scroll,
    hp.make_h_line(widget),
    hp.make_label(widget, "<b>Preview</b>"),
    QtCompactThemeSample(widget),
    spacing=8,
    margin=10,
    parent=widget,
)
layout.setStretch(3, 1)

THEMES.apply(widget)
widget.show()

app.exec_()
