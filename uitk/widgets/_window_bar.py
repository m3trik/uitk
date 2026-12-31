# !/usr/bin/python
# coding=utf-8
"""How a window's bar takes its place: what ``Header`` and ``Footer`` share."""

from typing import Callable

from qtpy import QtWidgets


class _WindowBar:
    """The attaching of a header or a footer to the widget it serves."""

    @staticmethod
    def attach(
        bar: QtWidgets.QWidget,
        name: str,
        widget: QtWidgets.QWidget,
        place: Callable[[QtWidgets.QLayout], None],
    ) -> bool:
        """Put *bar* in *widget*'s layout, and expose it there as *name*.

        A QMainWindow stands for its central widget, and a widget with no
        layout is given a vertical one with no margins.

        Parameters:
            bar: The header or footer.
            name: The attribute it is reached by on the widget (``"header"``).
            widget: The widget, or the QMainWindow, the bar serves.
            place: Adds the bar to the layout it is handed, at the bar's end.

        Returns:
            Whether it was attached: False when *widget* already holds it.
        """
        if getattr(widget, name, None) is bar:
            return False
        if isinstance(widget, QtWidgets.QMainWindow) and widget.centralWidget():
            widget = widget.centralWidget()
        layout = widget.layout()
        if not isinstance(layout, QtWidgets.QLayout):
            layout = QtWidgets.QVBoxLayout(widget)
            layout.setContentsMargins(0, 0, 0, 0)
            widget.setLayout(layout)
        place(layout)
        bar.setParent(widget)
        setattr(widget, name, bar)
        return True
