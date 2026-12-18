# !/usr/bin/python
# coding=utf-8
"""Tooltip presentation for managed widgets: :class:`TooltipPresenter`, the
per-widget ``widget.tooltip`` proxy and the Switchboard's ``sb.tooltip``
namespace.

The string DSL they all carry (``fmt`` / ``kbd`` / ``hl`` / ``wrap`` /
``display_ms`` ...) is :class:`pythontk.TooltipFormat`: pure string work, so it
lives below Qt where a headless engine surface can build its tooltips with it.
"""

import time
import weakref

import pythontk as ptk
from qtpy import QtCore, QtGui, QtWidgets


class _TooltipFilter(QtCore.QObject):
    """Hands a managed widget's ``QEvent.ToolTip`` to :class:`TooltipPresenter`.

    One per widget for the widget's lifetime (found again through
    :attr:`TooltipPresenter._FILTER_PROP`), carrying the widget's bound
    provider, if any. Every other event returns at the type check.
    """

    #: Resolved once: this check runs for EVERY event a managed widget gets.
    _TOOLTIP = QtCore.QEvent.Type.ToolTip

    def __init__(self, parent: "QtWidgets.QWidget"):
        super().__init__(parent)
        self.provider = None

    def eventFilter(self, obj, event) -> bool:
        if event.type() != self._TOOLTIP:
            return False
        return TooltipPresenter._on_tooltip(obj, event, self.provider)


class _TipKeeper(QtCore.QObject):
    """Keeps Qt's tooltip window up until the pointer has left what it describes.

    Qt starts a 300 ms hide on the Leave of any widget, and neither the pointer's
    return nor a second show of the same tip stops it: a pointer that slipped off an
    icon button for an instant lost its tip a moment later, at rest on the button,
    and nothing showed it again until it moved. So a hide that comes due goes ahead
    only when the pointer has been gone that long.

    One for the application (:meth:`shared`), held by this class and parented to
    nothing: the tip window is Qt's own, and Python reaches it only through a
    passing wrapper, so a keeper parented to it was held by nothing, and the
    collector took its timer while Qt still called it (measured on Linux: the error
    that followed, raised in an event filter, crashed shiboken). It filters each tip
    it is told to :meth:`hold`, and answers only for that tip as it then read; one
    that Qt has since reused or replaced is Qt's.
    """

    #: Qt's own display time, the least a tip without one of its own gets.
    QT_DISPLAY_MS = 10000
    #: How often the pointer is looked for while a tip is held.
    LOOK_MS = 20
    #: How long the pointer must be gone for a hide to go ahead: Qt's 300 ms, less
    #: the play in its timers and in the looks.
    GONE_MS = 250
    #: Qt's name for its tooltip window.
    TIP_NAME = "qtooltip_label"

    _TIMER = QtCore.QEvent.Type.Timer
    _shared = None

    def __init__(self):
        super().__init__()
        self._about = None  # (widget, rect, the tip's text)
        self._until = 0.0  # when its display time is up (time.monotonic)
        self._seen = 0.0  # when the pointer was last there
        self._looks = QtCore.QTimer(self)
        self._looks.setInterval(self.LOOK_MS)
        self._looks.timeout.connect(self._look)

    @classmethod
    def shared(cls) -> "_TipKeeper":
        """The application's keeper, made on first use."""
        if cls._shared is None:
            cls._shared = cls()
        return cls._shared

    def hold(self, tip, widget, rect, duration: int) -> None:
        """Keep *tip*, as it now reads, while the pointer is in *rect* of *widget*
        (the whole widget when empty), for *duration* ms at most."""
        tip.installEventFilter(self)  # once per tip: Qt moves a second one to the front
        about = (widget, rect, tip.text())
        if about != self._about:  # the same tip again: Qt restarts no display time
            self._about = about
            # Qt's timers may run 5% early, and an early one put off starts over.
            shown = duration if duration > 0 else self.QT_DISPLAY_MS
            self._until = time.monotonic() + 0.9 * shown / 1000
        self._look()
        self._looks.start()

    def let_go(self) -> None:
        """Leave the tip to Qt's timers."""
        self._looks.stop()

    def eventFilter(self, tip, event) -> bool:
        if event.type() != self._TIMER or not self._looks.isActive():
            return False
        self._look()
        now = time.monotonic()
        return (
            now < self._until
            and (now - self._seen) * 1000 < self.GONE_MS
            and tip.text() == self._about[2]
        )

    def _look(self) -> None:
        """Note the time when the pointer is on what the tip describes, with nothing
        but the tip over it: read from the cursor, not from Qt's hover state, which a
        stray Leave ends."""
        widget, rect, _ = self._about
        pos = QtGui.QCursor.pos()
        try:
            area = rect if not rect.isEmpty() else widget.rect()
            if not area.contains(widget.mapFromGlobal(pos)):
                return
            under = QtWidgets.QApplication.widgetAt(pos)
            if under is not None and (
                under is widget
                or under.objectName() == self.TIP_NAME
                or widget.isAncestorOf(under)
            ):
                self._seen = time.monotonic()
        except RuntimeError:  # the widget is gone
            self.let_go()


