"""Guard against slow optional imports when loading qtextra's config."""

from __future__ import annotations

import subprocess
import sys


def test_config_import_does_not_load_napari() -> None:
    code = "import sys, qtextra.config; print('napari' in sys.modules)"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    assert result.stdout.strip() == "False"
