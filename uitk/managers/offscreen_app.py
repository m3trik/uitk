# !/usr/bin/python
# coding=utf-8
"""A QApplication for a process no one looks at, whose widgets draw as they would on screen.

Qt's ``offscreen`` platform opens no window and takes no focus, but on Windows it
finds no font (every letter is a box) and falls back to another style and a light
palette, so sizes and pictures are not the ones a person gets.
:meth:`OffscreenApp.ensure` makes one that is given Windows' own.

A process that builds an application of its own as it starts (a DCC's headless
Python) must be given this one first: the one it makes holds no widgets, and Qt
allows one a process.
"""

import atexit
import os

from qtpy import QtCore, QtGui, QtWidgets


class _OffscreenAppInternal:
    """How the application is dressed."""

    #: What the ``offscreen`` platform's palette lacks of a dark Windows desktop's.
    PALETTE = {
        "Window": "#1e1e1e",
        "WindowText": "#ffffff",
        "Base": "#2d2d2d",
        "AlternateBase": "#0fffffff",
        "ToolTipBase": "#3c3c3c",
        "ToolTipText": "#d4d4d4",
        "PlaceholderText": "#80ffffff",
        "Text": "#ffffff",
        "Button": "#3c3c3c",
        "ButtonText": "#ffffff",
        "BrightText": "#6b6b6b",
        "Light": "#787878",
        "Midlight": "#5a5a5a",
        "Dark": "#1e1e1e",
        "Mid": "#282828",
        "Shadow": "#000000",
        "Highlight": "#404040",
        "HighlightedText": "#ffffff",
        "Link": "#6b6b6b",
    }
    #: Windows' own text, and its style where this Qt has it.
    FONT, POINTS, STYLE = "Segoe UI", 9, "windows11"
    #: Where Qt's offscreen platform looks for fonts.
    FONTS_ENV = "QT_QPA_FONTDIR"

    @classmethod
    def _make(cls) -> QtWidgets.QApplication:
        """The application, its platform given as an argument: a variable would
        reach every program this process starts."""
        fonts = os.path.join(os.environ.get("SystemRoot", ""), "Fonts")
        lend = (
            os.name == "nt"
            and cls.FONTS_ENV not in os.environ
            and os.path.isdir(fonts)
        )
        if lend:
            os.environ[cls.FONTS_ENV] = fonts
        try:
            app = QtWidgets.QApplication(["offscreen", "-platform", "offscreen"])
            QtGui.QFontDatabase.families()  # read now: Qt puts it off to the first text
        finally:
            if lend:
                os.environ.pop(cls.FONTS_ENV, None)
        return app

    @classmethod
    def _dress(cls, app: QtWidgets.QApplication) -> None:
        if os.name == "nt":
            app.setFont(QtGui.QFont(cls.FONT, cls.POINTS))
        if cls.STYLE in QtWidgets.QStyleFactory.keys():
            app.setStyle(cls.STYLE)
        palette = QtGui.QPalette()
        for role, color in cls.PALETTE.items():
            palette.setColor(getattr(QtGui.QPalette, role), QtGui.QColor(color))
        app.setPalette(palette)


class OffscreenApp(_OffscreenAppInternal):
    """The application of a process with no screen (see the module docstring)."""

    @classmethod
    def ensure(cls) -> QtWidgets.QApplication:
        """The QApplication running, else a new offscreen one that draws as the desktop does.

        One already running is returned as it is, whatever its platform and look.

        Raises:
            RuntimeError: A Qt application runs that holds no widgets, and no
                other can be made: call this before what made it.
        """
        app = QtCore.QCoreApplication.instance()
        if app is not None:
            if not isinstance(app, QtWidgets.QApplication):
                raise RuntimeError(
                    f"this process runs a {type(app).__name__}, which holds no widgets, and Qt "
                    "allows one application: call OffscreenApp.ensure() before what made it"
                )
            return app
        app = cls._make()
        cls._dress(app)
        app.setQuitOnLastWindowClosed(False)
        atexit.register(cls._close)
        return app

    @staticmethod
    def _close() -> None:
        """End the application while Python is whole: a host that exits with one
        still up hangs or faults in Qt's own teardown."""
        app = QtWidgets.QApplication.instance()
        if app is not None:
            app.shutdown()
