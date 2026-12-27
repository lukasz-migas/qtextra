# qtextra API standardisation: review and list of changes

Goal: qtextra widgets should read like Qt (`thing()`, `setThing()`, `isThing()`), without breaking any existing code.
Status: bugs fixed (section 5), all 163 properties converted with a deprecation warning (3.2, 3.4), signals without `evt_` marked (section 8). The method renames are not done yet. Reviewed at v0.4.1-22-g76802ef.

## 1. Summary

- 184 classes need changes, 964 members in total. The full list is in section 6.
- 116 methods already have a camelCase alias, 685 need a new name, 163 are Python properties.
- Every old name can stay. The camelCase name becomes the real implementation and the snake_case name becomes an alias.
- 54 properties are the only real obstacle: `x.state` and `x.state()` cannot both work. They get a getter with a different name, `x.currentState()`.
- 91 methods cannot be renamed mechanically or need a better name. Several would have replaced a Qt method (for example `QtVisibleButton.visible` -> `setVisible()` would hide the button).
- 11 methods also take arguments in a different order than Qt.
- The review found 10 bugs, most of them caused by a qtextra name hiding a Qt name, and the fixes turned up one more (section 5).

## 2. Naming rules

| Today | New name |
|---|---|
| `set_thing(x)`, `add_thing(x)` | `setThing(x)`, `addThing(x)` |
| `get_thing()` | `thing()` (Qt has no `get` prefix) |
| `n_rows`, `n_checked` | `rowCount()`, `checkedCount()` |
| property `is_open`, `active` | `isOpen()`, `isActive()` / `setActive(x)` |
| property `current_index` | `currentIndex()` / `setCurrentIndex(x)` |
| property `state` (*) | `currentState()` / `setState(x)` |
| property `pages` (*) | `pageList()` |
| `insert_widget(widget, index)` | `insertWidget(index, widget)` |
| `get_value(col, row)` | `value(row, column)` |

(*) The old property and the plain Qt getter have the same name, see 3.2.

Not renamed:

- Functions in `qtextra.helpers`. They are module functions, not widget methods.
- Hooks that subclasses implement: `make_panel`, `connect_events`, `make_gui`, `make_pages`, `make_ui`, `run_with_screenshot`, `check_if_need_confirm`, `import_test`, `on_*`. `make_panel` alone is overridden about 240 times downstream.
- Class constants (`HIDE_WHEN_CLOSE`, `ICON_ON`, ...).
- Qt `Property` names (`lineColor`, `lineWidth`, `scrimOpacity`, ...). Stylesheets use them.
- Plain Python classes (`Task`, `TableConfig`, column filters, `TutorialStep`, `ScreenManager`).
- Private classes, and the already camelCase `QImageLabel` radius properties.
- Signals (`evt_*`), see section 8.

## 3. How existing code keeps working

### 3.1 Methods

A plain alias (`set_items = setItems`) is not enough. If a downstream subclass overrides `remove_item` and qtextra calls `removeItem` internally, the override is silently skipped. This affects 90 overrides in 36 downstream classes, mostly `remove_item`, `append_item`, `item_model` and `is_checked`. qtextra already has this bug (section 5, item 9).

Fix: a small mixin keeps both names in sync in every subclass.

```python
class QtListItem(QFrame, QtNamesMixin):
    def isChecked(self) -> bool: ...
    is_checked = renamed_property(isChecked)        # warns, then calls isChecked()

class QtListWidget(QListWidget, ListMixin):         # not done yet, methods come next
    def removeItem(self, ...): ...
    remove_item = removeItem                        # plain alias, no warning
```

`QtNamesMixin` (`qtextra/_compat.py`) checks which of the two names a subclass overrides and points the other one at it. It finds the pairs by itself: a `renamed_property`, or an alias that differs only in style. `tests/test_compat.py` covers overrides by old name, by new name, through `super()`, from a plain mixin, and in stacked subclasses.

Not covered: replacing a method on a single instance (`widget.remove_item = func`) changes only that name. No such use was found in ionglow, image2image or qtextraplot.

### 3.2 Properties

- Every property still works for reading and writing, and warns (3.4). The replacement is a getter and, if the property was writable, a setter.
- **Properties marked (*)**: the property and the plain Qt getter would have the same name, so the getter has a different one.
- `QtToggleButton.toggled` is the one exception. It hid the Qt signal, so it is gone (bug 1). Use `isToggled()` / `setToggled()`.
- `QtLabelledToolbarPushButton.has_right_click` warns, but the same name on `QtImagePushButton` and `QtPushButton` is a plain attribute and does not.
- Making `x.state()` itself work would break every `x.state` read, so it can only happen in a major release. I do not recommend it. A return value that is also callable was considered and rejected: it cannot be done for `bool` and it breaks `is` checks.
- Qt itself uses this style (`QColorDialog.currentColor()`, `QComboBox.currentText()`).

### 3.3 Changed argument order

The old method keeps its order. The new method is a wrapper that calls the old one, so downstream overrides of the old method still run. These methods are left out of the automatic sync. Parameter names of old methods must also stay, because they are used as keywords.

### 3.4 Warnings

Using any of the 163 old properties, for reading or writing, raises a `DeprecationWarning` that names the replacement:

> The property `QtToggleGroup.value` is deprecated and will be removed in a future major release, use `currentValue()` instead.

Python hides this warning in applications, so users see nothing. Pytest shows it, and some of our libraries turn warnings into errors in their test settings. Measured with their own test suites against this branch (Qt related tests only):

| Library | Passed before | Of those, fail or not reached now | Lines using an old property |
|---|---|---|---|
| image2image | 350 | 196 | 33 in 14 files |
| qtextraplot | 359 | 40 | 4 in 2 files |
| napari-imzy | 39 | 6 | 7 in 4 files |
| ionglow | 3241 | 0 | 655 in 149 files |
| napari-plot | 349 | 0 | 0 |

With the warning silenced, all five give exactly the same results as before. The line counts only include code that the tests run, so the real number is higher. ionglow does not fail because its filter names `image2image` instead of `ionglow`.

The old names are replaced in image2image, qtextraplot, napari-imzy, annotine-review, ionglow, autoims, autoims-run and ims-viewer, each on a branch `refactor/qtextra-names`. napari-plot and autoims-core do not use any. Those branches need this version of qtextra as the minimum, so merge and release qtextra first.

Until a branch is merged, this last entry of `filterwarnings` in `pyproject.toml` silences the warning:

```toml
"ignore:The property:DeprecationWarning",
```

With this filter the failing tests of all three pass again, except `test_viewers_do_not_use_deprecated_napari_api` in qtextraplot. It forbids any deprecation warning and only passes on the branch.

autoims and autoims-core turn all warnings into errors too. Without its branch, 31 of the 168 autoims tests that ran fail. autoims-core only calls `qtextra.auto.get_data_for_widgets`, which works as before.

autoims-run and ims-viewer turn all warnings into errors as well. Without its branch, 3 autoims-run tests fail because of `theme_btn.dark`. ims-viewer has no real tests, so its main window was run with the old and the new code instead, with the same result. autoims-run does not list qtextra in `pyproject.toml`, so its minimum version has to be added there.

## 4. Inconsistencies worth knowing about

The same name is a property on one class and a method on another. `if table.is_checked:` on a method is always true and never raises.

| Name | Property on | Method on |
|---|---|---|
| `is_checked` | QtCheckCollapsible, QtDirectoryWidget, QtListItem | QtCheckableTableView, QtDirectoryManager |
| `current_index` | QtShowcaseWidget, QtWelcomeDialog | QtOnboardingDialog, QtSettingsDialog |
| `visible_columns` | DataFrameProxyModel, DataFrameTreeModel | QtDataFrameWidget, QtDataFrameTreeWidget |
| `proxy_model` | QtDataFrameWidget | QtProxySortCheckableTableView |
| `text` | QtOverlayLabel, QtSegmentedButton, QtTagButton, QtAttributeTagButton | QtClickableLabel, QtFloatingProgressBar |
| `value` | QtToggleGroup, QtAttributeTagButton, QtStepProgressBar | QtFloatingProgressBar, QClimLineItem |
| `selected` | ColorCircleButton, QtThemeSwatchCard | QtMultiSelectComboBox |

`QtCheckableTableView` mixes argument orders: `get_value(col, row)` and `set_value(col, row, value)`, but `update_value(row, col, value)`.

The `state` of a toggle button is independent of Qt's `isChecked()`. `QtExpandButton` can report `state == True` and `isChecked() == False`. This is why the new getter is `currentState()` and not `isChecked()`.

## 5. Bugs

All fixed, each with a test that fails on the old code.