class TooltipPresenter:
    """The one path a managed widget's tooltip is shown through.

    Qt shows a tooltip from inside the widget's own ``event()`` (or an item
    view's delegate), handing ``QToolTip`` the raw text: a plain tooltip is
    never wrapped below the screen width, and the display timer is Qt's fixed
    formula. Nothing in Qt lets that be overridden for every widget at once,
    and the process-wide route -- an application event filter -- is ruled out:
    it puts every event in the process through Python (measured ~3x slower
    suite) and faults natively on half-built widgets (PySide 6.9).

    So the override is per widget, at uitk's chokepoint: ``MainWindow.
    register_widget`` hands every widget of every UI to :meth:`manage`, which
    installs one small filter that takes the ``QEvent.ToolTip`` and shows the
    text through :meth:`show_text` -- wrapped (:meth:`TooltipFormat.wrap`) and
    up for a time that scales with it (:attr:`DYNAMIC_DURATION`). An item
    view's viewport, and a combo box's popup list, are managed with it, so
    their items' ``ToolTipRole`` text is shown the same way.

    Anything uitk does not register -- a widget a composite builds for itself,
    a direct ``QToolTip.showText`` call -- joins by calling :meth:`manage` or
    :meth:`show_text`. Text that must be computed at hover time is a bound
    provider (``widget.tooltip.bind``), which the same filter calls first; a
    separate filter that rewrites the tooltip on ``QEvent.ToolTip`` would run
    after this one (Qt runs filters newest-first) and never be seen.
    """

    #: Scale each tooltip's display time with its content
    #: (:meth:`TooltipFormat.display_ms`). ``False`` hands the timing back to
    #: Qt. A widget's own ``setToolTipDuration`` wins either way.
    DYNAMIC_DURATION = True

    #: How near, in px, a tip may come to the pointer over something too tall to
    #: be kept clear whole (:meth:`_keep_clear`). Below the pointer it is Qt's own
    #: distance; above it Qt leaves half that.
    REACH_PX = 16

    #: Dynamic property holding a widget's filter. Kept on the WIDGET, so every
    #: entry point finds the same one: a widget keeps one filter for life, and a
    #: re-bind only swaps the provider on it (a second filter would stack, and
    #: re-installing would move it to the front of Qt's newest-first queue).
    _FILTER_PROP = "_uitk_tooltip_filter"

    #: Views whose tooltips belong to what is drawn in them -- items, graphics
    #: items -- and are shown over their viewport, which manage() covers too.
    _VIEW_TYPES = (QtWidgets.QAbstractItemView, QtWidgets.QGraphicsView)

    @classmethod
    def manage(cls, widget) -> "_TooltipFilter":
        """Show *widget*'s tooltips through the presenter. Idempotent.

        Covers what a view draws, too: an item view's items, a combo box's
        popup list, a graphics view's items. A widget that is already managed
        keeps its filter (and its provider).

        Parameters:
            widget: The widget (any ``QObject``); ``None`` is ignored.

        Returns:
            The widget's filter, or ``None`` when there is nothing to manage.
        """
        if widget is None:
            return None
        filt = cls._install(widget)
        view = widget.view() if isinstance(widget, QtWidgets.QComboBox) else widget
        if isinstance(view, cls._VIEW_TYPES):
            cls._install(view.viewport())
        return filt

    @classmethod
    def show_text(cls, pos, text: str, widget=None, rect=None, duration=None) -> None:
        """Show *text* as a tooltip the way every managed tooltip is shown.

        The drop-in for ``QToolTip.showText``: wrapped at a readable width, up
        for its dynamic display time, clear of what it describes
        (:meth:`_keep_clear`) and up while the pointer is on it
        (:class:`_TipKeeper`). Empty *text* hides the current tip.

        Parameters:
            pos: Global position (``QPoint``).
            text: Tooltip text, plain or rich.
            widget: The widget the tip belongs to (Qt hides it on leaving it).
            rect: Area of *widget* (its coordinates) the tip stays up within.
            duration: Display time in ms. ``None`` resolves it: *widget*'s own
                ``toolTipDuration`` when set, else the dynamic time.
        """
        if not text:
            cls._let_go()
            QtWidgets.QToolTip.hideText()
            return
        rich = ptk.TooltipFormat.is_rich(text)
        if duration is None:
            duration = cls._duration_for(text, widget, rich)
        rect = rect if rect is not None else QtCore.QRect()
        tip = cls._tip()
        before = tip.geometry() if tip is not None else None
        # Qt's roll-in is drawn by a window of its own, where Qt put the tip: a
        # tip that may be moved shows at once, the effects back on after.
        app, effects = QtWidgets.QApplication, QtCore.Qt.UI_General
        animated = app.isEffectEnabled(effects)
        if animated:
            app.setEffectEnabled(effects, False)
        try:
            QtWidgets.QToolTip.showText(
                pos, ptk.TooltipFormat.wrap(text, rich=rich), widget, rect, duration
            )
        finally:
            if animated:
                app.setEffectEnabled(effects, True)
        tip = cls._tip()
        if tip is None or widget is None:
            return
        # Unmoved, it is the tip already up, which Qt leaves where it is.
        if tip.geometry() != before:
            cls._keep_clear(tip, pos, widget, rect)
        _TipKeeper.shared().hold(tip, widget, rect, duration)

    @staticmethod
    def _tip():
        """Qt's tooltip window while one is up, else ``None``."""
        for widget in QtWidgets.QApplication.topLevelWidgets():
            if widget.objectName() == _TipKeeper.TIP_NAME and widget.isVisible():
                return widget
        return None

    @classmethod
    def _let_go(cls) -> None:
        """Let the tip that is up, if any, hide when Qt says so."""
        if _TipKeeper._shared is not None:
            _TipKeeper._shared.let_go()

    @classmethod
    def _keep_clear(cls, tip, pos, widget, rect) -> None:
        """Move *tip* off what it describes, where the pointer would run into it.

        Qt puts a tip under the pointer, and near the bottom of the screen turns it
        up to a few pixels above it: over an icon button that is on the button. The
        next small move put the pointer on the tip, which Qt takes for leaving the
        button, so the tip hid, showed at the next rest and hid again.

        The tip goes below *rect* (the widget, when empty) and the cursor drawn at
        *pos*, or above *rect* where the screen ends. Over something taller than a
        row the pointer's surroundings are kept clear instead (:attr:`REACH_PX` each
        way). With room on neither side it stays where Qt put it.
        """
        area = rect if not rect.isEmpty() else widget.rect()
        area = QtCore.QRect(widget.mapToGlobal(area.topLeft()), area.size())
        place = tip.geometry()
        if not area.contains(pos):  # shown away from the pointer, where asked
            return
        reach = cls.REACH_PX
        if area.height() > 2 * reach:
            area.setTop(max(area.top(), pos.y() - reach))
            area.setBottom(min(area.bottom(), pos.y() + reach - 1))
        if not place.intersects(area):
            return
        area.setBottom(max(area.bottom(), pos.y() + reach - 1))  # the cursor's own
        screen = tip.screen().geometry()
        if area.bottom() + place.height() <= screen.bottom():
            place.moveTop(area.bottom() + 1)
        elif area.top() - place.height() >= screen.top():
            place.moveBottom(area.top() - 1)
        tip.setGeometry(place)

    @classmethod
    def _duration_for(cls, text: str, widget, rich: bool) -> int:
        explicit = widget.toolTipDuration() if widget is not None else -1
        if explicit > 0:
            return explicit
        return (
            ptk.TooltipFormat.display_ms(text, rich=rich)
            if cls.DYNAMIC_DURATION
            else -1
        )

    @classmethod
    def _install(cls, obj) -> "_TooltipFilter":
        filt = obj.property(cls._FILTER_PROP)
        if filt is None:
            filt = _TooltipFilter(obj)
            obj.installEventFilter(filt)
            obj.setProperty(cls._FILTER_PROP, filt)
        return filt

    @classmethod
    def _bind(cls, widget, provider) -> None:
        """Manage *widget* and make *provider* its hover-time text source."""
        filt = cls.manage(widget)
        if filt is not None:
            filt.provider = cls._safe_provider(provider)

    @staticmethod
    def _safe_provider(fn):
        """Wrap bound-method providers in a weakref to avoid retaining slot instances."""
        if hasattr(fn, "__self__") and hasattr(fn, "__func__"):
            obj_ref = weakref.ref(fn.__self__)
            func = fn.__func__

            def _wrapped():
                obj = obj_ref()
                return func(obj) if obj is not None else ""

            return _wrapped
        return fn

    @staticmethod
    def _item_text(view, index):
        """The tooltip *view* shows for the cell at *index*, or ``None``.

        Its ``ToolTipRole`` text, as the view composes it at hover time
        (TreeWidget's row status and elided-cell text):
        ``item_tooltip(index, text) -> text``.
        """
        if not index.isValid():
            return None
        text = index.data(QtCore.Qt.ToolTipRole)
        refine = getattr(view, "item_tooltip", None)
        return refine(index, text) if callable(refine) else text

    @classmethod
    def _shared_rect(cls, view, index, tip) -> "QtCore.QRect":
        """The run of cells around *index*, in its row, that show *tip* too.

        Qt hides an item's tip 300 ms after the pointer leaves the rect it was
        shown for -- one cell, so a tip describing the whole row went as the
        pointer drifted into the next column. The run is of the text SHOWN
        (:meth:`_item_text`): a tip the view composes is no cell's role.
        """
        rect = view.visualRect(index)
        if not tip:  # nothing shown: no run to walk
            return rect
        for step in (-1, 1):
            # Walked to the first invalid sibling: a list model's columnCount
            # is private in PySide, and a raise here faults the event filter.
            sibling = index.siblingAtColumn(index.column() + step)
            while sibling.isValid():
                cell = view.visualRect(sibling)
                # A hidden column's cell takes no space and shows nothing: it
                # neither joins the run nor ends it.
                if not cell.isEmpty():
                    if cls._item_text(view, sibling) != tip:
                        break
                    rect = rect.united(cell)
                sibling = sibling.siblingAtColumn(sibling.column() + step)
        return rect

    @classmethod
    def _on_tooltip(cls, obj, event, provider) -> bool:
        """Show *obj*'s tooltip for *event*; ``False`` leaves it to Qt."""
        if not isinstance(obj, QtWidgets.QWidget):
            return False
        view, rect = obj.parentWidget(), None
        if isinstance(view, QtWidgets.QAbstractItemView) and view.viewport() is obj:
            index = view.indexAt(event.pos())
            text = cls._item_text(view, index)
            rect = cls._shared_rect(view, index, text)
        elif isinstance(view, QtWidgets.QGraphicsView) and view.viewport() is obj:
            # The topmost item under the pointer that has one, as the scene picks.
            tips = (item.toolTip() for item in view.items(event.pos()))
            text = next((tip for tip in tips if tip), None)
        else:
            if provider is not None:
                text = provider()
                if text is not None:
                    obj.setToolTip(text)
            text = obj.toolTip()
        if not isinstance(text, str) or not text:
            # Nothing here: Qt's own path hides a stale tip and hands the event
            # on -- to the view, or up to the parent.
            cls._let_go()
            return False
        cls.show_text(event.globalPos(), text, obj, rect)
        event.accept()
        return True


