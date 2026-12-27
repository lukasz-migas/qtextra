"""Bar to pick, save and share named sets of parameter values."""

from __future__ import annotations

import typing as ty
from collections.abc import Callable, Mapping
from copy import deepcopy
from decimal import Decimal
from functools import partial
from html import escape

from loguru import logger
from qtpy.QtCore import QEvent, QObject, Qt, Signal
from qtpy.QtGui import QPaintEvent
from qtpy.QtWidgets import QComboBox, QDialog, QStyle, QStyleOptionComboBox, QStylePainter, QWidget

import qtextra.helpers as hp
from qtextra.utils.presets import Preset, PresetError, PresetStore, diff_values, values_equal

__all__ = ("PresetMode", "QtPresetBar")

PresetMode = ty.Literal["basic", "advanced"]
Values = Mapping[str, ty.Any]

_MODES: dict[PresetMode, str] = {"basic": "Basic", "advanced": "Advanced"}
_MODIFIED = " (modified)"
_FILE_FILTER = "Presets (*.json)"
_MAX_CHANGES = 12
_KEY_ROLE = Qt.ItemDataRole.UserRole


def _is_rounded(value: ty.Any, shown: ty.Any) -> bool:
    """Return whether ``shown`` is ``value`` rounded to the number of decimals that ``shown`` has."""
    if not isinstance(value, float) or not isinstance(shown, float):
        return False
    exponent = Decimal(repr(shown)).as_tuple().exponent
    return isinstance(exponent, int) and abs(value - shown) <= 0.5 * 10.0 ** min(exponent, 0) * (1 + 1e-6)


def _format_value(value: ty.Any) -> str:
    if isinstance(value, bool):
        return "on" if value else "off"
    text = f"{value:.6g}" if isinstance(value, float) else str(value)
    if not text:
        return "empty"
    return text if len(text) <= 40 else f"{text[:37]}..."


class _PresetCombo(QComboBox):
    """Combobox that shortens a long preset name but always shows the modified marker."""

    def paintEvent(self, event: QPaintEvent | None) -> None:
        """Paint the combobox with the preset name shortened to the available width."""
        if self.currentIndex() < 0:
            super().paintEvent(event)  # draws the placeholder
            return
        painter = QStylePainter(self)
        option = QStyleOptionComboBox()
        self.initStyleOption(option)
        field = self.style().subControlRect(
            QStyle.ComplexControl.CC_ComboBox, option, QStyle.SubControl.SC_ComboBoxEditField, self
        )
        metrics = self.fontMetrics()
        marker = _MODIFIED if option.currentText.endswith(_MODIFIED) else ""
        width = field.width() - 4 - metrics.horizontalAdvance(marker)
        name = option.currentText.removesuffix(marker)
        option.currentText = metrics.elidedText(name, Qt.TextElideMode.ElideRight, max(0, width)) + marker
        painter.drawComplexControl(QStyle.ComplexControl.CC_ComboBox, option)
        painter.drawControl(QStyle.ControlElement.CE_ComboBoxLabel, option)


