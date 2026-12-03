# !/usr/bin/python
# coding=utf-8
import logging
import warnings
from qtpy import QtWidgets, QtGui, QtCore
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.convert import ConvertMixin

logger = logging.getLogger(__name__)


class ColorSwatch(QtWidgets.QPushButton, AttributesMixin, ConvertMixin):
    """Color picker button that displays and stores a selectable color value."""

    # Qt Designer widget-box entry. Declared here rather than inherited from
    # PushButton -- ``designer_spec`` is read per class, not through the MRO.
    designer_spec = {"icon": "theme", "object_name": "swatch", "size": (40, 20)}

    initializeRequested = QtCore.Signal()
    colorChanged = QtCore.Signal(QtGui.QColor)

    def __init__(self, parent=None, color=None, settings=None, **kwargs):
        super().__init__(parent)

        # Default/override color used when nothing is persisted. May be set
        # externally AFTER construction: mayatk/blendertk Color ID build
        # swatches from a .ui (so they get no `color=` kwarg) and then assign
        # `button._initialColor` to seed the per-column pastel default.
        # initializeColor() honors it as the no-settings fallback.
        self._initialColor = color
        self._settings = None
        self._keep_square = False

        # Resolve a valid _color synchronously so `.color` / updateBackgroundColor
        # work before the deferred initializeColor() runs — reading `.color`
        # (or any repaint) before the event loop spun previously raised
        # AttributeError, since _color was only created in that deferred call.
        # initializeColor() still overrides this from persisted settings.
        converted = (
            ConvertMixin.to_qobject(color, QtGui.QColor) if color is not None else None
        )
        self._color = (
            converted
            if isinstance(converted, QtGui.QColor) and converted.isValid()
            else QtGui.QColor(QtCore.Qt.white)
        )

        # Connect the custom signal to the initialization method
        self.initializeRequested.connect(
            self.initializeColor, QtCore.Qt.UniqueConnection
        )

        self.setMinimumSize(10, 10)
        # self.setProperty("class", self.__class__.__name__)
        self.set_attributes(**kwargs)  # Assume this method is defined elsewhere

        # Set settings last to ensure it can trigger initialization if necessary
        self.settings = settings

    @property
    def color(self):
        """Return the current color."""
        return self._color

    @color.setter
    def color(self, value):
        # Attempt to convert the value to a QColor using the ConvertMixin's to_qobject method
        converted_color = ConvertMixin.to_qobject(value, QtGui.QColor)

        if converted_color and isinstance(converted_color, QtGui.QColor):
            self._color = converted_color
        else:
            logger.warning("Not a colour: %r; the swatch shows white.", value)
            self._color = QtGui.QColor(QtCore.Qt.white)  # Default fallback color

        self.updateBackgroundColor()
        self.saveColor()
        self.colorChanged.emit(self._color)

    @property
    def keep_square(self):
        """Whether the swatch keeps a 1:1 aspect ratio, tracking its width."""
        return self._keep_square

    @keep_square.setter
    def keep_square(self, value):
        # Opt-in: when True the swatch pins its height to its current width on
        # every resize, so it stays square as its grid column stretches. Off by
        # default so explicit setFixedSize callers are left untouched.
        self._keep_square = bool(value)
        if self._keep_square:
            self._apply_square()

    def setSwatchColor(self, value) -> None:
        """Set the swatch colour (Qt-property setter for :attr:`color`)."""
        self.color = value

    def setKeepSquare(self, value: bool) -> None:
        """Set aspect locking (Qt-property setter for :attr:`keep_square`)."""
        self.keep_square = value

    # Qt-property mirrors so both are editable in Designer — ``swatchColor``
    # gets Designer's colour picker — and round-trip through a ``.ui`` file.
    # The snake_case properties above stay the Python-facing API; the
    # ``set<Name>`` methods exist because ``pyside6-uic`` compiles a ``.ui``
    # property into a call to one.
    #
    # Named ``swatchColor``, not ``color``: ``ColorSwatch`` extends
    # ``QPushButton``, and a Qt property named ``color`` on a widget is read by
    # the QSS engine as a style hint, which would fight the stylesheet.
    swatchColor = QtCore.Property(
        QtGui.QColor, fget=lambda self: self.color, fset=setSwatchColor
    )
    keepSquare = QtCore.Property(
        bool, fget=lambda self: self.keep_square, fset=setKeepSquare
    )

    def _apply_square(self):
        w = self.width()
        if w > 0 and self.height() != w:
            self.setFixedHeight(w)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._keep_square:
            self._apply_square()

    @property
    def settings(self):
        return self._settings

    @settings.setter
    def settings(self, value):
        self._settings = value
        # Defer the initialization trigger to ensure all properties, like
        # objectName, are set; on a timer the swatch owns, so a swatch deleted
        # before the loop turns is never called (see CollapsableGroup.__init__).
        timer = QtCore.QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self.initializeRequested.emit)
        timer.timeout.connect(timer.deleteLater)
        timer.start(0)

    def saveColor(self):
        if self.settings is None:
            return

        if not self.objectName():
            warnings.warn(
                "Attempting to save settings for a ColorSwatch widget without an objectName set.",
                RuntimeWarning,
            )
            return  # Early return to avoid attempting to save without an objectName

        # HexArgb (#AARRGGBB), not name() (#RRGGBB): the picker enables
        # ShowAlphaChannel, so alpha must survive the round-trip. Legacy
        # #RRGGBB values still load (alpha defaults to opaque).
        self.settings.setValue(
            f"colorSwatch/{self.objectName()}/color",
            self._color.name(QtGui.QColor.HexArgb),
        )

    def loadColor(self) -> bool:
        """Apply this swatch's persisted color, if one exists.

        Returns:
            bool: True if a saved value was found and applied; False otherwise
                (so initializeColor can fall back to _initialColor).
        """
        if self.settings is None:
            return False

        if not self.objectName():
            warnings.warn(
                "Attempting to load settings for a ColorSwatch widget without an objectName set.",
                RuntimeWarning,
            )
            return (
                False  # Early return to avoid attempting to load without an objectName
            )

        colorValue = self.settings.value(f"colorSwatch/{self.objectName()}/color", None)

        # Nothing persisted yet — let initializeColor apply the _initialColor
        # fallback (or keep the color resolved synchronously in __init__).
        if colorValue is None:
            return False

        self.color = colorValue
        return True

    def canSaveLoadColor(self):
        """Check if the widget is in a state that allows saving or loading the color."""
        return self.settings is not None and self.objectName()

    def initializeColor(self):
        # _color is resolved synchronously in __init__; loadColor overrides it
        # from persisted settings when present. With nothing persisted, honor
        # _initialColor — which may have been set externally after construction
        # (the mayatk/blendertk Color ID pastel defaults) — instead of leaving
        # the __init__ white fallback in place.
        if not self.loadColor() and self._initialColor is not None:
            converted = ConvertMixin.to_qobject(self._initialColor, QtGui.QColor)
            if isinstance(converted, QtGui.QColor) and converted.isValid():
                self._color = converted

        # Update UI without emitting signal
        self.updateBackgroundColor()

    def _contrast_color(self) -> QtGui.QColor:
        """Black on a light fill, white on a dark one: the text and ring color."""
        return QtGui.QColor(
            QtCore.Qt.black if self._color.lightness() > 127 else QtCore.Qt.white
        )

    def updateBackgroundColor(self):
        """Updates the widget's background color based on the check state."""
        # Fixed black outline so light fills don't blend into the panel. The
        # checked state is painted (paintEvent), not styled: a style can only
        # re-color the one border, which never reads as "selected".
        self.setStyleSheet(
            f"QPushButton {{"
            f"background-color: {self._color.name()};"
            f"color: {self._contrast_color().name()};"
            f"border-radius: 5px;"
            f"border: 1px solid black;"
            f"}}"
        )

    #: The selected ring: its distance in from the swatch's edge and its width.
    SELECTED_RING_INSET = 3
    SELECTED_RING_WIDTH = 2

    def paintEvent(self, event):
        """Paint the swatch, then -- when checked -- a ring in the fill's
        contrast color just inside the outline, so the selected swatch of a
        palette stands out whatever its color."""
        super().paintEvent(event)
        if not self.isChecked():
            return
        painter = QtGui.QPainter(self)
        try:
            painter.setRenderHint(QtGui.QPainter.Antialiasing)
            painter.setPen(QtGui.QPen(self._contrast_color(), self.SELECTED_RING_WIDTH))
            painter.setBrush(QtCore.Qt.NoBrush)
            inset = self.SELECTED_RING_INSET + self.SELECTED_RING_WIDTH / 2
            rect = QtCore.QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
            painter.drawRoundedRect(rect, 3, 3)
        finally:
            painter.end()

    def mouseDoubleClickEvent(self, event):
        """Open the colour editor on double click.

        Routed through :class:`ColorEditorPopup` rather than ``QColorDialog``:
        the swatch is the one entry point every other consumer of this widget
        already goes through -- the style editor, the colour-mapping editor and
        the DCC Color ID palettes -- so this is where they all pick up the new
        picker without an edit of their own.

        Imported inside the handler, not at module scope: the editor pulls in
        the slider and the shared model, and a swatch must stay importable
        (and paintable) wherever those are not wanted.
        """
        if event.button() != QtCore.Qt.LeftButton:
            super().mouseDoubleClickEvent(event)
            return

        # Don't call super -- it internally calls mousePressEvent which
        # would toggle the checked state a second time on double-click.
        event.accept()

        from uitk.widgets.editors.color_editor import ColorEditorPopup

        popup = ColorEditorPopup(
            color=self._color, parent=self, title="Colour", advanced=("rgb", "alpha")
        )
        # Live: the swatch IS the preview, so the colour lands as it is dragged
        # rather than on a confirmation the popup has no room for.
        popup.editor.colorChanged.connect(lambda c: setattr(self, "color", c))
        popup.exec_() if hasattr(popup, "exec_") else popup.exec()
        self.color = popup.qcolor()
        # Parented to the swatch, so it would live as long as the swatch does:
        # one hidden dialog per double-click.
        popup.deleteLater()


