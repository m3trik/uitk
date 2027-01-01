# !/usr/bin/python
# coding=utf-8
"""The one monospace font of the widgets that show code and logs."""

from typing import Optional

from pythontk import LoggerExt
from qtpy import QtGui


class _MonospaceFont:
    """The fixed-width font Qt finds here."""

    #: First installed wins: read from the stack pythontk's ``log_box`` pins its
    #: tinted rows to, so those rows render in the family a pane counts its
    #: columns in. The trailing generic resolves through fontconfig on Linux.
    FAMILIES = tuple(family.strip("'\" ") for family in LoggerExt.MONOSPACE_FAMILIES.split(","))

    @classmethod
    def get(cls, point_size: Optional[int] = None) -> QtGui.QFont:
        """A new font over :attr:`FAMILIES`, resolved the way Qt resolves a CSS
        ``font-family`` list; at the application's size when none is given."""
        font = QtGui.QFont()
        font.setFamilies(list(cls.FAMILIES))
        font.setStyleHint(QtGui.QFont.Monospace)
        if point_size is not None:
            font.setPointSize(point_size)
        return font
