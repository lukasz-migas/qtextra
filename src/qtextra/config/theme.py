"""Themes configuration file."""

from __future__ import annotations

import re
import sys
import typing as ty
import warnings
from functools import lru_cache, partial
from itertools import product
from pathlib import Path

import numpy as np
from koyo.json import read_json_data
from koyo.timer import MeasureTimer
from loguru import logger
from psygnal import EventedModel
from pydantic import ConfigDict, ValidationError, field_validator
from pydantic_extra_types.color import Color
from qtpy.QtCore import QDateTime, Qt, QTime, Signal
from qtpy.QtGui import QColor, QPalette
from qtpy.QtWidgets import QApplication, QWidget

from qtextra.assets import THEME_PATH
from qtextra.config.config import ConfigBase, _get_previous_configs
from qtextra.utils.appdirs import USER_CACHE_DIR


def time_to_qt_time(value: str) -> QTime:
    """Parse config time to QTime format."""
    time = QTime()
    try:
        _, _ = value.split(":")
    except ValueError:
        return time
    return time.fromString(value, "HH:mm")


def parse_time(value: str) -> tuple[int, ...]:
    """Parse time."""
    try:
        hh, mm = value.split(":")
        return int(hh), int(mm)
    except ValueError:
        return -1, -1


def get_builtin_theme_data(name: str) -> dict[str, ty.Any]:
    """Load a built-in theme definition from packaged assets."""
    path = THEME_PATH / f"{name}.json"
    theme_data = read_json_data(path)
    if not isinstance(theme_data, dict):
        raise TypeError(f"Theme file must contain a JSON object: {path}")
    return theme_data


DARK_THEME = get_builtin_theme_data("dark")
LIGHT_THEME = get_builtin_theme_data("light")


class Theme(EventedModel):
    """Theme model.

    Attributes
    ----------
    name : str
        Name of the virtual folder where icons will be saved to.
    syntax_style : str
        Name of the console style.
        See for more details: https://pygments.org/docs/styles/
    canvas : Color
        Background color of the canvas.
    background : Color
        Color of the application background.
    foreground : Color
        Color to contrast with the background.
    primary : Color
        Color used to make part of a widget more visible.
    secondary : Color
        Alternative color used to make part of a widget more visible.
    highlight : Color
        Color used to highlight visual element.
    text : Color
        Color used to display text.
    warning : Color
        Color used to indicate something is wrong.
    info : Color
        Color used to indicate informational status.
    current : Color
        Color used to highlight Qt widget.
    """

    model_config = ConfigDict(validate_assignment=True)

    name: str
    type: str
    syntax_style: str
    canvas: Color
    console: Color
    background: Color
    foreground: Color
    primary: Color
    secondary: Color
    highlight: Color
    text: Color
    icon: Color
    warning: Color
    error: Color
    success: Color
    info: Color = Color("rgb(0, 122, 204)")
    current: Color
    progress: Color
    standout: Color
    font_size: str = "14pt"
    header_size: str = "18pt"

    def __getattr__(self, item: str) -> str | Color:
        return getattr(self, item)

    @field_validator(
        "canvas",
        "console",
        "background",
        "foreground",
        "primary",
        "secondary",
        "highlight",
        "text",
        "icon",
        "warning",
        "error",
        "success",
        "info",
        "current",
        "progress",
        "standout",
        mode="before",
    )
    def _validate_color(value) -> Color:
        if isinstance(value, np.ndarray):
            value = value.tolist()
        elif isinstance(value, str):
            value = Color(value).as_hex()
        return Color(value)

    @field_validator("syntax_style", mode="before")
    def _ensure_syntax_style(value: str) -> str:
        from pygments.styles import STYLE_MAP

        assert value in STYLE_MAP, (
            f"Incorrect `syntax_style` value provided. Please use one of the following: {', '.join(STYLE_MAP)}"
        )
        return value

    @field_validator("font_size", "header_size", mode="before")
    def _ensure_font_size(value: int | str) -> str:
        if isinstance(value, int):
            value = str(value)
        value = value.replace("px", "").replace("pt", "")
        if not value.endswith("pt"):
            return value + "pt"
        return value

    @property
    def id(self) -> str:
        """Return theme id."""
        return self.name

    def to_dict(self) -> dict:
        """Export as dictionary."""
        data = {}
        for key, value in self:
            if isinstance(value, Color):
                data[key] = value.as_hex()
            else:
                data[key] = value
        return data