| # | Problem | Fix | Risk for existing code |
|---|---|---|---|
| 1 | `QtToggleButton.toggled` (property) hides the Qt signal. On PyQt6 `btn.toggled.connect(...)` and `set_toggle_qta(...)` raise | Remove the property, use `state` / `isToggled()` | Code reading `btn.toggled` as a bool. None found downstream |
| 2 | `PixmapLabel.setPixmap(pixmap)` raises `TypeError`, only `set_pixmap` works | Store the pixmap in `setPixmap`, and let `resizeEvent` call the Qt version so the original is not replaced by a scaled copy | None |
| 3 | `QtQtaToggleGroup.value = "x"` selects nothing (the setter compares button text, the getter reads the icon name) | Compare `icon_text` | None |
| 4 | `sortByColumn(column, order)` raises on `QtCheckableTableView` and `QtArrayTableView`: the override dropped `order`. image2image already works around it | Accept an optional `order` | None |
| 5 | `ImageViewer.scene()` raises: `scene` is an attribute | Use a `QGraphicsScene` subclass whose `__call__` returns itself, so `viewer.scene` and `viewer.scene()` both work (tested on both bindings) | None. ionglow uses `viewer.scene.addItem(...)`, so do not simply remove the attribute |
| 6 | `.parent()` raises on `DataTableView`, `CornerView`, `HeaderView`: `parent` is an attribute | Rename the attribute to `_parent` | Code reading `view.parent.x`. None found downstream |
| 7 | `QtPillActionButton.icon()` raises: `icon` is a string property | Added `iconName()` / `setIconName()`. `icon()` itself still raises until the old property is removed | None |
| 8 | `QtActiveOverlay.minimumHeight()` returns a `QSize`, not an `int` | Return the height | None |
| 9 | Existing aliases go stale in subclasses: `QtPriorityButton.onClick` and `QtThemeGalleryButton.setAndShowMenu` call the base version | The sync mixin (3.1) | None |
| 10 | `import qtextra.widgets.qt_stacked_widget` always fails (`pyqtSignal` does not exist in qtpy). On PySide6 the end of the animation raised as well | Use `Signal`, and disconnect only our own slot | None |
| 11 | `QtHorizontalDirectionButton.left` calls itself until Python raises `RecursionError` | Return `not isRight()` | None |

## 6. List of changes per widget

- "Rename" = same words, Qt spelling. The old name stays as an alias.
- "Method" = hand-picked name, because the plain rename clashes with Qt or is unclear.
- "Property (*)" = deprecated, and the getter has a name that differs from the property (3.2).
- "Property" = deprecated, use the Qt-style methods.

### widgets/_qt_table_models.py

**BaseTabularTableModel**

- Rename: `set_shape` -> `setShape`, `set_formatting` -> `setFormatting`, `reset_model` -> `resetModel`

### widgets/_qta_mixin.py

**QtaMixin**

- Rename: `get_icon_size_for_name` -> `iconSizeForName`
- Already has the Qt name, make it the main one: `setQta`, `setDefaultSize`, `setQtaSizePreset`, `setQtaSize`, `setXXSmall`, `setXSmall`, `setSmall`, `setNormal`, `setAverage`, `setMedium`, `setLarge`, `setXLarge`, `setXXLarge`, `setXXXLarge`

### widgets/qt_action.py

**QtQtaAction**

- Rename: `set_qta` -> `setQta`

### widgets/qt_animation.py

**QtAnimationBase**

- Rename: `set_writer` -> `setWriter`, `set_writer_extras` -> `setWriterExtras`, `close_writer` -> `closeWriter`, `set_fps` -> `setFps`, `set_loop_mode` -> `setLoopMode`
- Property (*) `writer` (read-only) -> `currentWriter()`
- Property `writer_max_iter` (read/write) -> `writerMaxIter()` and `setWriterMaxIter(...)`

### widgets/qt_attribute_editor.py

**SampleAttributeTableModel**

- Rename: `key_at` -> `keyAt`, `column_of` -> `columnOf`, `attribute_keys` -> `attributeKeys`, `title_of` -> `titleOf`

**SampleAttributeHeader**

- Rename: `tooltip_for` -> `toolTipFor`

**SampleAttributePalette**

- Rename: `set_key` -> `setKey`, `set_selection_count` -> `setSelectionCount`

**SampleAttributeImportDialog**

- Rename: `selected_columns` -> `selectedColumns`

**QtSampleAttributeEditor**

- Rename: `set_data` -> `setData`, `add_samples` -> `addSamples`, `remove_samples` -> `removeSamples`, `is_dirty` -> `isDirty`, `mark_saved` -> `markSaved`, `set_failed` -> `setFailed`, `cancel_save` -> `cancelSave`, `reload_sample` -> `reloadSample`, `reload_samples` -> `reloadSamples`, `set_colors` -> `setColors`, `current_attribute` -> `currentAttribute`, `set_current_attribute` -> `setCurrentAttribute`, `add_attribute` -> `addAttribute`, `rename_attribute` -> `renameAttribute`, `merge_attributes` -> `mergeAttributes`, `delete_attribute` -> `deleteAttribute`, `rename_value` -> `renameValue`, `selected_samples` -> `selectedSamples`, `apply_to_selection` -> `applyToSelection`, `copy_selection` -> `copySelection`, `export_table` -> `exportTable`, `plan_import` -> `planImport`, `apply_import` -> `applyImport`, `add_toolbar_widget` -> `addToolbarWidget`, `add_header_action` -> `addHeaderAction`, `sort_by` -> `sortBy`, `set_filter` -> `setFilter`

### widgets/qt_button.py

**QtPushButton**

- Rename: `connect_to_right_click` -> `connectToRightClick`

**QtActivePushButton**

- Property `active` (read/write) -> `isActive()` and `setActive(...)`

### widgets/qt_button_attribute.py

**QtAttributeTagButton**

- Already has the Qt name, make it the main one: `setItem`
- Property (*) `key` (read-only) -> `itemKey()`
- Property (*) `value` (read-only) -> `itemValue()`
- Property (*) `text` (read-only) -> `itemText()`

**QtAttributeTagManager**

- Rename: `get_value` -> `value`
- Already has the Qt name, make it the main one: `exportDict`, `setItems`, `setKeyOptions`, `addItem`, `addItems`, `removeItem`, `clearItems`, `hasItem`, `editItem`

### widgets/qt_button_clipboard.py

**QtCopyToClipboardButton**

- Rename: `text_to_copy` -> `textToCopy`
- Already has the Qt name, make it the main one: `copyToClipboard`

### widgets/qt_button_color.py

**QtColorButton**

- Property (*) `color` (read-only) -> `currentColor()`

**QtColorSwatch**

- Already has the Qt name, make it the main one: `setColor`
- Property (*) `color` (read-only) -> `currentColor()`
- Property `hex_color` (read-only, also available as `hexColor`) -> `currentHexColor()`
- Property `hex_color_no_alpha` (read-only) -> `hexColorNoAlpha()`

**ColorCircleButton**

- Rename: `set_color` -> `setColor`, `set_selected` -> `setSelected`
- Property (*) `color` (read-only) -> `currentColor()`
- Property `selected` (read-only) -> `isSelected()`

### widgets/qt_button_icon.py

**QtImagePushButton**

- Already has the Qt name, make it the main one: `setCount`, `setBadge`, `clearBadge`, `setTransparent`, `setToggleQta`, `connectToRightClick`

**QtTogglePushButton**

- Already has the Qt name, make it the main one: `setState`, `autoConnect`, `toggleState`
- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`

**QtAnimationPlayButton**

- Property `playing` (read/write) -> `isPlaying()` and `setPlaying(...)`

**QtPauseButton**

- Property `paused` (read/write) -> `isPaused()` and `setPaused(...)`

**QtLockButton**

- Property `locked` (read/write) -> `isLocked()` and `setLocked(...)`

**QtThemeButton**

- Property `dark` (read/write) -> `isDark()` and `setDark(...)`

**QtAndOrButton**

- Property `dark` (read/write) -> `isDark()` and `setDark(...)`

**QtExpandButton**

- Property `expanded` (read/write) -> `isExpanded()` and `setExpanded(...)`

**QtUnfoldButton**

- Property `expanded` (read/write) -> `isExpanded()` and `setExpanded(...)`

**QtToggleButton**

- Property `toggled` (read/write) -> `isToggled()` and `setToggled(...)`

**QtVerticalDirectionButton**

- Property `up` (read/write) -> `isUp()` and `setUp(...)`
- Property `down` (read-only) -> (use not isUp()): plain rename would clash with `isDown()` / `setDown()`

**QtHorizontalDirectionButton**

- Property `right` (read/write) -> `isRight()` and `setRight(...)`
- Property `left` (read-only) -> (use not isRight())

**QtVisibleButton**

- Property (*) `visible` (read/write) -> `currentState()` and `setState(...)`: `setVisible()` hides the widget
- Property (*) `hidden` (read-only) -> (use not currentState())

**QtHiddenButton**

- Property (*) `hidden` (read/write) -> `currentState()` and `setState(...)`: `setHidden()` hides the widget
- Property (*) `visible` (read-only) -> (use not currentState())

**QtPinButton**

- Property `pin` (read/write) -> `isPinned()` and `setPinned(...)`

**QtFullscreenButton**

- Property (*) `fullscreen` (read/write) -> `currentState()` and `setState(...)`: differs from `isFullScreen()` only by case

**QtMinimizeButton**

- Property (*) `minimized` (read/write) -> `currentState()` and `setState(...)`: plain rename would clash with `isMinimized()`

**QtMultiStatePushButton**

- Rename: `get_default_state` -> `defaultState`, `get_state_to_icon` -> `stateToIcon`, `get_state_to_option` -> `stateToOption`
- Already has the Qt name, make it the main one: `setState`, `setAutoShowMenuOnHover`, `setAndShowMenu`
- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`

**QtPriorityButton**

- Property (*) `priority` (read/write) -> `currentPriority()` and `setPriority(...)`

**QtMultiThemeButton**

- Rename: `get_default_state` -> `defaultState`, `get_state_to_option` -> `stateToOption`, `get_state_to_icon` -> `stateToIcon`, `auto_connect` -> `autoConnect`

**QtThemeGalleryButton**

- Rename: `set_and_show_menu` -> `setAndShowMenu`

**QtToolbarPushButton**

- Already has the Qt name, make it the main one: `setIndicator`, `startPulse`, `stopPulse`
- Property `indicator_color` (read-only) -> `indicatorColor()`
- Property `edge_color` (read-only) -> `edgeColor()`

