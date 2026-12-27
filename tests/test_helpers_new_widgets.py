"""Tests for the widget factories in qtextra.helpers that wrap the newer widgets."""

from __future__ import annotations

import subprocess
import sys
import typing as ty
from importlib import import_module
from unittest import mock

import pytest
from pytestqt.qtbot import QtBot
from qtpy.QtGui import QKeySequence
from qtpy.QtWidgets import QComboBox, QDoubleSpinBox, QLineEdit, QListView, QShortcut, QSpinBox, QWidget

import qtextra.helpers as hp
from qtextra.utils.presets import PresetStore
from qtextra.utils.recent import RecentPaths
from qtextra.widgets.qt_list_widget import QtListWidget
from qtextra.widgets.qt_review_bar import ReviewLabel

NEW_MODULES = (
    "empty_state",
    "filter_builder",
    "input_popup",
    "list_toolbar",
    "path_edit",
    "playback_bar",
    "preset_bar",
    "range_edit",
    "recent_list",
    "review_bar",
    "run_bar",
    "shortcut_sheet",
    "tolerance_edit",
)


def test_helpers_import_does_not_load_the_new_widgets() -> None:
    modules = [f"qtextra.widgets.qt_{name}" for name in NEW_MODULES]
    code = f"import sys, qtextra.helpers; print([m for m in {modules!r} if m in sys.modules])"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "[]"


def _values() -> dict[str, float]:
    return {"a": 1.0}


def _set_values(values: ty.Mapping[str, ty.Any]) -> None:
    pass


# factory, widget class, arguments, {func argument: signal name}
FACTORIES = [
    (
        hp.make_run_bar,
        "run_bar.QtRunBar",
        {"text": "Go", "rerun_text": "Again", "shortcut": "Ctrl+R", "tooltip": "Start"},
        {"func": "evt_run", "func_cancel": "evt_cancel"},
    ),
    (hp.make_list_toolbar, "list_toolbar.QtListToolbar", {"search": False, "placeholder": "Find"}, {}),
    (
        hp.make_path_edit,
        "path_edit.QtPathEdit",
        {
            "mode": "open_file",
            "file_filter": "CSV (*.csv)",
            "multiple": True,
            "must_exist": False,
            "recent": RecentPaths(),
            "placeholder": "Peaklist",
            "required": True,
            "start_dir": ".",
            "show_message": False,
        },
        {"func": "evt_path_changed"},
    ),
    (hp.make_recent_list, "recent_list.QtRecentList", {"store": RecentPaths(), "kind": "data"}, {"func": "evt_open"}),
    (
        hp.make_range_edit,
        "range_edit.QtRangeEdit",
        {
            "minimum": 1.0,
            "maximum": 100.0,
            "value": (2.0, 3.0),
            "decimals": 1,
            "step": 0.5,
            "suffix": " Da",
            "log": True,
            "show_slider": False,
        },
        {"func": "evt_value_changed", "func_committed": "evt_value_committed"},
    ),
    (
        hp.make_tolerance_edit,
        "tolerance_edit.QtToleranceEdit",
        {
            "value": 0.2,
            "unit": "mm",
            "reference": (100.0, 200.0),
            "units": ("mm", "%"),
            "quantity": "length",
            "show_hint": False,
        },
        {"func": "evt_value_changed"},
    ),
    (hp.make_filter_builder, "filter_builder.QtFilterBuilder", {"filters_path": None}, {"func": "evt_filter_changed"}),
    (
        hp.make_preset_bar,
        "preset_bar.QtPresetBar",
        {
            "store": PresetStore(),
            "getter": _values,
            "setter": _set_values,
            "preset": None,
            "mode": "advanced",
            "show_mode": True,
        },
        {"func": "evt_preset_applied"},
    ),
    (
        hp.make_review_bar,
        "review_bar.QtReviewBar",
        {
            "labels": [ReviewLabel("good", "Good", "G")],
            "items": ["a", "b"],
            "auto_advance": False,
            "skip_reviewed": True,
            "compact": True,
        },
        {"func": "evt_labelled"},
    ),
    (
        hp.make_playback_bar,
        "playback_bar.QtPlaybackBar",
        {"n_frames": 20, "fps": 5, "labels": str},
        {"func": "evt_frame_changed"},
    ),
]

# one value per type of signal argument
_PAYLOADS: dict[str, tuple] = {
    "evt_run": (),
    "evt_cancel": (),
    "evt_path_changed": ("a.csv",),
    "evt_open": ("a.csv",),
    "evt_value_changed": ((1.0, 2.0),),
    "evt_value_committed": ((1.0, 2.0),),
    "evt_filter_changed": (None,),
    "evt_preset_applied": (None,),
    "evt_labelled": ("a", "good"),
    "evt_frame_changed": (3,),
}