class Themes(ConfigBase):
    """Themes."""

    DEFAULT_CONFIG_NAME = "themes-config.json"
    DEFAULT_CONFIG_GROUPS = ("settings",)
    EXTRA_CONFIG_GROUPS = ("themes",)

    REQUIRED_KEYS = (
        "name",  # name of the theme so the icons can be placed there
        "type",  # type of theme - either dark or light
        "background",  # background color
        "foreground",  # foreground color
        "primary",  # primary color for highlights
        "secondary",  # secondary color for less intense highlights
        "highlight",  # highlight color
        "text",  # color of text
        "icon",  # color of icons
        "warning",  # color of warning
        "error",  # color of error
        "success",  # color of success
        "info",  # color of informational state
        "progress",  # color of progress
        "current",  # color of current item
        "syntax_style",  # used by console
        "console",  # used by console
        "canvas",  # color of the canvas
        "standout",  # standout color
    )

    # event emitted whenever a new theme is added
    evt_theme_added = Signal()
    # event emitted whenever a theme is changed
    evt_theme_changed = Signal()
    # event emitted whenever user changed time check
    evt_update_timer = Signal()
    # event emitted whenever icon color is changed
    evt_theme_icon_changed = Signal()
    # event emitted whenever stylesheets are changed
    evt_qss_changed = Signal()

    def __init__(self):
        super().__init__(None)

        self._theme: str = "light"
        self._sync_with_time: bool = True
        self._light_start_time: str = "08:00"
        self._light_end_time: str = "20:00"
        self.themes: dict[str, Theme] = {}
        self._load_builtin_themes()
        # synchronize our icon with napari icon color
        self.sync_napari_icons()

    def sync_napari_icons(self) -> None:
        """Synchronize napari icon colour with ours, only if napari is already loaded (importing it is slow)."""
        napari_theme = sys.modules.get("napari.utils.theme")
        if napari_theme is None:
            return
        for name in napari_theme._themes:
            napari_theme._themes[name].icon = self.get_hex_color("icon")

    @staticmethod
    def _get_builtin_theme_paths() -> list[Path]:
        """Return built-in theme files in a stable UI order."""
        priority = {
            "light": 0,
            "dark": 1,
        }
        return sorted(THEME_PATH.glob("*.json"), key=lambda path: (priority.get(path.stem, 99), path.stem))

    def _load_builtin_themes(self) -> None:
        """Load built-in themes from asset files."""
        for path in self._get_builtin_theme_paths():
            theme_data = get_builtin_theme_data(path.stem)
            self.add_theme(theme_data["name"], Theme(**theme_data))

    def __getitem__(self, item):
        return self.themes[item]

    @property
    def active(self) -> Theme:
        """Return active theme."""
        return self.themes[self.theme]

    def get_sync_theme(self) -> str:
        """Get theme based on synchronization settings."""
        curr_time: QTime = QDateTime.currentDateTime().time()
        start_time = time_to_qt_time(self.light_start_time)
        end_time = time_to_qt_time(self.light_end_time)
        if start_time <= curr_time <= end_time:
            return "light"
        return "dark"

    def synchronize_theme(self) -> None:
        """Synchronize theme."""
        if self.sync_with_time:
            theme = self.get_sync_theme()
            self.theme = theme

    @property
    def sync_with_time(self) -> bool:
        """Flag to indicate whether theme should be synchronized with time."""
        return self._sync_with_time

    @sync_with_time.setter
    def sync_with_time(self, value: bool):
        self._sync_with_time = value
        self.evt_update_timer.emit()

    @property
    def light_start_time(self) -> str:
        """Get morning time."""
        return self._light_start_time

    @light_start_time.setter
    def light_start_time(self, value: str) -> None:
        self._light_start_time = value
        self.synchronize_theme()

    @property
    def light_end_time(self) -> str:
        """Get evening time."""
        return self._light_end_time

    @light_end_time.setter
    def light_end_time(self, value: str) -> None:
        self._light_end_time = value
        self.synchronize_theme()

    def set_theme(self, value: str) -> None:
        """Set theme."""
        self.theme = value

    @property
    def theme(self) -> str:
        """Get theme."""
        return self._theme

    @theme.setter
    def theme(self, value: str) -> None:
        """Set theme."""
        if self._theme == value:
            return
        if value not in self.themes:
            raise ValueError(f"Unrecognized theme {value}. Available themes are {self.available_themes()}")
        self._theme = value
        # synchronize our icon with napari icon color
        self.sync_napari_icons()
        with MeasureTimer() as timer:
            self.evt_theme_changed.emit()
            self.evt_theme_icon_changed.emit()
        logger.debug(f"Changed theme to '{value}' in {timer()}")

    @staticmethod
    def update_palette() -> None:
        """Get updated palette."""
        qapp = QApplication.instance()
        if qapp is None:
            return
        palette = qapp.palette()
        palette.setColor(QPalette.ColorRole.Link, QColor("#f56833"))
        palette.setColor(QPalette.ColorRole.LinkVisited, QColor("#f56833"))
        qapp.setPalette(palette)

    @property
    def syntax_style(self) -> str:
        """Get syntax style."""
        return self.active.syntax_style

    def get_font_size(self) -> int:
        """Get font size."""
        unit = "pt" if "pt" in self.active.font_size else "px"
        return int(self.active.font_size.split(unit)[0])

    def get_rgb_color(self, name: str) -> str:
        """Get color in the default style."""
        color: Color = getattr(self.active, name)
        return color.as_rgb()

    def get_hex_color(self, name: str) -> str:
        """Get color in hex format."""
        try:
            color: Color = getattr(self.active, name)
            return color.as_hex(format="long")
        except RecursionError:
            warnings.warn(
                f"Failed to get hex color for {name}. This may be caused by a recursive reference in the theme"
                f" configuration.",
                stacklevel=2,
            )
            return "#000000"

    def get_qt_color(self, name: str) -> QColor:
        """Get QColor."""
        color = self.get_hex_color(name)
        return QColor(color)

    @staticmethod
    def get_text_color_for_background(color: str) -> str:
        """Get text color for background."""
        from qtextra.utils.color import get_text_color, rgb_to_hex

        color = QColor(color)
        return rgb_to_hex(get_text_color(color).getRgb())

    def get_theme(
        self,
        theme_name: str | None = None,
        as_dict: bool = False,
    ) -> Theme | dict[str, str]:
        """Get a theme based on its name.

        Parameters
        ----------
        theme_name : str
            Name of requested theme.
        as_dict : bool
            Flag to return as dictionary.

        Returns
        -------
        theme: dict of str: str
            Theme mapping elements to colors. A copy is created
            so that manipulating this theme can be done without
            side effects.
        """
        if theme_name is None:
            theme_name = self.theme
        if theme_name in self.themes:
            theme = self.themes[theme_name]
            _theme = theme.model_copy()
            if as_dict:
                return _theme.to_dict()
            return _theme
        raise ValueError(f"Unrecognized theme {theme_name}. Available themes are {self.available_themes()}")

    @property
    def is_dark(self) -> bool:
        """Check if theme is dark."""
        return self.active.type == "dark"

    def add_theme(self, name: str, theme_data: Theme | dict[str, str], register: bool = False):
        """Add theme."""
        is_new_theme = name not in self.themes
        if name not in self.themes:
            self.add_resource(name)
        if isinstance(theme_data, dict):
            theme_data = Theme(**theme_data)

        self.themes[name] = theme_data
        self.themes[name].events.icon.connect(partial(self._emit_icon_color_change, name), max_args=0)
        self.themes[name].events.connect(self._emit_theme_changed, max_args=0)
        if register:
            self.register_themes([name])
        if is_new_theme:
            self.evt_theme_added.emit()

    def add_resource(self, name: str) -> None:
        """Add resources to QDir."""
        from qtpy.QtCore import QDir

        QDir.addSearchPath(f"theme_{name}", str(self.get_theme_path(name)))
        logger.trace(f"Added '{name}' theme to resources path")

    def register_themes(self, names: list[str] | None = None) -> None:
        """Register themes."""
        from qtextra.icons import build_theme_svgs

        if names is None:
            names = list(self.themes.keys())

        for name in names:
            build_theme_svgs(name)

    def available_themes(self) -> tuple[str, ...]:
        """Get list of available themes."""
        return tuple(self.themes)

    def get_theme_color(self, key: str = "text", theme_name: str | None = None) -> str:
        """Get text color appropriate for the theme."""
        if theme_name is None:
            theme_name = self.theme
        palette = self.themes[theme_name]
        return getattr(palette, key).as_hex()

    def get_theme_stylesheet(self, theme_name: str | None = None) -> str:
        """Get stylesheet."""
        from qtextra.assets import get_stylesheet
        from qtextra.utils.template import template

        if theme_name is None:
            theme_name = self.theme
        palette = self.themes[theme_name].to_dict()
        palette["theme_path"] = self.get_theme_path(theme_name).as_posix()
        stylesheet = get_stylesheet()
        stylesheet = template(stylesheet, **palette)
        return self._resolve_theme_icon_urls(stylesheet, theme_name)

    get_stylesheet = get_theme_stylesheet

    def set_theme_stylesheet(self, widget: QWidget, theme_name: str | None = None) -> None:
        """Set stylesheet on widget."""
        widget.setStyleSheet(self.get_theme_stylesheet(theme_name))

    set_stylesheet = set_theme_stylesheet

    def apply(self, widget: QWidget) -> None:
        """Apply theme on widget."""
        self.set_theme_stylesheet(widget)

    @staticmethod
    def _resolve_theme_icon_urls(stylesheet: str, theme_name: str) -> str:
        """Replace theme search-path URLs with concrete absolute icon paths."""
        theme_path = Themes.get_theme_path(theme_name).as_posix().rstrip("/")
        prefix = f"theme_{theme_name}:"
        stylesheet = stylesheet.replace(f"{prefix}//", f"{theme_path}/")
        stylesheet = stylesheet.replace(f"{prefix}/", f"{theme_path}/")
        return stylesheet.replace(prefix, f"{theme_path}/")

    @staticmethod
    def get_theme_path(theme_name: str) -> Path:
        """Get the path of directory for a given theme name."""
        from qtextra.utils.appdirs import USER_THEME_DIR

        return USER_THEME_DIR / theme_name

    def _get_config_parameters(self, config: dict) -> dict:
        """Get configuration parameters."""
        config["themes"] = {}
        for name, theme in self.themes.items():
            config["themes"][name] = theme.to_dict()
        config["settings"] = {
            "theme": self.theme,
            "sync_with_time": self._sync_with_time,
            "light_start_time": self._light_start_time,
            "light_end_time": self._light_end_time,
        }
        return config

    def get_overrides(self) -> dict[str, dict[str, str]]:
        """Return theme values that differ from the built-in themes.

        Built-in themes only include changed colors, custom themes are returned in full. Font sizes are excluded
        since applications usually manage them separately.
        """
        excluded = {"font_size", "header_size"}
        overrides: dict[str, dict[str, str]] = {}
        for name, theme in self.themes.items():
            data = {key: value for key, value in theme.to_dict().items() if key not in excluded}
            if not (THEME_PATH / f"{name}.json").exists():
                overrides[name] = data
                continue
            builtin = Theme(**get_builtin_theme_data(name)).to_dict()
            changed = {key: value for key, value in data.items() if builtin.get(key) != value}
            if changed:
                overrides[name] = changed
        return overrides

    def apply_overrides(self, overrides: dict[str, dict[str, ty.Any]]) -> None:
        """Apply theme values, e.g. those returned by `get_overrides`; unknown themes are added."""
        self._set_config_parameters({"themes": overrides})

    def _emit_icon_color_change(self, name: str) -> None:
        """Emit icon color change event."""
        self.register_themes([name])
        self.evt_theme_icon_changed.emit()
        logger.debug(f"Updating icon color for '{name}'...")

    def _emit_theme_changed(self) -> None:
        """Emit theme changed event."""
        self.evt_theme_changed.emit()

    def _set_config_parameters(self, config: dict) -> None:
        """Set extra configuration parameters."""
        for config_group_title in ("themes",):
            _config_group = config.get(config_group_title, {})
            for theme_name, theme in _config_group.items():
                try:
                    if theme_name in self.themes:
                        for key, value in theme.items():
                            try:
                                setattr(self.themes[theme_name], key, value)
                            except ValidationError as err:
                                logger.warning(
                                    f"Failed setting of {key} because it did not pass validation."
                                    f"\nFailed with error=`{err}`",
                                )
                    else:
                        self.add_theme(theme_name, theme)
                except ValidationError as err:
                    logger.warning(
                        f"Skipping {theme_name} theme because it did not pass validation.\nFailed with error=`{err}`",
                    )
                except (AttributeError, TypeError, ValueError) as err:
                    logger.warning(f"Could not load theme data for '{theme_name}': {err}")

    def lighten(self, color: str, percentage: float = 10, as_hex: bool = False) -> str:
        """Lighted color."""
        from qtextra.utils.template import lighten

        color = lighten(color, percentage)
        if as_hex:
            color = Color(color).as_hex()
        return color

    def darken(self, color: str, percentage: float = 10, as_hex: bool = False) -> str:
        """Lighted color."""
        from qtextra.utils.template import darken

        color = darken(color, percentage)
        if as_hex:
            color = Color(color).as_hex()
        return color