**QtLabelledToolbarPushButton**

- Rename: `set_qta` -> `setQta`, `set_qta_size` -> `setQtaSize`, `set_indicator` -> `setIndicator`, `start_pulse` -> `startPulse`, `stop_pulse` -> `stopPulse`, `connect_to_right_click` -> `connectToRightClick`
- Already has the Qt name, make it the main one: `setLabel`, `setDefaultSize`, `setQtaSizePreset`
- Property `has_right_click` (read-only) -> `hasRightClick()`
- Property `label_hidden` (read/write) -> `isLabelHidden()` and `setLabelHidden(...)`
- Property `elide` (read/write) -> `isElideEnabled()` and `setElideEnabled(...)`

### widgets/qt_button_progress.py

**QtActiveProgressBarButton**

- Property `active` (read/write) -> `isActive()` and `setActive(...)`
- Property (*) `step` (read/write) -> `value()` and `setValue(...)`

### widgets/qt_button_segmented.py

**QtSegmentedButton**

- Rename: `set_flat` -> `setFlat`
- Method `add_action()` -> `addSegment()`: plain rename would clash with `QWidget.addAction`
- Property (*) `text` (read-only) -> `currentText()`

### widgets/qt_button_tag.py

**QtPillActionButton**

- Property (*) `icon` (read/write) -> `iconName()` and `setIconName(...)`: plain rename would clash with `icon()` / `setIcon(QIcon)`
- Property (*) `mode` (read/write) -> `currentMode()` and `setMode(...)`

**QtTagButton**

- Property (*) `text` (read/write) -> `tagText()` and `setTagText(...)`
- Property `active` (read/write) -> `isActive()` and `setActive(...)`

**QtTagManager**

- Rename: `add_filter` -> `addFilter`
- Already has the Qt name, make it the main one: `addTag`, `addTags`, `removeTag`, `removeTags`, `updateLabel`, `addButton`, `addPlus`, `addClear`, `clearSelection`
- Property `selected_ids` (read-only) -> `selectedIds()`
- Property `selected_options` (read-only) -> `selectedOptions()`

### widgets/qt_button_tool.py

**QtToolButton**

- Method `set_menu()` -> `setPopupMenu()`: plain rename would clash with `setMenu` (called internally)
- Method `set_icon()` -> `setStatusIcon()`: plain rename would clash with `setIcon` (called internally)
- Method `set_size()` -> `setButtonSize()`

### widgets/qt_collapsible.py

**QtCheckCollapsible**

- Already has the Qt name, make it the main one: `setCheckboxVisible`, `setIconVisible`, `setWarningVisible`
- Property `is_checked` (read-only) -> `isChecked()`

### widgets/qt_combobox_check.py

**QtCheckableComboBox**

- Already has the Qt name, make it the main one: `checkedTexts`, `checkedData`, `setCheckedTexts`
- Method `get_checked()` -> `checkedIndexes()`

### widgets/qt_combobox_color.py

**QtColorSwatchComboBox**

- Rename: `add_swatch` -> `addSwatch`, `add_swatches` -> `addSwatches`, `current_color` -> `currentColor`

### widgets/qt_combobox_multi.py

**QtMultiSelectComboBox**

- Rename: `set_items` -> `setItems`, `set_selected` -> `setSelected`
- `addItems` already exists but replaces the items instead of appending. Keep as is for now, document it

### widgets/qt_combobox_search.py

**QtSearchComboBox**

- Rename: `set_items` -> `setItems`, `current_text` -> `currentText`, `set_current_text` -> `setCurrentText`
- `addItems` already exists but replaces the items instead of appending. Keep as is for now, document it

**QtSearchableComboBox**

- Rename: `set_data` -> `setData`

### widgets/qt_combobox_theme.py

**QtThemeComboBox**

- Rename: `set_theme_name` -> `setThemeName`
- Property `theme_name` (read-only) -> `themeName()`

### widgets/qt_command_palette.py

**QtCommandPalette** (via `_CommandRegistration`)

- Rename: `add_command` -> `addCommand`, `set_context_provider` -> `setContextProvider`, `remove_command` -> `removeCommand`
- Method `add_action()` -> `addCommandAction()`: plain rename would clash with `QWidget.addAction` on QtCommandPalette

### widgets/qt_countdown.py

**QtCircularCountdownWidget**

- Rename: `set_duration` -> `setDuration`
- Property `remaining_ms` (read-only) -> `remainingMs()`

**QtCountdownWidget**

- Property (*) `message` (read/write) -> `currentMessage()` and `setMessage(...)`
- Property `label_visible` (read/write) -> `isLabelVisible()` and `setLabelVisible(...)`
- Property `remaining_seconds` (read-only) -> `remainingSeconds()`

### widgets/qt_dependency_graph.py

**QtDependencyGraph**

- Rename: `get_nodes` -> `nodes`, `set_nodes` -> `setNodes`, `get_nodes_movable` -> `nodesMovable`, `set_nodes_movable` -> `setNodesMovable`, `get_grid_visible` -> `gridVisible`, `set_grid_visible` -> `setGridVisible`, `get_snap_to_grid` -> `snapToGrid`, `set_snap_to_grid` -> `setSnapToGrid`, `get_grid_spacing` -> `gridSpacing`, `set_grid_spacing` -> `setGridSpacing`, `get_minimum_group_size` -> `minimumGroupSize`, `set_minimum_group_size` -> `setMinimumGroupSize`, `get_node_positions` -> `nodePositions`, `set_node_position` -> `setNodePosition`, `set_node_positions` -> `setNodePositions`, `reset_layout` -> `resetLayout`, `set_node_icon` -> `setNodeIcon`, `set_orientation` -> `setOrientation`, `get_state_colors` -> `stateColors`, `set_state_colors` -> `setStateColors`, `set_node_state` -> `setNodeState`, `selected_node_id` -> `selectedNodeId`, `select_node` -> `selectNode`, `center_on_node` -> `centerOnNode`, `set_group_collapsed` -> `setGroupCollapsed`, `is_group_collapsed` -> `isGroupCollapsed`, `get_group_nodes` -> `groupNodes`, `fit_to_view` -> `fitToView`, `zoom_factor` -> `zoomFactor`, `set_zoom_factor` -> `setZoomFactor`, `zoom_in` -> `zoomIn`, `zoom_out` -> `zoomOut`, `reset_zoom` -> `resetZoom`
- Method `get_orientation()` -> `currentOrientation()`

### widgets/qt_dialog.py

**DialogMixin**

- Rename: `show_on_mouse` -> `showOnMouse`, `show_right_of_mouse` -> `showRightOfMouse`, `show_left_of_mouse` -> `showLeftOfMouse`, `show_above_mouse` -> `showAboveMouse`, `show_below_mouse` -> `showBelowMouse`, `show_in_center_of_screen` -> `showInCenterOfScreen`, `show_in_center_of_widget` -> `showInCenterOfWidget`, `show_above_widget` -> `showAboveWidget`, `show_below_widget` -> `showBelowWidget`, `show_right_of_widget` -> `showRightOfWidget`, `show_left_of_widget` -> `showLeftOfWidget`, `move_to` -> `moveTo`, `move_to_widget` -> `moveToWidget`

**ScreenshotMixin**

- Rename: `to_screenshot` -> `toScreenshot`

**QtDialog**

- Rename: `is_valid_` -> `isValid`, `close_with_confirm` -> `closeWithConfirm`

**QtFramelessPopup**

- Rename: `toggle_persist` -> `togglePersist`, `toggle_popup` -> `togglePopup`, `disable_while_open` -> `disableWhileOpen`

**QtCollapsibleFramelessTool**

- Rename: `toggle_expansion` -> `toggleExpansion`, `move_to_top_right` -> `moveToTopRight`, `move_to_bottom_right` -> `moveToBottomRight`
- Property `is_expanded` (read-only) -> `isExpanded()`

**SubWindowBase**

- Rename: `move_to` -> `moveTo`, `move_to_top_right` -> `moveToTopRight`, `move_to_bottom_right` -> `moveToBottomRight`, `move_to_top_left` -> `moveToTopLeft`, `move_to_bottom_left` -> `moveToBottomLeft`, `slide_in` -> `slideIn`, `fade_in` -> `fadeIn`, `fade_out` -> `fadeOut`, `close_with_fade` -> `closeWithFade`

### widgets/qt_dict_tag_editor.py

**QtDictTagEditor**

- Rename: `get_value` -> `value`
- Already has the Qt name, make it the main one: `exportDict`, `setItems`, `addItem`, `addItems`, `addCurrentItem`, `removeItem`, `removeSelectedItem`, `clearItems`, `confirmClearItems`, `hasItem`

### widgets/qt_dict_tag_viewer.py

**QtDictTagViewer**

- Rename: `get_value` -> `value`
- Already has the Qt name, make it the main one: `exportDict`, `setItems`, `clearItems`, `hasItem`

### widgets/qt_dock_widget.py

**QtDockedWidget**

- Property `is_vertical` (read-only) -> `isVertical()`

### widgets/qt_filter_edit.py

**QtFilterEdit**

- Rename: `get_filters` -> `filters`
- Already has the Qt name, make it the main one: `addFilter`, `emitCurrentFilters`
- Property (*) `mode` (read-only) -> `currentMode()`

### widgets/qt_histogram.py

**QHistogramView**

- Rename: `set_clim` -> `setClim`, `set_minmax` -> `setMinmax`, `set_histogram_from_array` -> `setHistogramFromArray`, `set_view_range` -> `setViewRange`

