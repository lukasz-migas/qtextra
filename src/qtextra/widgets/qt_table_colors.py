"""Per-column cell coloring shared by the table widgets.

``ColumnColorModelMixin`` adds colormap-based background/foreground colors to a table model,
``add_color_menu`` builds the matching 'Color' context submenu and ``TableHeaderMenuMixin`` gives a
``QTableView`` a column header context menu with sort, filter and color actions.
"""

from __future__ import annotations

import typing as ty
from dataclasses import dataclass

import numpy as np
import pandas as pd
from qtpy.QtCore import QModelIndex, QPoint, Qt
from qtpy.QtGui import QBrush, QColor
from qtpy.QtWidgets import QMenu

if ty.TYPE_CHECKING:
    from qtpy.QtWidgets import QTableView

__all__ = (
    "ColumnColorModelMixin",
    "ColumnColorSpec",
    "TableHeaderMenuMixin",
    "add_color_menu",
    "categorical_colors",
    "foreground_from_background",
    "is_numeric_values",
    "numeric_colors",
    "rgba_from_colormap",
)

#: Pre-computed (background, foreground) uint8 RGBA arrays of shape (N, 4).
ColorArrays = tuple[np.ndarray, np.ndarray]
_NUMERIC_INFERRED_TYPES = frozenset({"integer", "floating", "mixed-integer-float", "decimal"})


def _role_value(role: ty.Any) -> int:
    """Return the integer value of a Qt item data role."""
    return int(getattr(role, "value", role))


_COLOR_ROLES = frozenset({_role_value(Qt.ItemDataRole.BackgroundRole), _role_value(Qt.ItemDataRole.ForegroundRole)})


def rgba_from_colormap(values: np.ndarray, norm: ty.Any, cmap: ty.Any) -> np.ndarray:
    """Apply a matplotlib norm and colormap to a 1-D float array and return uint8 RGBA (N, 4).

    NaN values receive alpha=0, which means no color is rendered for them.
    """
    nan_mask = np.isnan(values)
    safe = np.where(nan_mask, 0.0, values)
    rgba_u8 = (cmap(np.clip(norm(safe), 0.0, 1.0)) * 255).astype(np.uint8)
    rgba_u8[nan_mask, 3] = 0
    return rgba_u8


def foreground_from_background(bg_rgba: np.ndarray) -> np.ndarray:
    """Return a readable text color (white or black) for each background color as uint8 RGBA (N, 4).

    Transparent backgrounds (alpha=0) also get a transparent foreground.
    """
    r = bg_rgba[:, 0].astype(np.float32) / 255.0
    g = bg_rgba[:, 1].astype(np.float32) / 255.0
    b = bg_rgba[:, 2].astype(np.float32) / 255.0
    is_dark = (1.0 - (0.299 * r + 0.587 * g + 0.114 * b)) >= 0.45
    fg = np.where(
        is_dark[:, np.newaxis],
        np.array([255, 255, 255, 255], dtype=np.uint8),
        np.array([0, 0, 0, 255], dtype=np.uint8),
    ).astype(np.uint8)
    fg[bg_rgba[:, 3] == 0, 3] = 0
    return fg


def _to_float_array(values: ty.Any) -> np.ndarray:
    """Coerce values to a float64 array, with NaN for anything that is not a number."""
    if isinstance(values, np.ndarray) and values.dtype.kind in "iuf":
        return values.astype(np.float64)
    return pd.to_numeric(pd.Series(values, dtype=object), errors="coerce").to_numpy(np.float64)


def is_numeric_values(values: ty.Any) -> bool:
    """Return whether values are numeric (booleans are treated as categorical)."""
    if isinstance(values, (np.ndarray, pd.Series)) and values.dtype.kind in "iuf":
        return True
    return pd.api.types.infer_dtype(values, skipna=True) in _NUMERIC_INFERRED_TYPES


