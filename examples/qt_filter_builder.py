"""QtFilterBuilder: narrow lipid annotations by m/z, FDR and class, and keep the filters for the next dataset."""

from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from qtpy.QtWidgets import QApplication, QVBoxLayout, QWidget

from qtextra.config import THEMES
from qtextra.utils.filters import FilterGroup, FilterRule
from qtextra.widgets.qt_filter_builder import QtFilterBuilder
from qtextra.widgets.qt_table_view_dataframe import QtDataFrameWidget

rng = np.random.default_rng(7)
n_rows = 500
lipid_class = rng.choice(["PC", "PE", "PS", "PI", "SM", "TG", "Cer"], n_rows, p=[0.3, 0.2, 0.1, 0.08, 0.12, 0.15, 0.05])
intensity = rng.lognormal(9, 1.1, n_rows).round(0)
intensity[rng.random(n_rows) < 0.06] = np.nan  # not detected in this tissue
annotations = pd.DataFrame(
    {
        "mz": rng.uniform(480, 980, n_rows).round(4),
        "name": [f"{kind} {rng.integers(30, 44)}:{rng.integers(0, 7)}" for kind in lipid_class],
        "class": lipid_class,
        "adduct": rng.choice(["[M+H]+", "[M+Na]+", "[M+K]+"], n_rows, p=[0.55, 0.3, 0.15]),
        "fdr": rng.beta(1.2, 12, n_rows).round(3),
        "intensity": intensity,
        "tissue": rng.choice(["kidney", "liver", "brain"], n_rows),
        "flagged": rng.random(n_rows) < 0.1,
    }
)

app = QApplication([])

widget = QWidget()
widget.setWindowTitle("Lipid annotations")
THEMES.apply(widget)
layout = QVBoxLayout(widget)

storage = TemporaryDirectory()  # an application would use a file in its own settings folder
builder = QtFilterBuilder(widget, filters_path=Path(storage.name) / "filters.json")
table = QtDataFrameWidget(widget, annotations, column_formatters={"intensity": "{:,.0f}", "fdr": "{:.3f}"})
layout.addWidget(builder)
layout.addWidget(table, stretch=1)

builder.set_table(table)
builder.save_filter("Confident hits", FilterGroup("all", [FilterRule("fdr", "<=", 0.05)]))
builder.save_filter(
    "Needs a second look",
    FilterGroup("any", [FilterRule("flagged", "is true"), FilterRule("intensity", "is empty")]),
)
builder.set_filter(
    FilterGroup(
        "all",
        [
            FilterRule("mz", "between", [700, 900]),
            FilterRule("fdr", "<=", 0.1),
            FilterGroup(
                "any",
                [FilterRule("class", "is one of", ["PC", "PE"]), FilterRule("adduct", "equals", "[M+K]+")],
            ),
        ],
    )
)
builder.evt_filter_changed.connect(lambda group: print(group.describe()))

widget.resize(980, 640)
widget.show()

app.exec()
