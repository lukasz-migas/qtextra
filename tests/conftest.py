"""Configuration for pytest."""

import gc
import os
import sys
from collections.abc import Generator, Iterator
from typing import Any, TypeVar

import pytest
from pytestqt.qtbot import QtBot
from qtpy import API_NAME
from qtpy.QtCore import QCoreApplication, QEvent, Qt
from qtpy.QtGui import QKeySequence, QShortcut
from qtpy.QtWidgets import QApplication, QWidget

# Select the platform before pytest creates a QApplication or collects GUI tests.
if sys.platform == "darwin" and not os.environ.get("CI"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

_WIDGETS_BEFORE_TEST = pytest.StashKey[set[QWidget]]()
_TEST_PASSED = pytest.StashKey[bool]()

T = TypeVar("T")
try:
    from PIL import Image
except ImportError:
    Image = None


@pytest.fixture(scope="session", autouse=False)
def get_icon_path(tmpdir_factory):
    """Get icon path."""
    if Image is None:
        return None
    icon = Image.new("RGB", (16, 16), color="red")
    path = str(tmpdir_factory.mktemp("data").join("img.png"))
    icon.save(path)
    return path


@pytest.fixture
def simulated_shortcuts(qtbot: QtBot) -> None:
    """Skip on Windows when simulated key presses do not even reach a plain QShortcut, as on the CI machines."""
    window = QWidget()
    qtbot.addWidget(window)
    seen: list[bool] = []
    QShortcut(QKeySequence("G"), window).activated.connect(lambda: seen.append(True))
    window.show()
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    qtbot.keyClick(window, Qt.Key.Key_G)
    window.close()
    if not seen and sys.platform == "win32":
        pytest.skip("simulated key presses do not reach a plain QShortcut")
    assert seen


@pytest.fixture(autouse=True)
def _hold_qtbot_widgets(monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Iterator[None]:
    """Keep widgets registered with ``qtbot.addWidget`` alive until pytest-qt closes them in teardown.

    pytest-qt only keeps weak references. A widget that sits in a Python reference cycle is then freed by
    the cyclic garbage collector at a random moment once the test function returns - if that happens while
    Qt is painting it (pytest-qt processes events right after the test), PySide6 crashes with a segfault or
    'pure virtual method called'.
    """
    import pytestqt.plugin

    # Keep existing wrappers stable even when Qt owns the native widget.
    request.node.stash[_WIDGETS_BEFORE_TEST] = _parentless_widgets()

    held: list[Any] = []
    add_widget = QtBot.addWidget
    close_widgets = pytestqt.plugin._close_widgets

    def _add_widget(self: QtBot, widget: Any, *args: Any, **kwargs: Any) -> None:
        held.append(widget)
        add_widget(self, widget, *args, **kwargs)

    def _close_live_widgets(item: pytest.Item) -> None:
        # widgets deleted on the C++ side during the test (e.g. WA_DeleteOnClose) are still referenced here, so
        # drop them before pytest-qt tries to close them
        widgets = getattr(item, "qt_widgets", None)
        if widgets:
            item.qt_widgets = [(ref, func) for ref, func in widgets if not _is_deleted(ref())]
        close_widgets(item)

    monkeypatch.setattr(QtBot, "addWidget", _add_widget)
    monkeypatch.setattr(pytestqt.plugin, "_close_widgets", _close_live_widgets)
    yield
    held.clear()


def _parentless_widgets() -> set[QWidget]:
    if not isinstance(QApplication.instance(), QApplication):
        return set()
    return {widget for widget in QApplication.topLevelWidgets() if widget.parent() is None}


@pytest.hookimpl(wrapper=True)
def pytest_runtest_makereport(
    item: pytest.Item, call: pytest.CallInfo[None]
) -> Generator[None, pytest.TestReport, pytest.TestReport]:
    """Record successful test calls so failure tracebacks do not look like leaks."""
    report = yield
    if call.when == "call":
        item.stash[_TEST_PASSED] = report.passed
    return report


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item: pytest.Item) -> Generator[None, None, None]:
    """Report new parentless widgets left alive after pytest-qt and fixture cleanup."""
    before = item.stash.get(_WIDGETS_BEFORE_TEST, None)
    if before is not None:
        del item.stash[_WIDGETS_BEFORE_TEST]
    yield
    if before is None or not item.stash.get(_TEST_PASSED, False):
        return
    if not isinstance(QApplication.instance(), QApplication):
        return

    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    if not _parentless_widgets().difference(before):
        return

    # Release unreachable Python cycles before deciding which widgets are retained.
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    details = sorted(
        f"{widget.metaObject().className()} (objectName={widget.objectName()!r})"
        for widget in _parentless_widgets().difference(before)
    )
    before.clear()
    if details:
        pytest.fail("Parentless Qt widgets survived test teardown:\n  " + "\n  ".join(details), pytrace=False)


def _is_deleted(widget: Any) -> bool:
    """Return whether the C++ object behind a Qt wrapper no longer exists."""
    if widget is None:
        return True
    if API_NAME.startswith("PySide"):
        import shiboken6

        return not shiboken6.isValid(widget)
    from qtpy import sip

    return sip.isdeleted(widget)


@pytest.fixture(scope="session", autouse=False)
def add_qt_widget() -> Any:
    """Return a helper that registers a widget with ``qtbot``."""

    def _add(qtbot: Any, widget: T) -> T:
        qtbot.addWidget(widget)
        return widget

    return _add