def numeric_colors(
    values: ty.Any,
    colormap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
    vcenter: float | None = None,
) -> np.ndarray | None:
    """Map numeric values to uint8 RGBA (N, 4) background colors.

    Parameters
    ----------
    values:
        Column values; anything that is not a number is left uncolored.
    colormap:
        Matplotlib colormap name.
    vmin, vmax:
        Normalization range, defaulting to the finite minimum and maximum.
    vcenter:
        Center of a diverging normalization, or ``None`` for a sequential one.

    Returns
    -------
    np.ndarray | None
        Background colors, or ``None`` when there are no finite values.
    """
    import matplotlib.colors
    from matplotlib import colormaps

    floats = _to_float_array(values)
    valid = floats[np.isfinite(floats)]
    if valid.size == 0:
        return None
    lo = float(valid.min()) if vmin is None else float(vmin)
    hi = float(valid.max()) if vmax is None else float(vmax)
    if lo >= hi:
        lo, hi = min(lo, hi) - 1.0, max(lo, hi) + 1.0
    if vcenter is not None:
        center = float(np.clip(vcenter, lo + 1e-9, hi - 1e-9))
        norm = matplotlib.colors.TwoSlopeNorm(vmin=lo, vcenter=center, vmax=hi)
    else:
        norm = matplotlib.colors.Normalize(vmin=lo, vmax=hi, clip=True)
    return rgba_from_colormap(floats, norm, colormaps[colormap])


def categorical_colors(
    values: ty.Any,
    colormap: str = "tab20",
    colors: ty.Mapping[str, str] | None = None,
) -> np.ndarray | None:
    """Map each unique value to a distinct uint8 RGBA (N, 4) background color.

    Parameters
    ----------
    values:
        Column values; nulls and empty strings are left uncolored.
    colormap:
        Matplotlib colormap that unique values are sampled from, in sorted order.
    colors:
        Optional explicit colors keyed by the string form of a value (e.g. ``{"True": "#2e7d32"}``).

    Returns
    -------
    np.ndarray | None
        Background colors, or ``None`` when every value is null.
    """
    import matplotlib.colors
    from matplotlib import colormaps

    series = pd.Series(values, dtype=object)
    keys = series.astype(str).to_numpy()
    null = series.isna().to_numpy() | (keys == "")
    unique = sorted(set(keys[~null]))
    if not unique:
        return None
    cmap = colormaps[colormap]
    positions = np.linspace(0.0, 1.0, max(len(unique), 2))[: len(unique)]
    palette = (np.asarray(cmap(positions)) * 255).astype(np.uint8)
    for i, key in enumerate(unique):
        if colors and key in colors:
            palette[i] = (np.asarray(matplotlib.colors.to_rgba(colors[key])) * 255).astype(np.uint8)
    codes = pd.Categorical(keys, categories=unique).codes
    bg = palette[np.maximum(codes, 0)]
    bg[null | (codes < 0)] = 0
    return bg


@dataclass(slots=True)
class ColumnColorSpec:
    """How one column is colored."""

    kind: ty.Literal["numeric", "categorical"]
    colormap: str
    vmin: float | None = None
    vmax: float | None = None
    vcenter: float | None = None
    colors: dict[str, str] | None = None

    def compute(self, values: ty.Any) -> np.ndarray | None:
        """Return background colors for the column values."""
        if self.kind == "numeric":
            return numeric_colors(values, self.colormap, vmin=self.vmin, vmax=self.vmax, vcenter=self.vcenter)
        return categorical_colors(values, self.colormap, colors=self.colors)