def get_previous_configs(base_dir: str | None = None, filename: str = "themes-config.json") -> dict[str, str]:
    """Return dictionary of version : path of previous configuration files."""
    return _get_previous_configs(base_dir, filename)


svg_elem = re.compile(r"(<svg[^>]*>)")
svg_style = """<style type="text/css">
path {{fill: {0}; opacity: {1};}}
polygon {{fill: {0}; opacity: {1};}}
circle {{fill: {0}; opacity: {1};}}
rect {{fill: {0}; opacity: {1};}}
</style>"""


def get_theme_cache_dir(theme_name: str) -> Path:
    """Get theme cache directory."""
    return Path(USER_CACHE_DIR) / "_themes" / theme_name


@lru_cache
def get_raw_svg(path: str) -> str:
    """Get and cache SVG XML."""
    return Path(path).read_text()


@lru_cache
def get_colorized_svg(path_or_xml: str | Path, color: str | None = None, opacity=1) -> str:
    """Return a colorized version of the SVG XML at ``path``.

    Raises
    ------
    ValueError
        If the path exists but does not contain valid SVG data.
    """
    path_or_xml = str(path_or_xml)
    xml = path_or_xml if "</svg>" in path_or_xml else get_raw_svg(path_or_xml)
    if not color:
        return xml

    if not svg_elem.search(xml):
        raise ValueError(f"Could not detect svg tag in {path_or_xml!r}")
    # use regex to find the svg tag and insert css right after
    # (the '\\1' syntax includes the matched tag in the output)
    return svg_elem.sub(f"\\1{svg_style.format(color, opacity)}", xml)