**QHistogramItem**

- Rename: `with_brush` -> `withBrush`, `set_histogram_from_array` -> `setHistogramFromArray`

### widgets/qt_label_elide.py

**QtElidingLabel**

- Rename: `full_text` -> `fullText`

### widgets/qt_label_icon.py

**QtActiveIcon**

- Already has the Qt name, make it the main one: `setActive`
- Property `active` (read/write) -> `isActive()` and `setActive(...)`

**QtPulsingAttentionLabel**

- Rename: `start_pulsing` -> `startPulsing`, `stop_pulsing` -> `stopPulsing`

**QtQtaNotificationLabel**

- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`

**QtSeverityLabel**

- Property (*) `severity` (read/write) -> `currentSeverity()` and `setSeverity(...)`

**QtStateLabel**

- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`

**QtWorkerLabel**

- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`

**QtValidLabel**

- Property `state` (read/write) -> `isValid()` and `setValid(...)`

### widgets/qt_label_image.py

**QPixmapLabel**

- Rename: `update_margins` -> `updateMargins`

**ImageViewer**

- Rename: `set_image` -> `setImage`, `reset_zoom` -> `resetZoom`

**PixmapLabel**

- Rename: `set_image` -> `setImage`, `set_pixmap` -> `setPixmap`

### widgets/qt_label_read_more.py

**QReadMoreLessLabel**

- Rename: `state_toggle` -> `stateToggle`

### widgets/qt_label_scroll.py

**QtScrollableLabel**

- Rename: `set_image` -> `setImage`

### widgets/qt_layout_flow.py

**QtFlowLayout**

- Method `get_widget()` -> `widgetAt()`

### widgets/qt_layout_scroll.py

**QtScrollableLayoutWidget**

- Rename: `minimum_height_for_widgets` -> `minimumHeightForWidgets`, `minimum_width_for_widgets` -> `minimumWidthForWidgets`
- Method `get_widget()` -> `widgetAt()`
- Method `set_min_height()` -> `setContentMinimumHeight()`

**QtScrollableHLayoutWidget**

- Method `set_min_height()` -> `setContentMinimumHeight()`

### widgets/qt_list_select.py

**QtSelectionList**

- Rename: `add_item` -> `addItem`, `add_items` -> `addItems`, `remove_item` -> `removeItem`
- Method `get_checked()` -> `checkedTexts()`
- Method `get_unchecked()` -> `uncheckedTexts()`
- Method `set_checked()` -> `setCheckedTexts()`

### widgets/qt_list_widget.py

**QtListItem**

- Rename: `set_state` -> `setState`
- Property `item_model` (read/write) -> `itemModel()` and `setItemModel(...)`
- Property `is_checked` (read-only) -> `isChecked()`
- Property (*) `name` (read-only) -> `itemName()`
- Property `hash_id` (read-only) -> `hashId()`
- Property `mode` (read/write) -> `isActive()` and `setActive(...)`

**ListMixin**

- Rename: `refresh_list` -> `refreshList`, `set_filter_text` -> `setFilterText`, `apply_filter` -> `applyFilter`, `filter_items` -> `filterItems`, `filter_by_text` -> `filterByText`, `all_widget_iter` -> `allWidgetIter`, `get_index_for_hash_id` -> `indexForHashId`
- Property `n_rows` (read-only) -> `rowCount()`
- Method `get_all_checked()` -> `checkedRows()`
- Method `get_all_unchecked()` -> `uncheckedRows()`

**QtListWidget**

- Rename: `widget_iter` -> `widgetIter`, `item_iter` -> `itemIter`, `item_model_widget_iter` -> `itemModelWidgetIter`, `model_iter` -> `modelIter`, `all_widget_iter` -> `allWidgetIter`, `all_item_iter` -> `allItemIter`, `all_item_model_widget_iter` -> `allItemModelWidgetIter`, `all_model_iter` -> `allModelIter`, `get_hash_ids` -> `hashIds`, `get_item_widget_for_index` -> `itemWidgetForIndex`, `get_item_model_for_index` -> `itemModelForIndex`, `get_widget_for_hash_id` -> `widgetForHashId`, `get_item_for_item_model` -> `itemForItemModel`, `get_widget_for_item_model` -> `widgetForItemModel`, `get_hash_id_for_index` -> `hashIdForIndex`, `remove_item` -> `removeItem`, `remove_by_index` -> `removeByIndex`, `remove_by_item_model` -> `removeByItemModel`, `move_item` -> `moveItem`, `select_by_index` -> `selectByIndex`, `select_by_item_model` -> `selectByItemModel`, `select_by_item` -> `selectByItem`, `reset_data` -> `resetData`, `filter_items` -> `filterItems`, `disable_updates` -> `disableUpdates`
- Method `get_attr()` -> `attributeValues()`
- Method `append_item()` -> `appendItemModel()`
- Method `insert_item()` -> `insertItemModel()`: plain rename would clash with `insertItem(row, item)`; argument order: now (index, item_model)

**QtListScrollWidget**

- Rename: `widget_iter` -> `widgetIter`, `model_iter` -> `modelIter`, `all_widget_iter` -> `allWidgetIter`, `all_model_iter` -> `allModelIter`, `get_widget_for_item_model` -> `widgetForItemModel`, `remove_item` -> `removeItem`, `remove_by_item_model` -> `removeByItemModel`, `get_item_widget_for_index` -> `itemWidgetForIndex`, `get_widget_for_hash_id` -> `widgetForHashId`, `get_item_for_index` -> `itemForIndex`, `get_widget_for_index` -> `widgetForIndex`, `filter_items` -> `filterItems`, `reset_data` -> `resetData`
- Property `n_visible` (read-only) -> `visibleCount()`
- Method `append_item()` -> `appendItemModel()`

### widgets/qt_message.py

**MessageWidget**

- Property (*) `message` (read/write) -> `currentMessage()` and `setMessage(...)`

### widgets/qt_multi_dict_summary.py

**QtMultiDictSummaryWidget**

- Rename: `build_summary` -> `buildSummary`
- Already has the Qt name, make it the main one: `summaryData`, `setItems`, `clearItems`

### widgets/qt_multi_dict_tag_editor.py

**QtMultiDictTagEditor**

- Rename: `sample_names` -> `sampleNames`, `current_value_type` -> `currentValueType`, `get_value` -> `value`, `current_target_sample` -> `currentTargetSample`, `current_target_samples` -> `currentTargetSamples`, `select_all_samples` -> `selectAllSamples`
- Already has the Qt name, make it the main one: `setCurrentValueType`, `setSamples`, `exportDicts`, `setItems`, `addKey`, `setValue`, `addCurrentKey`, `applyCurrentValue`, `removeKey`, `removeSelectedKey`, `clearItems`, `confirmClearItems`, `setTargetSamples`

### widgets/qt_multi_dict_tag_viewer.py

**QtMultiDictTagViewer**

- Rename: `sample_names` -> `sampleNames`, `get_value` -> `value`
- Already has the Qt name, make it the main one: `exportDicts`, `setSamples`, `setItems`, `clearItems`

### widgets/qt_notification.py

**QtNotification**

- Rename: `set_notification` -> `setNotification`, `slide_in` -> `slideIn`, `timer_start` -> `timerStart`, `timer_stop` -> `timerStop`, `auto_expand` -> `autoExpand`, `toggle_expansion` -> `toggleExpansion`, `close_with_fade` -> `closeWithFade`, `setup_buttons` -> `setupButtons`, `from_notification` -> `fromNotification`, `show_notification` -> `showNotification`
- Property `is_expanded` (read-only) -> `isExpanded()`

### widgets/qt_notification_badge.py

**QtNotificationBadge**

- Rename: `set_state` -> `setState`, `set_mode` -> `setMode`, `set_badge_size` -> `setBadgeSize`, `set_count` -> `setCount`, `set_visible_when_zero` -> `setVisibleWhenZero`, `set_auto_clear_on_click` -> `setAutoClearOnClick`, `attach_to` -> `attachTo`
- Property (*) `state` (read-only) -> `currentState()`
- Property (*) `mode` (read-only) -> `currentMode()`
- Property `badge_size` (read-only) -> `badgeSize()`
- Property (*) `count` (read-only) -> `currentCount()`

### widgets/qt_overlay.py

**QtOverlay**

- Rename: `set_widget` -> `setWidget`, `attach_to` -> `attachTo`

**QtOverlayLabel**

- Rename: `set_text` -> `setText`
- Property (*) `text` (read-only) -> `currentText()`

**QtMessageWidget**

- Rename: `set_buttons` -> `setButtons`
- Property `is_dismissed` (read-only) -> `isDismissed()`

**QtOverlayMessage**

- Property `is_dismissed` (read-only) -> `isDismissed()`
- Property `is_displayed` (read-only) -> `isDisplayed()`

### widgets/qt_polygon.py

**QPolygonView**

- Rename: `shape_count` -> `shapeCount`, `set_face_color` -> `setFaceColor`, `set_edge_color` -> `setEdgeColor`, `set_face_colors` -> `setFaceColors`, `set_edge_colors` -> `setEdgeColors`, `set_edge_width` -> `setEdgeWidth`, `fit_to_view` -> `fitToView`
- Method `set_shape()` -> `setPolygonShape()`: plain rename would clash with `QFrame.setShape`
- Method `set_shapes()` -> `setPolygonShapes()`

### widgets/qt_popout.py

**PopoutViewBase**

- Rename: `background_color` -> `backgroundColor`, `border_color` -> `borderColor`

**QtPopout**

- Rename: `fade_out` -> `fadeOut`

### widgets/qt_progress_bar.py

**QtLineProgressBar**

- Rename: `update_value` -> `updateValue`
- Property (*) `alpha` (read/write) -> `currentAlpha()` and `setAlpha(...)`

### widgets/qt_progress_bar_floating.py

**QtFloatingProgressBar**

- Rename: `attach_to` -> `attachTo`, `set_text` -> `setText`, `set_range` -> `setRange`, `set_value` -> `setValue`, `set_busy` -> `setBusy`, `is_busy` -> `isBusy`
- Property `progress_bar` (read-only) -> `progressBar()`
- Property `text_label` (read-only) -> `textLabel()`

### widgets/qt_progress_report.py

**QtProgressReport**

- Rename: `set_steps` -> `setSteps`, `set_step_status` -> `setStepStatus`, `set_active_step` -> `setActiveStep`, `current_step_index` -> `currentStepIndex`
- Method `get_steps()` -> `stepList()`

### widgets/qt_progress_step.py

**QtStepProgressBar**

- Rename: `set_labels` -> `setLabels`, `set_value` -> `setValue`
- Method `get_labels()` -> `labelList()`
- Method `get_value()` -> `currentValue()`

### widgets/qt_pulse.py

**QtIndicator**

- Rename: `start_pulse` -> `startPulse`, `stop_pulse` -> `stopPulse`, `temporary_pulse` -> `temporaryPulse`
- Property (*) `state` (read/write) -> `currentState()` and `setState(...)`
- Property `active` (read/write) -> `isActive()` and `setActive(...)`

### widgets/qt_select_multi.py

**SelectionWidget**

- Rename: `set_options` -> `setOptions`
- Property `selected_options` (read-only) -> `selectedOptions()`

**QtMultiSelect**

- Rename: `from_schema` -> `fromSchema`, `clear_current` -> `clearCurrent`, `toggle_clear_action` -> `toggleClearAction`, `set_options` -> `setOptions`, `set_selected_options` -> `setSelectedOptions`, `set_selected_options_temp` -> `setSelectedOptionsTemp`
- Method `get_checked()` -> `checkedOptions()`

**IconSelectionWidget**

- Rename: `set_options` -> `setOptions`
- Property `selected_options` (read-only) -> `selectedOptions()`

**QtMultiIconSelect**

- Rename: `from_schema` -> `fromSchema`, `set_options` -> `setOptions`, `set_selected_options` -> `setSelectedOptions`, `set_selected_options_temp` -> `setSelectedOptionsTemp`, `clear_current` -> `clearCurrent`, `toggle_clear_action` -> `toggleClearAction`
- Method `get_checked()` -> `checkedOptions()`

### widgets/qt_showcase.py

**QtShowcaseWidget**

- Rename: `set_pages` -> `setPages`, `set_current_index` -> `setCurrentIndex`, `next_page` -> `nextPage`, `previous_page` -> `previousPage`
- Property (*) `pages` (read-only) -> `pageList()`
- Property `current_index` (read-only) -> `currentIndex()`
- Property `interval_ms` (read-only) -> `intervalMs()`

### widgets/qt_side_overlay.py

**QtSideOverlay**

- Rename: `set_blocks` -> `setBlocks`, `set_scrim_opacity` -> `setScrimOpacity`
- Method `get_scrim_opacity()` -> `currentScrimOpacity()`

### widgets/qt_splitter.py

**QtTextSplitterHandle**

- Rename: `set_line_color` -> `setLineColor`, `set_line_width` -> `setLineWidth`
- Method `get_line_color()` -> `currentLineColor()`
- Method `get_line_width()` -> `currentLineWidth()`

### widgets/qt_status.py

**QtStatusbarIconWidget**

- Rename: `update_tooltip` -> `updateToolTip`
- Method `get_tooltip()` -> `toolTipText()`: plain rename would clash with `toolTip()`

**QtStatusbarWidget**

- Rename: `set_value` -> `setValue`, `update_tooltip` -> `updateToolTip`

**QtStatusbarTimerBase**

- Rename: `is_supported` -> `isSupported`, `update_status` -> `updateStatus`, `set_interval` -> `setInterval`
- Method `get_value()` -> `currentValue()`

**QtStatusbarMemory**

- Method `get_value()` -> `currentValue()`
- Method `get_tooltip()` -> `toolTipText()`

**QtStatusbarProcessMemory**

- Method `get_value()` -> `currentValue()`
- Method `get_tooltip()` -> `toolTipText()`

**QtStatusbarCPU**

- Method `get_value()` -> `currentValue()`
- Method `get_tooltip()` -> `toolTipText()`

**QtStatusbarProcessCPU**

- Method `get_value()` -> `currentValue()`
- Method `get_tooltip()` -> `toolTipText()`

### widgets/qt_svg.py

**QtColoredSVGIcon**

- Rename: `from_resources` -> `fromResources`

### widgets/qt_system_summary.py

**QtSystemSummaryWidget**

- Rename: `update_all` -> `updateAll`, `update_cpu` -> `updateCpu`, `update_mem` -> `updateMem`, `update_gpu` -> `updateGpu`

### widgets/qt_table_colors.py

**ColumnColorModelMixin**

- Rename: `can_color_column` -> `canColorColumn`, `is_numeric_column` -> `isNumericColumn`, `is_column_colored` -> `isColumnColored`, `set_column_color` -> `setColumnColor`, `set_numeric_colormap` -> `setNumericColormap`, `set_categorical_colormap` -> `setCategoricalColormap`, `color_table` -> `colorTable`, `clear_column_colors` -> `clearColumnColors`, `clear_all_colors` -> `clearAllColors`, `invalidate_column_colors` -> `invalidateColumnColors`

**TableHeaderMenuMixin**

- Rename: `color_model` -> `colorModel`

### widgets/qt_table_view_array.py

**QtArrayTableModel**

- Rename: `set_formatting` -> `setFormatting`, `set_colormap` -> `setColormap`, `reset_data` -> `resetData`
- Method `set_data()` -> `setArray()`: plain rename would clash with `setData(index, value, role)`

**QtArrayTableView**

- Rename: `set_data` -> `setData`, `set_formatting` -> `setFormatting`, `set_colormap` -> `setColormap`, `reset_data` -> `resetData`

### widgets/qt_table_view_check.py

**FilterProxyModelBase**

- Rename: `find_visible_rows` -> `findVisibleRows`
- Property `multi_filter_mode` (read/write) -> `multiFilterMode()` and `setMultiFilterMode(...)`

**MultiColumnMultiValueProxyModel**

- Rename: `column_compare_func` -> `columnCompareFunc`

**QtCheckableItemModel**

- Rename: `can_color_column` -> `canColorColumn`, `update_value` -> `updateValue`, `update_values` -> `updateValues`, `update_row` -> `updateRow`, `update_column` -> `updateColumn`, `toggle_all_rows` -> `toggleAllRows`, `check_all_rows` -> `checkAllRows`, `uncheck_all_rows` -> `uncheckAllRows`, `get_initial_index` -> `initialIndex`, `get_initial_indices` -> `initialIndexes`, `get_sort_index` -> `sortIndex`, `get_sort_indices` -> `sortIndexes`, `add_data` -> `addData`, `reset_data` -> `resetData`
- Property `n_checked` (read-only) -> `checkedCount()`
- Property `n_unchecked` (read-only) -> `uncheckedCount()`
- Method `get_all_checked()` -> `checkedRows()`
- Method `get_all_unchecked()` -> `uncheckedRows()`
- Method `get_data()` -> `tableData()`: plain rename would clash with `data(index, role)`
- Method `get_row_id()` -> `findRow()`
- Method `get_row_id_for_values()` -> `findRowForValues()`
- Method `data_changed()` -> `emitDataChanged()`: plain rename would clash with `dataChanged` signal

**QtCheckableTableView**

- Rename: `activate_word_wrap` -> `activateWordWrap`, `resize_wrapped_rows` -> `resizeWrappedRows`, `column_count` -> `columnCount`, `row_count` -> `rowCount`, `is_proxy` -> `isProxy`, `proxy_or_model` -> `proxyOrModel`, `set_column_resize_mode` -> `setColumnResizeMode`, `init_from_config` -> `initFromConfig`, `setup_model_from_config` -> `setupModelFromConfig`, `setup_model` -> `setupModel`, `reset_data` -> `resetData`, `add_row` -> `addRow`, `append_data` -> `appendData`, `add_data` -> `addData`, `toggle_all_rows` -> `toggleAllRows`, `check_all_rows` -> `checkAllRows`, `uncheck_all_rows` -> `uncheckAllRows`, `get_initial_index` -> `initialIndex`, `get_row_data` -> `rowData`, `update_value` -> `updateValue`, `remove_row` -> `removeRow`, `remove_rows` -> `removeRows`, `update_row` -> `updateRow`, `block_model` -> `blockModel`, `update_column` -> `updateColumn`, `update_values` -> `updateValues`, `sort_by_column` -> `sortByColumn`, `find_index_of` -> `findIndexOf`, `find_indices_of` -> `findIndexesOf`, `find_index_of_value_with_indices` -> `findIndexOfValueWithIndexes`, `create_index` -> `createIndex`
- Property `n_rows` (read-only) -> `rowCount()`
- Property `n_cols` (read-only) -> `columnCount()`
- Method `row_visible_count()` -> `visibleRowCount()`
- Property (*) `header` (read-only) -> `horizontalHeader()`: the Qt method already exists
- Property (*) `index` (read-only) -> `verticalHeader()`: the Qt method already exists
- Property (*) `config` (read/write) -> `tableConfig()`: its setter only stores the config, `set_config` rebuilds the table
- Method `set_config()` -> `setTableConfig()`
- Method `set_model()` -> `setTableModel()`: plain rename would clash with `setModel` (called internally)
- Method `set_data()` -> `setTableData()`
- Method `get_data()` -> `tableData()`
- Method `get_all_checked()` -> `checkedRows()`
- Method `get_all_shown()` -> `shownRows()`
- Method `get_all_unchecked()` -> `uncheckedRows()`
- Method `get_row_id()` -> `findRow()`
- Method `get_row_id_for_values()` -> `findRowForValues()`
- Method `get_col_data()` -> `columnData()`
- Method `is_checked()` -> `isRowChecked()`
- Method `get_value()` -> `value()`: argument order: now (row, column); was (col, row)
- Method `set_value()` -> `setValue()`: argument order: now (row, column, value); was (col, row, value)
- Method `select_row()` -> `selectSourceRow()`: `selectRow` ignores the sort mapping

### widgets/qt_table_view_dataframe.py

**DataFrameProxyModel**

- Rename: `source_row` -> `sourceRow`, `source_column` -> `sourceColumn`, `set_source_dataframe` -> `setSourceDataFrame`, `clear_state` -> `clearState`, `clear_sorting` -> `clearSorting`, `clear_filters` -> `clearFilters`, `clear_filter_for_column` -> `clearFilterForColumn`, `toggle_sort` -> `toggleSort`, `set_sort` -> `setSort`, `set_numeric_filter` -> `setNumericFilter`, `set_string_filter` -> `setStringFilter`, `is_column_filtered` -> `isColumnFiltered`, `is_column_visible` -> `isColumnVisible`, `is_row_visible` -> `isRowVisible`, `set_column_visible` -> `setColumnVisible`, `set_row_visible` -> `setRowVisible`, `distinct_values_for_column` -> `distinctValuesForColumn`, `filter_state_for_column` -> `filterStateForColumn`
- Property `df` (read-only) -> `dataFrame()`
- Property `sort_column` (read-only) -> `sortColumn()`
- Property `sort_order` (read-only) -> `sortOrder()`
- Property `visible_rows` (read-only) -> `visibleRows()`
- Property `visible_columns` (read-only) -> `visibleColumns()`
- Property `visible_row_count` (read-only) -> `visibleRowCount()`
- Property `visible_column_count` (read-only) -> `visibleColumnCount()`

**NumericColumnFilterDialog**

- Rename: `filter_values` -> `filterValues`

**StringColumnFilterDialog**

- Rename: `selected_values` -> `selectedValues`

**ColumnVisibilityDialog**

- Rename: `checked_columns` -> `checkedColumns`

**RowVisibilityDialog**

- Rename: `checked_rows` -> `checkedRows`

**QtDataFrameWidget**

- Rename: `auto_size_column` -> `autoSizeColumn`, `auto_size_row` -> `autoSizeRow`, `clear_sorting` -> `clearSorting`, `clear_filters` -> `clearFilters`, `set_numeric_filter` -> `setNumericFilter`, `set_value_filter` -> `setValueFilter`, `clear_filter` -> `clearFilter`, `color_numeric` -> `colorNumeric`, `color_categorical` -> `colorCategorical`, `color_table` -> `colorTable`, `clear_colors` -> `clearColors`, `set_column_visible` -> `setColumnVisible`, `set_row_visible` -> `setRowVisible`, `visible_columns` -> `visibleColumns`, `visible_rows` -> `visibleRows`, `toggle_sort` -> `toggleSort`
- Method `set_data()` -> `setDataFrame()`
- Property `proxy_model` (read-only) -> `proxyModel()`

**DataTableView**

- Rename: `set_data` -> `setData`, `copy_selection_to_clipboard` -> `copySelectionToClipboard`, `copy_selected_rows_to_clipboard` -> `copySelectedRowsToClipboard`, `copy_selected_columns_to_clipboard` -> `copySelectedColumnsToClipboard`

**CornerModel**

- Property `column_level_names` (read-only) -> `columnLevelNames()`
- Property `index_level_names` (read-only) -> `indexLevelNames()`

**CornerView**

- Rename: `set_data` -> `setData`, `sync_to_headers` -> `syncToHeaders`

**HeaderView**

- Rename: `set_data` -> `setData`, `refresh_data` -> `refreshData`, `header_extent` -> `headerExtent`, `over_header_edge` -> `overHeaderEdge`

### widgets/qt_table_view_sort_check.py

**QtProxySortCheckableTableView**

- Rename: `visible_model` -> `visibleModel`, `proxy_model` -> `proxyModel`, `proxy_or_model` -> `proxyOrModel`, `is_proxy` -> `isProxy`, `set_proxy_model` -> `setProxyModel`, `get_row_data` -> `rowData`, `update_value` -> `updateValue`, `update_values` -> `updateValues`, `update_row` -> `updateRow`, `remove_row` -> `removeRow`, `remove_rows` -> `removeRows`
- Method `set_model()` -> `setTableModel()`
- Method `get_data()` -> `tableData()`
- Method `get_col_data()` -> `columnData()`
- Method `get_value()` -> `value()`: argument order: now (row, column)
- Method `set_value()` -> `setValue()`: argument order: now (row, column, value)
- Method `select_row()` -> `selectSourceRow()`

### widgets/qt_tag_editor.py

**QtTagEditor**

- Already has the Qt name, make it the main one: `setTags`, `addTag`, `addTags`, `addCurrentText`, `removeTag`, `clearTags`, `hasTag`

### widgets/qt_text_search.py

**QtSearchPanel**

- Already has the Qt name, make it the main one: `searchText`, `setSearchText`, `replaceText`, `setReplaceText`, `searchOptions`, `setMatchCount`, `setReplaceVisible`, `findNext`, `findPrevious`, `replaceOne`, `replaceAll`, `closePanel`, `setTargetEditor`
- Property `case_sensitive` (read-only) -> `isCaseSensitive()`
- Property `whole_word` (read-only) -> `isWholeWord()`
- Property `regex` (read-only) -> `isRegex()`

### widgets/qt_theme_gallery.py

**QtThemeGallery**

- Rename: `set_card_style` -> `setCardStyle`
- Property `card_style` (read-only) -> `cardStyle()`

### widgets/qt_theme_swatch_card.py

**QtThemeSwatchCard**

- Rename: `set_card_style` -> `setCardStyle`, `set_selected` -> `setSelected`, `set_theme` -> `setTheme`
- Property (*) `title` (read-only) -> `currentTitle()`
- Property `card_style` (read-only) -> `cardStyle()`
- Property `selected` (read-only) -> `isSelected()`

### widgets/qt_toast.py

**QtToast**

- Rename: `show_message` -> `showMessage`

### widgets/qt_toggle_group.py

**QtToggleGroup**

- Rename: `from_schema` -> `fromSchema`
- Property (*) `buttons` (read-only) -> `buttonList()`
- Property (*) `options` (read-only) -> `optionList()`
- Property `checked_buttons` (read-only) -> `checkedButtons()`
- Property (*) `value` (read/write) -> `currentValue()` and `setValue(...)`
- Property (*) `index` (read-only) -> `currentIndex()`

**QtQtaToggleGroup**

- Property (*) `options` (read-only) -> `optionList()`
- Property `checked_buttons` (read-only) -> `checkedButtons()`
- Property (*) `value` (read/write) -> `currentValue()` and `setValue(...)`

### widgets/qt_toolbar_mini.py

**QtMiniToolbar**

- Rename: `add_qta_tool` -> `addQtaTool`, `add_layout` -> `addLayout`, `add_button` -> `addButton`, `add_widget` -> `addWidget`, `add_separator` -> `addSeparator`, `add_spacer` -> `addSpacer`, `show_border` -> `showBorder`, `swap_orientation` -> `swapOrientation`
- Property `max_size` (read/write) -> `maxSize()` and `setMaxSize(...)`
- Property `n_items` (read-only) -> `itemCount()`
- Method `insert_layout()` -> `insertLayout()`: argument order: now (index, layout)
- Method `insert_button()` -> `insertButton()`: argument order: now (index, button)
- Method `insert_widget()` -> `insertWidget()`: argument order: now (index, widget)
- Method `insert_qta_tool()` -> `insertQtaTool()`: argument order: now (index, name, ...)
- Method `insert_separator()` -> `insertSeparator()`: argument order: gains `index=0`
- Method `insert_spacer()` -> `insertSpacer()`: argument order: gains `index=0`

### widgets/qt_toolbar_panel.py

**QtAboutWidget**

- Rename: `make_widget` -> `makeWidget`

**QtPanelWidget**

- Rename: `add_separator_before` -> `addSeparatorBefore`, `add_separator_after` -> `addSeparatorAfter`, `add_home_button` -> `addHomeButton`, `show_about_stack` -> `showAboutStack`
- Property `auto_hide` (read/write) -> `autoHide()` and `setAutoHide(...)`
- Property `label_hidden` (read/write) -> `isLabelHidden()` and `setLabelHidden(...)`
- Property `stack_widget` (read-only) -> `stackWidget()`
- Method `get_widget()` -> `panelButton()`
- Method `get_index()` -> `indexOf()`
- Method `widget_iter()` -> `panelButtonIter()`
- Method `add_widget()` -> `addPanel()`: plain rename would clash with `QToolBar.addWidget` on QtPanelToolbar
- Method `connect_widget()` -> `connectPanel()`
- Method `enable_widget()` -> `enablePanel()`
- Method `disable_widget()` -> `disablePanel()`

**QtPanelToolbar**

- Rename: `deactivate_all` -> `deactivateAll`
- Property `stack_widget` (read-only) -> `stackWidget()`
- Property `context_menu` (read-only) -> `contextMenu()`
- Property `toggle_titles_action` (read-only) -> `toggleTitlesAction()`
- Property `label_hidden` (read/write) -> `isLabelHidden()` and `setLabelHidden(...)`
- Property `auto_hide` (read/write) -> `autoHide()` and `setAutoHide(...)`
- Method `set_disabled()` -> `setPanelDisabled()`: plain rename would clash with `setDisabled(bool)`
- Forwards instance attributes from `QtPanelWidget` (`add_widget`, `get_widget`, `connect_widget`, ...): forward the new names (`addPanel`, `panelButton`, `connectPanel`, ...) the same way

### widgets/qt_tooltip.py

**QtToolTip**

- Property (*) `view` (read-only) -> `tipView()`

### widgets/qt_tooltip_alt.py

**QtToolTipWidget**

- Rename: `set_behavior` -> `setBehavior`, `show_tooltip` -> `showToolTip`, `move_tooltip` -> `moveToolTip`

### widgets/qt_tooltip_rich.py

**QtRichToolTip**

- Rename: `show_tooltip` -> `showToolTip`, `show_from_data` -> `showFromData`

### widgets/qt_tree_view_dataframe.py

**DataFrameTreeModel**

- Rename: `set_group_by` -> `setGroupBy`, `set_row_mask` -> `setRowMask`, `set_sort` -> `setSort`, `toggle_sort` -> `toggleSort`, `clear_sorting` -> `clearSorting`, `set_numeric_filter` -> `setNumericFilter`, `set_string_filter` -> `setStringFilter`, `clear_filter_for_column` -> `clearFilterForColumn`, `clear_filters` -> `clearFilters`, `is_column_filtered` -> `isColumnFiltered`, `filter_state_for_column` -> `filterStateForColumn`, `distinct_values_for_column` -> `distinctValuesForColumn`, `is_column_visible` -> `isColumnVisible`, `set_visible_columns` -> `setVisibleColumns`, `set_column_visible` -> `setColumnVisible`, `set_row_hidden` -> `setRowHidden`, `color_numeric` -> `colorNumeric`, `color_categorical` -> `colorCategorical`, `color_table` -> `colorTable`, `clear_colors` -> `clearColors`, `set_row_background` -> `setRowBackground`, `leaf_colors` -> `leafColors`, `group_colors` -> `groupColors`, `is_group` -> `isGroup`, `source_rows` -> `sourceRows`, `visible_leaf_rows` -> `visibleLeafRows`, `index_for_node` -> `indexForNode`, `index_for_source_row` -> `indexForSourceRow`, `node_for_key` -> `nodeForKey`, `group_count` -> `groupCount`, `group_value` -> `groupValue`, `source_column` -> `sourceColumn`, `model_column` -> `modelColumn`
- Property `df` (read-only) -> `dataFrame()`
- Property `group_by` (read-only) -> `groupBy()`
- Property `sort_column` (read-only) -> `sortColumn()`
- Property `sort_order` (read-only) -> `sortOrder()`
- Method `set_data()` -> `setDataFrame()`: plain rename would clash with `setData(index, value, role)`
- Property `visible_columns` (read-only) -> `visibleColumns()`

**DataFrameTreeHeader**

- Rename: `show_column_menu` -> `showColumnMenu`, `open_filter_dialog` -> `openFilterDialog`, `open_column_dialog` -> `openColumnDialog`
- Property `tree_model` (read-only) -> `treeModel()`

**QtDataFrameTreeWidget**

- Rename: `set_group_by` -> `setGroupBy`, `set_row_mask` -> `setRowMask`, `set_numeric_filter` -> `setNumericFilter`, `set_value_filter` -> `setValueFilter`, `clear_filter` -> `clearFilter`, `clear_filters` -> `clearFilters`, `set_sort` -> `setSort`, `clear_sorting` -> `clearSorting`, `color_numeric` -> `colorNumeric`, `color_categorical` -> `colorCategorical`, `clear_colors` -> `clearColors`, `set_column_visible` -> `setColumnVisible`, `set_visible_columns` -> `setVisibleColumns`, `visible_columns` -> `visibleColumns`, `expand_all` -> `expandAll`, `collapse_all` -> `collapseAll`, `current_selection` -> `currentSelection`, `current_source_rows` -> `currentSourceRows`, `selected_source_rows` -> `selectedSourceRows`, `visible_dataframe` -> `visibleDataFrame`, `visible_count` -> `visibleCount`, `select_source_row` -> `selectSourceRow`, `select_group` -> `selectGroup`
- Property `df` (read-only) -> `dataFrame()`
- Method `set_data()` -> `setDataFrame()`

### widgets/qt_tutorial.py

**QtTutorialOverlay**

- Rename: `set_spotlight` -> `setSpotlight`

**QtTutorial**

- Rename: `set_steps` -> `setSteps`, `add_step` -> `addStep`, `add_steps` -> `addSteps`, `set_step` -> `setStep`, `move_to_widget` -> `moveToWidget`, `set_chevron` -> `setChevron`

### widgets/qt_value_bar.py

**QtValueBar**

- Rename: `set_label` -> `setLabel`, `set_color` -> `setColor`, `set_count` -> `setCount`, `pick_color` -> `pickColor`
- Property (*) `label` (read-only) -> `currentLabel()`
- Property (*) `color` (read-only) -> `currentColor()`
- Property (*) `count` (read-only) -> `currentCount()`

**QtValueBarGroup**

- Rename: `set_items` -> `setItems`

### dialogs/qt_close_window.py

**QtConfirmCloseDialog**

- Rename: `save_and_accept` -> `saveAndAccept`

### dialogs/qt_color_dialog.py

**QtColorListDialog**

- Property `n_colors` (read-only) -> `swatchCount()`

### dialogs/qt_console.py

**QtConsoleDialog**

- Rename: `push_variables` -> `pushVariables`

### dialogs/qt_dialog_overlay.py

**QtOverlayWidget**

- Rename: `make_section` -> `makeSection`, `set_default_position` -> `setDefaultPosition`, `add_page` -> `addPage`, `has_page` -> `hasPage`, `current_tab` -> `currentTab`, `set_open` -> `setOpen`
- Property `is_open` (read-only) -> `isOpen()`
- Property `is_minimized` (read-only) -> `isCollapsed()`: plain rename would clash with `isMinimized()`
- Method `set_minimized()` -> `setCollapsed()`
- Method `set_current()` -> `setCurrentTab()`

### dialogs/qt_logger.py

**QtLogger**

- Rename: `update_log` -> `updateLog`, `append_log_entry` -> `appendLogEntry`, `swap_theme` -> `swapTheme`, `set_theme` -> `setTheme`, `recolor_old_text` -> `recolorOldText`

### dialogs/qt_onboarding.py

**QtOnboardingDialog**

- Rename: `current_index` -> `currentIndex`, `set_current_index` -> `setCurrentIndex`, `next_page` -> `nextPage`, `previous_page` -> `previousPage`, `dont_show_again` -> `dontShowAgain`

### dialogs/qt_settings.py

**QtSettingsPage**

- Rename: `add_section` -> `addSection`, `add_row` -> `addRow`

**QtSettingsDialog**

- Rename: `add_page` -> `addPage`, `current_index` -> `currentIndex`, `focus_search` -> `focusSearch`
- Property (*) `pages` (read-only) -> `pageList()`
- Method `set_index()` -> `setCurrentIndex()`

### dialogs/qt_sysinfo.py

**QtSystemInfo**

- Rename: `show_sys_info` -> `showSysInfo`

### dialogs/qt_text_replace.py

**QtTextReplace**

- Rename: `process_text` -> `processText`
- Property `new_texts` (read-only) -> `newTexts()`

### dialogs/qt_update_available.py

**QtUpdateAvailableDialog**

- Property `result_action` (read-only) -> `resultAction()`

### dialogs/qt_welcome.py

**QtWelcomeDialog**

- Rename: `set_current_index` -> `setCurrentIndex`, `previous_page` -> `previousPage`, `next_page` -> `nextPage`
- Property (*) `pages` (read-only) -> `pageList()`
- Property `current_index` (read-only) -> `currentIndex()`

### dialogs/qt_whats_new.py

**QtWhatsNewDialog**

- Rename: `show_if_new` -> `showIfNew`

### custom/qt_directory_manager.py

**QtDirectoryWidget**

- Rename: `set_new` -> `setNew`, `show_as_path` -> `showAsPath`
- Property `is_checked` (read-only) -> `isChecked()`
- Property (*) `path` (read/write) -> `currentPath()` and `setPath(...)`
- Property `is_new` (read-only) -> `isNew()`
- Method `set_style()` -> `setPathStyle()`: plain rename would clash with `setStyle(QStyle)`

**QtDirectoryManager**

- Rename: `add_path` -> `addPath`, `update_path` -> `updatePath`, `remove_path` -> `removePath`, `show_as_path` -> `showAsPath`
- Property (*) `paths` (read-only) -> `pathList()`
- Property `checked_paths` (read-only) -> `checkedPaths()`
- Property `n_new` (read-only) -> `newCount()`
- Method `set_new()` -> `setPathNew()`
- Method `is_checked()` -> `isPathChecked()`

### queue/cli_qprocess.py

**QProcessWrapper**

- Rename: `is_running` -> `isRunning`, `populate_command_queue` -> `populateCommandQueue`
- Property `master_started` (read/write) -> `isMasterStarted()` and `setMasterStarted(...)`
- Property `master_finished` (read-only) -> `isMasterFinished()`
- Property `task_id` (read-only) -> `taskId()`

### queue/cli_queue.py

**CLIQueueHandler**

- Rename: `add_action` -> `addAction`, `has_actions` -> `hasActions`, `set_max_parallel` -> `setMaxParallel`, `task_started` -> `taskStarted`, `task_finished` -> `taskFinished`, `task_cancelled` -> `taskCancelled`, `task_errored` -> `taskErrored`, `task_part_errored` -> `taskPartErrored`, `add_complete_task` -> `addCompleteTask`, `add_task` -> `addTask`, `add_worker` -> `addWorker`, `make_process` -> `makeProcess`, `run_queued` -> `runQueued`, `run_force` -> `runForce`, `can_cancel` -> `canCancel`, `can_pause` -> `canPause`, `check_if_in_active` -> `checkIfInActive`, `is_running` -> `isRunning`, `is_available` -> `isAvailable`, `is_queued` -> `isQueued`, `is_finished` -> `isFinished`, `remove_task` -> `removeTask`
- Property `n_tasks` (read-only) -> `taskCount()`

### queue/info.py

**TaskInfoDialog**

- Rename: `update_progress` -> `updateProgress`, `copy_selection_to_clipboard` -> `copySelectionToClipboard`

### queue/item.py

**TaskWidget**

- Rename: `toggle_visibility` -> `toggleVisibility`, `set_task` -> `setTask`, `update_progress` -> `updateProgress`, `part_failed` -> `partFailed`
- Property `toggled` (read/write) -> `isToggled()` and `setToggled(...)`

### queue/queue_widget.py

**QueueList**

- Rename: `widget_iter` -> `widgetIter`, `task_iter` -> `taskIter`, `set_text_filter` -> `setTextFilter`, `purge_finished` -> `purgeFinished`, `purge_all` -> `purgeAll`, `check_if_exists` -> `checkIfExists`

### No member renames needed

`AvatarWidget`, `BadgeDelegate`, `BarDelegate`, `BottomLeftQtInfoToastManager`, `BottomQtInfoToastManager`, `BottomRightQtInfoToastManager`, `CheckableAbstractModel`, `Codelighter`, `ColorSwatchDelegate`, `ComboBoxDelegate`, `CommandPaletteController`, `DoubleSpinBoxDelegate`, `ElidedTextDelegate`, `FeedbackDialog`, `FeedbackForm`, `HTMLDelegate`, `HeaderModel`, `HeatmapDelegate`, `HyperlinkDelegate`, `InfoDialog`, `NoFocusDelegate`, `OpacityAniStackedWidget`, `PopUpAniStackedWidget`, `PopoutAnimationManager`, `PopupToolTip`, `PreviewDialog`, `ProgressBarDelegate`, `QBaseGraphicsScene`, `QBaseGraphicsView`, `QClimLineItem`, `QClimMenu`, `QCommaSeparatedDoubleLineEdit`, `QCommaSeparatedDoubleValidator`, `QCommaSeparatedIntLineEdit`, `QCommaSeparatedIntValidator`, `QCommaSeparatedValidator`, `QDevPopup`, `QDoubleLineEdit`, `QDoubleOrNoneValidator`, `QFormatter`, `QImageLabel`, `QIntLineEdit`, `QIntOrNoneValidator`, `QListWidgetItemWithModel`, `QValuedLineEdit`, `QtActiveOverlay`, `QtActiveWidget`, `QtAnimatedFlowLayout`, `QtBase`, `QtBoolButton`, `QtChangelogDialog`, `QtChoosePopup`, `QtClickLabel`, `QtClickableLabel`, `QtCommandPalette`, `QtCompactThemeSample`, `QtConfirmWithTextDialog`, `QtConsole`, `QtCustomTitleBar`, `QtDragWidget`, `QtElideComboBox`, `QtEmotionButton`, `QtExpandLayout`, `QtFilterButton`, `QtFramelessTool`, `QtHandler`, `QtHorzLine`, `QtHorzLineWithText`, `QtIconLabel`, `QtImageButton`, `QtInfoToast`, `QtInfoToastManager`, `QtKeepAspectLabel`, `QtLabeledProgressBar`, `QtLargeLabel`, `QtLeftPillLabel`, `QtListSelectPopup`, `QtLoggerDialog`, `QtMaskButton`, `QtNDisplayButton`, `QtOverlayDismissMessage`, `QtOverlayWidget`, `QtPickOption`, `QtPickOptionBase`, `QtQtaHelpLabel`, `QtQtaLabel`, `QtQtaTooltipLabel`, `QtRemovableComboBox`, `QtRichTextButton`, `QtRotatedHeaderView`, `QtSampleWidget`, `QtScrollablePickOption`, `QtScrollableVLayoutWidget`, `QtShortcut`, `QtShortcutLabel`, `QtSortButton`, `QtSplashScreen`, `QtStateButton`, `QtStatusbarLabel`, `QtStatusbarProgressbar`, `QtStatusbarSpinner`, `QtStatusbarToolBtn`, `QtSystemTrayIcon`, `QtTab`, `QtTextSplitter`, `QtThemeEditorDialog`, `QtTileWidget`, `QtToolTipView`, `QtTransparentPopup`, `QtTriCheckBox`, `QtVertLine`, `QtVertLineWithText`, `QtVerticalLabel`, `QtVerticalScrollArea`, `QtWaitPopup`, `QtWarningPulseLabel`, `QtWelcomeLabel`, `Queue`, `QueueCommand`, `QueuePopup`, `QueueTask`, `SVGBufferIconEngine`, `SampleAttributeDelegate`, `SampleFilterProxy`, `SettingsPopup`, `SparklineDelegate`, `StarRatingDelegate`, `SystemSummaryPopup`, `TabDemo`, `TelemetryOptInDialog`, `ToggleDelegate`, `ToolTipBubble`, `ToolTipManager`, `TopLeftQtInfoToastManager`, `TopQtInfoToastManager`, `TopRightQtInfoToastManager`, `TrackingSpacer`, `TruncationTooltipDelegate`, `WordWrapDelegate`, `WordWrapFasterDelegate`, `WrapTextDelegate`

## 7. Order of work

1. Done: fix the bugs in section 5, with a test for each.
2. Done: add `QtNamesMixin` and `renamed_property`, with tests.
3. Done: convert the properties, and move qtextra, its tests, examples and docs to the new names.
4. On branches, not merged: move the downstream libraries off the deprecated properties (3.4).
5. Convert the methods in small pull requests: buttons and labels, then lists, then tables, then toolbars, then dialogs and queue. Plain aliases, so nothing downstream needs to change.
6. Remove the old property names in a major release.

## 8. Decisions taken

1. **Getters for the (*) properties**: `currentState()` style. All properties warn.
2. **Signals**: the `evt_*` names stay. Signals we added without the prefix are marked with ``no `evt_` prefix`` in the source and listed below. None is renamed.
3. **Hand-picked names**: accepted. One changed since: `hex_color` -> `currentHexColor()`, because `hexColor` already exists as a property.

Signals without the `evt_` prefix. The names in the last column are suggestions.

| Class | Signal | Same name as a Qt signal | With prefix |
|---|---|---|---|
| QtOnboardingDialog | `skipped` | no | `evt_skipped` |
| QtOnboardingDialog | `finished_viewing` | no | `evt_finished_viewing` |
| QtOnboardingDialog | `dont_show_again_changed` | no | `evt_dont_show_again_changed` |
| ColorCircleButton | `colorChanged` | no | `evt_color_changed` |
| PopUpAniStackedWidget | `aniStart`, `aniFinished` | no | `evt_ani_start`, `evt_ani_finished` |
| MacApplication (`utils/dev.py`) | `sig_open_external_file` | no | `evt_open_external_file` |
| QtRemovableComboBox | `currentIndexChanged`, `currentTextChanged` | QComboBox | leave |
| QtSearchComboBox | `currentTextChanged` | QComboBox | leave |
| QValuedLineEdit | `valueChanged` | QSpinBox | leave |
| QtMultiSelect, QtMultiIconSelect | `editingFinished`, `textChanged` | QLineEdit | leave |
| `_MultiItemRow` (private) | `toggled_item` | no | `evt_toggled_item` |
| `_SearchPanel` (private) | `itemSelected` | no | `evt_item_selected` |

## How this was checked

- The class and member list was read from the source of `widgets`, `dialogs`, `custom`, `queue` and `mixins.py`. `qtextra.games` was skipped.
- All proposed names were compared with the real Qt classes on PyQt6 6.9 and PySide6 6.12, including all qtextra subclasses. The four matches left are intended: `horizontalHeader()`, `verticalHeader()`, `sortByColumn()` and `setPixmap()`.
- They were also compared with 518 subclasses in ionglow, image2image, qtextraplot, napari-imzy, napari-plot, autoims, autoims-core and annotine-review. One match: `sortByColumn` in image2image (bug 4).
- qtextra tests pass on PyQt6 (1034 passed, 6 skipped, 3 xpassed) and PySide6 (1038 passed, 1 skipped, 4 xpassed).
- The previous tests, unchanged, were also run on the new code. 4 failed, all because of the new warning.
- The tests for the bugs in section 5 fail on the old code.
- Downstream tests were run three times: old code, new code, and new code with the warning silenced (3.4). There was no screen, so OpenGL calls were replaced by a stub. A few files crashed on the old code as well and are not compared: one each in image2image, qtextraplot and ionglow, and two in napari-plot.
