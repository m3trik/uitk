# !/usr/bin/python
# coding=utf-8
"""The one look of an icon button that is a switch."""
from qtpy import QtCore, QtGui, QtWidgets


class _FramePainter(QtCore.QObject):
    """Draws the checked frame over a switch, after the button paints itself.

    An event filter rather than a stylesheet border: an option box trims its
    buttons' side borders on the buttons themselves, to close the seams between
    them, and a theme's ``BORDER_W`` may be 0, so a stylesheet border would lose
    sides, or the whole frame, there.
    """

    def eventFilter(self, widget, event):
        if event.type() != QtCore.QEvent.Paint or not SwitchLook.is_checked(widget):
            return False
        try:
            widget.paintEvent(event)
        except (AttributeError, RuntimeError, TypeError):
            # A widget whose paintEvent Python cannot reach paints as usual,
            # unframed: the check color still marks it checked.
            return False
        SwitchLook._paint_frame(widget)
        return True


class SwitchLook:
    """A switch's two looks: checked, and not.

    Checked, its glyph takes the theme's check color (:attr:`CHECKED_TOKEN`)
    and a frame of :attr:`FRAME_WIDTH` in the theme's highlight color
    (:attr:`FRAME_TOKEN`) rings the button; unchecked, its glyph takes the
    theme's off color (:attr:`OFF_TOKEN`) and no frame. Both follow the theme.
    Every icon switch wears it: an option box's toggles (``ToggleOption``,
    ``DisableOption``, the spin-box locks) and a state-cycling button whose
    states say ``checked`` (``IconStates``).

    The glyph's color is drawn by ``IconManager`` from :meth:`token`; the frame
    by :meth:`set_checked`, on any widget.
    """

    CHECKED_TOKEN = "ICON_CHECKED"
    OFF_TOKEN = "ICON_OFF"
    FRAME_TOKEN = "BUTTON_HOVER"
    FRAME_WIDTH = 1
    #: The widget property that marks a switch checked.
    PROPERTY = "switchChecked"

    _painter = None

    @classmethod
    def token(cls, checked: bool) -> str:
        """The theme color a switch's glyph takes, *checked* or not."""
        return cls.CHECKED_TOKEN if checked else cls.OFF_TOKEN

    @classmethod
    def is_checked(cls, widget) -> bool:
        """Whether *widget* wears the checked look."""
        return bool(widget is not None and widget.property(cls.PROPERTY))

    @classmethod
    def set_checked(cls, widget: QtWidgets.QWidget, checked: bool) -> None:
        """Show *widget* checked (framed) or not; a no-op on ``None``."""
        if widget is None:
            return
        checked = bool(checked)
        if cls.is_checked(widget) == checked:
            return
        if checked and not widget.property("_switchFramed"):
            if cls._painter is None:
                cls._painter = _FramePainter()
            widget.installEventFilter(cls._painter)
            widget.setProperty("_switchFramed", True)
        widget.setProperty(cls.PROPERTY, checked)
        widget.update()

    @classmethod
    def _paint_frame(cls, widget) -> None:
        from uitk.themes.style_sheet import StyleSheet
        from uitk.managers.icon_manager import IconManager

        parsed = StyleSheet._parse_color(
            StyleSheet.resolve_variable(cls.FRAME_TOKEN, widget, "#6482a0")
        )
        if not parsed:
            return
        color = QtGui.QColor(*parsed[:3], round(StyleSheet._alpha(parsed)))
        if not widget.isEnabled():
            color.setAlphaF(color.alphaF() * IconManager.DISABLED_OPACITY)
        width = cls.FRAME_WIDTH
        rect = QtCore.QRectF(widget.rect()).adjusted(
            width / 2, width / 2, -width / 2, -width / 2
        )
        painter = QtGui.QPainter(widget)
        try:
            painter.setPen(QtGui.QPen(color, width))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawRect(rect)
        finally:
            painter.end()