def generate_colorized_svgs(
    svg_paths: ty.Iterable[str | Path],
    colors: ty.Iterable[str | tuple[str, str]],
    opacities: ty.Iterable[float] = (1.0,),
    theme_override: dict[str, str] | None = None,
) -> ty.Iterator[tuple[str, str]]:
    """Helper function to generate colorized SVGs.

    This is a generator that yields tuples of ``(alias, icon_xml)`` for every
    combination (Cartesian product) of `svg_path`, `color`, and `opacity`
    provided. It can be used as input to :func:`_temporary_qrc_file`.

    Parameters
    ----------
    svg_paths : Iterable[Union[str, Path]]
        An iterable of paths to svg files
    colors : Iterable[Union[str, Tuple[str, str]]]
        An iterable of colors.  Every icon will be generated in every color. If
        a `color` item is a string, it should be valid svg color style. Items
        may also be a 2-tuple of strings, in which case the first item should
        be an available theme name
        (:func:`~napari.utils.theme.available_themes`), and the second item
        should be a key in the theme (:func:`~napari.utils.theme.get_theme`),
    opacities : Iterable[float], optional
        An iterable of opacities to generate, by default (1.0,) Opacities less
        than one can be accessed in qss with the opacity as a percentage
        suffix, e.g.: ``my_svg_50.svg`` for opacity 0.5.
    theme_override : Optional[Dict[str, str]], optional
        When one of the `colors` is a theme ``(name, key)`` tuple,
        `theme_override` may be used to override the `key` for a specific icon
        name in `svg_paths`.  For example ``{'exclamation': 'warning'}``, would
        use the theme "warning" color for any icon named "exclamation.svg" by
        default `None`

    Yields
    ------
    (alias, xml) : Iterator[Tuple[str, str]]
        `alias` is the name that will used to access the icon in the Qt
        Resource system (such as QSS), and `xml` is the *raw* colorzied SVG
        text (as read from a file, perhaps pre-colored using one of the below
        functions).
    """
    # mapping of svg_stem to theme_key
    theme_override = theme_override or {}

    ALIAS_T = "{color}/{svg_stem}{opacity}.svg"

    for color, path, op in product(colors, svg_paths, opacities):
        clrkey = color
        svg_stem = Path(path).stem
        if isinstance(color, tuple):
            clrkey, theme_key = color
            theme_key = theme_override.get(svg_stem, theme_key)
            color = getattr(THEMES.get_theme(clrkey, False), theme_key).as_hex()
            # convert color to string to fit get_colorized_svg signature

        op_key = "" if op == 1 else f"_{op * 100:.0f}"
        alias = ALIAS_T.format(color=clrkey, svg_stem=svg_stem, opacity=op_key)
        yield alias, get_colorized_svg(path, color, op)


