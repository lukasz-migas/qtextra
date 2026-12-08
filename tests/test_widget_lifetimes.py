"""Tests for the suite's automatic widget lifetime check."""

from pathlib import Path

import pytest

pytest_plugins = ("pytester",)


def test_check_reports_a_retained_parentless_widget(pytester: pytest.Pytester, monkeypatch: pytest.MonkeyPatch) -> None:
    """A detached widget that survives teardown is reported on the test that detached it."""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    pytester.makeconftest(Path(__file__).with_name("conftest.py").read_text(encoding="utf-8"))
    pytester.makepyfile(
        """
        from qtpy.QtWidgets import QDialog, QLabel, QWidget

        retained = []

        def test_detaches_child(qtbot):
            parent = QWidget()
            qtbot.addWidget(parent)
            child = QLabel(parent)
            child.setObjectName("detached-child")
            child.setParent(None)
            retained.append(child)

        def test_existing_widget_is_not_reported_again():
            assert retained[0].objectName() == "detached-child"

        def test_cleanup_and_parented_windows(qtbot):
            registered = QWidget()
            qtbot.addWidget(registered)
            deferred = QWidget()
            deferred.deleteLater()
            retained.extend((registered, deferred, QDialog(retained[0])))
        """
    )

    result = pytester.runpytest_subprocess("-q", "-p", "no:napari", "-p", "no:pretty")

    result.assert_outcomes(passed=3, errors=1)
    result.stdout.fnmatch_lines(["*ERROR at teardown of test_detaches_child*", "*QLabel*detached-child*"])
