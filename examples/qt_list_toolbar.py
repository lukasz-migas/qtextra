"""List of image masks with a toolbar to select, search, sort and act on many masks at once."""

from __future__ import annotations

from dataclasses import dataclass

from qtpy.QtWidgets import QApplication, QListWidgetItem, QWidget

import qtextra.helpers as hp
from qtextra.config import THEMES
from qtextra.widgets.qt_list_toolbar import QtListToolbar
from qtextra.widgets.qt_list_widget import QtListItem, QtListWidget


@dataclass
class Mask:
    """Named region of an image."""

    name: str
    color: str
    n_pixels: int
    checked: bool = False


class MaskRow(QtListItem):
    """Row with a checkbox, color swatch, name and size of a mask."""

    def __init__(self, item: QListWidgetItem, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.item = item
        self.checkbox = hp.make_checkbox(self, "", expand=False, func=self.set_state)
        self.swatch = hp.make_swatch(self, self.itemModel().color)
        self.name_label = hp.make_label(self, "")
        self.size_label = hp.make_label(self, "")
        hp.make_h_layout(
            self.checkbox, self.swatch, self.name_label, self.size_label, stretch_id=2, spacing=8, margin=2, parent=self
        )
        self._set_from_model()
        self.set_state(self.itemModel().checked)

    def _set_from_model(self, _=None) -> None:
        self.checkbox.setAccessibleName(f"Select {self.itemModel().name}")
        self.name_label.setText(self.itemModel().name)
        self.size_label.setText(f"{self.itemModel().n_pixels:,} px")


class MaskList(QtListWidget):
    """List of masks that can be searched by name."""

    def _make_widget(self, item: QListWidgetItem) -> MaskRow:
        return MaskRow(item, self)

    @staticmethod
    def _get_search_terms(item_model: Mask) -> list[str]:
        return [item_model.name]


def describe(masks: list[Mask]) -> str:
    """Return a short text about the masks."""
    names = ", ".join(mask.name for mask in masks)
    noun = "mask" if len(masks) == 1 else "masks"
    return f"{len(masks)} {noun} ({sum(mask.n_pixels for mask in masks):,} px): {names}"


def on_merge(masks: list[Mask]) -> None:
    """Replace the masks with one that covers all of them."""
    merged = Mask(" + ".join(mask.name for mask in masks), masks[0].color, sum(mask.n_pixels for mask in masks), True)
    on_remove(masks)
    mask_list.append_item(merged)
    status.setText(f"Merged {describe(masks)}")


def on_remove(masks: list[Mask]) -> None:
    """Remove the masks from the list."""
    for mask in masks:
        mask_list.remove_by_item_model(mask)
    status.setText(f"Removed {describe(masks)}")


app = QApplication([])
window = QWidget()
window.setWindowTitle("Masks")
THEMES.apply(window)  # before the rows are added, because the list asks for their height only once

mask_list = MaskList(window)
for mask in (
    Mask("Whole section", "#4e79a7", 48_210),
    Mask("Cortex", "#f28e2b", 15_872, checked=True),
    Mask("Medulla", "#e15759", 9_406, checked=True),
    Mask("Renal pelvis", "#76b7b2", 3_120),
    Mask("Tumor core", "#59a14f", 2_745, checked=True),
    Mask("Tumor margin", "#edc948", 1_318),
    Mask("Necrotic area", "#b07aa1", 864),
    Mask("Vessels", "#ff9da7", 1_992),
    Mask("Capsule", "#9c755f", 2_207),
    Mask("Fat", "#bab0ac", 5_034),
    Mask("Background", "#499894", 21_560),
    Mask("Calibration spots", "#d37295", 412),
):
    mask_list.append_item(mask)

toolbar = QtListToolbar(window, mask_list, placeholder="Search masks...")
toolbar.addListAction(
    "Show", "visible", lambda masks: status.setText(f"Showing {describe(masks)}"), "Show the mask", "single"
)
toolbar.addListAction("Merge", "mdi6.call-merge", on_merge, "Merge the selected masks into one")
toolbar.addListAction(
    "Export", "export", lambda masks: status.setText(f"Exported {describe(masks)}"), "Export the selected masks"
)
toolbar.addListAction("Remove", "delete", on_remove, "Remove the selected masks")
toolbar.setSortOptions({"Name": lambda mask: mask.name.lower(), "Size": lambda mask: mask.n_pixels})
toolbar.sortBy("Size", descending=True)

status = hp.make_label(window, "Select masks, then use the buttons above the list.", wrap=True)
hp.make_v_layout(toolbar, mask_list, status, stretch_id=1, spacing=6, margin=10, parent=window)

window.resize(640, 560)
window.show()
app.exec()
