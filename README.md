# qtextra

[![License](https://img.shields.io/pypi/l/qtextra.svg?color=green)](https://github.com/lukasz-migas/qtextra/raw/main/LICENSE)
[![PyPI](https://img.shields.io/pypi/v/qtextra.svg?color=green)](https://pypi.org/project/qtextra)
[![Python Version](https://img.shields.io/pypi/pyversions/qtextra.svg?color=green)](https://python.org)
[![Test](https://github.com/lukasz-migas/qtextra/actions/workflows/test_and_deploy.yml/badge.svg?branch=main)](https://github.com/lukasz-migas/qtextra/actions/workflows/test_and_deploy.yml)
[![codecov](https://codecov.io/gh/lukasz-migas/qtextra/branch/main/graph/badge.svg)](https://codecov.io/gh/lukasz-migas/qtextra)

Reusable, themed Qt widgets, dialogs and helpers for building desktop apps with
PyQt6/PySide6 via [`qtpy`](https://github.com/spyder-ide/qtpy).

![qtextra widget showcase](docs/assets/readme_showcase.jpg)

## What's inside

- `qtextra.helpers` - factory functions (`make_btn`, `make_combobox`, `make_form_layout`, ...) for quickly building widgets
- `qtextra.widgets` - buttons, comboboxes, collapsibles, tables, tag editors, overlays, progress indicators, splitters and more
- `qtextra.dialogs` - ready-made dialogs (changelog, confirm, console, logger, theme editor, what's new, ...)
- `qtextra.config` - theme management and bundled stylesheets
- `qtextra.queue` - task queue for running CLI tasks with progress UI

Tested on macOS, Windows and Linux with Python 3.10+ and PyQt6/PySide6.

## Installation

```bash
pip install "qtextra[pyqt6]"   # or qtextra[pyside6]
```

Other extras: `console`, `sentry`, `df` (pandas/polars tables), `all`.

## Quick start

```python
from qtpy.QtWidgets import QApplication, QVBoxLayout, QWidget

from qtextra.config import THEMES
from qtextra.widgets.qt_collapsible import QtCheckCollapsible
from qtextra.widgets.qt_progress_step import QtStepProgressBar

app = QApplication([])
window = QWidget()
layout = QVBoxLayout(window)

steps = QtStepProgressBar()
steps.labels = ["Load", "Validate", "Export"]
steps.value = 2
layout.addWidget(steps)

details = QtCheckCollapsible("Advanced options")
details.addRow("Status", QWidget())
layout.addWidget(details)

THEMES.apply(window)
window.show()
app.exec()
```

See [`examples/`](examples) for one script per widget/dialog, or run
[`examples/showcase.py`](examples/showcase.py) for an overview.

## Documentation

https://lukasz-migas.github.io/qtextra/

## Development

```bash
git clone https://github.com/lukasz-migas/qtextra.git
cd qtextra
uv sync --group dev --extra pyqt6
uv run pytest
```

Local macOS tests default to Qt's offscreen platform, so test windows stay
off the desktop. To see the windows for a specific test, select Cocoa for
that run:

```bash
QT_QPA_PLATFORM=cocoa uv run pytest path/to/test_file.py
```

Contributions are welcome.
