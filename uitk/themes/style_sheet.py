# !/usr/bin/python
# coding=utf-8
import logging
import re
import importlib.resources
from typing import Optional, Tuple, Union
from qtpy import QtWidgets, QtCore, QtGui
import pythontk as ptk
from uitk._bootstrap import Bootstrap
from uitk.managers.settings_manager import SettingsManager

_logger = logging.getLogger(__name__)


class _ActionTokens:
    """A theme's input-feedback tokens (``ACTION_*``, the ``actionState`` QSS)
    read from ``ptk.Palette.status`` -- the ecosystem's one severity scheme --
    so a field marked invalid wears the same error colors as a log or a
    footer. The theme names are Palette's ``STATUS_THEMES`` keys."""

    #: Token stem -> Palette tier.
    TIERS = {"VALID": "success", "INVALID": "error", "WARNING": "warn", "INFO": "info"}

    @classmethod
    def for_theme(cls, theme: str) -> dict:
        status = ptk.Palette.status(theme)
        tokens = {}
        for stem, tier in cls.TIERS.items():
            fg, bg = status[tier]
            tokens[f"ACTION_{stem}_FG"] = str(fg)
            tokens[f"ACTION_{stem}_BG"] = str(bg)
        tokens["ACTION_INACTIVE_FG"] = str(status["locked"][0])
        return tokens


class _ThemeSignalBus(QtCore.QObject):
    """Process-wide emitter backing :attr:`StyleSheet.theme_changed`.

    ``theme_changed`` is connected per-instance (``ui.style.theme_changed``),
    but the classmethod paths (``reload`` / ``set_theme`` / ``set_variable``)
    emit from a throwaway ``StyleSheet()`` instance. Routing every instance's
    signal to one shared bus makes those class-level emits reach subscribers
    connected via any instance.
    """

    # Signal emitted when theme changes: (widget, theme_name, theme_vars)
    theme_changed = QtCore.Signal(object, str, dict)