def write_colorized_svgs(
    dest: str | Path,
    svg_paths: ty.Iterable[str | Path],
    colors: ty.Iterable[str | tuple[str, str]],
    opacities: ty.Iterable[float] = (1.0,),
    theme_override: dict[str, str] | None = None,
):
    """Write colorized SVG variants to a destination directory."""
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    svgs = generate_colorized_svgs(
        svg_paths=svg_paths,
        colors=colors,
        opacities=opacities,
        theme_override=theme_override,
    )

    for alias, svg in svgs:
        (dest / Path(alias).name).write_text(svg)


def build_theme_svgs(theme_name: str) -> str:
    """Build theme SVGs."""
    from qtextra.assets import ICONS

    out = get_theme_cache_dir(theme_name)
    write_colorized_svgs(
        out,
        svg_paths=ICONS.values(),
        colors=[(theme_name, "icon")],
        opacities=(0.5, 1),
        theme_override={"warning": "warning", "logo_silhouette": "background"},
    )
    return str(out)


def is_dark() -> bool:
    """Check if theme is dark."""
    return THEMES.is_dark


def get_system_theme() -> ty.Literal["dark", "light"] | None:
    """Return Qt's system color scheme, or None if it is unavailable.

    Qt 6.5 and later expose this hint. An explicit Qt color-scheme override
    may cause it to differ from the system appearance.
    """
    app = QApplication.instance()
    color_scheme = getattr(Qt, "ColorScheme", None)
    if app is None or color_scheme is None:
        return None
    get_scheme = getattr(app.styleHints(), "colorScheme", None)
    if get_scheme is None:
        return None
    scheme = get_scheme()
    if scheme == color_scheme.Dark:
        return "dark"
    if scheme == color_scheme.Light:
        return "light"
    return None


