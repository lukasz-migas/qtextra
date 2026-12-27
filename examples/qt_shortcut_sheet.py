"""List every keyboard shortcut of a window on one searchable sheet (press F1)."""

from functools import partial

from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication, QMainWindow, QPlainTextEdit

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_shortcut_sheet import QtShortcutSheet

app = QApplication([])
window = QMainWindow()
window.setWindowTitle("Imaging viewer")

log = QPlainTextEdit(window)
log.setReadOnly(True)
log.setPlainText("Loaded kidney_section_04 (512 x 384 pixels, 1204 ions).\nPress F1 to see the keyboard shortcuts.")
window.setCentralWidget(log)

menus = {
    "&File": [
        ("&Open dataset...", "Ctrl+O", "open"),
        ("&Save project", "Ctrl+S", "save"),
        ("&Export image...", "Ctrl+E", "screenshot"),
        ("Close dataset", "Ctrl+W", "cross"),
    ],
    "&Edit": [
        ("&Undo", "Ctrl+Z", "reload"),
        ("&Redo", "Ctrl+Shift+Z", "reload"),
        ("&Copy ion list", "Ctrl+C", "copy"),
        ("Find ion...", "Ctrl+F", "search"),
    ],
    "&View": [
        ("Zoom &in", "Ctrl+=", "zoom"),
        ("Zoom &out", "Ctrl+-", "zoom_out"),
        ("Toggle &scale bar", "Ctrl+B", "ruler"),
        ("Show &console", "Ctrl+K, Ctrl+C", "console"),
    ],
}
actions = {}
for title, items in menus.items():
    menu = window.menuBar().addMenu(title)
    for text, keys, icon in items:
        actions[text] = hp.make_menu_item(
            window, text, keys, icon, menu, func=partial(log.appendPlainText, text.replace("&", ""))
        )
actions["&Redo"].setEnabled(False)  # nothing to redo yet, so the sheet shows it muted

next_ion = QShortcut(QKeySequence("Ctrl+Right"), window)
next_ion.setWhatsThis("Next ion image")
next_ion.activated.connect(partial(log.appendPlainText, "Next ion image"))

THEMES.apply(window)
sheet = QtShortcutSheet.install(window, shortcut="F1")
sheet.add_entries("Canvas", [("Space", "Pan while held"), ("Shift+drag", "Zoom to box"), ("Wheel", "Zoom")])
sheet.add_entries("Regions", [("Click", "Add a polygon point"), ("Right-click", "Close the polygon")])

window.resize(1000, 640)
window.show()
sheet.show_sheet()
app.exec()