@pytest.mark.parametrize(("factory", "path", "kwargs", "funcs"), FACTORIES, ids=[f[1] for f in FACTORIES])
def test_factory(qtbot: QtBot, factory: ty.Callable, path: str, kwargs: dict, funcs: dict[str, str]) -> None:
    module, name = path.split(".")
    cls = getattr(import_module(f"qtextra.widgets.qt_{module}"), name)
    parent = QWidget()
    qtbot.addWidget(parent)
    callbacks = {key: mock.Mock() for key in funcs}

    with mock.patch.object(cls, "__init__", autospec=True, side_effect=cls.__init__) as init:
        widget = factory(parent, **kwargs, **callbacks)

    assert type(widget) is cls
    assert widget.parent() is parent
    passed = init.call_args.kwargs
    assert {key: passed[key] for key in kwargs} == kwargs
    for key, signal in funcs.items():
        payload = _PAYLOADS[signal]
        if path.startswith("tolerance_edit"):
            payload = (1.0, "mm")
        callbacks[key].reset_mock()
        getattr(widget, signal).emit(*payload)
        callbacks[key].assert_called_once_with(*payload)


def test_factory_accepts_several_callbacks(qtbot: QtBot) -> None:
    first, second = mock.Mock(), mock.Mock()
    widget = hp.make_run_bar(None, func=[first, second])
    qtbot.addWidget(widget)
    widget.evt_run.emit()
    first.assert_called_once_with()
    second.assert_called_once_with()


def test_make_list_toolbar_sets_the_list(qtbot: QtBot) -> None:
    list_widget = QtListWidget()
    qtbot.addWidget(list_widget)
    with mock.patch("qtextra.widgets.qt_list_toolbar.QtListToolbar.setListWidget") as set_list_widget:
        widget = hp.make_list_toolbar(None, list_widget)
    qtbot.addWidget(widget)
    set_list_widget.assert_called_once_with(list_widget)


def test_make_empty_state(qtbot: QtBot) -> None:
    parent = QWidget()
    qtbot.addWidget(parent)
    assert hp.make_empty_state(parent).parent() is parent

    view = QListView()
    qtbot.addWidget(view)
    widget = hp.make_empty_state(target=view, auto=True)
    assert widget.parent() is view


def test_make_empty_state_auto_needs_an_item_view(qtbot: QtBot) -> None:
    target = QWidget()
    qtbot.addWidget(target)
    with pytest.raises(TypeError):
        hp.make_empty_state(auto=True)
    with pytest.raises(TypeError):
        hp.make_empty_state(target=target, auto=True)


def test_make_shortcut_sheet(qtbot: QtBot) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    controller = hp.make_shortcut_sheet(window, "Ctrl+H", entries={"Mouse": [("Wheel", "Zoom in and out")]})
    assert [s.key() for s in window.findChildren(QShortcut)] == [QKeySequence("Ctrl+H")]
    markdown = controller.asMarkdown()
    assert "Mouse" in markdown
    assert markdown.index("Wheel") < markdown.index("Zoom in and out")


@pytest.mark.parametrize(
    ("value", "kwargs", "editor", "expected"),
    [
        (3, {"minimum": 0, "maximum": 10}, QSpinBox, 3),
        (2.5, {"minimum": 0.0, "maximum": 10.0}, QDoubleSpinBox, 2.5),
        ("name", {}, QLineEdit, "name"),
        ("b", {"items": ["a", "b"]}, QComboBox, "b"),
        (None, {"items": ["a", "b"]}, QComboBox, "a"),
    ],
)
def test_make_input_popup(qtbot: QtBot, value: ty.Any, kwargs: dict, editor: type, expected: ty.Any) -> None:
    func, func_preview = mock.Mock(), mock.Mock()
    popup = hp.make_input_popup(None, "Value", value, func=func, func_preview=func_preview, **kwargs)
    qtbot.addWidget(popup)

    assert isinstance(popup.editor, editor)
    assert popup.value() == expected
    popup.evt_preview.emit(1)
    func_preview.assert_called_once_with(1)
    func.assert_not_called()
    popup.evt_accepted.emit(2)
    func.assert_called_once_with(2)


@pytest.mark.parametrize("value", [True, None, [1]])
def test_make_input_popup_rejects_unsupported_values(qtbot: QtBot, value: ty.Any) -> None:
    with pytest.raises(TypeError):
        hp.make_input_popup(None, "Value", value)
