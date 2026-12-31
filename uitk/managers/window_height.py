# !/usr/bin/python
# coding=utf-8
"""How a window follows the height of what it is holding."""

from typing import List, Optional

from qtpy import QtCore, QtWidgets

from uitk.widgets.mixins.size_grip import SizeGripMixin


class WindowHeight:
    """One implementation of "my content changed -- follow it".

    Anything that adds, removes, shows or hides widgets changes how tall its
    window wants to be: a group collapsing, a tool switching modes, a form
    growing rows. Resizing directly is never the whole job, and it is the
    rest of the job that gets forgotten -- layouts activated in the wrong
    order report a STALE hint, a cached minimum clamps the shrink away, and a
    layout whose every visible child is height-fixed keeps dead space nobody
    asked for. That bookkeeping lives here, once, so a caller only has to say
    which of the three shapes it means:

        WindowHeight.adjust_by(window, delta, baseline=before)  # keeps extra
        WindowHeight.fit_to_content(window)                     # snaps to fit
        WindowHeight.fit_to_table(window)                       # ... to its rows
        WindowHeight.restore(window, height)                    # returns

    The difference between them is what happens to height the USER added by
    hand. :meth:`adjust_by` applies a signed delta, so an expanded window
    stays expanded; :meth:`fit_to_content` snaps to what the content needs
    and that extra height is gone. Prefer the delta whenever the caller knows
    the before/after change in pixels. :meth:`restore` is for content that
    takes turns in one window (a page for a page), where no delta is the
    answer: each turn has a height of its own, and the window returns to it.

    :meth:`fit_host` is the form for a caller that holds a widget rather than
    a window -- it resolves the window and picks that window's own way of
    fitting, which is how a panel and a popup menu can share one call site.
    :meth:`fit_host_later` is the same a turn later, for a widget that has
    just shown or hidden parts of itself. Both take ``height=`` for the
    third shape.

    Companion to :class:`SizeGripMixin`, which owns what the content's real
    minimum and maximum ARE (and the grip that drags between them); this owns
    what a window does about them when its content changes.
    """

    # ------------------------------------------------------------------
    # Measuring
    # ------------------------------------------------------------------

    @staticmethod
    def activate_layouts(window: QtWidgets.QWidget) -> None:
        """Invalidate + re-activate every layout in *window*'s tree so size
        hints reflect the latest visibility/content state before we resize.

        Pure ``activate()`` is not enough on its own -- Qt caches sizeHints
        aggressively and visibility changes on form layouts won't propagate
        without an explicit invalidate.
        """
        layouts: List[QtWidgets.QLayout] = []
        own_layout = WindowHeight._layout_of(window)
        if own_layout:
            layouts.append(own_layout)
        # Walk descendants and collect each owned layout. The callable check
        # in _layout_of guards against widgets that shadowed Qt's layout()
        # method with an instance attribute (legacy pattern in some uitk
        # widgets).
        for child in window.findChildren(QtWidgets.QWidget):
            child_layout = WindowHeight._layout_of(child)
            if child_layout:
                layouts.append(child_layout)
        # Two-pass: invalidate first (drops cached sizes everywhere), then
        # activate from the LEAVES UP.
        #
        # The order of the second pass is load-bearing, and the collection
        # above produces the wrong one: the window's own layout goes in
        # first, then ``findChildren`` walks the tree parent-first. Activating
        # a parent before the layouts nested inside it recomputes it from
        # child hints that have not refreshed yet, so the window's own
        # ``minimumSizeHint`` comes back STALE for one more event cycle.
        # Reading it in the same call frame -- which is exactly what
        # :meth:`fit_to_content` does -- then snaps the window to the PREVIOUS
        # content's height: a bridge panel switched to a template with fewer
        # parameter rows kept the taller window until some later change
        # happened to fit it again (measured on the substance panel: content
        # 265px, window stuck at 341px, every time).
        #
        # Sorted by depth rather than merely reversed: ``findChildren``'s order
        # is not a documented contract, and "every layout is activated after
        # everything nested inside it" is the property that actually matters.
        for layout in layouts:
            layout.invalidate()
        for layout in sorted(
            layouts, key=lambda lay: WindowHeight._depth(window, lay), reverse=True
        ):
            layout.activate()
        # Mark the window's size hint dirty so the next call returns the
        # recomputed value, not the cached one.
        window.updateGeometry()

    @staticmethod
    def _layout_of(widget) -> Optional[QtWidgets.QLayout]:
        """*widget*'s own layout, tolerating a shadowed ``layout`` attribute."""
        layout_attr = getattr(widget, "layout", None)
        if callable(layout_attr):
            return layout_attr()
        if isinstance(layout_attr, QtWidgets.QLayout):
            return layout_attr
        return None

    @staticmethod
    def _depth(window: QtWidgets.QWidget, layout: QtWidgets.QLayout) -> int:
        """How many widgets separate *layout*'s owner from *window* (0 = own).

        The sort key for the leaves-up activation above. Only the ORDER
        matters, so the two degenerate cases are both harmless: a layout with
        no owner yet reads as 0 and activates alongside the window's own
        layout (last), and one owned outside the window's tree counts its own
        ancestors and activates early -- neither can displace a real
        descendant from behind its parent.
        """
        widget = layout.parentWidget()
        depth = 0
        while widget is not None and widget is not window:
            widget = widget.parentWidget()
            depth += 1
        return depth

    @staticmethod
    def sync_min(window: QtWidgets.QWidget, hint: int) -> None:
        """Align *window*'s ``minimumHeight`` with a freshly-computed hint.

        QMainWindow's auto-cached ``minimumSize`` follows ``minimumSizeHint``
        UP automatically when content grows, but does NOT follow it BACK DOWN
        when content shrinks (e.g. a CollapsableGroup hides its body). The
        stale-high minimum then clamps the next ``resize()`` and masks the
        requested shrink.

        The first explicit ``setMinimumHeight()`` also disables Qt's auto-grow
        on the *same* widget -- so once we've taken over the min, we have to
        keep it in sync in BOTH directions, not just lower it on shrink.
        Always tracking the hint is what Qt was trying to do automatically;
        we're just doing it deterministically and in the same call-frame as
        the resize that needs it.
        """
        if hint < 0:
            return
        if window.minimumHeight() != hint:
            window.setMinimumHeight(hint)

    # ------------------------------------------------------------------
    # Resizing
    # ------------------------------------------------------------------

    @staticmethod
    def adjust_by(
        window: QtWidgets.QWidget, delta: int, baseline: Optional[int] = None
    ) -> None:
        """Apply a signed pixel delta to *window*'s height.

        Use when a widget knows the before/after change in pixels and wants
        the window to follow gracefully -- preserving any extra height the
        user previously expanded into, as long as the content can still use
        it. Width is preserved. Result is clamped to the true content minimum
        (``SizeGripMixin.content_min_height``, which owns the rule and
        explains why a bare ``minimumSizeHint`` is not a safe floor), so it
        can't shrink into overlap, and to the
        content maximum (via ``sync_window_max_to_content``) so it can't
        preserve or create dead space once every visible child is
        height-fixed (e.g. a CollapsableGroup hiding the only growable
        widget).

        Parameters:
            window: The window to resize.
            delta: Signed pixel delta. Positive grows, negative shrinks.
            baseline: The window height measured BEFORE the caller changed its
                content. Pass it whenever it is known -- reading ``height()``
                here instead races Qt's automatic minimum tracking: revealing
                content raises the layout minimum, and a QMainWindow sitting
                below its fresh minimum is grown to meet it, sometimes before
                this call is even reached. That growth *is* the caller's delta
                already applied, so adding delta to the grown height
                double-counts it. The surplus then lands in whatever absorbs
                slack (a trailing Expanding spacer) and reads as dead space
                above the footer once the content collapses again. Whether the
                auto-grow lands before or after entry is timing-dependent, so
                the caller's own baseline is the only stable reference.
        """
        if delta == 0:
            return
        old_height = window.height() if baseline is None else baseline
        WindowHeight._resize_within_content(window, old_height + delta)

    #: For :meth:`restore`: content with no height of its own yet.
    NATURAL = 0

    @staticmethod
    def restore(window: QtWidgets.QWidget, height: int = NATURAL) -> None:
        """Return *window* to *height*, the height it had for the content it
        now shows.

        Use when content takes turns in one window -- a page for a page --
        so each turn has a height of its own: a page with a table comes back
        as tall as the user left it, and a page of fixed rows stands at the
        height of its rows, never spread over the height of the page before
        it. Clamped as :meth:`adjust_by` clamps: the window grows to what the
        content needs, and height nothing showing can use is dropped. Width
        is preserved.

        Parameters:
            window: The window to resize.
            height: The height to return to. :attr:`NATURAL` (content not
                seen yet) is the height the window has, and what the content
                asks for (its size hint) where that is more: a table shown
                for the first time fills the window it finds, and a page of
                fixed rows still drops to its rows.
        """
        if height == WindowHeight.NATURAL:
            WindowHeight.activate_layouts(window)  # A fresh hint.
            height = max(window.height(), window.sizeHint().height())
        WindowHeight._resize_within_content(window, height)

    @staticmethod
    def _resize_within_content(window: QtWidgets.QWidget, height: int) -> None:
        """Resize *window* to *height*, clamped to what its content allows:
        never below its true minimum, never into dead space."""
        WindowHeight.activate_layouts(window)
        min_h = SizeGripMixin.content_min_height(window)
        # Also BEFORE the max-sync: syncing may itself shrink the window
        # (snapping off dead space), and the height asked for is measured
        # against the window as it was.
        new_height = max(height, min_h)
        WindowHeight.sync_min(window, min_h)
        SizeGripMixin.sync_window_max_to_content(window)
        window.resize(window.width(), new_height)  # Qt clamps to the synced max

    @staticmethod
    def fit_to_content(window: QtWidgets.QWidget) -> None:
        """Snap *window*'s height to its layout's natural content size.

        Use after bulk visibility changes (dynamic form rows, populated
        lists, ...) where computing a delta is awkward. Width is preserved.

        Loses any "extra" vertical space the user had manually expanded into.
        Use :meth:`adjust_by` when that preservation matters.
        """
        WindowHeight.activate_layouts(window)
        # Target the layout's natural content height, falling back to sizeHint.
        # When BOTH are 0 the layout exposes no height at all (e.g. marking-menu
        # submenus whose content — an ExpandableList, nested Regions — is
        # absolutely positioned in a layout-less central): leave the window at
        # its natural size rather than resize. The content floor must NOT override
        # this early return — it reports only the tiny *laid-out* part (~18px
        # for a lone nav button), and resizing to that collapsed such submenus
        # to a sliver with their real content rendered detached ("submenu shows
        # in the wrong location").
        target = window.minimumSizeHint().height()
        if target <= 0:
            target = window.sizeHint().height()
        if target <= 0:
            return
        # We have a positive content target: floor it by the true content
        # minimum so an under-reporting central (a layout min smaller than the
        # space its fixed-height children need) can't pack them into overlap.
        floor = SizeGripMixin.content_min_height(window)
        target = max(target, floor)
        WindowHeight.sync_min(window, floor)
        # Lock/free the window max to match the content so a fully-fixed
        # layout can't be stretched into dead space afterwards (and a stale
        # lock clears once the content is growable again).
        SizeGripMixin.sync_window_max_to_content(window)
        window.resize(window.width(), target)

    @staticmethod
    def fit_to_table(window: QtWidgets.QWidget) -> None:
        """Snap *window*'s height to the rows of the table it holds.

        For a window whose growable child is a table: a layout's hint says
        nothing of how many rows it has. The height stops at 85 % of the
        available screen height, past which the table scrolls. Width is
        preserved. A window with no table, or one with no rows, takes its
        ``adjustSize``.

        Parameters:
            window: The top-level window; its first ``QTableWidget`` is read.
        """
        table = window.findChild(QtWidgets.QTableWidget)
        if table is None or table.rowCount() == 0:
            window.adjustSize()
            return
        rows = sum(table.rowHeight(r) for r in range(table.rowCount()))
        table_h = table.horizontalHeader().height() + 2 + rows  # 2: the border
        around = window.height() - table.height()
        screen = window.screen()
        max_h = int(screen.availableGeometry().height() * 0.85) if screen else 800
        window.resize(window.width(), min(table_h + around, max_h))

    @staticmethod
    def fit_host(widget, height: Optional[int] = None) -> None:
        """Fit the window *widget* lives in, however that window fits.

        The form for a caller that holds a widget rather than a window -- a
        registry of rows it has just shown or hidden, say. A host that states
        its own ``fit_height_to_content`` (any :class:`MainWindow` or
        :class:`Menu`, and anything that overrides it) is asked in its own
        terms, so a panel that fits differently keeps doing so; anything else
        has its layouts settled and is asked to ``adjustSize``. Resolved at
        call time rather than bound once, because the window a widget is in
        is not necessarily the one it was built in.

        Parameters:
            widget: Any widget in the window.
            height: Return the window to this height (:meth:`restore`;
                :attr:`NATURAL` for content not seen yet) instead of fitting
                it.
        """
        if widget is None:
            return
        host = widget.window() if hasattr(widget, "window") else None
        if host is None:
            return
        if height is not None:
            WindowHeight.restore(host, height)
            return
        fit = getattr(host, "fit_height_to_content", None)
        if callable(fit):
            fit()
        elif callable(getattr(host, "adjustSize", None)):
            # Measured as fit_to_content measures: a hidden child's change
            # reaches the host's hint one posted event per level, so a bare
            # adjustSize sized it to the content it just left.
            WindowHeight.activate_layouts(host)
            host.adjustSize()

    #: Dynamic property on a window while a :meth:`fit_host_later` is queued:
    #: what was asked for (:attr:`_FIT`, or the height to return to).
    _PENDING_PROPERTY = "windowHeightFitPending"
    #: Dynamic property on a hidden window while a fit waits for its next
    #: show: what was asked for.
    _ON_SHOW_PROPERTY = "windowHeightFitOnShow"
    _FIT = -1

    @staticmethod
    def _ask(host, name: str, height: Optional[int]) -> bool:
        """Record what is asked of *host* under property *name*; ``True`` when
        nothing was waiting there. A fit outranks a height asked for the same
        turn or the same show: whoever asked for a fit needs the window at
        its content's height. Of two heights the later is the one meant."""
        waiting = host.property(name)
        if waiting is None or height is None or waiting != WindowHeight._FIT:
            host.setProperty(name, WindowHeight._FIT if height is None else int(height))
        return waiting is None

    @staticmethod
    def _asked(host, name: str) -> Optional[int]:
        """Clear what waits on *host* under *name*; the height to return to,
        ``None`` for a fit."""
        waiting = host.property(name)
        host.setProperty(name, None)
        return None if waiting in (None, WindowHeight._FIT) else int(waiting)

    @staticmethod
    def is_pending(widget) -> bool:
        """Whether a :meth:`fit_host_later` still waits on the window *widget*
        lives in, for the next turn or (hidden) for its next show: its height
        is then the one it is about to leave."""
        host = widget.window() if hasattr(widget, "window") else None
        return host is not None and any(
            host.property(name) is not None
            for name in (WindowHeight._PENDING_PROPERTY, WindowHeight._ON_SHOW_PROPERTY)
        )

    @staticmethod
    def fit_host_later(widget, height: Optional[int] = None) -> None:
        """:meth:`fit_host`, a turn of the event loop later.

        The form for a widget that has just shown or hidden parts of itself --
        a page switched, a section disclosed, a comparison put up. Deferred,
        because a container asked to re-measure while it is still hiding
        children measures the layout it is leaving. Calls for one window in
        the same turn fit it once; a fit among them outranks a *height* to
        return to (:meth:`fit_host`).

        A window not on screen when asked is not fitted then. One that has
        been shown before and announces its shows (a ``MainWindow``:
        ``is_initialized``, ``on_show``) is fitted once when it is shown
        again -- a later show restores no size of its own, so it would come
        back sized for what it held when it hid. One never shown yet is left
        to its first show, which sizes it: a fit queued during its build
        would land after that show and override the size it restored. Any
        other window not on screen is left alone; its host refits it.
        """
        if widget is None:
            return
        host = widget.window() if hasattr(widget, "window") else None
        if host is None:
            return
        if not host.isVisible():
            WindowHeight._fit_on_next_show(host, height)
            return
        if not WindowHeight._ask(host, WindowHeight._PENDING_PROPERTY, height):
            return

        def fit() -> None:
            try:
                asked = WindowHeight._asked(host, WindowHeight._PENDING_PROPERTY)
                if host.isVisible():
                    WindowHeight.fit_host(widget, height=asked)
            except RuntimeError:
                pass  # Deleted while the fit was queued.

        QtCore.QTimer.singleShot(0, fit)

    @staticmethod
    def _fit_on_next_show(host, height: Optional[int] = None) -> None:
        """Fit *host* once on its next show (see :meth:`fit_host_later`): only
        a window shown before that announces its shows; once however many
        changes arrive while it is hidden."""
        on_show = getattr(host, "on_show", None)
        if not getattr(host, "is_initialized", False) or on_show is None:
            return
        if not WindowHeight._ask(host, WindowHeight._ON_SHOW_PROPERTY, height):
            return

        def fit() -> None:
            on_show.disconnect(fit)
            asked = WindowHeight._asked(host, WindowHeight._ON_SHOW_PROPERTY)
            WindowHeight.fit_host_later(host, height=asked)

        on_show.connect(fit)