class ColumnColorModelMixin:
    """Per-column cell coloring for ``QAbstractItemModel`` subclasses.

    Colors are stored as a spec per column and computed lazily, so they follow data changes. A subclass must:

    - call ``_init_column_colors()`` at the end of ``__init__``
    - implement ``_color_values(column)`` returning all values of a column
    - return ``self._color_brush(row, column, role)`` from ``data()`` for the background and foreground roles

    Override ``_color_index(row)`` when model rows do not map 1:1 to the values from ``_color_values`` and
    set ``_COLOR_INVALIDATE_ON_LAYOUT`` when ``layoutChanged`` reorders the underlying values (in-place sort).
    """

    _COLOR_INVALIDATE_ON_LAYOUT: ty.ClassVar[bool] = False
    _color_specs: dict[int, ColumnColorSpec]
    _color_cache: dict[int, ColorArrays | None]

    def _init_column_colors(self) -> None:
        """Set up color state and invalidate cached colors when the model data changes."""
        self._color_specs = {}
        self._color_cache = {}
        self.modelReset.connect(self.invalidate_column_colors)
        self.rowsInserted.connect(lambda *_: self.invalidate_column_colors())
        self.rowsRemoved.connect(lambda *_: self.invalidate_column_colors())
        self.dataChanged.connect(self._on_data_changed_colors)
        if self._COLOR_INVALIDATE_ON_LAYOUT:
            self.layoutChanged.connect(lambda *_: self.invalidate_column_colors())

    def _color_values(self, column: int) -> ty.Any:
        """Return every value of a column, indexed the same way as ``_color_index``."""
        raise NotImplementedError

    def _color_index(self, row: int) -> int:
        """Map a model row to a position in the values returned by ``_color_values``."""
        return row

    def _resolve_color_column(self, column: int | str) -> int:
        """Resolve a column name or index to a column index."""
        if isinstance(column, str):
            raise KeyError(f"Column {column!r} cannot be resolved by name.")
        return int(column)

    def can_color_column(self, column: int) -> bool:
        """Return whether a column can be colored."""
        return 0 <= column < self.columnCount()

    def is_numeric_column(self, column: int) -> bool:
        """Return whether a column holds numeric values."""
        return is_numeric_values(self._color_values(column))

    def is_column_colored(self, column: int | str) -> bool:
        """Return whether a column has a color mapping."""
        return self._resolve_color_column(column) in self._color_specs

    def set_column_color(self, column: int | str, spec: ColumnColorSpec) -> None:
        """Color a column using an explicit spec."""
        column = self._resolve_color_column(column)
        self._color_specs[column] = spec
        self._color_cache.pop(column, None)
        self._emit_color_changed(column)

    def set_numeric_colormap(
        self,
        column: int | str,
        colormap: str = "viridis",
        vmin: float | None = None,
        vmax: float | None = None,
        vcenter: float | None = None,
    ) -> None:
        """Color a numeric column with a sequential (``vcenter=None``) or diverging colormap."""
        self.set_column_color(column, ColumnColorSpec("numeric", colormap, vmin=vmin, vmax=vmax, vcenter=vcenter))

    def set_categorical_colormap(
        self,
        column: int | str,
        colormap: str = "tab20",
        colors: ty.Mapping[str, str] | None = None,
    ) -> None:
        """Give each unique value of a column its own color, optionally fixing some of them via ``colors``."""
        spec = ColumnColorSpec("categorical", colormap, colors=dict(colors) if colors else None)
        self.set_column_color(column, spec)

    def color_table(
        self,
        colormap_numeric: str = "RdBu_r",
        colormap_categorical: str = "tab20",
        vcenter: float | None = 0.0,
    ) -> None:
        """Color every colorable column, picking numeric or categorical coloring from its values."""
        for column in range(self.columnCount()):
            if not self.can_color_column(column):
                continue
            if self.is_numeric_column(column):
                self.set_numeric_colormap(column, colormap=colormap_numeric, vcenter=vcenter)
            else:
                self.set_categorical_colormap(column, colormap=colormap_categorical)

    def clear_column_colors(self, column: int | str) -> None:
        """Remove the color mapping of a single column."""
        column = self._resolve_color_column(column)
        self._color_specs.pop(column, None)
        self._color_cache.pop(column, None)
        self._emit_color_changed(column)

    def clear_all_colors(self) -> None:
        """Remove every column color mapping."""
        columns = list(self._color_specs)
        self._color_specs.clear()
        self._color_cache.clear()
        for column in columns:
            self._emit_color_changed(column)

    def invalidate_column_colors(self, column: int | None = None) -> None:
        """Drop cached colors so they are recomputed from the current values on the next paint."""
        if column is None:
            self._color_cache.clear()
        else:
            self._color_cache.pop(column, None)

    def _on_data_changed_colors(self, top_left: QModelIndex, bottom_right: QModelIndex, roles: ty.Any = ()) -> None:
        """Invalidate colors of the changed columns unless only colors changed."""
        if roles and {_role_value(role) for role in roles} <= _COLOR_ROLES:
            return
        for column in range(top_left.column(), bottom_right.column() + 1):
            self._color_cache.pop(column, None)

    def _column_color_arrays(self, column: int) -> ColorArrays | None:
        """Return (computing if needed) the background and foreground arrays of a column."""
        if column in self._color_cache:
            return self._color_cache[column]
        spec = self._color_specs.get(column)
        arrays = None
        if spec is not None:
            bg = spec.compute(self._color_values(column))
            if bg is not None:
                arrays = (bg, foreground_from_background(bg))
        self._color_cache[column] = arrays
        return arrays

    def _color_brush(self, row: int, column: int, role: ty.Any) -> QBrush | None:
        """Return the background/foreground brush of a cell, or ``None`` when it is not colored."""
        if column not in self._color_specs:
            return None
        arrays = self._column_color_arrays(column)
        if arrays is None:
            return None
        index = self._color_index(row)
        array = arrays[0] if _role_value(role) == _role_value(Qt.ItemDataRole.BackgroundRole) else arrays[1]
        if not 0 <= index < len(array):
            return None
        rgba = array[index]
        if rgba[3] == 0:
            return None
        return QBrush(QColor(int(rgba[0]), int(rgba[1]), int(rgba[2]), int(rgba[3])))

    def _emit_color_changed(self, column: int) -> None:
        """Repaint a whole column."""
        n_rows = self.rowCount()
        if n_rows == 0:
            return
        self.dataChanged.emit(
            self.index(0, column),
            self.index(n_rows - 1, column),
            [Qt.ItemDataRole.BackgroundRole, Qt.ItemDataRole.ForegroundRole],
        )


