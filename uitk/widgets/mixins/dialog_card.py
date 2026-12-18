# !/usr/bin/python
# coding=utf-8
"""Mixin: the surface a quick dialog wears -- one rounded card.

:class:`~uitk.widgets.messageBox.MessageBox` (a toast or a prompt) and
:class:`~uitk.widgets.input_dialog.InputDialog` (one answer to type or pick)
are the same thing to whoever reads them: something small that came up over
their work and asks to be read. So they share one look, declared once in
``style.qss`` under ``DialogCard``: the menus' opaque ground, a hairline
(``DIALOG_BORDER``), rounded corners (``DIALOG_RADIUS``), the window shadow, and
buttons sized to their labels, of which the one Enter answers is filled.

A form or a viewer is a window, with a header and a footer: see
:class:`~uitk.widgets.windowPanel.WindowPanel`.
"""

from typing import Optional

from qtpy import QtCore, QtGui, QtWidgets

from uitk._bootstrap import Bootstrap


class DialogCardMixin:
    """Makes a ``QDialog`` subclass a card. Call :meth:`_init_card` once the
    dialog is constructed."""

    #: The style class ``style.qss`` draws the card by.
    CARD_CLASS = "DialogCard"

    #: The theme worn when nothing names another.
    DEFAULT_THEME = "dark"

    #: A modal card's window flags. ``Qt.Dialog`` is required: a set of hints
    #: alone has no window type, and with a parent Qt then makes the dialog an
    #: embedded child. No ``Qt.Tool``, which need not show above the host, and
    #: the dialog blocking a session has to be findable.
    CARD_FLAGS = (
        QtCore.Qt.Dialog
        | QtCore.Qt.WindowStaysOnTopHint
        | QtCore.Qt.FramelessWindowHint
    )

    #: Dragging the card's ground moves it: it has no title bar to hold. Off
    #: for a toast, which a click sends away.
    card_movable: bool = True

    _drag_from: Optional[QtCore.QPoint] = None

    def _init_card(self) -> None:
        Bootstrap.set_translucent(self)  # what lets the corners be round
        self.setProperty("class", f"{type(self).__name__} {self.CARD_CLASS}")

    def _style_card(self, theme: str, **tokens) -> None:
        """Wear *theme*, with any *tokens* of it replaced on this card."""
        from uitk.themes.style_sheet import StyleSheet

        # One sheet a card: a shared popup restyles for every message it shows.
        sheet = self.findChild(StyleSheet, "", QtCore.Qt.FindDirectChildrenOnly) or StyleSheet(self)
        # Never blurred: the blur is the window's rectangle, past the corners.
        sheet.set(theme=theme, WINDOW_BLUR="off", **tokens)

    def paintEvent(self, event) -> None:  # noqa: N802 -- Qt override
        """Paint the card: Qt draws no style sheet background on a translucent
        window (``WA_StyledBackground`` included)."""
        option = QtWidgets.QStyleOption()
        option.initFrom(self)
        painter = QtGui.QPainter(self)
        self.style().drawPrimitive(
            QtWidgets.QStyle.PE_Widget, option, painter, self
        )
        painter.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802 -- Qt override
        if self.card_movable and event.button() == QtCore.Qt.LeftButton:
            self._drag_from = event.globalPos() - self.pos()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802 -- Qt override
        if self._drag_from is not None and event.buttons() & QtCore.Qt.LeftButton:
            self._drag_to(event.globalPos() - self._drag_from)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802 -- Qt override
        self._drag_from = None
        super().mouseReleaseEvent(event)

    def _drag_to(self, position: QtCore.QPoint) -> None:
        """Move the card, or hand the drag to the compositor where a client
        can't move its own window (native Wayland)."""
        if Bootstrap.positions_windows():
            self.move(position)
            return
        self._drag_from = None  # the compositor has the pointer now
        handle = self.windowHandle()
        if handle is not None:
            handle.startSystemMove()
