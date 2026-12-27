from unittest.mock import Mock, patch

import pytest
from qtpy.QtCore import QEvent, Qt
from qtpy.QtWidgets import QVBoxLayout, QWidget

from qtextra.widgets.qt_button_icon import (
    PRESET_TO_BADGE_SIZE,
    QtAnimationPlayButton,
    QtHorizontalDirectionButton,
    QtImagePushButton,
    QtPauseButton,
    QtPriorityButton,
    QtThemeGalleryButton,
    QtToggleButton,
    QtToolbarPushButton,
)
from qtextra.widgets.qt_notification_badge import QtNotificationBadge


@pytest.fixture
def setup_image_widget(qtbot):
    """Setup panel"""

    def _widget() -> QtImagePushButton:
        widget = QtImagePushButton()
        qtbot.addWidget(widget)
        return widget

    return _widget


@pytest.fixture
def setup_animation_widget(qtbot):
    """Setup panel"""

    def _widget() -> QtAnimationPlayButton:
        widget = QtAnimationPlayButton()
        qtbot.addWidget(widget)
        return widget

    return _widget


@pytest.fixture
def setup_pause_widget(qtbot):
    """Setup panel"""

    def _widget() -> QtPauseButton:
        widget = QtPauseButton()
        qtbot.addWidget(widget)
        return widget

    return _widget


@pytest.fixture
def setup_toolbar_widget(qtbot):
    """Setup toolbar button."""

    def _widget() -> QtToolbarPushButton:
        widget = QtToolbarPushButton()
        widget.setToolTip("tip")
        qtbot.addWidget(widget)
        widget.show()
        return widget

    return _widget


@pytest.fixture
def setup_priority_widget(qtbot):
    """Setup priority button."""

    def _widget(*, auto_show_menu_on_hover: bool = True) -> QtPriorityButton:
        widget = QtPriorityButton(auto_show_menu_on_hover=auto_show_menu_on_hover)
        qtbot.addWidget(widget)
        return widget

    return _widget