def add_color_menu(menu: QMenu, model: ColumnColorModelMixin, column: int) -> QMenu:
    """Append a 'Color' submenu with actions for ``column`` and for the whole table to ``menu``."""
    color_menu = menu.addMenu("Color")
    if model.can_color_column(column):
        if model.is_numeric_column(column):
            action = color_menu.addAction("This column - numeric (diverging, center=0)")
            action.triggered.connect(
                lambda _checked=False: model.set_numeric_colormap(column, colormap="RdBu_r", vcenter=0.0)
            )
            action = color_menu.addAction("This column - numeric (sequential)")
            action.triggered.connect(lambda _checked=False: model.set_numeric_colormap(column, colormap="viridis"))
        else:
            action = color_menu.addAction("This column - categorical (unique values)")
            action.triggered.connect(lambda _checked=False: model.set_categorical_colormap(column))
        action = color_menu.addAction("Clear this column")
        action.setEnabled(model.is_column_colored(column))
        action.triggered.connect(lambda _checked=False: model.clear_column_colors(column))
        color_menu.addSeparator()
    action = color_menu.addAction("Color entire table (auto)")
    action.triggered.connect(lambda _checked=False: model.color_table())
    action = color_menu.addAction("Clear all colors")
    action.triggered.connect(lambda _checked=False: model.clear_all_colors())
    return color_menu


class TableHeaderMenuMixin:
    """Column header context menu with sort, filter and color actions for ``QTableView`` subclasses.

    Call ``_init_header_menu()`` once in ``__init__``. Override ``_can_sort_column``/``_sort_column`` to change
    sorting and ``_add_filter_actions`` to offer filtering. Color actions are shown when the model (or the source
    model behind a proxy) uses ``ColumnColorModelMixin``.
    """

    def _init_header_menu(self: QTableView) -> None:
        """Enable the header context menu."""
        header = self.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._show_header_menu)

    def color_model(self: QTableView) -> ColumnColorModelMixin | None:
        """Return the model that colors cells, looking through proxy models."""
        model = self.model()
        while model is not None and not isinstance(model, ColumnColorModelMixin) and hasattr(model, "sourceModel"):
            model = model.sourceModel()
        return model if isinstance(model, ColumnColorModelMixin) else None

    def _column_label(self: QTableView, column: int) -> str:
        """Return a column header label for menu entries."""
        label = self.model().headerData(column, Qt.Orientation.Horizontal, Qt.ItemDataRole.DisplayRole)
        return str(label) if label not in (None, "") else "column"

    def _can_sort_column(self: QTableView, column: int) -> bool:
        """Return whether the header menu offers sorting of a column."""
        return self.isSortingEnabled()

    def _sort_column(self: QTableView, column: int, order: Qt.SortOrder) -> None:
        """Sort by a column."""
        self.sortByColumn(column, order)

    def _add_filter_actions(self, menu: QMenu, column: int) -> bool:
        """Add filter actions for a column, returning whether any were added."""
        return False

    def _populate_header_menu(self, menu: QMenu, column: int) -> None:
        """Fill the header context menu of a column."""
        label = self._column_label(column)
        if self._can_sort_column(column):
            action = menu.addAction(f"Sort {label} ascending")
            action.triggered.connect(lambda _checked=False: self._sort_column(column, Qt.SortOrder.AscendingOrder))
            action = menu.addAction(f"Sort {label} descending")
            action.triggered.connect(lambda _checked=False: self._sort_column(column, Qt.SortOrder.DescendingOrder))
            menu.addSeparator()
        if self._add_filter_actions(menu, column):
            menu.addSeparator()
        model = self.color_model()
        if model is not None:
            add_color_menu(menu, model, column)

    def _show_header_menu(self: QTableView, position: QPoint) -> None:
        """Show the context menu of the clicked header section."""
        header = self.horizontalHeader()
        column = header.logicalIndexAt(position)
        if column < 0:
            return
        menu = QMenu(self)
        self._populate_header_menu(menu, column)
        if not menu.isEmpty():
            menu.exec(header.viewport().mapToGlobal(position))
        menu.deleteLater()
