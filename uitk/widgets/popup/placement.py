# !/usr/bin/python
# coding=utf-8
"""Where a top-level popup surface may sit: its screen, and the on-screen clamp."""

from typing import Optional

from qtpy import QtCore, QtGui, QtWidgets


class PopupPlacement:
    """Screen resolution and the clamp for top-level surfaces.

    Shared by every surface that floats on its own: ``Menu``, an
    ``ExpandableList`` flyout, and ``MainWindow``. Each carried its own copy of
    the clamp, and the flyout's trimmed copy fell back to the PRIMARY screen
    whenever its center was off every screen, sliding a flyout that opened
    past the far edge of a secondary monitor across the desk to the primary.
    """

    @staticmethod
    def screen_for(rect: QtCore.QRect) -> Optional[QtGui.QScreen]:
        """The screen a surface with global geometry *rect* belongs to.

        The screen under its center; failing that (the center is off every
        screen) the screen it overlaps most; failing that the primary screen.

        Parameters:
            rect: The surface's global frame geometry.

        Returns:
            QtGui.QScreen or None: None only when the application has no screen.
        """
        screen = None
        if hasattr(QtWidgets.QApplication, "screenAt"):
            screen = QtWidgets.QApplication.screenAt(rect.center())

        if not screen:
            max_area = 0
            for candidate in QtWidgets.QApplication.screens():
                overlap = rect.intersected(candidate.geometry())
                area = overlap.width() * overlap.height()
                if area > max_area:
                    max_area = area
                    screen = candidate

        if not screen:
            screen = QtWidgets.QApplication.primaryScreen()
        return screen

    @classmethod
    def max_width(
        cls, widget: QtWidgets.QWidget, at: Optional[QtCore.QPoint] = None
    ) -> int:
        """The widest a top-level *widget* may grow to fit its content: two
        thirds of the available width of the screen it opens on, the bound Qt's
        ``adjustSize`` puts on a window (a menu holding a long label opened past
        its screen). A bound of the screen alone: the widget's own maximum is
        its caller's to apply (a width it was pinned to is no ceiling).

        Parameters:
            widget: A top-level widget; its frame geometry is global.
            at: Where it is about to stand, a global point: the screen under it.
                ``None``: the screen it stands on now.

        Returns:
            int: The width in pixels; Qt's widget maximum when no screen is found.
        """
        screen = None
        if at is not None and hasattr(QtWidgets.QApplication, "screenAt"):
            screen = QtWidgets.QApplication.screenAt(at)
        screen = screen or cls.screen_for(widget.frameGeometry())
        if not screen:
            return 16777215  # QWIDGETSIZE_MAX
        return screen.availableGeometry().width() * 2 // 3

    @staticmethod
    def slide_into(rect: QtCore.QRect, area: QtCore.QRect) -> QtCore.QRect:
        """*rect* moved the least that stands it inside *area*, its size kept.

        One larger than the area starts at the area's left or top edge.

        Parameters:
            rect: The surface's geometry.
            area: Where it may stand, in the same coordinates.
        """
        # The first column and row past the area: QRect's right() and bottom()
        # are its last pixel, inclusive, and measured against them a surface
        # flush with a corner moved 1 px at every check.
        right = area.x() + area.width()
        bottom = area.y() + area.height()
        x = max(area.x(), min(rect.x(), right - rect.width()))
        y = max(area.y(), min(rect.y(), bottom - rect.height()))
        return QtCore.QRect(QtCore.QPoint(x, y), rect.size())

    @classmethod
    def clamp_to_screen(cls, widget: QtWidgets.QWidget) -> None:
        """Slide a top-level *widget* fully into its screen's available area.

        Slides rather than flips: a surface near an edge may end up covering
        the thing it was anchored to. Moves only when a correction is needed,
        so an on-screen surface sees no ``move()`` at all.

        Parameters:
            widget: A top-level widget; its frame geometry is global.
        """
        frame_geo = widget.frameGeometry()
        screen = cls.screen_for(frame_geo)
        if not screen:
            return

        # Available geometry excludes taskbars and docks.
        spot = cls.slide_into(frame_geo, screen.availableGeometry()).topLeft()
        if spot != frame_geo.topLeft():
            widget.move(spot)
