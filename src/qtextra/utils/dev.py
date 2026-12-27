"""Utilities for QtExtra widgets."""

from __future__ import annotations

import os
import sys
import typing as ty

from koyo.system import is_installed
from loguru import logger
from qtpy.QtCore import QEvent, Qt, QTimer, Signal
from qtpy.QtWidgets import QApplication, QDialog, QDockWidget, QLayout, QMainWindow, QWidget

if ty.TYPE_CHECKING:
    from qtreload.qt_reload import QtReloadWidget


DEFAULT_MODULES = ("qtextra", "koyo")
if is_installed("qtextraplot"):
    DEFAULT_MODULES += ("qtextraplot",)


def _make_style_reapply_handler(widget: QWidget) -> ty.Callable[[], None]:
    """Create a stylesheet refresh callback for ``widget``."""

    def _reapply_style() -> None:
        _apply_style_on_widget(widget)

    return _reapply_style


def exec_(app: QApplication) -> None:
    """Run the Qt application with interrupt support."""
    from napari._qt.utils import _maybe_allow_interrupt

    with _maybe_allow_interrupt(app):
        sys.exit(app.exec_())


def disable_warnings() -> None:
    """Disable warnings."""
    import warnings

    # disable warnings
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="vispy")
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="pydantic")
    warnings.filterwarnings("ignore", category=DeprecationWarning, module="numpy")
    warnings.filterwarnings("ignore", category=FutureWarning, module="shiboken2")
    warnings.filterwarnings("ignore", category=FutureWarning, module="pandas")
    warnings.filterwarnings("ignore", category=FutureWarning, module="xgboost")
    warnings.filterwarnings("ignore", category=ResourceWarning, module="sentry_sdk")


def qdev(
    parent=None,
    modules: ty.Iterable[str] = DEFAULT_MODULES,
    log_func: ty.Callable[[str], None] | None = None,
) -> QtReloadWidget:
    """Create reload widget."""
    from qtreload.qt_reload import QtReloadWidget

    from qtextra.config.theme import THEMES

    widget = QtReloadWidget(modules, parent=parent, log_func=log_func)
    widget.evt_stylesheet.connect(THEMES.evt_qss_changed.emit)
    return widget


def enable_dev_border(app_or_widget) -> None:
    """Enable dev border on widget."""
    try:
        if hasattr(app_or_widget, "DEV_WIDGET"):
            widget = app_or_widget.DEV_WIDGET
            widget._enable_widget_borders.setChecked(True)
    except RuntimeError:
        pass


def qdev_dock(
    parent=None,
    modules: ty.Iterable[str] = DEFAULT_MODULES,
    log_func: ty.Callable[[str], None] | None = None,
) -> ty.Tuple[QtReloadWidget, QDockWidget]:
    """Create reload widget in dock."""
    widget = qdev(parent, modules, log_func=log_func)
    dock = QDockWidget("Reload", widget)
    return widget, dock


def qdev_popup(
    parent=None,
    modules: ty.Iterable[str] = DEFAULT_MODULES,
    log_func: ty.Callable[[str], None] | None = None,
) -> ty.Tuple[QtReloadWidget, QWidget]:
    """Create reload widget in popup."""
    widget = qdev(parent, modules, log_func=log_func)
    popup = QDialog()
    popup.qdev = widget
    popup.setLayout(widget.layout())
    return widget, popup


def qapplication(test_time: int = 3, init_func: ty.Callable[[], QApplication] | None = None):
    """Return QApplication instance.

    Creates it if it doesn't already exist.
    """
    import faulthandler

    disable_warnings()
    logger.enable("qtextra")

    if init_func is not None:
        app = init_func()
    else:
        os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "1"
        if hasattr(Qt, "AA_EnableHighDpiScaling"):
            QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
        if hasattr(Qt, "AA_UseHighDpiPixmaps"):
            QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
        if hasattr(Qt, "AA_UseStyleSheetPropagationInWidgetStyles"):
            QApplication.setAttribute(Qt.AA_UseStyleSheetPropagationInWidgetStyles, True)
        if hasattr(Qt, "AA_ShareOpenGLContexts"):
            QApplication.setAttribute(Qt.AA_ShareOpenGLContexts, True)

        faulthandler.enable()

        Application = MacApplication if sys.platform == "darwin" else QApplication
        app = Application.instance()
    if app is None:
        # Set Application name for Gnome 3
        # https://groups.google.com/forum/#!topic/pyside/24qxvwfrRDs
        app = Application(["qtextra"])

        # Set application name for KDE. See spyder-ide/spyder#2207.
        app.setApplicationName("qtextra")

    test_ci = os.environ.get("TEST_CI_WIDGETS", None)
    if test_ci is not None:
        timer_shutdown = QTimer(app)
        timer_shutdown.timeout.connect(app.quit)
        timer_shutdown.start(test_time * 1000)
    return app


