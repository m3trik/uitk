# !/usr/bin/python
# coding=utf-8
"""Scrolls a widget's laid-out rows when it is shorter than they are."""

from typing import Callable, List, Optional, Tuple

from qtpy import QtCore, QtWidgets

from uitk.widgets._layout_items import _LayoutItems
from uitk.widgets.overflow_indicator import OverflowIndicator


class _RowScroller(QtCore.QObject):
    """Moves the rows of one box layout inside a host shorter than they are.

    The rows stay the host's own children in the host's own layout: the layout
    is set aside while it scrolls, seats the rows over the full height they
    take, and each scroll moves them from there (a layout itself seats nothing
    above its widget's top edge). The host clips what is past its edges.
    A hidden ``QScrollBar`` holds the value and its range, so the wheel's steps
    and limits are Qt's, and the shared :class:`OverflowIndicator` marks the
    ends that have more rows.

    The pointer resting on an arrow scrolls that way, faster the longer it
    rests. It is polled rather than waited for: during a marking-menu gesture
    one of the rows holds the mouse grab, and no Enter reaches anything else.

    Parameters:
        host: The widget whose rows scroll; it answers ``verticalScrollBar()``
            with :attr:`bar`.
        layout: The host's layout holding the rows.
        cursor_pos: Returns the pointer's global position.
        on_moved: Called after a scroll has moved the rows.
        on_left_arrow: Called once the pointer no longer rests on an arrow.
    """

    TICK_MS = 16
    #: Pixels per tick as the pointer reaches an arrow, and the most times
    #: faster it gets (one more for each second it rests there).
    STEP_PX = 8
    MAX_SPEEDUP = 5

    def __init__(
        self,
        host: QtWidgets.QWidget,
        layout: QtWidgets.QLayout,
        cursor_pos: Callable[[], QtCore.QPoint],
        on_moved: Callable[[], None],
        on_left_arrow: Callable[[], None],
    ):
        super().__init__(host)
        self._host = host
        self._layout = layout
        self._cursor_pos = cursor_pos
        self._on_moved = on_moved
        self._on_left_arrow = on_left_arrow
        self._seats: List[Tuple[QtWidgets.QWidget, QtCore.QPoint]] = []
        self._ticks_on_arrow = 0
        self._arrows: Optional[OverflowIndicator] = None
        self.active = False

        self.bar = QtWidgets.QScrollBar(QtCore.Qt.Vertical, host)
        self.bar.hide()
        self.bar.valueChanged.connect(self._on_value_changed)
        self._timer = QtCore.QTimer(self)
        self._timer.setInterval(self.TICK_MS)
        self._timer.timeout.connect(self._tick)
        host.installEventFilter(self)

    def eventFilter(self, obj, event):
        """Place the rows when the set-aside layout would have."""
        if self.active:
            # LayoutRequest: a row came, went or changed. Show: rows never
            # shown until now had no seat in the layout.
            if event.type() in (QtCore.QEvent.LayoutRequest, QtCore.QEvent.Show):
                self._seat_rows()
        return False

    def begin(self, row_height: int, value: int) -> None:
        """Scroll the rows in the host as tall as it stands now.

        Parameters:
            row_height: One row's, the wheel's step.
            value: How far down the rows to start, in pixels.
        """
        self.active = False  # the bar's setup below is not a scroll
        self._layout.setEnabled(False)
        self.bar.setPageStep(self._host.height())
        self.bar.setSingleStep(max(1, row_height))
        self._seat_rows()
        self.bar.setValue(value)
        self.active = True
        self._move_rows()
        if self._arrows is None:
            self._arrows = OverflowIndicator.attach(self._host)
        self._arrows.raise_()  # above the rows added since
        self._arrows.refresh()
        self._ticks_on_arrow = 0
        self._timer.start()

    def end(self) -> None:
        """Give the rows back to the layout."""
        self.pause()
        if not self.active:
            return
        self.active = False
        self._seats = []
        self.bar.setRange(0, 0)
        self._layout.setEnabled(True)
        self._layout.invalidate()
        self._layout.activate()

    def pause(self) -> None:
        """Stop following the pointer (the host is hidden)."""
        self._timer.stop()
        self._ticks_on_arrow = 0

    def wheel(self, event) -> bool:
        """Scroll by a wheel *event*; False when nothing scrolls here."""
        if not self.active:
            return False
        QtWidgets.QApplication.sendEvent(self.bar, event)
        # At either end too: passed on, it would scroll what is behind.
        event.accept()
        return True

    def on_arrow(self, pos: QtCore.QPoint) -> bool:
        """Whether the global point *pos* is on a scroll arrow."""
        return self.active and self._arrows.edge_at(pos) is not None

    def _seat_rows(self) -> None:
        """Lay the rows over the height they take, then scroll them back."""
        host = self._host
        height = max(host.height(), host.sizeHint().height())
        self._layout.invalidate()
        self._layout.setGeometry(QtCore.QRect(0, 0, host.width(), height))
        self._seats = [(w, w.pos()) for w in _LayoutItems.widgets(self._layout)]
        self.bar.setRange(0, height - host.height())
        self._move_rows()

    def _move_rows(self) -> None:
        up = QtCore.QPoint(0, -self.bar.value())
        for row, seat in self._seats:
            row.move(seat + up)

    def _on_value_changed(self, _value: int) -> None:
        if self.active:
            self._move_rows()
            self._on_moved()

    def _tick(self) -> None:
        edge = self._arrows.edge_at(self._cursor_pos())
        if edge is None:
            if self._ticks_on_arrow:
                self._ticks_on_arrow = 0
                self._on_left_arrow()
            return
        seconds = self._ticks_on_arrow * self.TICK_MS / 1000
        step = round(self.STEP_PX * min(self.MAX_SPEEDUP, 1 + seconds))
        self._ticks_on_arrow += 1
        self.bar.setValue(self.bar.value() + (step if edge == "bottom" else -step))