class _PresetDialog(QDialog):
    """Ask for the name and description of a preset, and explain why a name cannot be used."""

    def __init__(
        self,
        parent: QWidget,
        title: str,
        accept_text: str,
        name_error: Callable[[str], str],
        name: str = "",
        description: str = "",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self._name_error = name_error
        self.name_edit = hp.make_line_edit(self, name, placeholder="e.g. Low intensity data")
        self.name_edit.selectAll()
        self.description_edit = hp.make_line_edit(self, description, placeholder="When to use it (optional)")
        self.error_label = hp.make_label(self, wrap=True)
        self.accept_btn = hp.make_btn(self, accept_text, func=self.accept)
        self.accept_btn.setDefault(True)
        cancel_btn = hp.make_btn(self, "Cancel", func=self.reject)
        cancel_btn.setAutoDefault(False)

        form = hp.make_form_layout(("Name", self.name_edit), ("Description", self.description_edit), margin=0)
        buttons = hp.make_h_layout(cancel_btn, self.accept_btn, stretch_before=True, spacing=6, margin=0)
        hp.make_v_layout(form, self.error_label, buttons, spacing=8, margin=12, parent=self)
        self.setMinimumWidth(420)
        self.name_edit.textChanged.connect(self._validate)
        self._validate()

    def _validate(self) -> None:
        error = self._name_error(self.name_edit.text())
        self.error_label.setText(error)
        hp.update_property(self.error_label, "type", "warning" if error and self.name_edit.text().strip() else "")
        self.accept_btn.setEnabled(not error)

    @property
    def name(self) -> str:
        """Entered name."""
        return self.name_edit.text().strip()

    @property
    def description(self) -> str:
        """Entered description."""
        return self.description_edit.text().strip()


class QtPresetBar(QWidget):
    """Pick, save, import and export named sets of parameter values.

    The bar does not know the parameter widgets. Give it a ``getter`` and a ``setter`` and call :meth:`refresh` when a
    value changes, or let :meth:`bind` do all of that for a dictionary of widgets.

    Parameters
    ----------
    parent : QWidget or None
        Parent widget.
    store : PresetStore
        Presets to offer. User presets are saved through it.
    getter : Callable[[], Mapping[str, Any]] or None
        Returns the current parameter values.
    setter : Callable[[Mapping[str, Any]], None] or None
        Sets the given parameter values. It gets only the keys that both the preset and the getter have.
    preset : str or None
        Key of the preset to select without applying it, e.g. the one used last. A key that is not in the store is
        ignored.
    mode : {"basic", "advanced"}
        Initial mode.
    show_mode : bool
        Whether to show the Basic/Advanced switch. The owner decides which controls each mode shows.
    """

    #: A preset was selected, reverted to or saved under a new name; the parameters now hold its values.
    evt_preset_applied = Signal(object)
    #: The mode changed to "basic" or "advanced".
    evt_mode_changed = Signal(str)
    #: The parameters started or stopped to differ from the preset.
    evt_modified_changed = Signal(bool)

    def __init__(
        self,
        parent: QWidget | None,
        store: PresetStore,
        getter: Callable[[], Values] | None = None,
        setter: Callable[[Values], None] | None = None,
        preset: str | None = None,
        mode: PresetMode = "basic",
        show_mode: bool = False,
    ) -> None:
        super().__init__(parent)
        _check_mode(mode)
        self._store = store
        self._getter = getter
        self._setter = setter
        self._mode: PresetMode = mode
        self._key = preset if preset is not None and preset in store else None
        self._rounded: Values = {}
        self._changes: dict[str, tuple[ty.Any, ty.Any]] = {}
        self._applying = False

        self.mode_toggle = hp.make_toggle(self, *_MODES.values(), value=_MODES[mode])
        self.mode_toggle.setStyleSheet("QLabel { padding: 0px 6px; }")  # keeps the text off the edges
        self.mode_toggle.setAccessibleName("Parameter mode")
        self.mode_toggle.setVisible(show_mode)
        self.mode_toggle.button_group.buttonClicked.connect(self._on_mode_clicked)

        self.preset_combo = hp.make_combobox(self, klass=_PresetCombo)
        self.preset_combo.setAccessibleName("Preset")
        self.preset_combo.setPlaceholderText("Choose a preset...")
        self.preset_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.preset_combo.setMinimumContentsLength(10)
        self.preset_combo.installEventFilter(self)
        self.preset_combo.activated.connect(self._on_activated)

        self.revert_btn = hp.make_qta_btn(
            self,
            "mdi6.undo-variant",
            tooltip="Revert to the values of the preset.",
            size_preset="normal",
            func=self.revert,
        )
        self.revert_btn.setAccessibleName("Revert to preset")
        self.menu = self._make_menu()
        self.menu_btn = hp.make_qta_btn(
            self,
            "mdi6.dots-vertical",
            tooltip="Save, import and export presets.",
            size_preset="normal",
            func=self._show_menu,
        )
        self.menu_btn.setAccessibleName("Preset menu")

        self.description_label = hp.make_eliding_label(
            self, "", elide=Qt.TextElideMode.ElideRight, object_name="hint_label"
        )
        self.description_label.setTextFormat(Qt.TextFormat.PlainText)

        row = hp.make_h_layout(
            self.mode_toggle, self.preset_combo, self.revert_btn, self.menu_btn, stretch_id=1, spacing=4, margin=0
        )
        hp.make_v_layout(row, self.description_label, spacing=4, margin=0, parent=self)
        self.reload()

    # Public API ------------------------------------------------------------------------------------------------------
    @property
    def store(self) -> PresetStore:
        """Store with the presets."""
        return self._store

    @property
    def preset(self) -> Preset | None:
        """Selected preset, or None."""
        return self._store.get(self._key) if self._key is not None and self._key in self._store else None

    def set_preset(self, key: str | None) -> None:
        """Select a preset and set its values, or clear the selection with None and leave the values alone.

        Raises ``KeyError`` when the store has no such preset. Selecting the current preset again sets its values again.
        """
        if key is None:
            self._select(None)
            return
        preset = self._store.get(key)
        self._key, self._rounded = key, {}
        self._applying = True
        try:
            if self._setter is not None:
                known = self._current_values()
                self._setter({name: deepcopy(value) for name, value in preset.values.items() if name in known})
        finally:
            self._applying = False
            # A spin box may round the value it was given, which is not a change made by the user.
            current = self._current_values()
            self._rounded = {
                name: current[name]
                for name, value in preset.values.items()
                if name in current and _is_rounded(value, current[name])
            }
            self.refresh()
        self.evt_preset_applied.emit(preset)

    def revert(self) -> None:
        """Set the values of the selected preset again, dropping the changes made since."""
        if self.is_modified:
            self.set_preset(self._key)

    @property
    def is_modified(self) -> bool:
        """Whether the current values differ from the selected preset."""
        return bool(self._changes)

    def changes(self) -> dict[str, tuple[ty.Any, ty.Any]]:
        """Return ``{key: (preset value, current value)}`` for the changed parameters."""
        return dict(self._changes)

    @property
    def mode(self) -> PresetMode:
        """Current mode, "basic" or "advanced"."""
        return self._mode

    def set_mode(self, mode: PresetMode) -> None:
        """Change the mode and emit ``evt_mode_changed`` when it differs from the current one."""
        _check_mode(mode)
        if mode == self._mode:
            return
        self._mode = mode
        self.mode_toggle.setValue(_MODES[mode])
        self.evt_mode_changed.emit(mode)

    def bind(self, widgets: Mapping[str, QWidget]) -> None:
        """Read and write the parameters through widgets, and follow their changes.

        Parameters
        ----------
        widgets : Mapping[str, QWidget]
            Widgets by parameter name: spin boxes, sliders, checkboxes, comboboxes (by their text), line edits and
            the other widgets that :mod:`qtextra.auto` can read. Raises ``ValueError`` for an unsupported widget.
        """
        from qtextra.auto import get_data_for_widgets

        widgets = dict(widgets)
        get_data_for_widgets(widgets)  # raises for an unsupported widget before anything is connected
        self._getter = partial(get_data_for_widgets, widgets)
        self._setter = partial(_set_widget_values, widgets)
        for widget in widgets.values():
            signal = _change_signal(widget)
            if signal is not None:
                signal.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        """Compare the current values with the preset. Call this whenever a parameter changes."""
        if self._applying:
            return
        was_modified = self.is_modified
        preset = self.preset
        expected = {**preset.values, **self._rounded} if preset is not None else {}
        self._changes = diff_values(expected, self._current_values())
        self._update_view()
        if was_modified != self.is_modified:
            self.evt_modified_changed.emit(self.is_modified)

    def reload(self) -> None:
        """List the presets again, e.g. after the store was changed elsewhere."""
        with hp.qt_signals_blocked(self.preset_combo):
            self.preset_combo.clear()
            self._add_group("Built-in", self._store.builtins)
            self._add_group("My presets", self._store.user_presets)
        self.refresh()

    def save(self) -> None:
        """Store the current values in the selected user preset. A partial preset keeps the parameters it has."""
        preset = self.preset
        if preset is None:
            raise PresetError("Select a preset first.")
        current = self._current_values()
        self._store.update(preset.key, {name: current.get(name, value) for name, value in preset.values.items()})
        self._select(preset.key)

    def save_as(self, name: str, description: str = "") -> Preset:
        """Store the current values as a new user preset and select it."""
        preset = self._store.add(name, self._current_values(), description)
        self._key, self._rounded = preset.key, {}
        self.reload()
        self.evt_preset_applied.emit(preset)
        return preset

    # Internals -------------------------------------------------------------------------------------------------------
    def eventFilter(self, watched: QObject | None, event: QEvent | None) -> bool:
        """Leave the mouse wheel to a surrounding scroll area; scrolling over the bar must not replace the values."""
        if watched is self.preset_combo and event is not None and event.type() == QEvent.Type.Wheel:
            event.ignore()
            return True
        return super().eventFilter(watched, event)

    def _current_values(self) -> Values:
        return self._getter() if self._getter is not None else {}

    def _select(self, key: str | None) -> None:
        """Make a preset current without setting its values."""
        self._key, self._rounded = key, {}
        self.refresh()

    def _add_group(self, title: str, presets: list[Preset]) -> None:
        if not presets:
            return
        self.preset_combo.addItem(title)
        header = self.preset_combo.model().item(self.preset_combo.count() - 1)
        header.setFlags(Qt.ItemFlag.NoItemFlags)
        for preset in presets:
            self.preset_combo.addItem(preset.label, preset.key)
            self.preset_combo.setItemData(
                self.preset_combo.count() - 1, preset.description or None, Qt.ItemDataRole.ToolTipRole
            )

    def _make_menu(self) -> ty.Any:
        menu = hp.make_menu(self)
        self.save_action = hp.make_menu_item(self, "Save", icon="save", menu=menu, func=self._on_save)
        self.save_as_action = hp.make_menu_item(self, "Save as...", menu=menu, func=self._on_save_as)
        self.rename_action = hp.make_menu_item(self, "Rename...", icon="edit", menu=menu, func=self._on_rename)
        self.delete_action = hp.make_menu_item(self, "Delete...", icon="delete", menu=menu, func=self._on_delete)
        menu.addSeparator()
        self.import_action = hp.make_menu_item(self, "Import...", icon="import", menu=menu, func=self._on_import)
        self.export_action = hp.make_menu_item(self, "Export...", icon="export", menu=menu, func=self._on_export)
        self.export_all_action = hp.make_menu_item(
            self, "Export all my presets...", menu=menu, func=self._on_export_all
        )
        return menu

    def _show_menu(self) -> None:
        self.menu.popup(self.menu_btn.mapToGlobal(self.menu_btn.rect().bottomLeft()))

    def _update_view(self) -> None:
        preset, modified = self.preset, self.is_modified
        for index in range(self.preset_combo.count()):
            key = self.preset_combo.itemData(index, _KEY_ROLE)
            if key is not None:
                label = self._store.get(key).label if key in self._store else self.preset_combo.itemText(index)
                self.preset_combo.setItemText(index, f"{label}{_MODIFIED}" if modified and key == self._key else label)
        with hp.qt_signals_blocked(self.preset_combo):
            self.preset_combo.setCurrentIndex(self.preset_combo.findData(self._key) if preset is not None else -1)

        if preset is None:
            description, tooltip = "Choose a preset, or save the current values as a new one.", ""
        else:
            description = preset.description
            tooltip = self._changes_tooltip(preset) if modified else escape(preset.label)
        self._set_description(description)
        self.preset_combo.setToolTip(tooltip)
        hp.disable_widgets(self.revert_btn, disabled=not modified, min_opacity=0.5)

        is_user = preset is not None and not preset.builtin
        self.save_action.setEnabled(is_user and modified)
        self.rename_action.setEnabled(is_user)
        self.delete_action.setEnabled(is_user)
        self.export_action.setEnabled(preset is not None)
        self.export_all_action.setEnabled(bool(self._store.user_presets))

    def _set_description(self, text: str) -> None:
        self.description_label.setText(text)
        self.description_label.setToolTip(escape(text))

    def _changes_tooltip(self, preset: Preset) -> str:
        lines = [f"Changed from {escape(preset.label)}:"]
        for name, (old, new) in list(self._changes.items())[:_MAX_CHANGES]:
            change = f"{name.replace('_', ' ')}: {_format_value(old)} to {_format_value(new)}"
            lines.append(escape(change))
        if len(self._changes) > _MAX_CHANGES:
            lines.append(f"and {len(self._changes) - _MAX_CHANGES} more")
        return "<br>".join(lines)

    def _on_mode_clicked(self) -> None:
        self.set_mode("advanced" if self.mode_toggle.currentValue() == _MODES["advanced"] else "basic")

    def _on_activated(self, index: int) -> None:
        key = self.preset_combo.itemData(index, _KEY_ROLE)
        if key is not None and key != self._key:
            self.set_preset(key)

    def _attempt(self, func: Callable[..., ty.Any], *args: ty.Any) -> ty.Any:
        """Run a change of the store and tell the user when it fails."""
        try:
            return func(*args)
        except (PresetError, OSError) as error:
            hp.warn(self, str(error), "Presets")
            return None

    def _ask_name(self, title: str, accept_text: str, preset: Preset | None = None) -> tuple[str, str] | None:
        key, name, description = (preset.key, preset.label, preset.description) if preset else (None, "", "")
        dialog = _PresetDialog(self, title, accept_text, partial(self._store.name_error, key=key), name, description)
        if hp.exec_dialog(dialog) != QDialog.DialogCode.Accepted:
            return None
        return dialog.name, dialog.description

    def _on_save(self) -> None:
        self._attempt(self.save)

    def _on_save_as(self) -> None:
        answer = self._ask_name("Save preset", "Save")
        if answer is not None:
            self._attempt(self.save_as, *answer)

    def _on_rename(self) -> None:
        preset = self.preset
        answer = self._ask_name("Rename preset", "Rename", preset) if preset is not None else None
        if answer is not None and self._attempt(self._store.rename, preset.key, *answer) is not None:
            self._update_view()

    def _on_delete(self) -> None:
        preset = self.preset
        if preset is None or not hp.confirm(
            self, f"Delete the preset '{escape(preset.label)}'? The current values stay as they are.", "Delete preset"
        ):
            return
        self._attempt(self._store.delete, preset.key)
        self.reload()

    def _on_import(self) -> None:
        path = hp.get_filename(self, "Import presets", file_filter=_FILE_FILTER)
        added = self._attempt(self._store.import_file, path) if path else None
        if added is None:
            return
        self.reload()
        names = ", ".join(preset.label for preset in added)
        self._set_description(f"Imported {names}." if added else "The file contains no presets.")

    def _on_export(self) -> None:
        if self.preset is not None:
            self._export(f"{self.preset.key}.json", [self.preset.key])

    def _on_export_all(self) -> None:
        self._export("presets.json", None)

    def _export(self, filename: str, keys: list[str] | None) -> None:
        path = hp.get_save_filename(self, "Export presets", base_filename=filename, file_filter=_FILE_FILTER)
        if path:
            self._attempt(self._store.export_file, path, keys)


def _check_mode(mode: str) -> None:
    if mode not in _MODES:
        raise ValueError(f"Unknown mode {mode!r}. Use 'basic' or 'advanced'.")


def _change_signal(widget: QWidget) -> ty.Any:
    """Return the signal that a widget emits when its value changes, or None when it has none, e.g. a label."""
    if hasattr(widget, "button_group"):  # `QtToggleGroup.evt_changed` misses changes back to an earlier option
        return widget.button_group.buttonToggled
    names = (
        "evt_checked",
        "evt_selection_changed",
        "evt_changed",
        "evt_color_changed",
        "valueChanged",
        "currentTextChanged",
        "toggled",
        "textChanged",
    )
    return next((getattr(widget, name) for name in names if hasattr(widget, name)), None)


def _set_widget_values(widgets: Mapping[str, QWidget], values: Values) -> None:
    """Set widgets one by one with their signals on, so that dependent controls follow.

    A value that does not fit its widget, e.g. from a file edited by hand, is skipped and shows up as a change.
    """
    from qtextra.auto import get_value_from_widget, set_value_to_widget

    for name, value in values.items():
        widget = widgets[name]
        if values_equal(value, get_value_from_widget(widget)):
            continue
        try:
            set_value_to_widget(widget, value)
        except (TypeError, ValueError, OverflowError) as error:
            logger.warning(f"Could not set {name} to {value!r}: {error}")