# -----------------------------------------------------------------------------

if __name__ == "__main__":
    import sys
    from uitk import __package__

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    main_window = QtWidgets.QMainWindow()
    main_window.setWindowTitle("Color Swatch Example")
    main_window.setStyleSheet("QMainWindow {background-color: #555;}")
    main_window.resize(300, 100)

    # Create a widget to serve as the central widget
    central_widget = QtWidgets.QWidget()
    main_window.setCentralWidget(central_widget)

    # Create a layout for the central widget
    layout = QtWidgets.QHBoxLayout(central_widget)

    test_settings = QtCore.QSettings(__package__, "DefaultSettings")
    colors = ("red", "blue", "green", "cyan")
    for index, color in enumerate(colors):  # Use enumerate to get an index
        color_swatch = ColorSwatch(
            color=QtGui.QColor(color),
            settings=test_settings,
            setObjectName=f"colorSwatch{index}",
            set_fixed_size=(50, 50),
            setCheckable=True,
        )
        layout.addWidget(color_swatch)

    main_window.show()

    sys.exit(app.exec_())

# -----------------------------------------------------------------------------
# Notes
# -----------------------------------------------------------------------------

"""
Promoting a widget in designer to use a custom class:
>   In Qt Designer, select all the widgets you want to replace,
        then right-click them and select 'Promote to...'.

>   In the dialog:
        Base Class:     Class from which you inherit. ie. QWidget
        Promoted Class: Name of the class. ie. "MyWidget"
        Header File:    Path of the file (changing the extension .py to .h)  ie. myfolder.mymodule.mywidget.h

>   Then click "Add", "Promote",
        and you will see the class change from "QWidget" to "MyWidget" in the Object Inspector pane.
"""

# deprecated ---------------------
