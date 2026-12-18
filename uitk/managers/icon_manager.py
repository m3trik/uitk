# !/usr/bin/python
# coding=utf-8
import logging
import re
import weakref
from qtpy import QtGui, QtCore, QtWidgets
import importlib.resources
from pathlib import Path

from uitk.managers.icon_map import IconMap


class _HoverLight(QtCore.QObject):
    """Redraws one button's glyph as the pointer comes and goes, for
    :meth:`IconManager.light_on_hover`. The button owns it."""

    _KINDS = (
        QtCore.QEvent.Enter,
        QtCore.QEvent.Leave,
        QtCore.QEvent.EnabledChange,
    )

    def __init__(self, button):
        super().__init__(button)
        button.installEventFilter(self)

    def eventFilter(self, watched, event) -> bool:
        if event.type() in self._KINDS:
            IconManager._redraw_widget(watched)
        return False


class IconManager:
    """Theme-aware SVG icon loader with caching and color customization.

    Features:
        - SVG colorization with proper handling of fill/stroke attributes
        - High-DPI aware icon rendering with smooth scaling
        - Efficient caching with LRU-style eviction
        - Weak references for widget tracking to prevent memory leaks
        - Multiple icon states support (normal, disabled, active, selected)
        - Each name drawn through :attr:`icon_map`, the application's or one button's own
    """

    _MAX_CACHE_SIZE = 500  # Maximum number of cached icons
    _cache = {}
    _cache_order = []  # Track access order for LRU eviction
    _icon_dirs = []  # List of extra Path objects to search before defaults
    _svg_cache = {}  # Cache for raw SVG content
    #: Names with no file, each warned about once: a blank button is otherwise the only sign.
    _warned_names = set()
    _widget_icons = weakref.WeakValueDictionary()  # Weak refs to widgets
    _widget_icon_info = {}  # Icon settings keyed by id(widget)
    _default_color = None  # Default icon color (set by theme)
    _last_update_color = {}  # Track last color applied per widget
    #: Opacity of a disabled widget's glyph: it recedes in its own color. Left
    #: to the style, the generated pixmap keeps full opacity and is retinted
    #: from the palette, which barely dims a light glyph on a dark ground.
    DISABLED_OPACITY = 0.35
    #: Which drawing a name shows; a change to it redraws every live icon.
    icon_map = IconMap(on_changed=lambda: IconManager.redraw())
    #: The dynamic property holding the key of a button that may have a drawing
    #: of its own (:meth:`name_button`).
    BUTTON_PROPERTY = "iconButton"
    #: The dynamic property of a button that lights (:meth:`light_on_hover`).
    HOVER_PROPERTY = "iconLightsOnHover"
    #: How far toward white a glyph in a color of its own lights.
    HOVER_TINT = 0.4
    #: label -> (set_label_icon's arguments, the text it left on the label)
    _label_icons = weakref.WeakKeyDictionary()

    @classmethod
    def set_default_color(cls, color: str):
        """Set the default icon color for icons created without explicit color.

        This is typically called when a theme is applied.
        """
        color = cls._normalize_color(color)
        if cls._default_color != color:
            cls._default_color = color
            # Clear caches to force re-creation with new color
            cls._cache.clear()
            cls._cache_order.clear()
            cls._last_update_color.clear()

    @staticmethod
    def _normalize_color(color: str) -> str:
        """Normalize color to lowercase hex format for consistent comparison.

        Converts rgb(r,g,b), rgba(r,g,b,a), and named colors to #rrggbb format.
        """
        if not color:
            return color

        color = color.strip().lower()

        # Already hex format - normalize to 6-digit
        if color.startswith("#"):
            if len(color) == 4:  # #rgb -> #rrggbb
                return f"#{color[1] * 2}{color[2] * 2}{color[3] * 2}"
            return color[:7]  # Strip alpha if present (#rrggbbaa -> #rrggbb)

        # Convert rgb(r,g,b) or rgba(r,g,b,a) to hex
        match = re.match(
            r"rgba?\s*\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*[\d.]+)?\s*\)", color
        )
        if match:
            r, g, b = int(match.group(1)), int(match.group(2)), int(match.group(3))
            return f"#{r:02x}{g:02x}{b:02x}"

        # Return as-is if can't parse (could be a named color)
        return color

    @classmethod
    def register_icon_dir(cls, path):
        """Register an additional icon directory (searched first)."""
        path = Path(path)
        if path not in cls._icon_dirs:
            cls._icon_dirs.insert(0, path)  # Insert at front for precedence
            # A newly-registered dir may override already-resolved names, and
            # the name-keyed caches (_svg_cache, _cache) are consulted before
            # _icon_dirs — drop them so the next get()/_load_svg_content re-resolves.
            cls.clear_cache()

    @classmethod
    def names(cls) -> list:
        """Every drawing there is to show, sorted: uitk's set and each
        registered folder's (:meth:`register_icon_dir`)."""
        folders = [Path(__file__).parent.parent / "icons", *cls._icon_dirs]
        return sorted({path.stem for folder in folders for path in folder.glob("*.svg")})

    @classmethod
    def name_button(cls, widget, key: str) -> None:
        """Let *widget* have a drawing of its own, mapped under *key*.

        The switchboard names each button a panel's Slots class handles,
        ``"<panel>/<objectName>"``. The buttons uitk adds to every panel (its
        header's, its option boxes') have no key: theirs is the application's.
        """
        widget.setProperty(cls.BUTTON_PROPERTY, key)
        cls._redraw_widget(widget)  # its icon may have been set already

    @classmethod
    def buttons(cls) -> dict:
        """The live buttons that have a key and show an icon: ``{key: widget}``.
        A panel and its submenu may each hold one of a key; one stands for both."""
        found = {}
        for widget in list(cls._widget_icons.values()):
            try:
                key = widget.property(cls.BUTTON_PROPERTY)
            except RuntimeError:  # its C++ side is gone
                continue
            if key:
                found[key] = widget
        return found

    @classmethod
    def resolve(cls, name: str, button: str = None) -> str:
        """The drawing icon *name* shows, or shows on *button* (:attr:`icon_map`).

        Parameters:
            name: The icon name code asks for.
            button: A button's key (:meth:`name_button`), for its own mapping.

        Returns:
            The first mapped drawing that has a file; *name* when none has.
        """
        picks = cls.icon_map.candidates(name, button)
        if picks == [name]:
            return name
        return next((pick for pick in picks if cls._load_svg_content(pick)), name)

    @classmethod
    def _evict_cache_if_needed(cls):
        """Evict oldest cache entries if cache exceeds max size."""
        while len(cls._cache) > cls._MAX_CACHE_SIZE and cls._cache_order:
            oldest_key = cls._cache_order.pop(0)
            cls._cache.pop(oldest_key, None)

    @classmethod
    def _load_svg_content(cls, name: str) -> str:
        """Load raw SVG content from file."""
        if name in cls._svg_cache:
            return cls._svg_cache[name]

        svg_content = None

        # 1. Check any registered custom icon directories
        for icon_dir in cls._icon_dirs:
            file_path = icon_dir / f"{name}.svg"
            if file_path.exists():
                svg_content = file_path.read_text(encoding="utf-8")
                break

        # 2. Package resources
        if svg_content is None:
            try:
                icon_path = importlib.resources.files("uitk.icons") / f"{name}.svg"
                with importlib.resources.as_file(icon_path) as file_path:
                    svg_content = Path(file_path).read_text(encoding="utf-8")
            except Exception:
                pass

        # 3. Fallback: local dev path
        if svg_content is None:
            icon_dir = Path(__file__).parent.parent / "icons"
            file_path = icon_dir / f"{name}.svg"
            if file_path.exists():
                svg_content = file_path.read_text(encoding="utf-8")

        # A miss too: a name mapped to another application's drawing is looked
        # up on every draw. ``clear_cache`` (a newly registered folder) asks again.
        cls._svg_cache[name] = svg_content
        return svg_content

    @classmethod
    def _colorize_svg(cls, svg_content: str, color: str) -> str:
        """Replace colors in SVG content with the specified color.

        Handles:
        - fill="..." and stroke="..." attributes (except 'none' and 'transparent')
        - currentColor values
        - Inline styles with fill: and stroke:
        - Preserves opacity values
        """
        if not svg_content or not color:
            return svg_content

        # Patterns to preserve (don't colorize these)
        preserve_values = {"none", "transparent"}

        # Replace fill attribute colors (preserve none/transparent)
        def replace_fill(match):
            value = match.group(1).lower().strip()
            if value in preserve_values:
                return match.group(0)
            return f'fill="{color}"'

        def replace_stroke(match):
            value = match.group(1).lower().strip()
            if value in preserve_values:
                return match.group(0)
            return f'stroke="{color}"'

        # Replace fill="..." except none/transparent
        svg_content = re.sub(r'fill="([^"]*)"', replace_fill, svg_content)

        # Replace stroke="..." except none/transparent
        svg_content = re.sub(r'stroke="([^"]*)"', replace_stroke, svg_content)

        # Replace currentColor with the target color
        svg_content = re.sub(
            r"\bcurrentColor\b", color, svg_content, flags=re.IGNORECASE
        )

        # Handle inline styles: style="...fill:#xxx..." and style="...stroke:#xxx..."
        def replace_style_colors(match):
            style = match.group(1)
            # Replace fill: color in style (but not fill-opacity, fill-rule, etc.)
            style = re.sub(
                r"fill\s*:\s*(?!none|transparent)[^;\"]+",
                f"fill:{color}",
                style,
                flags=re.IGNORECASE,
            )
            # Replace stroke: color in style
            style = re.sub(
                r"stroke\s*:\s*(?!none|transparent)[^;\"]+",
                f"stroke:{color}",
                style,
                flags=re.IGNORECASE,
            )
            return f'style="{style}"'

        svg_content = re.sub(r'style="([^"]*)"', replace_style_colors, svg_content)

        return svg_content

    @classmethod
    def _get_device_pixel_ratio(cls) -> float:
        """Get the device pixel ratio for high-DPI scaling."""
        app = QtWidgets.QApplication.instance()
        if app:
            # Try to get from primary screen
            try:
                screen = app.primaryScreen()
                if screen:
                    return screen.devicePixelRatio()
            except Exception:
                pass
        return 1.0

    @classmethod
    def _create_icon_from_svg(
        cls, svg_content: str, size: tuple, for_states: bool = True
    ) -> QtGui.QIcon:
        """Create a QIcon from SVG content string with high-DPI support.

        Args:
            svg_content: The SVG XML content
            size: Requested logical size (width, height)
            for_states: If True, also adds the Disabled-mode pixmap (the glyph
                at :attr:`DISABLED_OPACITY`)

        Returns:
            QIcon with proper scaling and anti-aliasing
        """
        if not svg_content:
            return QtGui.QIcon()

        from qtpy import QtSvg

        svg_data = svg_content.encode("utf-8")
        renderer = QtSvg.QSvgRenderer(QtCore.QByteArray(svg_data))

        if not renderer.isValid():
            return QtGui.QIcon()

        icon = QtGui.QIcon()
        dpr = cls._get_device_pixel_ratio()

        # Create pixmaps at multiple scales for high-DPI displays
        scales = [1.0]
        if dpr > 1.0:
            scales.append(dpr)
        if dpr > 1.5:
            scales.append(2.0)

        for scale in scales:
            # Calculate physical pixel size
            physical_size = QtCore.QSize(int(size[0] * scale), int(size[1] * scale))

            pixmap = QtGui.QPixmap(physical_size)
            pixmap.fill(QtCore.Qt.transparent)
            pixmap.setDevicePixelRatio(scale)

            painter = QtGui.QPainter(pixmap)
            # Enable anti-aliasing and smooth transformations
            painter.setRenderHint(QtGui.QPainter.Antialiasing, True)
            painter.setRenderHint(QtGui.QPainter.SmoothPixmapTransform, True)

            # Calculate viewport to maintain aspect ratio. In LOGICAL pixels:
            # the painter already scales by the pixmap's ratio, so a physical
            # rect drew the glyph `scale` times too large, cropped.
            width, height = float(size[0]), float(size[1])
            svg_size = renderer.defaultSize()
            if svg_size.isValid() and svg_size.width() > 0 and svg_size.height() > 0:
                # Scale SVG to fit while maintaining aspect ratio
                svg_aspect = svg_size.width() / svg_size.height()
                target_aspect = width / height

                if svg_aspect > target_aspect:
                    # SVG is wider - fit to width
                    new_height = width / svg_aspect
                    y_offset = (height - new_height) / 2
                    target_rect = QtCore.QRectF(0, y_offset, width, new_height)
                else:
                    # SVG is taller - fit to height
                    new_width = height * svg_aspect
                    x_offset = (width - new_width) / 2
                    target_rect = QtCore.QRectF(x_offset, 0, new_width, height)

                renderer.render(painter, target_rect)
            else:
                renderer.render(painter)

            painter.end()

            # Add for normal mode
            icon.addPixmap(pixmap, QtGui.QIcon.Normal, QtGui.QIcon.Off)
            if for_states:
                icon.addPixmap(
                    cls._faded(pixmap, cls.DISABLED_OPACITY),
                    QtGui.QIcon.Disabled,
                    QtGui.QIcon.Off,
                )

        return icon

    @staticmethod
    def _faded(pixmap: QtGui.QPixmap, opacity: float) -> QtGui.QPixmap:
        """*pixmap* drawn at *opacity* onto a transparent copy of its size."""
        faded = QtGui.QPixmap(pixmap.size())
        faded.fill(QtCore.Qt.transparent)
        faded.setDevicePixelRatio(pixmap.devicePixelRatio())
        painter = QtGui.QPainter(faded)
        painter.setOpacity(opacity)
        painter.drawPixmap(0, 0, pixmap)
        painter.end()
        return faded

    @classmethod
    def get(
        cls, name: str, size=(16, 16), color: str = None, use_theme: bool = True
    ) -> QtGui.QIcon:
        """Get an icon as :attr:`icon_map` draws it, optionally colorized.

        Args:
            name: Icon name (without .svg extension)
            size: Icon size tuple (width, height)
            color: Optional hex color to apply (e.g., "#ffffff").
            use_theme: If True and no color specified, uses the default theme color.

        Returns:
            QIcon instance
        """
        return cls.render(cls.resolve(name), size, color, use_theme)

    @classmethod
    def render(
        cls, name: str, size=(16, 16), color: str = None, use_theme: bool = True
    ) -> QtGui.QIcon:
        """The drawing called *name* itself, whatever the map shows for that
        name. Arguments as :meth:`get`'s."""
        # Normalize size to tuple
        if isinstance(size, (int, float)):
            size = (int(size), int(size))
        elif hasattr(size, "width"):  # QSize
            size = (size.width(), size.height())

        # Use default color if no explicit color and use_theme is True
        effective_color = cls._normalize_color(color) if color else None
        if effective_color is None and use_theme and cls._default_color:
            effective_color = cls._default_color

        icon_key = (name, size, effective_color)

        # Check cache and update access order
        if icon_key in cls._cache:
            # Move to end of access order (most recently used)
            if icon_key in cls._cache_order:
                cls._cache_order.remove(icon_key)
            cls._cache_order.append(icon_key)
            return cls._cache[icon_key]

        # Create the icon
        if effective_color:
            # Load and colorize SVG
            svg_content = cls._load_svg_content(name)
            if svg_content:
                colorized_svg = cls._colorize_svg(svg_content, effective_color)
                icon = cls._create_icon_from_svg(colorized_svg, size)
            else:
                icon = QtGui.QIcon()
        else:
            # Load icon without colorization - still use our renderer for consistency
            svg_content = cls._load_svg_content(name)
            if svg_content:
                icon = cls._create_icon_from_svg(svg_content, size)
            else:
                # Fallback to direct file loading if SVG content couldn't be loaded
                icon = cls._load_icon_from_file(name)

        if icon.isNull() and name not in cls._warned_names:
            cls._warned_names.add(name)
            logging.getLogger(__name__).warning(
                "No icon named %r: it draws nothing (a name that left the set? uitk's CHANGELOG lists each)", name
            )

        # Cache the icon with LRU eviction
        cls._cache[icon_key] = icon
        cls._cache_order.append(icon_key)
        cls._evict_cache_if_needed()

        return icon

    @classmethod
    def _load_icon_from_file(cls, name: str) -> QtGui.QIcon:
        """Load icon directly from file without colorization (fallback)."""
        # 1. Check any registered custom icon directories
        for icon_dir in cls._icon_dirs:
            file_path = icon_dir / f"{name}.svg"
            if file_path.exists():
                return QtGui.QIcon(str(file_path))

        # 2. Package resources
        try:
            icon_path = importlib.resources.files("uitk.icons") / f"{name}.svg"
            with importlib.resources.as_file(icon_path) as file_path:
                return QtGui.QIcon(str(file_path))
        except Exception:
            pass

        # 3. Fallback: local dev path
        icon_dir = Path(__file__).parent.parent / "icons"
        file_path = icon_dir / f"{name}.svg"
        if file_path.exists():
            return QtGui.QIcon(str(file_path))

        return QtGui.QIcon()

    @staticmethod
    def fit_size(container_size, margin: int = 4, min_size: int = 8) -> int:
        """Compute a square icon extent that fits inside ``container_size`` px.

        Leaves ``margin`` pixels of breathing room around the glyph (so the
        same formula works for cell decorations, header buttons, footer
        buttons and option-box buttons regardless of their host height).

        Parameters:
            container_size: Pixel size of the square hosting widget/cell.
            margin: Total padding to subtract (i.e. the result is
                ``container_size - margin``, clamped to ``min_size``).
            min_size: Lower bound for the returned extent.

        Returns:
            int: The computed icon edge length in pixels.
        """
        return max(int(min_size), int(container_size) - int(margin))

    @classmethod
    def fit_icon(
        cls,
        widget,
        name: str,
        container_size,
        margin: int = 4,
        min_size: int = 8,
        color: str = None,
        auto_theme: bool = True,
        token: str = None,
    ) -> int:
        """Render *name* onto *widget* sized to fit a square container.

        Convenience wrapper combining :meth:`fit_size` and :meth:`set_icon`:
        rasterizes the SVG at the computed extent (so it stays crisp instead
        of being scaled from a placeholder) and sets both ``setIcon`` and
        ``setIconSize`` in one call.  Use this anywhere an icon should track
        the size of its host widget.

        Returns the resolved icon extent.
        """
        extent = cls.fit_size(container_size, margin=margin, min_size=min_size)
        cls.set_icon(
            widget,
            name,
            size=(extent, extent),
            color=color,
            auto_theme=auto_theme,
            token=token,
        )
        return extent

    @classmethod
    def swap_icon(
        cls,
        widget,
        name: str,
        color: str = None,
        auto_theme: bool = True,
        fallback_size=(16, 16),
        token: str = None,
    ) -> None:
        """Replace the icon on *widget* without changing its display size.

        Use this for state-cycling buttons (active/inactive, pinned/unpinned,
        play/pause) where the host was already sized by something else
        (typically :meth:`fit_icon`) and only the glyph should change.
        Reads ``widget.iconSize()`` and re-rasterizes at that extent, falling
        back to the previously-registered size and finally *fallback_size*.
        """
        size = None
        if hasattr(widget, "iconSize"):
            qs = widget.iconSize()
            if qs.isValid() and qs.width() > 0:
                size = (qs.width(), qs.height())
        if size is None:
            info = cls.registered_info(widget)
            size = info["size"] if info else fallback_size
        cls.set_icon(
            widget, name, size=size, color=color, auto_theme=auto_theme, token=token
        )

    @classmethod
    def _resolve_icon_color(cls, widget, color, auto_theme, token=None):
        """Resolve ``(effective_color, pinned)`` for an icon render.

        An explicitly-passed *color* is a *pin*: the caller owns this icon's
        color (e.g. a state-cycling toggle's active/off tint), so theme
        sweeps and size re-fits must preserve it — the returned ``pinned`` is
        what :meth:`set_icon` records so a later theme-managed call
        (``color=None``, ``auto_theme=True``) clears it. With nothing pinned
        and *auto_theme* on, the color is resolved from *widget*'s theme
        hierarchy, falling back to the class default for widgets built before
        being parented to a themed window. A *token* names the theme color to
        resolve in place of ``ICON_COLOR`` (:meth:`set_icon`). Shared by
        :meth:`set_icon` (buttons) and :meth:`set_label_icon` (labels) so both
        tint alike.
        """
        pinned = cls._normalize_color(color) if color else None
        if pinned is None and auto_theme:
            from uitk.themes.style_sheet import StyleSheet

            if token:
                effective = cls._normalize_color(StyleSheet.resolve_variable(token, widget))
                if effective:
                    return effective, pinned
            effective = cls._normalize_color(StyleSheet.get_icon_color(widget))
            if effective == "#888888" and cls._default_color:
                effective = cls._default_color
        else:
            effective = pinned
        return effective, pinned

    @classmethod
    def light_on_hover(cls, widget) -> None:
        """Brighten *widget*'s glyph while the pointer is over it.

        A stylesheet gives hovered text its color but cannot recolor an icon.
        A glyph in the theme's color takes the hovered text's (``TEXT_HOVER``);
        one in a color of its own, a state's, keeps its hue and lightens. A
        disabled button does not light. The icon may be set before or after.
        """
        if not cls.lights_on_hover(widget):
            widget.setProperty(cls.HOVER_PROPERTY, True)
            _HoverLight(widget)
            cls._redraw_widget(widget)  # the pointer may be on it already

    @classmethod
    def lights_on_hover(cls, widget) -> bool:
        """Whether :meth:`light_on_hover` was called for *widget*."""
        return bool(widget.property(cls.HOVER_PROPERTY))

    @classmethod
    def _shown_color(cls, widget, color, pinned):
        """What *widget*'s glyph is drawn in now: *color*, its resting one
        (*pinned*: its own), or the brighter one while it is lit."""
        if not (
            color
            and cls.lights_on_hover(widget)
            and widget.isEnabled()
            and widget.underMouse()
        ):
            return color
        from uitk.themes.style_sheet import StyleSheet

        lit = None if pinned else StyleSheet.resolve_variable("TEXT_HOVER", widget)
        return cls._normalize_color(lit or StyleSheet._tint(color, cls.HOVER_TINT))

    @classmethod
    def set_icon(
        cls,
        widget,
        name: str,
        size=(16, 16),
        color: str = None,
        auto_theme: bool = True,
        token: str = None,
    ):
        """Set an icon on a widget.

        Args:
            widget: Widget to set icon on (must have setIcon method)
            name: Icon name (without .svg extension)
            size: Icon size tuple (width, height) or single int for square
            color: Optional hex color. If None and auto_theme is True, uses theme color.
            auto_theme: If True and no color specified, uses the widget's theme color.
            token: The theme color to use in place of ``ICON_COLOR``, by name
                (``"ICON_CHECKED"``, ``"ICON_OFF"``). Kept through theme
                changes, as the icon color is, and lit on hover as a color of
                its own.
        """
        # Normalize size
        if isinstance(size, (int, float)):
            size = (int(size), int(size))
        elif hasattr(size, "width"):  # QSize
            size = (size.width(), size.height())

        color, pinned = cls._resolve_icon_color(widget, color, auto_theme, token)
        own = pinned or (token if pinned is None and auto_theme else None)
        color = cls._shown_color(widget, color, own)

        drawing = cls.resolve(name, widget.property(cls.BUTTON_PROPERTY))
        widget.setIcon(cls.render(drawing, size, color))
        widget.setIconSize(QtCore.QSize(*size))

        # Register widget (weak reference) for theme updates and re-fits.
        # Pinned widgets register too — update_widget_icons skips their
        # color, but OptionBox._update_sizing needs their current
        # name/size/color on record to re-rasterize faithfully.
        widget_id = id(widget)
        if auto_theme or pinned:
            try:
                cls._widget_icons[widget_id] = widget
                cls._widget_icon_info[widget_id] = {
                    "name": name,
                    "size": size,
                    "color": pinned,
                    "token": None if pinned else token,
                    "drawing": drawing,
                }
                cls._last_update_color[widget_id] = color
            except TypeError:
                # Widget doesn't support weak references — leave it
                # untracked (it won't receive theme sweeps or re-fits).
                pass

    @classmethod
    def set_label_icon(
        cls,
        label,
        name: str,
        size=(14, 14),
        color: str = None,
        auto_theme: bool = True,
    ):
        """Prefix a text-bearing widget (e.g. QLabel) with a themed icon.

        QLabel has no ``setIcon`` — this composites the icon into the label's
        rich text so the row reads ``[icon] text``. The glyph is rasterized
        through the same colorized-SVG pipeline as :meth:`set_icon` and tinted
        by the same :meth:`_resolve_icon_color` path, so labels and buttons
        match. The plain text is stashed on the ``iconLabelText`` property, so
        a repeat call is idempotent (markup never nests) and callers can read
        the un-marked-up text back without parsing HTML.

        Unlike :meth:`set_icon`, the label is *not* registered for live theme
        sweeps (the color is baked into the embedded PNG) — re-call after a
        theme change; menus that ``refresh_on_show`` get this for free. A
        change to :attr:`icon_map` does redraw it.

        Args:
            label: Widget with ``text``/``setText`` and no ``setIcon`` (use
                :meth:`set_icon` for buttons).
            name: Icon name (without ``.svg``).
            size: Icon size ``(w, h)`` or a single int for square.
            color: Optional hex pin. If None and *auto_theme*, uses the theme.
            auto_theme: Resolve the theme color when *color* is None.
        """
        args = (name, size, color, auto_theme)

        # Normalize size (mirror set_icon).
        if isinstance(size, (int, float)):
            size = (int(size), int(size))
        elif hasattr(size, "width"):  # QSize
            size = (size.width(), size.height())

        color, _ = cls._resolve_icon_color(label, color, auto_theme)

        # Preserve the original plain text on first application; reuse it on
        # re-application so repeated calls don't nest markup.
        text = label.property("iconLabelText")
        if text is None:
            text = label.text() or ""
            label.setProperty("iconLabelText", text)

        pixmap = cls.get(name, size, color).pixmap(QtCore.QSize(*size))
        if pixmap.isNull():
            # No glyph resolved — leave the plain text intact.
            label.setText(text)
            cls._label_icons[label] = (args, label.text())
            return

        buffer = QtCore.QBuffer()
        buffer.open(QtCore.QIODevice.WriteOnly)
        pixmap.save(buffer, "PNG")
        b64 = bytes(buffer.data().toBase64()).decode("ascii")
        buffer.close()

        safe = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
        label.setTextFormat(QtCore.Qt.RichText)
        label.setText(
            f'<img src="data:image/png;base64,{b64}" width="{size[0]}" '
            f'height="{size[1]}" style="vertical-align:middle">&nbsp;&nbsp;{safe}'
        )
        # Rich text makes QLabel auto-enable mouse tracking (to hover-detect
        # links) — that floods any hover tracker (e.g. uitk's MouseTracking,
        # which drives ExpandableList/marking-menu flyouts) with button-less
        # MouseMove events and collapses hover on the first micro-move. Force
        # the plain-label baseline: no link interaction, no mouse tracking.
        cls._label_icons[label] = (args, label.text())
        label.setTextInteractionFlags(QtCore.Qt.NoTextInteraction)
        label.setMouseTracking(False)

    @classmethod
    def registered_info(cls, widget) -> "dict | None":
        """The icon registry entry for *widget* — name/size/color — or None.

        Validates ownership through the weak registry before trusting the
        entry: the info dict is keyed by ``id()``, which CPython reuses
        after a widget dies, so an unvalidated lookup could return a dead
        widget's icon (and pinned color) for a brand-new widget.
        """
        info = cls._widget_icon_info.get(id(widget))
        if info is None:
            return None
        if cls._widget_icons.get(id(widget)) is not widget:
            return None
        return info

    @classmethod
    def _draw_registered(cls, widget, info: dict, color: str) -> None:
        """Draw a registered icon in *color* (brighter while it is lit), unless
        it is drawn so already."""
        drawing = cls.resolve(info["name"], widget.property(cls.BUTTON_PROPERTY))
        color = cls._shown_color(widget, color, info.get("color") or info.get("token"))
        same_color = cls._last_update_color.get(id(widget)) == color
        if same_color and info.get("drawing") == drawing:
            return
        widget.setIcon(cls.render(drawing, info["size"], color))
        widget.setIconSize(QtCore.QSize(*info["size"]))
        info["drawing"] = drawing
        cls._last_update_color[id(widget)] = color

    @classmethod
    def _redraw_widget(cls, widget) -> None:
        """Draw a registered icon as the map now has it, in the color it has."""
        info = cls.registered_info(widget)
        if info is None:
            return
        try:
            color, _ = cls._resolve_icon_color(
                widget, info.get("color"), True, info.get("token")
            )
            cls._draw_registered(widget, info, color)
        except RuntimeError:  # its C++ side is gone; the next sweep drops it
            pass

    @classmethod
    def redraw(cls) -> None:
        """Draw every live icon again as :attr:`icon_map` now maps it, each in
        the color it has: widgets', labels', and the item views' that keep
        their icons' names (``refresh_item_icons``). Runs on each change."""
        for widget in list(cls._widget_icons.values()):
            cls._redraw_widget(widget)
        for label, (args, text) in list(cls._label_icons.items()):
            try:
                if label.text() == text:  # else it was given other text since
                    cls.set_label_icon(label, *args)
            except RuntimeError:
                cls._label_icons.pop(label, None)
        for view in QtWidgets.QApplication.allWidgets():
            # Off the class: an instance may answer any name (``MainWindow``).
            if callable(getattr(type(view), "refresh_item_icons", None)):
                view.refresh_item_icons()

    @classmethod
    def update_widget_icons(cls, root_widget: QtWidgets.QWidget, color: str):
        """Update all registered icons under a widget tree with a new color.

        Called when theme changes. Skips widgets already at the target color.
        Also refreshes tree widget item icons.
        """
        color = cls._normalize_color(color)

        # Clean up stale references and update valid widgets
        stale_ids = []

        for widget_id, widget in list(cls._widget_icons.items()):
            info = cls._widget_icon_info.get(widget_id)
            if info is None:
                stale_ids.append(widget_id)
                continue

            try:
                # Check if widget still exists and is valid
                if widget is None:
                    stale_ids.append(widget_id)
                    continue

                # Verify widget is still valid by accessing a property
                _ = widget.objectName()

                # Check if this widget is root or a descendant of root
                if widget is root_widget or root_widget.isAncestorOf(widget):
                    # Pinned (explicitly colored) icons are state-owned —
                    # repainting them with the theme color here was the
                    # "stateful icons start out of sync until first click"
                    # bug: the first style pass of a session wiped the
                    # state tint applied at construction.
                    own = info.get("color")
                    if own is None and info.get("token"):
                        own = cls._resolve_icon_color(widget, None, True, info["token"])[0]
                    cls._draw_registered(widget, info, own or color)

            except (RuntimeError, ReferenceError):
                # Widget was deleted
                stale_ids.append(widget_id)

        # Clean up stale entries
        for widget_id in stale_ids:
            cls._widget_icons.pop(widget_id, None)
            cls._widget_icon_info.pop(widget_id, None)
            cls._last_update_color.pop(widget_id, None)

        # Purge entries orphaned by the weak registry dropping their dead
        # widgets — the id-keyed side dicts never self-clean (the loop above
        # only visits ids still present in _widget_icons), which both leaked
        # per dead widget and left stale entries a recycled id could match.
        live_ids = set(cls._widget_icons.keys())
        for side in (cls._widget_icon_info, cls._last_update_color):
            for orphan_id in [k for k in side if k not in live_ids]:
                side.pop(orphan_id, None)

        # Also refresh tree widget item icons
        try:
            from uitk.widgets.treeWidget import TreeWidget

            for tree in root_widget.findChildren(TreeWidget):
                if hasattr(tree, "refresh_item_icons"):
                    tree.refresh_item_icons(color)
        except ImportError:
            pass  # TreeWidget not available

    @classmethod
    def clear_cache(cls):
        """Clear all cached icons and SVG content.

        Useful for releasing memory or forcing a complete reload.
        """
        cls._cache.clear()
        cls._cache_order.clear()
        cls._svg_cache.clear()
        cls._last_update_color.clear()

    @classmethod
    def get_cache_stats(cls) -> dict:
        """Get statistics about the icon cache.

        Returns:
            dict with cache size, SVG cache size, and registered widgets count
        """
        return {
            "icon_cache_size": len(cls._cache),
            "svg_cache_size": len(cls._svg_cache),
            "registered_widgets": len(cls._widget_icons),
            "max_cache_size": cls._MAX_CACHE_SIZE,
        }


# -----------------------------------------------------------------------------
# Notes
# -----------------------------------------------------------------------------