class TestQtImagePushButton:
    right_click = 0

    def _on_right_click(self):
        self.right_click += 1

    def test_init(self, qtbot, setup_image_widget):
        widget = setup_image_widget()
        widget.setObjectName("info")
        assert widget

        with patch.object(widget, "on_click") as mock_click:
            qtbot.mouseClick(widget, Qt.LeftButton)
            mock_click.assert_called_once()

        with patch.object(widget, "on_right_click") as mock_click:
            qtbot.mouseClick(widget, Qt.RightButton)
            mock_click.assert_called_once()

        widget.connect_to_right_click(self._on_right_click)
        qtbot.mouseClick(widget, Qt.RightButton)
        assert self.right_click == 1

    def test_set_count_attaches_badge_in_count_mode(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_count(5)

        assert isinstance(widget._badge, QtNotificationBadge)
        assert widget._badge.currentMode() == "count"
        assert widget._badge.currentCount() == 5
        assert widget._badge.currentState() == "info"
        assert widget.count_enabled is True

    def test_set_count_caps_display_at_99_plus(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_count(150)

        assert widget._badge.currentCount() == 150
        assert widget._badge._display_text == "99+"

    def test_set_count_disabled_hides_badge(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_count(3)
        widget.set_count(0, enabled=False)

        assert widget._badge.currentState() == ""
        assert widget.count_enabled is False

    def test_set_badge_dot_mode(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_badge(state="warning", mode="dot")

        assert widget._badge.currentState() == "warning"
        assert widget._badge.currentMode() == "dot"

    def test_clear_badge_resets_state(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_count(2)
        widget.clear_badge()

        assert widget.count == 0
        assert widget.count_enabled is False
        assert widget._badge.currentState() == ""

    @pytest.mark.parametrize(
        ("preset", "expected"),
        [
            ("xxsmall", "xs"),
            ("small", "sm"),
            ("normal", "md"),
            ("large", "lg"),
            ("xxlarge", "xl"),
        ],
    )
    def test_preset_syncs_badge_size(self, setup_image_widget, preset, expected):
        widget = setup_image_widget()
        widget.set_count(1)
        widget.set_qta_size_preset(preset)

        assert widget._badge.badgeSize() == expected
        assert PRESET_TO_BADGE_SIZE[preset] == expected

    def test_button_size_stays_fixed_when_badge_attached(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_qta_size_preset("normal")
        base_minimum = widget.minimumSize()
        base_maximum = widget.maximumSize()

        widget.set_count(5)

        assert widget.minimumSize() == base_minimum
        assert widget.maximumSize() == base_maximum

    def test_button_size_stays_fixed_when_badge_cleared(self, setup_image_widget):
        widget = setup_image_widget()
        widget.set_qta_size_preset("normal")
        base_minimum = widget.minimumSize()
        base_maximum = widget.maximumSize()
        widget.set_count(5)
        widget.clear_badge()

        assert widget.minimumSize() == base_minimum
        assert widget.maximumSize() == base_maximum

    def test_badge_visibility_follows_button_visibility(self, qtbot):
        host = QWidget()
        layout = QVBoxLayout(host)
        widget = QtImagePushButton(parent=host)
        widget.set_qta_size_preset("normal")
        layout.addWidget(widget)
        qtbot.addWidget(host)
        host.show()
        qtbot.waitExposed(host)

        widget.set_count(5)
        qtbot.wait(10)
        assert widget._badge.isVisible() is True

        widget.hide()
        qtbot.wait(10)
        assert widget._badge.isVisible() is False

        widget.show()
        qtbot.wait(10)
        assert widget._badge.isVisible() is True

        host.hide()
        qtbot.wait(10)
        assert widget._badge.isVisible() is False


class TestQtAnimationPlayButton:
    def test_init(self, qtbot, setup_animation_widget):
        widget = setup_animation_widget()
        assert widget.isPlaying() is False
        widget.setPlaying(True)
        assert widget.isPlaying() is True


class TestQtPauseButton:
    def test_init(self, qtbot, setup_pause_widget):
        widget = setup_pause_widget()
        assert widget.isPaused() is False
        widget.setPaused(True)
        assert widget.isPaused() is True


class TestQtToolbarPushButton:
    def test_click_suppresses_hover_tooltip_until_leave(self, qtbot, setup_toolbar_widget):
        widget = setup_toolbar_widget()

        widget.event(QEvent(QEvent.Type.Enter))
        assert widget.tooltip_timer.isActive() is True

        qtbot.mouseClick(widget, Qt.LeftButton)

        assert widget.tooltip_timer.isActive() is False
        assert widget._suppress_hover_tooltip is True

        widget.event(QEvent(QEvent.Type.Enter))
        assert widget.tooltip_timer.isActive() is False

        widget.event(QEvent(QEvent.Type.Leave))
        assert widget._suppress_hover_tooltip is False

        widget.event(QEvent(QEvent.Type.Enter))
        assert widget.tooltip_timer.isActive() is True


class TestQtMultiStatePushButton:
    def test_enter_event_shows_menu_on_hover_by_default(self, setup_priority_widget):
        widget = setup_priority_widget()

        with patch.object(widget, "set_and_show_menu") as mock_set_and_show_menu:
            widget.event(QEvent(QEvent.Type.Enter))

        mock_set_and_show_menu.assert_called_once()

    def test_enter_event_does_not_show_menu_when_hover_popup_disabled_in_init(self, setup_priority_widget):
        widget = setup_priority_widget(auto_show_menu_on_hover=False)

        with patch.object(widget, "set_and_show_menu") as mock_set_and_show_menu:
            widget.event(QEvent(QEvent.Type.Enter))

        mock_set_and_show_menu.assert_not_called()

    def test_setter_disables_hover_popup_and_leave_event_remains_safe(self, setup_priority_widget):
        widget = setup_priority_widget()
        widget.set_auto_show_menu_on_hover(False)

        with patch.object(widget, "set_and_show_menu") as mock_set_and_show_menu:
            widget.event(QEvent(QEvent.Type.Enter))

        mock_set_and_show_menu.assert_not_called()

        # When hover is disabled, leaveEvent should NOT close the menu
        # (the menu was opened by click and the user needs to reach it)
        menu = Mock()
        widget._menu = menu
        widget.event(QEvent(QEvent.Type.Leave))

        menu.close.assert_not_called()
        assert widget._menu is menu


def test_image_button_click_signals_and_right_click_property(qtbot):
    widget = QtImagePushButton()
    qtbot.addWidget(widget)
    left = []
    right = []
    widget.evt_click.connect(left.append)
    widget.connect_to_right_click(right.append)

    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton)
    qtbot.mouseClick(widget, Qt.MouseButton.RightButton)

    assert left == [widget]
    assert right == [widget]
    assert widget.has_right_click
    assert widget.property("right_click") is True


def test_toggle_button_emits_only_changes_and_can_block_signal(qtbot):
    widget = QtAnimationPlayButton(auto_connect=True)
    qtbot.addWidget(widget)
    states = []
    widget.evt_toggled.connect(states.append)

    qtbot.mouseClick(widget, Qt.MouseButton.LeftButton)
    widget.set_state(True)
    widget.set_state(False, trigger=False)
    widget.toggle_state()

    assert widget.isPlaying() is True
    assert states == [True, True]


def test_priority_button_state_and_change_signal(setup_priority_widget):
    widget = setup_priority_widget(auto_show_menu_on_hover=False)
    states = []
    widget.evt_changed.connect(states.append)

    assert widget.currentPriority() == "normal"
    widget.setPriority("high")
    widget.set_state("low")

    assert widget.currentPriority() == "low"
    assert states == ["high", "low"]


def test_toggle_button_keeps_toggled_signal(qtbot):
    """`toggled` used to be a property that replaced the Qt signal."""
    widget = QtToggleButton()
    qtbot.addWidget(widget)
    widget.setCheckable(True)
    with qtbot.waitSignal(widget.toggled, timeout=500):
        widget.setChecked(True)

    widget.setToggled(True)
    assert widget.isToggled() is True


def test_horizontal_direction_button_left(qtbot):
    """`left` used to call itself without end."""
    widget = QtHorizontalDirectionButton()
    qtbot.addWidget(widget)
    widget.setRight(True)
    with pytest.warns(DeprecationWarning, match=r"not isRight\(\)"):
        assert widget.left is False


def test_aliases_follow_overridden_methods(qtbot):
    """`onClick` and `setAndShowMenu` used to call the method of the base class."""
    priority = QtPriorityButton()
    gallery = QtThemeGalleryButton()
    for widget in (priority, gallery):
        qtbot.addWidget(widget)
        assert widget.onClick == widget.on_click
        assert widget.setAndShowMenu == widget.set_and_show_menu