def qframe(
    horz: bool = True,
    with_layout: bool = True,
    add_reload: bool = True,
    set_style: bool = True,
    modules: tuple[str, ...] = DEFAULT_MODULES,
    dev: bool = True,
    toggle: bool = True,
) -> tuple[QApplication, QWidget, QLayout]:
    """Create frame widget."""
    from qtpy import QtWidgets

    app = qapplication()
    frame = QtWidgets.QWidget()
    layout = None
    if with_layout:
        layout = QtWidgets.QHBoxLayout() if horz else QtWidgets.QVBoxLayout()  # type: ignore[assignment]
        if add_reload:
            w = qdev(modules=modules)
            if hasattr(w, "side_layout"):
                w.side_layout.addWidget(theme_toggle_btn(frame))
            # w.setMaximumHeight(300)
            layout.addWidget(w)
        frame.setLayout(layout)
    if set_style:
        apply_style(frame)
    if dev:
        from koyo.hooks import install_debugger_hook

        install_debugger_hook()
    # if toggle and layout is not None:
    #     layout.addWidget(theme_toggle_btn(frame))
    return app, frame, layout


def _apply_style_on_widget(widget: QWidget) -> None:
    """Apply stylesheet(s) on the widget."""
    from qtextra.config.theme import THEMES

    THEMES.set_theme_stylesheet(widget)
    print("Applying style on widget")


def apply_style(widget: QWidget, show_widget_borders: bool = False, theme_name: str | None = None) -> None:
    """Apply stylesheet(s) on the widget."""
    from qtextra.config.theme import THEMES

    if theme_name:
        THEMES.theme = theme_name
    THEMES.set_theme_stylesheet(widget)
    if show_widget_borders:
        tmp_stylesheet = "QWidget { border: 1px solid #ff0000;}"
        stylesheet = widget.styleSheet()
        stylesheet += "\n" + tmp_stylesheet
        widget.setStyleSheet(stylesheet)
    THEMES.evt_qss_changed.connect(_make_style_reapply_handler(widget))


def qmain(horz: bool = True, set_style: bool = True):
    """Create main widget."""
    from qtpy import QtWidgets

    app = qapplication()
    main = QtWidgets.QMainWindow()
    ha = QtWidgets.QHBoxLayout() if horz else QtWidgets.QVBoxLayout()
    main.setCentralWidget(QtWidgets.QWidget())
    main.centralWidget().setLayout(ha)
    if set_style:
        apply_style(main)
    return app, main, ha


def theme_toggle_btn(parent: QWidget):
    """Toggle button."""
    from random import choice

    from qtextra.config import THEMES
    from qtextra.helpers import make_btn

    def _toggle_theme():
        while True:
            theme = choice(THEMES.available_themes())
            if theme != THEMES.theme:
                THEMES.theme = theme
                break
        THEMES.set_theme_stylesheet(parent)

    button = make_btn(parent, "Click here to toggle theme")
    button.clicked.connect(_toggle_theme)
    return button


def get_parent(parent):
    """Get top level parent."""
    if parent is None:
        app = QApplication.instance()
        if app:
            for i in app.topLevelWidgets():
                if isinstance(i, QMainWindow):  # pragma: no cover
                    parent = i
                    break
    return parent


class MacApplication(QApplication):
    """Subclass to be able to open external files with our Mac app."""

    sig_open_external_file = Signal(str)  # no `evt_` prefix

    def __init__(self, *args):
        QApplication.__init__(self, *args)
        self._never_shown = True
        self._has_started = False
        self._pending_file_open = []
        self._original_handlers = {}

    def event(self, event):
        """Override event handler to catch file open events."""
        if event.type() == QEvent.Type.FileOpen:
            fname = str(event.file())
            if sys.argv and sys.argv[0] == fname:
                # Ignore requests to open own script
                # Later, mainwindow.initialize() will set sys.argv[0] to ''
                pass
            elif self._has_started:
                self.sig_open_external_file.emit(fname)
        return QApplication.event(self, event)