class TooltipProxy(ptk.TooltipFormat):
    """Per-widget tooltip namespace stamped on each registered MainWindow widget.

    Accessed as ``widget.tooltip`` after registration. Inherits the whole
    :class:`TooltipFormat` DSL (``fmt`` / ``kbd`` / ``hl`` /
    ``placeholder_preview``) and adds :meth:`bind`, so a slot never has to
    import anything to build a rich tooltip — the namespace is reachable from
    any registered widget (``widget.tooltip.fmt(...)``) and, for code that has
    no widget in hand yet, from the Switchboard (``self.sb.tooltip.fmt(...)``).

    Example::

        # Lazy dynamic content — always current on hover
        self.ui.some_widget.tooltip.bind(lambda: f"Current value: {self._state}")

        # Rich static content built at init time
        widget.menu.add(
            "QComboBox",
            setToolTip=self.sb.tooltip.fmt(
                title="Export Mode",
                bullets=["<b>Composite</b> — mixed WAV", "<b>Keyed Tracks</b> — per source"],
            ),
        )
    """

    def __init__(self, widget: "QtWidgets.QWidget"):
        self._ref = weakref.ref(widget)

    def bind(self, provider) -> None:
        """Register a callable() -> str called lazily on QEvent.ToolTip hover.

        The single-widget convenience form of :meth:`TooltipNamespace.bind` —
        the same relationship ``widget.call_slot`` has to ``sb.call_slot``.
        Both funnel into one installer, so binding a widget twice (by either
        route) replaces its provider instead of stacking event filters.

        The content is computed only when the user actually hovers, so it is
        always fresh without any manual refresh. Bound-method providers are
        captured via weakref so the binding does not keep the slot instance
        alive after the UI is rebuilt.

        Parameters:
            provider: A zero-argument callable returning the tooltip string.
        """
        TooltipPresenter._bind(self._ref(), provider)


