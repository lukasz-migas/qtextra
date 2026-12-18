"""Test QueueList filtering."""

from __future__ import annotations

from pytestqt.qtbot import QtBot

from qtextra.queue.popup import QueuePopup
from qtextra.queue.task import Task


def test_queue_popup_search(qtbot: QtBot) -> None:
    """Typing in the search box hides tasks whose name does not match."""
    popup = QueuePopup(None)
    qtbot.addWidget(popup)
    queue_list = popup.queue_list
    tasks = [Task(name, [["echo", name]], task_name=name) for name in ("Alpha-Project", "beta", "gamma")]
    for task in tasks:
        queue_list.on_task_queued(task)

    def _visible() -> set[str]:
        return {w.task.task_name for w in queue_list.widget_iter() if w.task and not w.isHidden()}

    assert _visible() == {"Alpha-Project", "beta", "gamma"}
    popup.search_edit.setText("alpha")
    assert _visible() == {"Alpha-Project"}
    popup.search_edit.setText("  A ")
    assert _visible() == {"Alpha-Project", "beta", "gamma"}
    # state filter still applies together with the text filter
    queue_list.validate(selected=["finished"])
    assert _visible() == set()
    queue_list.validate(selected=["queued"])
    popup.search_edit.clear()
    assert _visible() == {"Alpha-Project", "beta", "gamma"}
    queue_list.purge_all()
