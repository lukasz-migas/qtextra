"""Tests for QtPresetBar."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from qtpy.QtCore import QPoint, QPointF, Qt
from qtpy.QtGui import QWheelEvent
from qtpy.QtWidgets import QApplication, QDial, QDialog, QWidget

import qtextra.helpers as hp
from qtextra.utils.presets import Preset, PresetError, PresetStore
from qtextra.widgets.qt_preset_bar import QtPresetBar, _PresetDialog

BUILTINS = [
    Preset("fast", "Fast", "Quick look.", {"tolerance": 10.0, "snr": 8, "bins": [1, 2]}),
    Preset("balanced", "Balanced", "Good start.", {"tolerance": 5.0, "snr": 5, "bins": [1, 2]}),
    Preset("partial", "Partial", "Only one value.", {"tolerance": 1.0, "removed": 3}),
]


def _record(bar: QtPresetBar) -> list[tuple]:
    events: list[tuple] = []
    bar.evt_preset_applied.connect(lambda preset: events.append(("applied", preset.key)))
    bar.evt_modified_changed.connect(lambda state: events.append(("modified", state)))
    bar.evt_mode_changed.connect(lambda mode: events.append(("mode", mode)))
    return events


@pytest.fixture
def setup(qtbot):
    """Bar on plain values, with a setter that reports every single change like widgets do."""
    values = {"tolerance": 2.0, "snr": 1, "bins": [0]}
    received = []

    def _set(new):
        received.append(dict(new))
        for key, value in new.items():
            values[key] = value
            bar.refresh()

    bar = QtPresetBar(None, PresetStore(BUILTINS), lambda: dict(values), _set)
    qtbot.addWidget(bar)
    return SimpleNamespace(bar=bar, values=values, received=received, events=_record(bar))


def test_starts_without_preset(setup):
    bar = setup.bar
    assert bar.preset() is None
    assert not bar.isModified()
    assert bar.preset_combo.currentIndex() == -1
    assert not bar.revert_btn.isEnabled()
    assert not bar.export_action.isEnabled()
    assert bar.mode_toggle.isHidden()


def test_apply_modify_and_revert(setup):
    bar, values = setup.bar, setup.values
    bar.setPreset("balanced")
    assert values == {"tolerance": 5.0, "snr": 5, "bins": [1, 2]}
    assert setup.events == [("applied", "balanced")]
    assert bar.description_label.full_text() == "Good start."

    values["tolerance"] = 8.0
    bar.refresh()
    bar.refresh()
    assert setup.events[1:] == [("modified", True)]
    assert bar.isModified()
    assert bar.changes() == {"tolerance": (5.0, 8.0)}
    assert bar.preset_combo.currentText() == "Balanced (modified)"
    assert "tolerance: 5 to 8" in bar.preset_combo.toolTip()

    bar.revert_btn.click()
    assert values["tolerance"] == 5.0
    assert setup.events[2:] == [("modified", False), ("applied", "balanced")]
    assert bar.preset_combo.currentText() == "Balanced"
    assert not bar.revert_btn.isEnabled()
    bar.revert()
    assert len(setup.events) == 4


def test_applied_values_are_copies(setup):
    setup.bar.setPreset("fast")
    setup.values["bins"].append(3)
    setup.bar.refresh()
    assert setup.bar.isModified()
    assert setup.bar.preset().values["bins"] == [1, 2]


def test_partial_preset_and_unknown_keys(setup):
    setup.bar.setPreset("partial")
    assert setup.received == [{"tolerance": 1.0}]
    assert setup.values["snr"] == 1
    assert not setup.bar.isModified()
    setup.values["snr"] = 99
    setup.bar.refresh()
    assert not setup.bar.isModified()


def test_unknown_preset(setup, qtbot):
    with pytest.raises(KeyError):
        setup.bar.setPreset("missing")
    assert setup.events == []
    bar = QtPresetBar(None, PresetStore(BUILTINS), preset="missing")
    qtbot.addWidget(bar)
    assert bar.preset() is None


def test_initial_preset_is_not_applied(qtbot):
    values = {"tolerance": 5.0, "snr": 7}
    bar = QtPresetBar(None, PresetStore(BUILTINS), lambda: values, values.update, preset="balanced")
    qtbot.addWidget(bar)
    assert values["snr"] == 7
    assert bar.changes() == {"snr": (5, 7)}


def test_failing_setter_does_not_block_refresh(qtbot):
    def _set(_values):
        raise RuntimeError("no data")

    bar = QtPresetBar(None, PresetStore(BUILTINS), lambda: {"tolerance": 2.0}, _set)
    qtbot.addWidget(bar)
    with pytest.raises(RuntimeError):
        bar.setPreset("fast")
    assert bar.isModified()


def test_choose_in_combobox(setup):
    bar = setup.bar
    combo = bar.preset_combo
    assert [combo.itemText(i) for i in range(combo.count())] == ["Built-in", "Fast", "Balanced", "Partial"]
    assert not combo.model().item(0).isEnabled()
    combo.setCurrentIndex(1)
    combo.activated.emit(1)
    assert setup.events == [("applied", "fast")]
    setup.values["snr"] = 1
    bar.refresh()
    combo.activated.emit(1)  # choosing the modified preset again keeps the changes
    assert bar.isModified()


def test_wheel_does_not_change_the_preset(setup):
    bar = setup.bar
    bar.show()
    bar.setPreset("fast")
    event = QWheelEvent(
        QPointF(5, 5),
        QPointF(5, 5),
        QPoint(),
        QPoint(0, -120),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(bar.preset_combo, event)
    assert bar.preset().key == "fast"


def test_mode(qtbot):
    bar = QtPresetBar(None, PresetStore(BUILTINS), show_mode=True)
    qtbot.addWidget(bar)
    events = _record(bar)
    assert not bar.mode_toggle.isHidden()
    basic, advanced = bar.mode_toggle.buttonList()
    advanced.click()
    advanced.click()
    assert bar.mode() == "advanced"
    bar.setMode("advanced")
    bar.setMode("basic")
    assert basic.isChecked()
    advanced.click()  # also after a programmatic change
    assert events == [("mode", "advanced"), ("mode", "basic"), ("mode", "advanced")]
    with pytest.raises(ValueError, match="expert"):
        bar.setMode("expert")


def test_save_as_save_rename_delete(setup, monkeypatch):
    bar, values = setup.bar, setup.values
    bar.setPreset("fast")
    values["snr"] = 3
    bar.refresh()
    assert not bar.save_action.isEnabled()
    assert not bar.rename_action.isEnabled()

    monkeypatch.setattr(bar, "_ask_name", lambda *_args: ("Mine", "For me."))
    bar.save_as_action.trigger()
    assert (bar.preset().label, bar.preset().description, bar.preset().values["snr"]) == ("Mine", "For me.", 3)
    assert not bar.isModified()
    assert bar.preset_combo.currentText() == "Mine"
    assert bar.preset_combo.itemText(bar.preset_combo.count() - 2) == "My presets"
    assert not bar.save_action.isEnabled()

    values["snr"] = 4
    bar.refresh()
    bar.save_action.trigger()
    assert not bar.isModified()
    assert bar.preset().values["snr"] == 4

    monkeypatch.setattr(bar, "_ask_name", lambda *_args: ("Ours", ""))
    bar.rename_action.trigger()
    assert bar.preset_combo.currentText() == "Ours"
    assert bar.preset().key == "mine"

    monkeypatch.setattr(hp, "confirm", lambda *_args: False)
    bar.delete_action.trigger()
    assert bar.preset() is not None
    monkeypatch.setattr(hp, "confirm", lambda *_args: True)
    bar.delete_action.trigger()
    assert bar.preset() is None
    assert bar.store().user_presets == []
    assert values["snr"] == 4


def test_save_keeps_the_parameters_of_a_partial_preset(setup):
    bar = setup.bar
    mine = bar.store().add("Mine", {"tolerance": 1.0, "removed": 3})
    bar.reload()
    bar.setPreset(mine.key)
    setup.values["tolerance"] = 7.0
    bar.save()
    assert bar.preset().values == {"tolerance": 7.0, "removed": 3}
    bar.setPreset(None)
    with pytest.raises(PresetError):
        bar.save()


def test_errors_are_shown(setup, monkeypatch):
    bar = setup.bar
    messages = []
    monkeypatch.setattr(hp, "warn", lambda _parent, message, _title: messages.append(message))
    monkeypatch.setattr(bar, "_ask_name", lambda *_args: ("Fast", ""))
    bar.save_as_action.trigger()
    monkeypatch.setattr(hp, "get_filename", lambda *_args, **_kwargs: "missing.json")
    bar.import_action.trigger()
    assert "already exists" in messages[0]
    assert "missing.json" in messages[1]


def test_import_and_export(setup, monkeypatch, tmp_path):
    bar = setup.bar
    bar.setPreset("fast")
    path = str(tmp_path / "fast.json")
    monkeypatch.setattr(hp, "get_save_filename", lambda *_args, **_kwargs: path)
    monkeypatch.setattr(hp, "get_filename", lambda *_args, **_kwargs: path)
    bar.export_action.trigger()
    bar.import_action.trigger()
    assert [preset.label for preset in bar.store().user_presets] == ["Fast (2)"]
    assert bar.preset().key == "fast"
    assert bar.description_label.full_text() == "Imported Fast (2)."
    assert bar.export_all_action.isEnabled()


def test_name_dialog_validates(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    dialog = _PresetDialog(parent, "Save preset", "Save", PresetStore(BUILTINS).name_error)
    dialog.show()
    assert not dialog.accept_btn.isEnabled()
    qtbot.keyClicks(dialog.name_edit, "fast")
    assert not dialog.accept_btn.isEnabled()
    assert "already exists" in dialog.error_label.text()
    qtbot.keyClick(dialog.name_edit, Qt.Key.Key_Return)
    assert dialog.isVisible()
    qtbot.keyClicks(dialog.name_edit, "er")
    assert dialog.error_label.text() == ""
    qtbot.keyClick(dialog.name_edit, Qt.Key.Key_Return)
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert dialog.name == "faster"


def _make_form(qtbot, builtins):
    form = QWidget()
    qtbot.addWidget(form)
    widgets = {
        "method": hp.make_combobox(form, ["Local maxima", "Wavelet"]),
        "tolerance": hp.make_double_spin_box(form, 0, 100, n_decimals=2),
        "iterations": hp.make_int_spin_box(form, 1, 20),
        "smooth": hp.make_checkbox(form, "Smooth"),
        "suffix": hp.make_line_edit(form),
        "scale": hp.make_toggle(form, "Linear", "Log", value="Linear"),
    }
    bar = QtPresetBar(form, PresetStore(builtins))
    bar.bind(widgets)
    return bar, widgets


def test_bind_ordinary_widgets(qtbot):
    values = {
        "method": "Wavelet",
        "tolerance": 0.125,
        "iterations": 5,
        "smooth": True,
        "suffix": "_a",
        "scale": "Log",
    }
    bar, widgets = _make_form(qtbot, [Preset("a", values=values)])
    events = _record(bar)
    changed = []
    widgets["method"].currentTextChanged.connect(changed.append)
    bar.setPreset("a")
    assert changed == ["Wavelet"]  # dependent controls can follow
    assert widgets["iterations"].value() == 5
    assert widgets["suffix"].text() == "_a"
    # the spin box shows 0.13 (or 0.12), which is not a change made by the user
    assert events == [("applied", "a")]
    bar.reload()
    assert not bar.isModified()

    changes = (
        lambda: widgets["method"].setCurrentIndex(0),
        lambda: widgets["tolerance"].setValue(0.1),
        lambda: widgets["iterations"].setValue(6),
        lambda: widgets["smooth"].setChecked(False),
        lambda: widgets["suffix"].setText("_b"),
        lambda: widgets["scale"].buttonList()[0].click(),
    )
    for change in changes:
        change()
        assert bar.isModified()
        bar.revert()
        assert not bar.isModified()


def test_bind_shows_values_that_do_not_fit(qtbot):
    values = {"method": "Unknown", "tolerance": 500.0, "iterations": "many", "smooth": True}
    bar, widgets = _make_form(qtbot, [Preset("a", values=values)])
    bar.setPreset("a")
    assert widgets["smooth"].isChecked()
    assert set(bar.changes()) == {"method", "tolerance", "iterations"}


def test_bind_rejects_unsupported_widget(qtbot):
    bar = QtPresetBar(None, PresetStore(BUILTINS))
    qtbot.addWidget(bar)
    with pytest.raises(ValueError, match="Unknown widget"):
        bar.bind({"tolerance": QDial(bar)})
    assert not bar.isModified()


def test_long_name_keeps_the_marker(qtbot):
    values = {"a": 1}
    bar = QtPresetBar(
        None, PresetStore([Preset("a", "A very long preset name " * 5, values={"a": 2})]), lambda: values, preset="a"
    )
    qtbot.addWidget(bar)
    bar.resize(260, bar.sizeHint().height())
    bar.show()
    assert bar.width() == 260
    assert bar.preset_combo.currentText().endswith("(modified)")
    assert not bar.grab().isNull()