class TooltipNamespace(ptk.TooltipFormat):
    """The Switchboard's ``sb.tooltip`` namespace — owner of the tooltip surface.

    Carries the whole :class:`TooltipFormat` DSL (``fmt`` / ``kbd`` / ``hl`` /
    ``placeholder_preview``) plus :meth:`bind` and :meth:`manage`, whose *batch*
    forms only the Switchboard can serve: resolving a shorthand widget range like
    ``"chk000-2"`` against a UI needs ``get_widgets_by_string_pattern``, which
    lives here.

    This is the same ownership split the rest of the Switchboard uses — the
    implementation lives on ``sb``, and ``MainWindow.register_widget`` stamps a
    per-widget convenience (``widget.tooltip``) that delegates back to it, exactly
    as ``widget.call_slot`` delegates to ``sb.call_slot``.

    Example::

        self.sb.tooltip.bind(self.ui.txt000, self._preview)        # one widget
        self.sb.tooltip.bind("chk000-2", self._state, ui=self.ui)  # a range
    """

    def __init__(self, switchboard):
        self._sb = weakref.ref(switchboard)

    def bind(self, widgets, provider, ui=None) -> list:
        """Bind a lazy tooltip *provider* to one widget, several, or a name range.

        Parameters:
            widgets: A widget, an iterable of widgets, or a shorthand name string
                     (``"chk000-2"``) resolved against *ui*.
            provider: A zero-argument callable returning the tooltip string. It is
                     shared by every resolved widget — pass a closure over the
                     widget if each needs its own text.
            ui: The UI to resolve a name string against. Defaults to the
                switchboard's current UI.

        Returns:
            (list) The widgets actually bound.
        """
        bound = self._resolve(widgets, ui)
        for widget in bound:
            TooltipPresenter._bind(widget, provider)
        return bound

    def manage(self, widgets, ui=None) -> list:
        """Show these widgets' tooltips through :class:`TooltipPresenter`.

        Every registered widget already is; this is for the ones uitk never
        registers -- unnamed widgets a slot builds itself, a host's widgets.

        Parameters:
            widgets: A widget, an iterable of widgets, or a shorthand name string
                     (``"chk000-2"``) resolved against *ui*.
            ui: The UI to resolve a name string against. Defaults to the
                switchboard's current UI.

        Returns:
            (list) The widgets managed.
        """
        managed = self._resolve(widgets, ui)
        for widget in managed:
            TooltipPresenter.manage(widget)
        return managed

    def _resolve(self, widgets, ui) -> list:
        """*widgets* as a list: a lone object, an iterable, or a name range."""
        if isinstance(widgets, str):
            sb = self._sb()
            if sb is None:
                return []
            target = ui if ui is not None else sb.current_ui
            if target is None:
                raise ValueError(
                    f"Cannot resolve {widgets!r}: no UI to resolve it against. "
                    f"Pass ui=<your ui>, or bind the widget objects directly."
                )
            widgets = sb.get_widgets_by_string_pattern(target, widgets)
        elif isinstance(widgets, QtCore.QObject):
            # A lone widget/action — every install target is a QObject, since
            # that is what carries installEventFilter + dynamic properties.
            widgets = [widgets]
        return [w for w in (widgets or []) if w is not None]


class TooltipMixin:
    """Mixin for MainWindow — stamps ``widget.tooltip`` on every registered widget.

    Does not override ``__init__``; ``MainWindow.register_widget`` applies the
    stamp, and hands the widget to :meth:`TooltipPresenter.manage`, after the
    widget is otherwise fully set up.
    """
