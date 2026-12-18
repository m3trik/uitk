# !/usr/bin/python
# coding=utf-8
from qtpy import QtCore, QtGui, QtWidgets
from uitk._bootstrap import Bootstrap
from uitk.themes.style_sheet import StyleSheet
from uitk.widgets._layout_items import _LayoutItems
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.dialog_card import DialogCardMixin
from uitk.widgets.mixins.text import RichTextFormatter


class MessageBox(DialogCardMixin, QtWidgets.QMessageBox, AttributesMixin):
    """A short HTML message on a card: a toast that closes itself, or, given
    buttons, a prompt that waits for its answer.

    A toast takes no focus. It waits while the pointer rests on it, and a click
    sends it away. A prompt is dragged by its ground; Enter answers the filled
    button and Esc the one that means no, or nothing at all.

    Parameters:
        location (str/QPoint): Where it opens: ``"topMiddle"`` (default),
            ``"topLeft"``, ``"bottomLeft"``, ``"bottomRight"`` or a global
            point; any other word is the middle of the screen.
        theme (str/None): The theme worn, :attr:`_default_theme` when not
            given; ``None`` leaves the styling to the caller.
        timeout (float/str/None): seconds before a box without buttons
            closes itself; ``"auto"`` times it to its text
            (:meth:`reading_time`); ``None`` or ``0`` never closes it. A box
            with buttons waits for its answer.
    """

    buttonMapping = {
        "Ok": QtWidgets.QMessageBox.Ok,
        "Open": QtWidgets.QMessageBox.Open,
        "Save": QtWidgets.QMessageBox.Save,
        "Cancel": QtWidgets.QMessageBox.Cancel,
        "Close": QtWidgets.QMessageBox.Close,
        "Discard": QtWidgets.QMessageBox.Discard,
        "Apply": QtWidgets.QMessageBox.Apply,
        "Reset": QtWidgets.QMessageBox.Reset,
        "RestoreDefaults": QtWidgets.QMessageBox.RestoreDefaults,
        "Help": QtWidgets.QMessageBox.Help,
        "SaveAll": QtWidgets.QMessageBox.SaveAll,
        "Yes": QtWidgets.QMessageBox.Yes,
        "YesToAll": QtWidgets.QMessageBox.YesToAll,
        "No": QtWidgets.QMessageBox.No,
        "NoToAll": QtWidgets.QMessageBox.NoToAll,
        "Abort": QtWidgets.QMessageBox.Abort,
        "Retry": QtWidgets.QMessageBox.Retry,
        "Ignore": QtWidgets.QMessageBox.Ignore,
        "NoButton": QtWidgets.QMessageBox.NoButton,
        None: QtWidgets.QMessageBox.NoButton,
    }

    #: Default StyleSheet theme registered for new MessageBox instances.
    #: Set to ``None`` on the class to skip auto-registration globally
    #: (caller takes over styling).
    _default_theme = "dark"

    # Sentinel — using a class-level constant resolved at call time so changes
    # to ``MessageBox._default_theme`` after import affect new instances.
    _USE_DEFAULT_THEME = object()

    #: Label -> button for the non-standard names :meth:`setStandardButtons`
    #: was given. Read-only here; each box rebinds its own.
    _labelled_buttons: dict = {}

    #: ``timeout="auto"``: a glance to find the box plus the visible text at
    #: READING_CHARS_PER_SECOND (~200 wpm), clamped to AUTO_TIMEOUT_RANGE. The
    #: ceiling keeps a long message from lingering; the full text is logged.
    READING_GLANCE = 1.0
    READING_CHARS_PER_SECOND = 20
    AUTO_TIMEOUT_RANGE = (1.5, 4.0)

    #: How long a toast takes to fade once its time is up, in ms.
    FADE_MS = 140

    #: Room around the message (left, top, right, bottom), and half of what
    #: parts a prompt's message from its buttons (Qt keeps an empty row between).
    TOAST_MARGINS = (12, 7, 12, 8)
    PROMPT_MARGINS = (16, 14, 16, 14)
    BUTTON_GAP = 7

    #: px a corner :attr:`location` keeps from the screen's edges, and the
    #: ``"topMiddle"`` one from its top.
    EDGE_MARGIN = 24
    TOP_OFFSET = 150

    # A MessageBox is two widgets wearing one class: a PASSIVE TOAST that must
    # never take focus, and an INTERACTIVE PROMPT that cannot work unless it
    # does. Only the toast flags were ever applied, to both.
    _TOAST_FLAGS = (
        QtCore.Qt.WindowType.WindowDoesNotAcceptFocus
        | QtCore.Qt.WindowStaysOnTopHint
        | QtCore.Qt.Tool
        | QtCore.Qt.FramelessWindowHint
    )
    # ``exec_()`` is app-modal by definition: it blocks the host DCC until the
    # user answers. Carrying WindowDoesNotAcceptFocus there produced a prompt
    # that halted the host while refusing every keypress meant to dismiss it,
    # and ``autoClose`` deliberately skips buttoned boxes, so nothing else
    # could close it either -- an unrecoverable hang. Qt.Tool is dropped for the
    # same reason: a Tool window need not appear in the task bar or above the
    # host, so the thing blocking the session could not be found. Frameless and
    # always-on-top are KEPT -- they are the styled look, and neither prevents
    # answering the prompt.
    # (A modal card's flags, an input dialog's too: DialogCardMixin.CARD_FLAGS.)
    _PROMPT_FLAGS = DialogCardMixin.CARD_FLAGS

    card_movable = False  # a toast; as_prompt turns it on

    def __init__(
        self,
        parent=None,
        location="topMiddle",
        align="left",
        timeout=None,
        theme=_USE_DEFAULT_THEME,
        **kwargs,
    ):
        QtWidgets.QMessageBox.__init__(self, parent)

        self.setWindowModality(QtCore.Qt.NonModal)
        self.setStandardButtons(QtWidgets.QMessageBox.NoButton)
        self._init_card()
        self.setWindowFlags(self._TOAST_FLAGS)

        self.setTextFormat(QtCore.Qt.RichText)
        self._label = self.findChild(QtWidgets.QLabel, "qt_msgbox_label")
        self._background = None
        self._fade = None
        # The box came up under a pointer already there: not one reading it.
        self._under_pointer = False

        self.location = location
        self.align = align

        # Always initialize the timer
        self.menu_timer = QtCore.QTimer(self)
        self.menu_timer.setSingleShot(True)
        self.menu_timer.timeout.connect(self._fade_away)

        self.timeout = timeout

        # Resolve default sentinel against the *class* attribute at call time
        # so subclasses or runtime overrides of ``_default_theme`` win without
        # rebinding the default expression on this method.
        self._theme = self._default_theme if theme is self._USE_DEFAULT_THEME else theme
        self._apply_theme()
        self.set_attributes(**kwargs)

    @property
    def timeout(self):
        """Seconds before a buttonless box closes itself, ``"auto"``, or
        ``None`` (never). Set ``None``, ``0`` or less to never close."""
        return self._timeout

    @timeout.setter
    def timeout(self, value) -> None:
        if isinstance(value, str):
            if value != "auto":
                raise ValueError(f"timeout must be seconds, 'auto' or None: {value!r}")
            self._timeout = value
        else:
            self._timeout = float(value) if value and value > 0 else None

    @classmethod
    def reading_time(cls, text: str) -> float:
        """Seconds to read *text* (HTML or plain) -- the ``"auto"`` timeout.

        Counts the visible characters, so markup costs nothing and a long
        path costs what it takes to read; clamped to
        :attr:`AUTO_TIMEOUT_RANGE`.
        """
        doc = QtGui.QTextDocument()
        doc.setHtml(text or "")
        chars = len(" ".join(doc.toPlainText().split()))
        low, high = cls.AUTO_TIMEOUT_RANGE
        seconds = cls.READING_GLANCE + chars / cls.READING_CHARS_PER_SECOND
        return min(max(seconds, low), high)

    def _present(self) -> None:
        """Time and place the box for its current text: (re)start the
        auto-close countdown and move it to :attr:`location`."""
        self._end_fade()
        self._start_countdown()
        self.move_(self.location)
        self._under_pointer = self.geometry().contains(QtGui.QCursor.pos())

    def _start_countdown(self) -> None:
        """(Re)start the time to the auto-close. A box with buttons is waiting
        for an answer and gets none."""
        seconds = (
            self.reading_time(self.text()) if self._timeout == "auto" else self._timeout
        )
        if seconds is None or self.buttons():
            self.menu_timer.stop()
        else:
            self.menu_timer.start(round(seconds * 1000))

    @property
    def theme(self):
        """The theme the box wears, or ``None`` when its caller styles it."""
        return self._theme

    @theme.setter
    def theme(self, value) -> None:
        if value != self._theme:
            self._theme = value
            self._apply_theme()

    def _apply_theme(self) -> None:
        """Wear the theme, the current message's own background over it."""
        if self._theme is None:
            return
        tokens = {}
        if self._background is not None:
            fill = RichTextFormatter.resolve_background(self._background)
            tokens["MENU_BACKGROUND"] = fill or "transparent"
            if not fill:  # nothing but the words
                tokens.update(DIALOG_BORDER="transparent", WINDOW_SHADOW="off")
        self._style_card(self._theme, **tokens)

    def setStandardButtons(self, *buttons):
        """Set the box's buttons; none given means no buttons.

        Each is a Qt ``StandardButton`` or its name (case-insensitive,
        ``"YesToAll"``), or any other string, which becomes a button wearing
        that label -- so a prompt can name what each answer does
        (``"Override All"``) instead of borrowing Yes/No. Labeled buttons sit
        after the standard ones' roles in the platform's order, among
        themselves in the order given, and :meth:`exec_` answers with the
        label. Calling again replaces every button.
        """
        for custom in self._labelled_buttons.values():
            self.removeButton(custom)
            custom.deleteLater()
        self._labelled_buttons = {}
        if not buttons:
            # Set to no buttons if none are provided
            super().setStandardButtons(QtWidgets.QMessageBox.NoButton)
            return

        standardButtons = QtWidgets.QMessageBox.StandardButtons()
        labels = []
        for button in buttons:
            if isinstance(button, str):
                resolved = self._standard_button(button)
                if resolved is None:
                    # Not a Qt name: a button of its own. (A dropped name left
                    # a dialog missing its affirmative action -- live-caught:
                    # "Fix" produced a Cancel-only box.)
                    labels.append(button)
                    continue
                standardButtons |= resolved
            elif isinstance(button, QtWidgets.QMessageBox.StandardButton):
                standardButtons |= button

        super().setStandardButtons(standardButtons)
        # Qt names a key in the text (``&Yes``), which the base style always
        # draws underlined. The key stays; the underline goes.
        for button in self.buttons():
            key = button.shortcut()
            button.setText(button.text().replace("&", ""))
            button.setShortcut(key)
        for label in labels:
            # Shown as given: an ``&`` is a word here, not a shortcut key.
            self._labelled_buttons[label] = self.addButton(
                label.replace("&", "&&"), QtWidgets.QMessageBox.ActionRole
            )

    def set_default_button(self, name: str) -> None:
        """Make the button called *name* the one Enter answers.

        *name* is a standard button's name or a labeled button's label, as
        given to :meth:`setStandardButtons`. Left unset, Qt picks one itself
        -- for a prompt that can waive a safety check, name the safe answer.

        Raises:
            ValueError: No button of the box is called *name*.
        """
        self.setDefaultButton(self.button_named(name))

    def button_named(self, name: str) -> QtWidgets.QAbstractButton:
        """The button called *name*, a standard one's name or a labeled one's
        label, as given to :meth:`setStandardButtons` -- to disable it, say,
        with a tooltip that tells why.

        Raises:
            ValueError: No button of the box is called *name*.
        """
        button = self._labelled_buttons.get(name)
        if button is None:
            standard = self._standard_button(name)
            button = self.button(standard) if standard is not None else None
        if button is None:
            raise ValueError(f"MessageBox has no button called {name!r}.")
        return button

    @classmethod
    def _standard_button(cls, name: str):
        """The Qt ``StandardButton`` *name* spells, case-insensitively, or None.

        Matched against the real names: ``str.capitalize()`` once lowercased
        interior capitals, so "RestoreDefaults" / "YesToAll" never resolved.
        """
        wanted = str(name).lower()
        return next(
            (
                v
                for k, v in cls.buttonMapping.items()
                if isinstance(k, str) and k.lower() == wanted
            ),
            None,
        )

    def move_(self, location) -> None:
        # Honor an explicit QPoint — the class docstring promises point support.
        if isinstance(location, QtCore.QPoint):
            self.move(location)
            return

        # The screen under the cursor, not the primary one, so the popup lands
        # on the active display. Its rect carries the screen's global offset
        # (non-zero left/top on a secondary monitor) and leaves out a task bar.
        screen = (
            QtWidgets.QApplication.screenAt(QtGui.QCursor.pos())
            or QtWidgets.QApplication.primaryScreen()
        )
        area, box = screen.availableGeometry(), QtCore.QRect(self.rect())
        inset = area.adjusted(*(n * self.EDGE_MARGIN for n in (1, 1, -1, -1)))

        if location == "bottomRight":
            box.moveBottomRight(inset.bottomRight())
        elif location == "topLeft":
            box.moveTopLeft(inset.topLeft())
        elif location == "bottomLeft":
            box.moveBottomLeft(inset.bottomLeft())
        else:  # the middle of the screen if location is not recognized
            box.moveCenter(area.center())
            if location == "topMiddle":
                box.moveTop(area.top() + self.TOP_OFFSET)

        self.move(box.topLeft())

    def setText(
        self,
        string,
        fontColor=None,
        background=None,
        fontSize=4,
    ) -> None:
        """Set the text to be displayed with the specified alignment unless overridden by HTML.

        Parameters:
            string (str): The text or HTML content to display.
            fontColor (str): The text color; ``None`` is the theme's.
            background (bool/float/str/None): The card's ground for this
                message. ``None`` (default) is the theme's. ``True`` is an
                opaque dark gray; ``False`` / ``0`` shows the words alone;
                a ``float`` 0-1 sets the gray's opacity; a CSS color ``str``
                is used verbatim.
            fontSize (int): The HTML font size (3 is the widget's own).
        """
        s = RichTextFormatter.format(
            string,
            align=self.align,
            font_color=fontColor,
            font_size=fontSize,
            link_color=self._theme and StyleSheet.link_color(self),
        )
        super().setText(s)
        if background != self._background:
            self._background = background
            self._apply_theme()
        # A reused, still-showing box gets no showEvent from show(): time and
        # place the new text here, or it inherits what was left of the old
        # one's time and grows off-center from the old one's position.
        if self.isVisible():
            self._tighten()
            self._present()

    def _lay_out(self) -> None:
        """Set the card's margins on Qt's own layout, which starts with an
        indent meant for an icon."""
        prompt = bool(self.buttons())
        layout = self.layout()
        layout.setContentsMargins(*(self.PROMPT_MARGINS if prompt else self.TOAST_MARGINS))
        layout.setVerticalSpacing(self.BUTTON_GAP if prompt else 0)
        if (
            self.icon() == QtWidgets.QMessageBox.NoIcon
            and _LayoutItems.widget_at_position(layout, 0, 0) is None
        ):
            indent = layout.itemAtPosition(0, 0)  # itemAt on purpose: a spacer
            if indent is not None and indent.spacerItem():
                indent.spacerItem().changeSize(0, 0)
                layout.setHorizontalSpacing(0)
        # The row would shrink to its buttons' least width and crop their labels.
        for button in self.buttons():
            button.ensurePolished()
            button.setMinimumWidth(button.sizeHint().width())
        # The message takes the width, or the empty indent shares it.
        column = layout.getItemPosition(layout.indexOf(self._label))[1]
        layout.setColumnStretch(column, 1)
        layout.invalidate()

    def _tighten(self) -> None:
        """Narrow a wrapped message to the width its lines need: Qt gives each
        one the full width it may have, which leaves a word alone on the last
        line and nothing beside it."""
        label = self._label
        if not label.wordWrap():
            return
        self.layout().activate()
        widest = label.width()
        height = label.heightForWidth(widest)
        spare = self.width() - self.layout().totalMinimumSize().width()
        low, high = max(widest - spare, label.minimumSizeHint().width()), widest
        while low < high:
            middle = (low + high) // 2
            if label.heightForWidth(middle) <= height:
                high = middle
            else:
                low = middle + 1
        self.setFixedSize(self.width() - (widest - high), self.height())

    def event(self, event):
        handled = super().event(event)
        if event.type() == QtCore.QEvent.LayoutRequest and self.isVisible():
            self._tighten()  # Qt has just sized the box again
        return handled

    def autoClose(self):
        # Only a buttonless box closes itself. Asked of buttons(), not
        # standardButtons(): a prompt whose buttons are all labeled has no
        # standard one, and was closed before it was answered.
        if not self.buttons():
            self.accept()

    def _fade_away(self) -> None:
        """Close the box as its time runs out, fading where a window can."""
        if not Bootstrap.fades_windows():
            self.autoClose()
            return
        if self._fade is None:
            self._fade = QtCore.QPropertyAnimation(self, b"windowOpacity", self)
            self._fade.setDuration(self.FADE_MS)
            self._fade.setStartValue(1.0)
            self._fade.setEndValue(0.0)
            self._fade.finished.connect(self.autoClose)
        self._fade.start()

    def _end_fade(self) -> None:
        """Stop a fade under way: the box is wanted again, or gone."""
        if self._fade is not None:
            self._fade.stop()
            self.setWindowOpacity(1.0)

    def showEvent(self, event):
        self._lay_out()
        super().showEvent(event)  # Qt sizes the box to its message here
        self._tighten()
        self._present()

    def hideEvent(self, event):
        # Stop the timer when the MessageBox is hidden
        self.menu_timer.stop()
        self._end_fade()
        super().hideEvent(event)

    def enterEvent(self, event):
        """Hold a toast the pointer comes to: it is being read."""
        if not self._under_pointer:
            self.menu_timer.stop()
            self._end_fade()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._under_pointer = False
        if self.isVisible():
            self._start_countdown()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event):
        """A click sends a toast away; a prompt waits for its buttons."""
        super().mouseReleaseEvent(event)
        if event.button() == QtCore.Qt.LeftButton:
            self.autoClose()

    def keyPressEvent(self, event):
        """Esc leaves a prompt Qt would not let go of, having found no button
        in it that means no: unanswered, so :meth:`exec_` returns ``None``."""
        super().keyPressEvent(event)
        if event.matches(QtGui.QKeySequence.Cancel) and self.isVisible():
            self._answered = False
            self.reject()

    def as_prompt(self):
        """Re-flag this box as an interactive prompt rather than a toast.

        Idempotent, and applied before the window is realized so the change
        costs no flicker. Kept separate from :meth:`exec_` so the flag
        contract is assertable without entering a modal event loop -- a test
        that has to spin ``exec_()`` to check a window flag is a test that
        hangs the suite the same way the bug hangs the host.
        """
        # ORDER IS LOAD-BEARING: setWindowModality() RESETS the window flags to
        # Qt's defaults for the widget type (measured: 0x40801 -> 0x8003003, i.e.
        # the frameless/on-top set replaced by Dialog|Title|SysMenu|Close). Setting
        # the flags first therefore discards them silently, which is why modality
        # is applied FIRST here and in __init__.
        self.setWindowModality(QtCore.Qt.ApplicationModal)
        self.setWindowFlags(self._PROMPT_FLAGS)
        self.card_movable = True
        return self

    def exec_(self):
        """Ask, and answer with the clicked button's name or label; ``None``
        when the prompt was left unanswered."""
        # A modal prompt needs focus and needs to be findable; the toast flags
        # set in __init__ deny both. See _PROMPT_FLAGS.
        self.as_prompt()

        # Call the original exec_ method and store the result
        self._answered = True
        resultEnum = super().exec_()
        if not self._answered:
            return None

        # A labeled button answers with its label. Asked FIRST: Qt returns an
        # opaque index for a non-standard button, which could collide with a
        # standard button's enum value.
        clicked = self.clickedButton()
        for label, button in self._labelled_buttons.items():
            if button is clicked:
                return label

        # Convert the enum result to a string using the buttonMapping
        resultString = next(
            (k for k, v in MessageBox.buttonMapping.items() if v == resultEnum),
            None,
        )

        # Return the string representation of the result
        return resultString


# --------------------------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    # Return the existing QApplication object, or create a new one if none exists.
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    w = MessageBox()
    w.setText("Warning: Backface Culling is now <hl>OFF</hl>")
    w.show()

    sys.exit(app.exec_())

# --------------------------------------------------------------------------------------------
# Notes
# --------------------------------------------------------------------------------------------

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
