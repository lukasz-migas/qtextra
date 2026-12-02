"""QtSampleAttributeEditor with a fake 30-sample project."""

import random

from qtpy.QtWidgets import QApplication

from qtextra.config import THEMES
from qtextra.widgets.qt_sample_attribute_editor import QtSampleAttributeEditor


def make_data(n: int = 30) -> dict[str, dict]:
    """Fake per-dataset tags."""
    rng = random.Random(42)
    data = {}
    for i in range(n):
        tissue = rng.choice(["kidney", "liver", "brain"])
        group = rng.choice(["control", "treated", "treated", "sham"])
        tags = {
            "tag": f"{tissue.title()} {i + 1}",
            "group": group,
            "tissue": tissue,
            "batch": f"B{1 + i // 10}",
            "age": rng.randint(8, 24),
            "acquired": f"2025-{1 + i // 4:02d}-{1 + (i * 3) % 27:02d}",
            "pixel_size": "10um",
            "polarity": "positive" if i % 3 else "negative",
        }
        if rng.random() < 0.12:
            tags["outlier"] = True
        if rng.random() < 0.1:
            tags.pop("group")
        data[f"S{i + 1:02d}_{tissue}_{group}"] = tags
    # a key that only differs by case, to show the merge warning
    next(iter(data.values()))["Batch"] = "B1"
    return data


app = QApplication([])
editor = QtSampleAttributeEditor(
    sample_label="Dataset", display_key="tag", hidden_keys=("pixel_size", "polarity"), hidden_keys_label="Reader keys"
)
editor.set_data(make_data())
editor.add_header_action("Print key", print)


def _on_save(changes: dict) -> None:
    print(changes)
    # pretend the first dataset could not be written
    failed = dict.fromkeys(list(changes)[:1], "Permission denied")
    editor.mark_saved([s for s in changes if s not in failed])
    editor.set_failed(failed)


editor.evt_save_requested.connect(_on_save)
THEMES.apply(editor)
editor.resize(1400, 820)
editor.show()
app.exec_()
