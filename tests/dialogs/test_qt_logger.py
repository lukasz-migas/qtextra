import pytest
from loguru import logger
from pytestqt.qtbot import QtBot

from qtextra.dialogs.qt_logger import QtLogger, QtLoggerDialog


@pytest.fixture
def qt_logger(qtbot):
    widget = QtLoggerDialog(None)
    qtbot.addWidget(widget)
    return widget


def test_qt_logger_01(qtbot):
    widget = QtLoggerDialog(None)
    qtbot.addWidget(widget)


def test_qt_logger_02(qt_logger, qtbot):
    logger.debug("debug")
    logger.info("INFO")
    logger.warning("warning")
    logger.error("error")
    logger.critical("critical")

    expected = "light"
    qt_logger.logger.set_theme(expected)
    assert expected == qt_logger.logger.THEME

    expected = "dark"
    qt_logger.logger.set_theme(expected)
    assert expected == qt_logger.logger.THEME


def test_qt_logger_03(qt_logger, qtbot):
    expected = "other"
    with pytest.raises(ValueError) as __:
        qt_logger.logger.set_theme(expected)


def test_log_records_are_adjacent(qtbot: QtBot) -> None:
    """Keep intentional blank lines within a record while appending records directly after each other."""
    widget = QtLogger()
    qtbot.addWidget(widget)

    logger.info("first record")
    logger.info("second record\n\n  indented detail")
    qtbot.waitUntil(lambda: "indented detail" in widget.textedit.toPlainText())

    lines = widget.textedit.toPlainText().split("\n")
    assert len(lines) == 4, lines
    assert lines[0].endswith(" first record")
    assert lines[1].endswith(" second record")
    assert lines[2:] == ["", "  indented detail"]


if __name__ == "__main__":
    pytest.main()
