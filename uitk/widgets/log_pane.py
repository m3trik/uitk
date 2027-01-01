# !/usr/bin/python
# coding=utf-8
import logging
from typing import Optional

import pythontk as ptk
from qtpy import QtCore, QtGui, QtWidgets

from uitk.widgets.collapsableGroup import CollapsableGroup
from uitk.widgets.textEditLogHandler import TextEditLogHandler


class LogPane(CollapsableGroup):
    """A panel's log: a text area under a title that folds it away.

    The text area is :attr:`output`, a ``QTextBrowser`` whose links never
    navigate, so an ``action://`` link reaches the panel instead of blanking the
    log. A form places the pane as one widget and names the text area as its
    Slots class reads it::

        <widget class="LogPane" name="output_grp">
         <property name="outputName"><string notr="true">txt000</string></property>
        </widget>

    and says there how low the text area may go (``outputMinimumHeight``: the
    pane's own would keep it from folding), whether it opens that low, the rest
    of the room left to the form's other rows (``outputYields``), and whether it
    shows a scroll bar (``outputScrollBar``).

    Give the pane an ``objectName``: whether it is folded is kept under it, per
    window (:class:`CollapsableGroup`).

    Parameters:
        parent: The widget the pane sits in.
        **kwargs: Attributes to set, as :meth:`set_attributes` takes them.
    """

    # Qt Designer widget-box entry: a leaf, since it brings its own text area.
    designer_spec = {
        "icon": "code",
        "object_name": "output_grp",
        "size": (240, 120),
        "container": False,
    }

    TITLE = "• • •"

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, **kwargs):
        super().__init__(self.TITLE, parent)
        # The style sheet reads the class by this property, not by inheritance.
        self.setProperty("class", CollapsableGroup.__name__)
        self.setAlignment(QtCore.Qt.AlignCenter)
        # A new font, not a copy of the current one: only the weight is set, so
        # the family and size keep coming from the window.
        font = QtGui.QFont()
        font.setBold(True)
        self.setFont(font)
        self._logger = None

        self.output = QtWidgets.QTextBrowser(self)
        self.output.setObjectName("output")
        self.output.setOpenLinks(False)
        self.output.setOpenExternalLinks(False)
        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(1)
        layout.addWidget(self.output)

        self.set_attributes(**kwargs)

    def getOutputName(self) -> str:
        """The text area's ``objectName``."""
        return self.output.objectName()

    def setOutputName(self, name: str) -> None:
        """Name the text area as the panel's Slots class reads it."""
        self.output.setObjectName(name)

    outputName = QtCore.Property(str, fget=getOutputName, fset=setOutputName)

    def getOutputMinimumHeight(self) -> int:
        """The least height of the text area."""
        return self.output.minimumHeight()

    def setOutputMinimumHeight(self, height: int) -> None:
        """Keep the text area at least *height* high while the pane is open."""
        self.output.setMinimumHeight(height)

    outputMinimumHeight = QtCore.Property(
        int, fget=getOutputMinimumHeight, fset=setOutputMinimumHeight
    )

    def getOutputYields(self) -> bool:
        """Whether the text area asks for its least height alone."""
        policy = self.output.sizePolicy().verticalPolicy()
        return policy == QtWidgets.QSizePolicy.Ignored

    def setOutputYields(self, yields: bool) -> None:
        """Ask for the least height alone, so a row the form stretches (a table)
        has the rest; or for a text area's usual height. Either way the log
        takes the room no other row wants."""
        policy = self.output.sizePolicy()
        policy.setVerticalPolicy(
            QtWidgets.QSizePolicy.Ignored if yields else QtWidgets.QSizePolicy.Expanding
        )
        self.output.setSizePolicy(policy)

    outputYields = QtCore.Property(bool, fget=getOutputYields, fset=setOutputYields)

    def getOutputScrollBar(self) -> bool:
        """Whether a log longer than the pane shows a scroll bar."""
        policy = self.output.verticalScrollBarPolicy()
        return policy != QtCore.Qt.ScrollBarAlwaysOff

    def setOutputScrollBar(self, shown: bool) -> None:
        """Show a scroll bar when one is needed, or never: the log still scrolls
        by the wheel, the whole width its own."""
        self.output.setVerticalScrollBarPolicy(
            QtCore.Qt.ScrollBarAsNeeded if shown else QtCore.Qt.ScrollBarAlwaysOff
        )

    outputScrollBar = QtCore.Property(
        bool, fget=getOutputScrollBar, fset=setOutputScrollBar
    )

    @property
    def logger(self) -> logging.Logger:
        """A logger of this pane's own, whose records land in :attr:`output`.

        Per pane, not the class-shared one a ``LoggingMixin`` hands out: two
        panels open at once would append into each other's log, and closing one
        would tear down the other's handler.
        """
        if self._logger is None:
            self._logger = self.build_logger(self.output)
        return self._logger

    @staticmethod
    def build_logger(output: Optional[QtWidgets.QTextEdit] = None) -> logging.Logger:
        """A private logger writing to *output*, or to nothing without one.

        Parameters:
            output: The text area its records are appended to.
        """
        logger = logging.Logger(f"uitk.LogPane.{id(output):x}", logging.NOTSET)
        logger.propagate = False
        logger.parent = None
        ptk.LoggerExt.patch(logger)
        logger.setLevel(logging.INFO)
        logger.hide_logger_name(True)
        if output is not None:
            logger.set_text_handler(TextEditLogHandler)
            logger.setup_logging_redirect(output)
        return logger

    def clear(self) -> None:
        """Empty the log."""
        self.output.clear()