class StyleSheet(QtCore.QObject, ptk.LoggingMixin):
    """Theme and stylesheet manager with light/dark theme support."""

    # Shared theme-change emitter (see _ThemeSignalBus). Lazily instantiated
    # on first access so importing this module never constructs a QObject.
    _signal_bus: "Union[_ThemeSignalBus, None]" = None

    @staticmethod
    def repolish_tree(root: QtWidgets.QWidget) -> None:
        """Force re-evaluation of property-selector QSS for *root* and children.

        Dynamic-property rules (``[class="..."]``) are only re-matched on an
        ``unpolish``/``polish`` cycle — a property stamped after a widget's first
        polish leaves stale metrics until then (show performs the cycle
        implicitly, which is why post-show measurements differ from pre-show
        ones: the init-flash mechanism). Call this after stamping style-bearing
        properties and BEFORE measuring size hints, so first measurements are
        final. ``QStyle.polish`` is per-widget, so the tree is walked explicitly;
        cheap for row/menu-scale trees.
        """
        for w in [root] + root.findChildren(QtWidgets.QWidget):
            try:
                # NOT w.style(): uitk widgets attach a StyleSheet manager as the
                # instance attribute ``style`` (e.g. Menu.__init__), shadowing
                # QWidget.style() — the unbound base-class call bypasses that.
                style = QtWidgets.QWidget.style(w)
                style.unpolish(w)
                style.polish(w)
            except RuntimeError:
                pass  # C++ side died mid-walk

    @classmethod
    def _theme_signal_bus(cls) -> "_ThemeSignalBus":
        """Return the process-wide theme-change signal bus (creating it once)."""
        if StyleSheet._signal_bus is None:
            StyleSheet._signal_bus = _ThemeSignalBus()
        return StyleSheet._signal_bus

    @property
    def theme_changed(self):
        """Signal ``(widget, theme_name, theme_vars)`` emitted after a style applies.

        Backed by a shared bus so subscribers connected to *any* instance
        (``ui.style.theme_changed.connect(...)``) also receive the emits made
        from the classmethod paths (``reload`` / ``set_theme`` / ``set_variable``),
        which run on a throwaway instance.
        """
        return StyleSheet._theme_signal_bus().theme_changed

    themes = {
        "light": {
            # Surfaces
            "PANEL_BACKGROUND": "rgb(70,70,70)",
            # Window chrome (Header / Footer bands). Its own token rather than
            # PANEL_BACKGROUND because that one also paints scrollbars,
            # toolboxes, menubars and group titles — thinning it to make the
            # chrome glassy would wash all of those out. Note the alpha
            # composites over the window body fill (WINDOW_BACKGROUND, painted
            # across the full central-widget rect), not the desktop: it blends
            # the band toward the body tone and can never read as more
            # see-through than the window itself.
            "CHROME_BACKGROUND": "rgba(70,70,70,150)",
            "WINDOW_BACKGROUND": "rgba(80,80,80,170)",
            # Context-menu ground.  OPAQUE where WINDOW_BACKGROUND is
            # not: a menu is its own top-level popup, so it composites
            # over the desktop rather than over a window body, and an
            # alpha there reads as see-through instead of glassy.
            "MENU_BACKGROUND": "rgb(80,80,80)",
            "WIDGET_BACKGROUND": "rgb(125,125,125)",
            # How far a tinted widget's ground (``set_tinted``) moves from
            # WIDGET_BACKGROUND toward TEXT_COLOR, in percent.
            "TINT_OFFSET": "10%",
            "WIDGET_BACKGROUND_HOVER": "rgb(140,140,140)",
            "DISABLED_BACKGROUND": "rgb(85,85,85)",
            "ALTERNATE_BACKGROUND": "rgba(255,255,255,10)",
            "TREE_ALTERNATE_BG": "rgb(127,127,127)",
            # Text
            "TEXT_COLOR": "rgb(255,255,255)",
            "TEXT_HOVER": "rgb(255,255,255)",
            "TEXT_CHECKED": "rgb(255,255,255)",
            "TEXT_DISABLED": "rgba(150,150,150,175)",
            # Accents
            "BUTTON_HOVER": "rgb(100,130,150)",  # Desaturated blue
            "BUTTON_CHECKED": "rgb(165,135,110)",  # Further desaturated orange
            "PROGRESS_BAR_COLOR": "rgb(0,160,208)",
            # Borders + shape
            "BORDER_COLOR": "rgb(40,40,40)",
            "BORDER_HOVER": "rgba(255,255,255,110)",
            # Outline of an item view's check box -- always drawn, whatever
            # BORDER_W says: the box IS the control, not chrome.
            "INDICATOR_BORDER": "rgb(40,40,40)",
            "BORDER_W": "1px",
            "RADIUS": "4px",
            # A dialog card's (message boxes, quick input): a top-level popup
            # on MENU_BACKGROUND, so its edge is its own, whatever BORDER_W says.
            "DIALOG_BORDER": "rgb(40,40,40)",
            "DIALOG_RADIUS": "6px",
            # Metrics (layout, themeable)
            "COMBOBOX_ITEM_HEIGHT": "19px",  # min row height of popup items
            "TEXT_INSET": "2px",  # horizontal text inset shared by labels/inputs
            # Selection (text-selection inside inputs)
            "SELECTION_BG": "rgba(70,70,70,100)",
            "SELECTION_FG": "rgb(255,255,190)",
            # Status (input feedback)
            **_ActionTokens.for_theme("light"),
            # Misc (Python-consumed)
            "ICON_COLOR": "rgb(255,255,255)",
            "LINK_COLOR": "rgb(130,170,210)",
            # Blur the desktop seen through a translucent WINDOW_BACKGROUND
            # ("on"/"off"): frosted glass rather than see-through. Top-level
            # windows (and the popup menus they open) only, where the desktop
            # can blur (Bootstrap.blurs).
            "WINDOW_BLUR": "on",
            # WINDOW_BACKGROUND's alpha, in percent, while the blur is on:
            # under 100% shows more of the frosted desktop. The blur itself
            # has no strength to set; unblurred, the fill keeps its alpha.
            "WINDOW_BLUR_OPACITY": "60%",
            # The soft drop shadow under every floating surface: windows,
            # menus, flyouts, popups (StyleSheet.window_shadow), "on"/"off".
            # SIZE is the px it fades out over past the window, dropped a
            # quarter of that so the light reads as coming from above.
            # OPACITY is how dark it is (CSS-like: half of it at the window
            # edge); a fainter shadow keeps its reach.
            "WINDOW_SHADOW": "on",
            "WINDOW_SHADOW_SIZE": "18px",
            "WINDOW_SHADOW_OPACITY": "67%",
        },
        "dark": {
            # Surfaces
            "PANEL_BACKGROUND": "rgba(105,105,105,100)",
            "CHROME_BACKGROUND": "rgba(105,105,105,60)",
            "WINDOW_BACKGROUND": "rgba(100,100,100,125)",
            # Matches the sequencer's hardcoded QMenu ground (#333 in
            # ``widgets/sequencer/_data.py``) so the two menu systems
            # read as one surface; change them together.
            "MENU_BACKGROUND": "rgb(51,51,51)",
            "WIDGET_BACKGROUND": "rgb(60,60,60)",
            "TINT_OFFSET": "10%",
            "WIDGET_BACKGROUND_HOVER": "rgb(78,78,78)",
            "DISABLED_BACKGROUND": "rgb(85,85,85)",
            "ALTERNATE_BACKGROUND": "rgba(255,255,255,8)",
            "TREE_ALTERNATE_BG": "rgb(70,70,70)",
            # Text
            "TEXT_COLOR": "rgb(220,220,220)",
            "TEXT_HOVER": "rgb(255,255,255)",
            "TEXT_CHECKED": "rgb(255,255,255)",
            "TEXT_DISABLED": "rgb(150,150,150)",
            # Accents
            "BUTTON_HOVER": "rgb(100,130,150)",  # Desaturated blue
            "BUTTON_CHECKED": "rgb(165,135,100)",  # Further desaturated orange
            "PROGRESS_BAR_COLOR": "rgb(0,160,208)",
            # Borders + shape
            "BORDER_COLOR": "rgb(40,40,40)",
            "BORDER_HOVER": "rgba(255,255,255,110)",
            "INDICATOR_BORDER": "rgb(130,130,130)",
            "BORDER_W": "0px",  # Dark theme defaults borderless for a softer look.
            "RADIUS": "1px",
            "DIALOG_BORDER": "rgb(78,78,78)",
            "DIALOG_RADIUS": "6px",
            # Metrics (layout, themeable)
            "COMBOBOX_ITEM_HEIGHT": "19px",  # min row height of popup items
            "TEXT_INSET": "2px",  # horizontal text inset shared by labels/inputs
            # Selection (text-selection inside inputs)
            "SELECTION_BG": "rgba(80,80,80,100)",
            "SELECTION_FG": "rgb(255,255,190)",
            # Status (input feedback)
            **_ActionTokens.for_theme("dark"),
            # Misc (Python-consumed)
            "ICON_COLOR": "rgb(220,220,220)",
            "LINK_COLOR": "rgb(130,170,210)",
            "WINDOW_BLUR": "on",
            "WINDOW_BLUR_OPACITY": "60%",
            "WINDOW_SHADOW": "on",
            "WINDOW_SHADOW_SIZE": "18px",
            "WINDOW_SHADOW_OPACITY": "82%",
        },
        # Accessibility default: WCAG-minded high-contrast dark. Opaque
        # surfaces (no translucency — it degrades legibility over busy
        # viewports), white text on near-black (~18:1+), every control
        # outlined in white, and a yellow hover/selection indicator.
        # Accents are chosen to keep >=4.5:1 against white text.
        "high-contrast": {
            # Surfaces
            "PANEL_BACKGROUND": "rgb(0,0,0)",
            # Opaque by design — translucency is dropped here for the same
            # reason every other surface in this theme drops it (legibility
            # over busy viewports); the chrome reads via its bold title and
            # outlined buttons, not a tinted band.
            "CHROME_BACKGROUND": "rgb(0,0,0)",
            "WINDOW_BACKGROUND": "rgb(0,0,0)",
            "MENU_BACKGROUND": "rgb(0,0,0)",
            "WIDGET_BACKGROUND": "rgb(16,16,16)",
            "TINT_OFFSET": "10%",
            "WIDGET_BACKGROUND_HOVER": "rgb(48,48,48)",
            "DISABLED_BACKGROUND": "rgb(26,26,26)",
            "ALTERNATE_BACKGROUND": "rgba(255,255,255,24)",
            "TREE_ALTERNATE_BG": "rgb(26,26,26)",
            # Text
            "TEXT_COLOR": "rgb(255,255,255)",
            "TEXT_HOVER": "rgb(255,255,255)",
            "TEXT_CHECKED": "rgb(255,255,255)",
            "TEXT_DISABLED": "rgb(163,163,163)",  # >=7:1 on the disabled bg
            # Accents
            "BUTTON_HOVER": "rgb(0,96,192)",  # ~6.5:1 under white text
            "BUTTON_CHECKED": "rgb(153,68,0)",  # ~6.6:1 under white text
            "PROGRESS_BAR_COLOR": "rgb(0,200,255)",
            # Borders + shape
            "BORDER_COLOR": "rgb(255,255,255)",
            "BORDER_HOVER": "rgb(255,255,0)",
            "INDICATOR_BORDER": "rgb(255,255,255)",
            "BORDER_W": "1px",
            "RADIUS": "2px",
            "DIALOG_BORDER": "rgb(255,255,255)",
            "DIALOG_RADIUS": "4px",
            # Metrics (layout, themeable)
            "COMBOBOX_ITEM_HEIGHT": "22px",  # larger hit target
            "TEXT_INSET": "3px",
            # Selection (text-selection inside inputs)
            "SELECTION_BG": "rgb(255,255,0)",
            "SELECTION_FG": "rgb(0,0,0)",
            # Status (input feedback)
            **_ActionTokens.for_theme("high-contrast"),
            # Misc (Python-consumed)
            "ICON_COLOR": "rgb(255,255,255)",
            "LINK_COLOR": "rgb(77,166,255)",
            "WINDOW_BLUR": "off",  # opaque surfaces: nothing shows through to blur
            "WINDOW_BLUR_OPACITY": "100%",
            # Separation here is the white outline every surface wears; a
            # soft shadow would only blur that hard edge.
            "WINDOW_SHADOW": "off",
            "WINDOW_SHADOW_SIZE": "18px",
            "WINDOW_SHADOW_OPACITY": "100%",
        },
    }

    # Token substitution: ``{TOKEN_NAME}`` where TOKEN_NAME is UPPER_SNAKE.
    # Anchored so QSS rule-block braces ``{`` followed by whitespace/newline
    # never match.
    _token_pat = re.compile(r"\{([A-Z_][A-Z0-9_]*)\}")

    # Accent colors that get a derived ``<NAME>_TINT`` companion — consumed
    # by ``::selected:hover`` / ``::checked:hover`` rules so the hover state
    # of a highlighted item shifts subtly without losing the accent hue.
    # Internal: not exposed via ``themes`` / ``get_variables`` / ``set_variable``.
    # ``PANEL_BACKGROUND`` is also tinted: its ``_TINT`` is the slider handle's
    # resting color, a hair brighter than the panel so the knob reads as grabbable.
    # ``WIDGET_BACKGROUND_HOVER``'s is a dialog card's hovered button, which rests
    # on the plain one.
    _tint_sources = (
        "BUTTON_HOVER",
        "BUTTON_CHECKED",
        "PANEL_BACKGROUND",
        "WIDGET_BACKGROUND_HOVER",
    )
    _derived_token_suffixes = ("_TINT",)
    # Derived tokens with explicit (non-suffix) names — kept separate because
    # their names share suffixes (``_BACKGROUND``) with real exposed tokens.
    # ``WINDOW_FILL`` is WINDOW_BACKGROUND as a window paints it: thinned to
    # WINDOW_BLUR_OPACITY while the desktop behind it blurs.
    # The glyph of a switch: ``ICON_CHECKED`` while on, the check color made
    # readable on the button's ground (:meth:`readable`); ``ICON_OFF`` while off,
    # the ground lifted toward the icon color (:attr:`_icon_off_mix`), so it
    # stays dim whatever the theme, the icon color or an override of either.
    # ``TINTED_BACKGROUND`` is a tinted widget's ground: WIDGET_BACKGROUND moved
    # TINT_OFFSET toward the text drawn on it -- the one direction in which a
    # shift shows on any ground, where a ``_TINT``'s white is lost on a pale one.
    _derived_token_names = (
        "DISABLED_CHECKED_BACKGROUND",
        "WINDOW_FILL",
        "ICON_CHECKED",
        "ICON_OFF",
        "TINTED_BACKGROUND",
    )
    _icon_off_mix = 0.45
    # Disabled-but-checked background: the disabled background nudged a little
    # toward the checked accent, so a checked toggle that's been disabled reads
    # as *disabled with a hint of checked* rather than fully active.
    _disabled_checked_mix = 0.22
    _rgb_pat = re.compile(
        r"rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)\s*(?:,\s*([\d.]+)\s*)?\)"
    )

    @classmethod
    def _is_derived_token(cls, name: str) -> bool:
        """True if ``name`` is a derived token managed by ``_derive_internal_vars``.

        Used to reject user overrides on internal tokens — those would be
        silently overwritten on the next assembly pass.
        """
        return name in cls._derived_token_names or any(
            name.endswith(s) for s in cls._derived_token_suffixes
        )

    @classmethod
    def _tint(cls, color_str: str, mix: float = 0.12) -> str:
        """Subtly lighten ``color_str`` by mixing toward white.

        ``mix`` is the white-blend ratio (0.0 = unchanged, 1.0 = white).
        Preserves the input format (``rgb``/``rgba``, else ``#rrggbb``/
        ``#aarrggbb``) and the alpha channel. Returns ``color_str``
        unchanged if the format isn't recognized.
        """
        return cls._blend(color_str, "rgb(255,255,255)", mix)

    @classmethod
    def _parse_color(cls, s: str):
        """``(r, g, b, alpha, fmt)`` for a color as Qt reads it, or None.

        ``rgb()``/``rgba()`` is ``fmt="rgb"`` with its own alpha text; any
        other form Qt names -- ``#rgb``, ``#rrggbb``, ``#aarrggbb`` (alpha
        FIRST, as Qt reads it), a color name -- is ``fmt="hex"`` with its
        alpha as two hex digits. ``alpha`` is None when the color has none
        (opaque).
        """
        s = s.strip()
        m = cls._rgb_pat.fullmatch(s)
        if m:
            return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4), "rgb"
        color = QtGui.QColor(s)
        if not color.isValid():
            return None
        a = color.alpha()
        return (
            color.red(),
            color.green(),
            color.blue(),
            (None if a == 255 else f"{a:02x}"),
            "hex",
        )

    @staticmethod
    def _alpha(color) -> float:
        """The 0-255 alpha of a :meth:`_parse_color` result, as Qt reads it:
        an ``rgba()`` alpha that is a decimal or at most 1 is a fraction
        (``0.5`` paints 127, ``1`` opaque), any other integer 0-255, and a
        color without alpha is opaque."""
        alpha, fmt = color[3], color[4]
        if alpha is None:
            return 255.0
        if fmt == "hex":
            return float(int(alpha, 16))
        a = float(alpha)
        return a * 255 if "." in alpha or a <= 1 else a

    @classmethod
    def _scale_alpha(cls, color_str: str, factor: float) -> str:
        """``color_str`` with its alpha (:meth:`_alpha`) multiplied by
        ``factor``, as ``rgba()`` -- alpha 1 written as a fraction, which Qt
        would read as opaque. Returns ``color_str`` unchanged if it can't be
        parsed.
        """
        color = cls._parse_color(color_str)
        if not color:
            return color_str
        r, g, b = color[:3]
        n = max(0, min(255, round(cls._alpha(color) * factor)))
        return f"rgba({r},{g},{b},{'0.004' if n == 1 else n})"

    @classmethod
    def _blend(cls, base_str: str, accent_str: str, mix: float = 0.5) -> str:
        """Mix ``base_str`` toward ``accent_str`` by ``mix`` (0=base, 1=accent).

        Linear RGB interpolation; the result keeps ``base``'s format and alpha.
        Returns ``base_str`` unchanged if either color can't be parsed.
        """
        base, accent = cls._parse_color(base_str), cls._parse_color(accent_str)
        if not base or not accent:
            return base_str
        r = round(base[0] + (accent[0] - base[0]) * mix)
        g = round(base[1] + (accent[1] - base[1]) * mix)
        b = round(base[2] + (accent[2] - base[2]) * mix)
        if base[4] == "rgb":
            return (
                f"rgba({r},{g},{b},{base[3]})"
                if base[3] is not None
                else f"rgb({r},{g},{b})"
            )
        return f"#{base[3] or ''}{r:02x}{g:02x}{b:02x}"

    @classmethod
    def _derive_internal_vars(cls, theme_vars: dict) -> None:
        """Inject derived-only tokens into ``theme_vars``.

        Called right before QSS template assembly so the derived values always
        track the resolved sources (base + global overrides + widget overrides
        + kwargs): the ``<NAME>_TINT`` hover companions,
        ``DISABLED_CHECKED_BACKGROUND`` (disabled bg nudged toward the checked
        accent — see :attr:`_disabled_checked_mix`), ``ICON_CHECKED`` and
        ``ICON_OFF`` and ``TINTED_BACKGROUND`` (see
        :attr:`_derived_token_names`), and ``WINDOW_FILL``
        (WINDOW_BACKGROUND at WINDOW_BLUR_OPACITY of its alpha while the
        theme blurs on a desktop that can; as authored otherwise).
        """
        for name in cls._tint_sources:
            base = theme_vars.get(name)
            if base:
                theme_vars[f"{name}_TINT"] = cls._tint(base)
        disabled = theme_vars.get("DISABLED_BACKGROUND")
        checked = theme_vars.get("BUTTON_CHECKED")
        if disabled and checked:
            theme_vars["DISABLED_CHECKED_BACKGROUND"] = cls._blend(
                disabled, checked, cls._disabled_checked_mix
            )
        icon, ground = theme_vars.get("ICON_COLOR"), theme_vars.get("WIDGET_BACKGROUND")
        if checked and ground:
            theme_vars["ICON_CHECKED"] = cls.readable(checked, ground)
        if icon and ground:
            theme_vars["ICON_OFF"] = cls._blend(ground, icon, cls._icon_off_mix)
        text = theme_vars.get("TEXT_COLOR")
        if ground and text:
            offset = cls.percent(theme_vars.get("TINT_OFFSET"), default=0.0)
            theme_vars["TINTED_BACKGROUND"] = cls._blend(ground, text, offset / 100)
        fill = theme_vars.get("WINDOW_BACKGROUND")
        if fill is not None:
            if cls.is_on(theme_vars.get("WINDOW_BLUR")) and Bootstrap.blurs():
                opacity = cls.percent(theme_vars.get("WINDOW_BLUR_OPACITY"))
                fill = cls._scale_alpha(fill, opacity / 100)
            theme_vars["WINDOW_FILL"] = fill

    _qss_cache: dict[str, str] = {}
    # Parsed-template cache: cache_key -> [literal, TOKEN, literal, TOKEN, ...].
    # Built once per (package, resource) on first load; assembly is then a
    # single ``''.join`` of dict lookups, replacing N full-string ``str.replace``
    # passes (one per token) with one pass.
    _template_cache: dict[str, list[str]] = {}
    # Track current theme per widget for icon color lookups
    _widget_themes: dict = {}
    # Track configuration for reloading
    _widget_configs: dict = {}
    # Track custom overrides
    _global_overrides: dict = {}
    _widget_overrides: dict = {}
    _settings = None  # the store, opened on first use (_store)
    _settings_loaded = False

    @classmethod
    def _store(cls) -> SettingsManager:
        """Where the overrides are saved."""
        if StyleSheet._settings is None:
            # v3: token-set cleanup (drops + renames + adds). v2 left on disk.
            StyleSheet._settings = SettingsManager(
                org="uitk", app="GlobalStyle", namespace="overrides_v3"
            )
        return StyleSheet._settings

    @classmethod
    def _forget_store(cls) -> None:
        """Read the overrides again at the next use: another store has taken the
        place of the one they came from (:class:`uitk.testing.TestSandbox`)."""
        StyleSheet._settings, StyleSheet._settings_loaded = None, False
        StyleSheet._global_overrides = {}

    @classmethod
    def _ensure_settings_loaded(cls):
        """Lazy load settings from persistent storage."""
        if not cls._settings_loaded:
            stored_overrides = cls._store().value("global", {})
            if stored_overrides and isinstance(stored_overrides, dict):
                cls._global_overrides.update(stored_overrides)
            # Initialize structure for known themes if missing
            for theme_name in cls.themes:
                if theme_name not in cls._global_overrides:
                    cls._global_overrides[theme_name] = {}
            cls._settings_loaded = True

    def __init__(
        self, parent: Union[QtWidgets.QWidget, None] = None, log_level: str = "WARNING"
    ):
        StyleSheet._ensure_settings_loaded()
        super().__init__(parent)
        self.logger.setLevel(log_level)

    @classmethod
    def get_icon_color(cls, widget: QtWidgets.QWidget = None) -> str:
        """Get the icon color for a widget based on its current theme.

        Args:
            widget: The widget to get icon color for. If None, returns default.

        Returns:
            Hex color string for icons (e.g., "#ffffff")
        """
        # Resolved through get_variable so global/widget ICON_COLOR overrides
        # win over the base theme value (icons created after an override must
        # pick it up, not the un-overridden default).
        return cls.resolve_variable("ICON_COLOR", widget, "#888888")

    @classmethod
    def resolve_variable(
        cls, name: str, widget: QtWidgets.QWidget = None, default: str = ""
    ) -> str:
        """*name* as *widget* wears it: resolved for the theme of *widget* or
        its nearest themed ancestor -- an unregistered child, or a popup
        window, inherits its owner's theme through the stylesheet cascade.

        Parameters:
            name: Variable name.
            widget: Where to start the walk up the parent chain.
            default: Returned when no ancestor is themed or the value is empty.

        Returns:
            The resolved value, or *default*. Overrides are included, as is a
            per-call token *widget* or its ancestor was styled with
            (``style.set(..., WINDOW_BLUR="off")``), as :meth:`set` applies it.
        """
        w = widget
        while w is not None:
            if w in cls._widget_themes:
                kwargs = cls._widget_configs.get(w, {}).get("kwargs", {})
                if name in kwargs:
                    return str(kwargs[name]) or default
                if cls._is_derived_token(name):
                    value = cls._derived_value(name, cls._widget_themes[w], w, kwargs)
                    return value or default
                return cls.get_variable(name, cls._widget_themes[w], w) or default
            w = w.parent() if hasattr(w, "parent") else None
        return default

    @classmethod
    def _derived_value(cls, name: str, theme: str, widget=None, kwargs=None) -> str:
        """Derived token *name* as :meth:`set` assembles it for *theme*: from
        the theme, its overrides, *widget*'s and the per-call *kwargs*."""
        cls._ensure_settings_loaded()
        theme_vars = cls.themes.get(theme, {}).copy()
        theme_vars.update(cls._global_overrides.get(theme, {}))
        if widget is not None and widget in cls._widget_overrides:
            theme_vars.update(cls._widget_overrides[widget])
        for k, v in (kwargs or {}).items():
            if k in theme_vars:
                theme_vars[k] = str(v)
        cls._derive_internal_vars(theme_vars)
        return theme_vars.get(name, "")

    #: The least contrast a glyph keeps against the ground it is drawn on:
    #: WCAG 2.1's for graphics (1.4.11).
    GLYPH_CONTRAST = 3.0

    @classmethod
    def readable(cls, color: str, ground: str, contrast: float = None) -> str:
        """*color* as a glyph drawn on *ground* wears it.

        The color itself where it stands *contrast* off the ground (default
        :attr:`GLYPH_CONTRAST`); else blended toward white or black, whichever
        gets there sooner, just far enough. An accent made to be a fill under
        white text (``BUTTON_CHECKED``) can sit so near the ground's lightness
        that as a glyph it vanishes. The shorter way keeps most of its hue, and on
        a mid-gray ground it is the dark way, away from the light glyphs beside
        it, which the light way would turn it into.

        Parameters:
            color: Any form :meth:`_parse_color` reads.
            ground: The color the glyph is drawn on.
            contrast: The ratio to reach (WCAG 2.1).

        Returns:
            ``#rrggbb``, or *color* as given where either is no color.
        """
        rgb, back = cls._parse_color(color or ""), cls._parse_color(ground or "")
        if not rgb or not back:
            return color
        floor = cls.GLYPH_CONTRAST if contrast is None else contrast
        rgb = rgb[:3]
        if cls._contrast(rgb, back) < floor:
            steps = [
                tuple(round(c + (e - c) * step / 40) for c in rgb)
                for step in range(1, 41)
                for e in (0, 255)
            ]
            rgb = next(
                (s for s in steps if cls._contrast(s, back) >= floor),
                max(steps, key=lambda s: cls._contrast(s, back)),
            )
        return "#{:02x}{:02x}{:02x}".format(*rgb)

    @staticmethod
    def _luminance(rgb) -> float:
        """WCAG 2.1's relative luminance of an ``(r, g, b)`` in 0-255."""
        linear = ptk.Color.linear_from_srgb([c / 255 for c in rgb[:3]])
        return sum(w * c for w, c in zip(ptk.Color.REC709_LUMINANCE, linear))

    @classmethod
    def _contrast(cls, a, b) -> float:
        """WCAG 2.1's contrast ratio of two colors: ``(r, g, b)`` tuples or any
        form :meth:`_parse_color` reads; 1.0 where either is none."""
        a, b = (cls._parse_color(c) if isinstance(c, str) else c for c in (a, b))
        if not a or not b:
            return 1.0
        la, lb = sorted((cls._luminance(a), cls._luminance(b)), reverse=True)
        return (la + 0.05) / (lb + 0.05)

    @classmethod
    def theme_of(cls, widget: QtWidgets.QWidget = None, default: str = "dark") -> str:
        """The theme *widget* or its nearest themed ancestor wears, else
        *default* -- what a dialog opened from it should wear too."""
        while widget is not None:
            if widget in cls._widget_themes:
                return cls._widget_themes[widget]
            widget = widget.parent() if hasattr(widget, "parent") else None
        return default

    @classmethod
    def link_color(cls, widget: QtWidgets.QWidget = None) -> str:
        """The ``LINK_COLOR`` of *widget*'s theme, for the HTML it shows.

        Qt gives a link the APPLICATION palette's blue as it parses the HTML:
        neither a style sheet rule nor the widget's own palette changes it
        (measured, Qt 6.10), so the color goes into the markup
        (``RichTextFormatter.format(link_color=)``) or the document's default
        style sheet.
        """
        default = cls.themes["dark"]["LINK_COLOR"]
        return cls.resolve_variable("LINK_COLOR", widget, default)

    #: The style uitk's style sheet draws over, in every host. Qt draws what a
    #: sheet leaves undefined (an unstyled sub-control, a metric, a polish
    #: side effect) with the widget's base style, which is otherwise the
    #: HOST's: Maya's own style in Maya, ``windows11`` in Blender and in a
    #: standalone app. So the same panel drew different corners, indicators,
    #: tabs and indents per host. Fusion: the one Qt ships on every platform.
    BASE_STYLE = "Fusion"
    _base_style = None

    @classmethod
    def base_style(cls) -> QtWidgets.QStyle:
        """The shared :attr:`BASE_STYLE` instance (made once, owned by the
        application so it outlives every widget drawn with it)."""
        from qtpy import shiboken

        style = cls._base_style
        if style is None or not shiboken.isValid(style):  # or gone with an app
            style = QtWidgets.QStyleFactory.create(cls.BASE_STYLE)
            app = QtWidgets.QApplication.instance()
            if app is not None:
                style.setParent(app)
            cls._base_style = style
        return style

    @classmethod
    def pin_base_style(cls, widget: QtWidgets.QWidget) -> None:
        """Draw *widget* over :meth:`base_style` instead of the host's style.

        Per widget, never the application's (that would restyle the host).
        Its children inherit the pin through the style sheet's style, popups
        included -- until one calls ``setStyleSheet`` itself: Qt then draws it
        over the host style again. So a widget given a sheet of its own (or a
        copy of its parent's) is pinned first, as ``TreeWidget``, the option
        box, the flyout sublists and the switchboard dialogs do. A widget that
        set a style of its own (``ComboBox``'s Fusion proxy) keeps it.
        """
        if not widget.testAttribute(QtCore.Qt.WA_SetStyle):
            widget.setStyle(cls.base_style())

    @classmethod
    def window_blur(cls, widget: QtWidgets.QWidget) -> bool:
        """Whether *widget*'s ``WINDOW_BLUR`` is on, through its theme or its
        owner's -- the resolver a popup window hands ``Bootstrap.set_blur``."""
        return cls.is_on(cls.resolve_variable("WINDOW_BLUR", widget))

    # Style classes whose window paints no surface -- a gesture page whose
    # buttons float over the desktop. A shadow there would outline an
    # invisible rectangle, so they cast none.
    _shadowless_classes = ("transparentBgNoBorder", "translucentBgNoBorder")

    # The one style class whose window is rounded (``DIALOG_RADIUS``).
    _ROUNDED_CLASS = "DialogCard"

    @classmethod
    def window_shadow(
        cls, widget: QtWidgets.QWidget
    ) -> Optional[Tuple[QtGui.QColor, int, int]]:
        """The theme's drop shadow for *widget*'s window, through its theme or
        its owner's -- the resolver :meth:`cast_shadow` hands
        ``Bootstrap.set_shadow``.

        Read from ``WINDOW_SHADOW`` (on/off), ``WINDOW_SHADOW_SIZE`` (its
        reach in px) and ``WINDOW_SHADOW_OPACITY`` (the black's alpha, in
        percent). Its corners are the window's: square, as uitk windows are
        (``RADIUS`` rounds controls), or ``DIALOG_RADIUS`` round on a dialog
        card. A cut-out rounder than its window would leave a sliver of shadow
        showing through each corner.

        Returns:
            ``(QColor, size_px, radius_px)``, or None for no shadow: it is off, its
            size or opacity is 0, nothing above *widget* is themed, or
            *widget* wears a surfaceless style class.
        """
        config = cls._widget_configs.get(widget)
        if config and config.get("style_class") in cls._shadowless_classes:
            return None
        if not cls.is_on(cls.resolve_variable("WINDOW_SHADOW", widget)):
            return None
        size = cls._leading_int(cls.resolve_variable("WINDOW_SHADOW_SIZE", widget))
        opacity = cls.percent(cls.resolve_variable("WINDOW_SHADOW_OPACITY", widget))
        alpha = min(255, round(opacity * 255 / 100))
        if size <= 0 or alpha <= 0:
            return None
        radius = 0
        if cls._ROUNDED_CLASS in str(widget.property("class") or "").split():
            radius = cls._leading_int(cls.resolve_variable("DIALOG_RADIUS", widget))
        return QtGui.QColor(0, 0, 0, alpha), size, radius

    @classmethod
    def cast_shadow(cls, widget: QtWidgets.QWidget) -> bool:
        """Give *widget*'s window the theme's drop shadow (:meth:`window_shadow`).

        The one call for anything that floats over another window: a styled
        window (:meth:`set` makes it), a promoted popup, a context menu, or a
        combo box's dropdown. The theme is re-read each time the window shows,
        so a theme change reaches it. A framed window, or one on a desktop
        without shadows (``Bootstrap.shadows()``), casts none.

        A ``QMenu``'s submenus are popups of their own: each casts it too,
        found as the menu opens (so a submenu added up to then is included).

        Returns:
            Whether the window casts a shadow as it stands.
        """
        if isinstance(widget, QtWidgets.QMenu) and not widget.property(
            cls._SHADOW_SUBMENUS
        ):
            widget.setProperty(cls._SHADOW_SUBMENUS, True)
            widget.aboutToShow.connect(lambda: cls._cast_submenu_shadows(widget))
        return Bootstrap.set_shadow(widget, cls.window_shadow)

    #: Marks a ``QMenu`` whose submenus :meth:`cast_shadow` follows.
    _SHADOW_SUBMENUS = "uitk_shadow_submenus"

    @classmethod
    def _cast_submenu_shadows(cls, menu: QtWidgets.QMenu) -> None:
        """The shadow on *menu*'s submenus, as it opens."""
        for sub in menu.findChildren(QtWidgets.QMenu):
            cls.cast_shadow(sub)

    @classmethod
    def _stamp_theme(cls, theme: str, widget: QtWidgets.QWidget = None):
        """Record *theme* on a widget's (or every widget's) config — no reload.

        Split out of :meth:`set_theme` so callers that already own a reload
        pass (see :meth:`set_theme_overrides`) can re-theme without paying a
        second one.
        """
        targets = [widget] if widget else list(cls._widget_configs.keys())
        for w in targets:
            if w in cls._widget_configs:
                cls._widget_configs[w]["theme"] = theme

    @classmethod
    def set_theme(cls, theme: str, widget: QtWidgets.QWidget = None):
        """Set a new theme for a specific widget or all registered widgets.

        Args:
            theme: Name of the theme to apply (e.g. "light", "dark")
            widget: Specific widget to update. If None, updates all registered widgets.
        """
        # One reload pass AFTER all configs are stamped — reload() groups
        # widgets by config, so the shared QSS is assembled once per group
        # instead of once per widget (the old per-widget loop).
        cls._stamp_theme(theme, widget)
        cls.reload(widget)

    @classmethod
    def _store_theme_overrides(cls, theme: str, overrides: Union[dict, None]):
        """Validate *theme*, then replace and persist its global override set.

        The shared, reload-free core of :meth:`set_theme_overrides` and
        :meth:`apply_theme`, so each public entry point pays exactly one
        reload pass. Unknown and derived token names are dropped.
        """
        cls._ensure_settings_loaded()
        if theme not in cls.themes:
            raise ValueError(f"Unknown theme {theme!r}. Available: {list(cls.themes)}")
        if overrides is None:
            return
        cls._global_overrides[theme] = {
            k: str(v)
            for k, v in overrides.items()
            if k in cls.themes[theme] and not cls._is_derived_token(k)
        }
        cls._store().setValue("global", cls._global_overrides)

    @classmethod
    def set_theme_overrides(
        cls,
        theme: str,
        overrides: Union[dict, None],
        widget: QtWidgets.QWidget = None,
    ):
        """Replace *theme*'s global override set (persisted) and refresh only
        widgets already wearing that theme.

        The scoped counterpart to :meth:`apply_theme`: it updates and persists
        one theme's overrides and reloads, but never switches the base theme of
        any widget other than *widget* — so editing a theme in the
        ``StyleEditor`` cannot pull unrelated live windows onto it. Unknown /
        derived tokens are dropped.

        Args:
            theme: Name of the base theme (a key of :attr:`themes`).
            overrides: The new global override set for *theme*, replacing the
                current one. ``None`` leaves overrides untouched.
            widget: Optionally switch just this widget onto *theme* as part of
                the same reload pass — an editor previewing the theme it edits,
                without the global re-theme :meth:`apply_theme` performs.
        """
        cls._store_theme_overrides(theme, overrides)
        if widget is not None:
            cls._stamp_theme(theme, widget)
        cls.reload()

    @classmethod
    def apply_theme(cls, theme: str, overrides: Union[dict, None] = None):
        """Switch every registered widget to *theme* in one pass.

        The engine-level primitive behind named theme presets: optionally
        **replaces** the theme's global overrides (an empty dict clears them —
        the pure base theme), persists them, then re-themes all registered
        widgets. Use :meth:`set_theme_overrides` to edit a theme without
        dragging every window onto it.

        Args:
            theme: Name of the base theme (a key of :attr:`themes`).
            overrides: When given, the new global override set for *theme*
                (replacing the current one). Unknown and derived token
                names are dropped. ``None`` leaves overrides untouched.
        """
        cls._store_theme_overrides(theme, overrides)
        cls.set_theme(theme)

    @classmethod
    def reload(cls, widget: QtWidgets.QWidget = None):
        """Reload the style for a specific widget or all registered widgets.

        Widgets are grouped by ``(theme, resource, package, kwargs)`` so each
        unique configuration's QSS is assembled exactly once per call — large
        registries with a shared theme pay the template-apply cost once, not
        N times. Widgets with per-widget overrides take the slow path since
        their theme_vars dict is unique.

        Args:
            widget: Specific widget to reload. If None, reloads all registered widgets.
        """
        targets = [widget] if widget else list(cls._widget_configs.keys())
        styler = cls()
        # Per-call cache: (theme, resource, package, frozenset(kwargs.items())) -> qss_final
        assembled: dict = {}

        for w in targets:
            if w not in cls._widget_configs:
                continue
            config = cls._widget_configs[w].copy()
            kwargs = config.pop("kwargs", {})

            # Per-widget overrides break sharing — fall through to the slow path.
            if w in cls._widget_overrides:
                try:
                    styler.set(w, **config, **kwargs)
                except RuntimeError:
                    cls._widget_configs.pop(w, None)
                continue

            key = (
                config["theme"],
                config["resource"],
                config["package"],
                frozenset(kwargs.items()),
            )
            qss_final = assembled.get(key)
            if qss_final is None:
                theme_vars = cls.themes.get(config["theme"], {}).copy()
                if config["theme"] in cls._global_overrides:
                    theme_vars.update(cls._global_overrides[config["theme"]])
                for k, v in kwargs.items():
                    if k in theme_vars:
                        theme_vars[k] = str(v)
                # Derive into theme_vars here — it's not emitted from this
                # path (the slow path in ``set`` handles signal emission
                # with its own derivation-free dict).
                cls._derive_internal_vars(theme_vars)
                parts = cls._get_template(config["resource"], config["package"])
                qss_final = cls._apply_template(parts, theme_vars)
                assembled[key] = qss_final

            try:
                styler.set(w, **config, **kwargs, _qss_final=qss_final)
            except RuntimeError:
                cls._widget_configs.pop(w, None)

    @classmethod
    def clear_caches(cls) -> None:
        """Drop QSS + parsed-template caches.

        Call after editing ``style.qss`` during a dev session so the next
        ``reload()`` re-reads from disk and rebuilds its template.
        """
        cls._qss_cache.clear()
        cls._template_cache.clear()

    @classmethod
    def set_variable(
        cls,
        name: str,
        value: Union[str, QtGui.QColor, None],
        theme: str = "light",
        widget: QtWidgets.QWidget = None,
    ):
        """Set a theme variable override.

        Args:
            name: The variable name (e.g. "BUTTON_HOVER").
            value: The value. If None, the override is removed.
            theme: The theme to modify (e.g. "light"). Defaults to "light" for global fallback.
            widget: If provided, override only for this widget. Otherwise global for the theme.
        """
        cls._ensure_settings_loaded()
        if cls._is_derived_token(name):
            raise ValueError(
                f"{name!r} is a derived token (auto-computed from a base "
                f"accent). Override the source token instead."
            )
        if value is None:
            if widget:
                if (
                    widget in cls._widget_overrides
                    and name in cls._widget_overrides[widget]
                ):
                    del cls._widget_overrides[widget][name]
                    cls.reload(widget)
            else:
                if (
                    theme in cls._global_overrides
                    and name in cls._global_overrides[theme]
                ):
                    del cls._global_overrides[theme][name]
                    # Update settings
                    cls._store().setValue("global", cls._global_overrides)
                    cls.reload()
            return

        val_str = value
        if hasattr(value, "name"):  # Handle QColor
            if value.alpha() == 255:
                # Use hex for opaque colors to keep strings short/readable
                val_str = value.name()
            else:
                val_str = f"rgba({value.red()},{value.green()},{value.blue()},{value.alpha()})"
        elif hasattr(value, "toRgb"):  # Handle other Qt color objects
            c = value.toRgb()
            if c.alpha() == 255:
                val_str = c.name()
            else:
                val_str = f"rgba({c.red()},{c.green()},{c.blue()},{c.alpha()})"
        elif not isinstance(value, str):
            val_str = str(value)

        if widget:
            if widget not in cls._widget_overrides:
                cls._widget_overrides[widget] = {}
                # Ensure cleanup
                try:
                    widget.destroyed.connect(
                        lambda obj: cls._widget_overrides.pop(obj, None)
                    )
                except (AttributeError, RuntimeError):
                    pass
            cls._widget_overrides[widget][name] = val_str
            cls.reload(widget)
        else:
            if theme not in cls._global_overrides:
                cls._global_overrides[theme] = {}
            cls._global_overrides[theme][name] = val_str
            # Update settings
            cls._store().setValue("global", cls._global_overrides)
            cls.reload()

    @classmethod
    def get_variable(
        cls, name: str, theme: str = "light", widget: QtWidgets.QWidget = None
    ) -> str:
        """Get a theme variable value, resolving overrides.

        Args:
            name: Variable name.
            theme: Base theme name.
            widget: Context widget for checking overrides.
        """
        cls._ensure_settings_loaded()
        # Check widget override
        if widget and widget in cls._widget_overrides:
            if name in cls._widget_overrides[widget]:
                return cls._widget_overrides[widget][name]

        # Check global override for specific theme
        if theme in cls._global_overrides and name in cls._global_overrides[theme]:
            return cls._global_overrides[theme][name]

        if cls._is_derived_token(name):  # made from the others, never stored
            return cls._derived_value(name, theme, widget)

        # Check base theme
        return cls.themes.get(theme, {}).get(name, "")

    @classmethod
    def get_variable_px(
        cls,
        name: str,
        theme: str = "light",
        widget: QtWidgets.QWidget = None,
        default: Union[int, None] = None,
    ) -> Union[int, None]:
        """Get a length token as an integer pixel value.

        Parses the leading integer of a length variable (e.g. ``"19px"`` →
        ``19``). Returns ``default`` if the variable is unset or non-numeric.
        Single source of truth for token → px conversion so consumers
        (popup delegates, the style editor's px spin boxes, …) don't each
        re-implement the parse.

        Args:
            name: Variable name (e.g. ``"COMBOBOX_ITEM_HEIGHT"``).
            theme: Base theme name.
            widget: Context widget for checking overrides.
            default: Returned when the value is missing/unparseable.
        """
        return cls._leading_int(cls.get_variable(name, theme, widget), default)

    @staticmethod
    def _leading_int(value, default=0):
        """The leading integer of a length token (``"19px"`` -> ``19``), or
        *default* when it has none."""
        m = re.match(r"\s*(-?\d+)", str(value or ""))
        return int(m.group(1)) if m else default

    @staticmethod
    def is_on(value) -> bool:
        """Parse a switch token (e.g. ``WINDOW_BLUR``): ``"on"``/``"true"``/
        ``"yes"``/``"1"`` are on, anything else (``"off"``, unset) is off."""
        return str(value or "").strip().lower() in ("on", "true", "yes", "1")

    @staticmethod
    def percent(value, default: float = 100.0) -> float:
        """Parse a percent token (e.g. ``WINDOW_BLUR_OPACITY``) to its leading
        number: ``"80%"`` -> ``80.0``; *default* when it has none."""
        m = re.match(r"\s*(\d+(?:\.\d+)?)", str(value or ""))
        return float(m.group(1)) if m else default

    @classmethod
    def get_variables(cls, theme: str = "light") -> list[str]:
        """Get list of available theme variables."""
        return list(cls.themes.get(theme, {}).keys())

    @classmethod
    def export_overrides(cls) -> dict:
        """Export the current global overrides as a plain dict.

        Returns a deep copy of ``{theme_name: {var: value, ...}, ...}``
        suitable for JSON serialization.
        """
        cls._ensure_settings_loaded()
        import copy

        return copy.deepcopy(cls._global_overrides)

    @classmethod
    def import_overrides(cls, data: dict) -> None:
        """Bulk-replace global overrides from a dict and reload once.

        Args:
            data: A ``{theme_name: {var: value, ...}, ...}`` dict.
                  Keys not present in *data* are cleared.
        """
        cls._ensure_settings_loaded()
        cls._global_overrides.clear()
        for theme_name, overrides in data.items():
            if isinstance(overrides, dict):
                cls._global_overrides[theme_name] = dict(overrides)
        cls._store().setValue("global", cls._global_overrides)
        cls.reload()

    @classmethod
    def reset_overrides(cls, widget: QtWidgets.QWidget = None):
        """Clear overrides.

        Args:
            widget: If provided, clear only this widget's overrides.
                    If None, clear ALL overrides (global and all widgets).
        """
        cls._ensure_settings_loaded()
        if widget:
            if widget in cls._widget_overrides:
                del cls._widget_overrides[widget]
                cls.reload(widget)
        else:
            cls._widget_overrides.clear()
            cls._global_overrides.clear()
            # Clear settings
            cls._store().clear("global")
            cls.reload()

    @classmethod
    def _load_qss_file(
        cls, resource: str = "style.qss", package: str = "uitk.themes"
    ) -> str:
        """Read a QSS resource from a package, caching the result.

        Classmethod (not instance method) so callers like ``_get_template``
        don't have to instantiate ``cls()`` — instance creation triggers
        ``_ensure_settings_loaded`` and QObject init for no benefit when
        all we need is the file contents.
        """
        cache_key = f"{package}:{resource}"
        if cache_key not in cls._qss_cache:
            try:
                with (
                    importlib.resources.files(package)
                    .joinpath(resource)
                    .open("r", encoding="utf-8") as f
                ):
                    cls._qss_cache[cache_key] = f.read()
            except Exception as e:
                _logger.error(f"Failed to load QSS from {package}/{resource} ({e})")
                raise
        return cls._qss_cache[cache_key]

    @classmethod
    def _get_template(
        cls, resource: str = "style.qss", package: str = "uitk.themes"
    ) -> list[str]:
        """Return a parsed-template list for ``package/resource``.

        The list alternates literal chunks and token names:
        ``[literal, TOKEN, literal, TOKEN, ..., literal]``. Even indices are
        literals, odd indices are token names looked up against ``theme_vars``.
        """
        cache_key = f"{package}:{resource}"
        parts = cls._template_cache.get(cache_key)
        if parts is None:
            qss = cls._load_qss_file(resource, package)
            parts = cls._token_pat.split(qss)
            cls._template_cache[cache_key] = parts
        return parts

    @staticmethod
    def _apply_template(parts: list[str], theme_vars: dict) -> str:
        """Assemble a QSS string from a parsed template and a vars dict.

        Unknown tokens are left as ``{TOKEN}`` literals so missing vars are
        visible in the applied QSS rather than silently producing an empty
        substitution. Tokens inside commented-out QSS blocks are substituted
        too — harmless since the surrounding ``/* ... */`` still parses as
        a comment after substitution.
        """
        return "".join(
            p if i % 2 == 0 else theme_vars.get(p, "{" + p + "}")
            for i, p in enumerate(parts)
        )

    @staticmethod
    def _set_class_property(widget: QtWidgets.QWidget, style_class: str):
        widget.setProperty("class", style_class)
        if isinstance(widget, QtWidgets.QMainWindow) and widget.centralWidget():
            widget.centralWidget().setProperty("class", style_class)

    @ptk.listify
    def set(
        self,
        widget: Union[QtWidgets.QWidget, None] = None,
        theme: str = "light",
        style_class: str = "",
        recursive: bool = False,
        resource: str = "style.qss",
        package: str = "uitk.themes",
        _qss_final: Union[str, None] = None,
        **kwargs,
    ):
        """Apply a themed stylesheet to ``widget`` and register it for reloads.

        Args:
            widget: Target. Defaults to ``self.parent()`` if a QWidget.
            theme: Theme name (key of :attr:`themes`).
            style_class: Optional ``class`` property to set on the widget.
            recursive: If True, apply to every QWidget descendant.
            resource, package: Locate the QSS file via importlib.resources.
            _qss_final: **Internal.** Precomputed QSS string from
                :meth:`reload`'s group-by-config fast path. When supplied,
                template assembly is skipped — the widget must NOT have
                per-widget overrides (caller is responsible for filtering),
                otherwise the precomputed QSS won't reflect them.
            **kwargs: Per-call token overrides; keys matching theme vars
                replace those vars for this widget only (not persisted).
        """
        if widget is None:
            if isinstance(self.parent(), QtWidgets.QWidget):
                widget = self.parent()
            else:
                raise ValueError(
                    f"No valid QWidget found for styling (self={self}, parent={self.parent()})"
                )

        if not isinstance(widget, QtWidgets.QWidget):
            self.logger.error(f"Invalid datatype for widget: {type(widget)}")
            raise ValueError(f"Expected QWidget, got {type(widget)}.")

        if not style_class:
            default_class = getattr(widget, "_default_style_class", "")
            if default_class:
                style_class = default_class

        if style_class:
            self._set_class_property(widget, style_class)
            self.logger.debug(
                f"Set style class '{style_class}' on widget: {widget.objectName()}"
            )

        try:
            # Prepare theme variables with overrides
            theme_vars = self.themes.get(theme, {}).copy()
            # Apply global overrides for this theme
            if theme in self._global_overrides:
                theme_vars.update(self._global_overrides[theme])

            # Apply widget-specific overrides
            if widget in self._widget_overrides:
                theme_vars.update(self._widget_overrides[widget])
            # Apply kwargs overrides (if any match theme keys)
            for k, v in kwargs.items():
                if k in theme_vars:  # treat kwargs as overrides if they match keys
                    theme_vars[k] = str(v)

            # Reuse a precomputed QSS string if the caller (typically
            # ``reload()``) has already assembled it for our config group.
            # Derive internal tints into a scratch dict so the signal payload
            # below carries only user-facing tokens.
            if _qss_final is None:
                assembly_vars = theme_vars.copy()
                self._derive_internal_vars(assembly_vars)
                parts = self._get_template(resource, package)
                qss_final = self._apply_template(parts, assembly_vars)
            else:
                qss_final = _qss_final
            self.logger.debug(
                f"Applying QSS to widget '{widget.objectName()}':\n---BEGIN QSS---\n{qss_final}\n---END QSS---"
            )
            self.pin_base_style(widget)
            widget.setStyleSheet(qss_final)
            if widget.isWindow():
                Bootstrap.set_blur(widget, self.is_on(theme_vars.get("WINDOW_BLUR")))
            self.logger.info(
                f"Applied QSS style to widget: {widget.objectName()} (theme='{theme}', class='{style_class}')"
            )

            # Track theme for this widget
            StyleSheet._widget_themes[widget] = theme

            # Track configuration for reloading
            if widget not in StyleSheet._widget_configs:
                try:
                    widget.destroyed.connect(
                        lambda obj: StyleSheet._widget_themes.pop(obj, None)
                    )
                    widget.destroyed.connect(
                        lambda obj: StyleSheet._widget_configs.pop(obj, None)
                    )
                except (AttributeError, RuntimeError):
                    pass

            StyleSheet._widget_configs[widget] = {
                "theme": theme,
                "style_class": style_class,
                "recursive": recursive,
                "resource": resource,
                "package": package,
                "kwargs": kwargs,
            }
            # After registering: the shadow resolves through this config.
            if widget.isWindow():
                self.cast_shadow(widget)

            # Update default icon color and refresh icons for this widget tree
            # Use resolved color from theme_vars to ensure overrides are respected
            icon_color = theme_vars.get("ICON_COLOR", "#888888")
            from uitk.managers.icon_manager import IconManager

            IconManager.set_default_color(icon_color)
            IconManager.update_widget_icons(widget, icon_color)

            # Emit signal for any custom handlers
            self.theme_changed.emit(widget, theme, theme_vars)

        except Exception as e:
            self.logger.error(
                f"Failed to apply QSS style to {widget.objectName()}: {e}"
            )
            raise

        if recursive:
            for child in widget.findChildren(QtWidgets.QWidget):
                self.logger.debug(
                    f"Recursively setting style on: {child.objectName()} ({type(child).__name__})"
                )
                self.set(
                    child,
                    theme=theme,
                    recursive=False,
                    resource=resource,
                    package=package,
                    **kwargs,
                )


# --------------------------------------------------------------------------------------------

if __name__ == "__main__":
    ...

# --------------------------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------------------------