def is_system_dark() -> bool | None:
    """Return whether the system theme is dark, or None if unknown."""
    theme = get_system_theme()
    return theme == "dark" if theme is not None else None


class QtStyler:
    """Styling class for Qt widgets."""

    @classmethod
    def background(cls) -> QColor:
        """The color of the background widget."""
        return THEMES.get_qt_color("background")

    @classmethod
    def background_muted(cls) -> QColor:
        """The color of the highlight widget."""
        color = THEMES.get_qt_color("background")
        return color.lighter(10) if is_dark() else color.darker(20)

    @classmethod
    def foreground(cls) -> QColor:
        """The color of the foreground widget."""
        return THEMES.get_qt_color("foreground")

    @classmethod
    def primary(cls) -> QColor:
        """The color of the primary widget."""
        return THEMES.get_qt_color("primary")

    @classmethod
    def secondary(cls) -> QColor:
        """The color of the secondary widget."""
        return THEMES.get_qt_color("secondary")

    @classmethod
    def highlight(cls) -> QColor:
        """The color of the highlight widget."""
        return THEMES.get_qt_color("highlight")

    @classmethod
    def highlight_muted(cls) -> QColor:
        """The color of the highlight widget."""
        color = THEMES.get_qt_color("highlight")
        return color.darker(20) if is_dark() else color.lighter(50)

    @classmethod
    def text(cls) -> QColor:
        """The color of the text widget."""
        return THEMES.get_qt_color("text")

    @classmethod
    def text_muted(cls) -> QColor:
        """The muted color of the text widget."""
        color = THEMES.get_qt_color("text")
        return color.lighter(50) if is_dark() else color.darker(50)

    @classmethod
    def icon(cls) -> QColor:
        """The color of the icon widget."""
        return THEMES.get_qt_color("icon")

    @classmethod
    def warning(cls) -> QColor:
        """The color of the warning widget."""
        return THEMES.get_qt_color("warning")

    @classmethod
    def error(cls) -> QColor:
        """The color of the error widget."""
        return THEMES.get_qt_color("error")

    @classmethod
    def success(cls) -> QColor:
        """The color of the success widget."""
        return THEMES.get_qt_color("success")

    @classmethod
    def progress(cls) -> QColor:
        """The color of the progress widget."""
        return THEMES.get_qt_color("progress")

    @classmethod
    def current(cls) -> QColor:
        """The color of the current widget."""
        return THEMES.get_qt_color("current")


THEMES: Themes = Themes()
THEMES.register_themes()
