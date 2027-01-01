# !/usr/bin/python
# coding=utf-8
"""A small modal card that asks for one answer: a heading, what is wanted, the
field or list to answer in, and OK / Cancel.

What ``Switchboard.input_dialog`` and ``list_input_dialog`` open; a widget with
no Switchboard asks here. It is the same card as a :class:`~uitk.widgets.messageBox.MessageBox` prompt
(:class:`~uitk.widgets.mixins.dialog_card.DialogCardMixin`). Two or more answers
are a form: :class:`~uitk.widgets.formPanel.FormPanel`.
"""

from typing import Any, Callable, Iterable, Optional, Sequence, Tuple

from qtpy import QtCore, QtGui, QtWidgets

from uitk._bootstrap import Bootstrap
from uitk.managers.cursor_manager import CursorManager
from uitk.widgets.comboBox import ComboBox
from uitk.widgets.doubleSpinBox import DoubleSpinBox
from uitk.widgets.lineEdit import LineEdit
from uitk.widgets.mixins.dialog_card import DialogCardMixin
from uitk.widgets.popup.placement import PopupPlacement
from uitk.widgets.popup.window import PopupWindow


class InputDialog(DialogCardMixin, QtWidgets.QDialog):
    """Asks for one answer in *editor*, which takes the focus.

    :meth:`for_text`, :meth:`for_number`, :meth:`for_list` and :meth:`for_choice` build the kinds
    there are; :meth:`ask` opens one and answers::

        frame = InputDialog.for_number("Go to Frame", "Frame:", 12).ask()

    Parameters:
        editor: The widget answered in; the dialog takes ownership.
        value: Reads the answer *editor* holds.
        title: The card's heading, and the window's title.
        label: What to enter, above the editor.
        parent: The window that asks. The card opens over it and wears its
            theme. Without one it opens over the application's active window.
        theme: A theme to wear instead of the parent's.
    """

    # Not a Designer widget-box entry: a window, opened from code.
    designer_spec = {"visible": False}

    MARGINS = (16, 13, 16, 14)

    #: The editor's width: room for what it opens with, between these.
    EDITOR_WIDTH = (268, 480)

    #: The rows a list shows before it scrolls, and the fewest it makes room for.
    MAX_ROWS = 12
    MIN_ROWS = 3

    def __init__(
        self,
        editor: QtWidgets.QWidget,
        value: Callable[[], Any],
        title: str = "",
        label: str = "",
        parent: Optional[QtWidgets.QWidget] = None,
        theme: Optional[str] = None,
    ):
        super().__init__(parent, self.CARD_FLAGS)
        self._init_card()
        self.setWindowTitle(title)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(*self.MARGINS)
        layout.setSpacing(6)
        # The card is always its content's height: an error line comes and goes.
        layout.setSizeConstraint(QtWidgets.QLayout.SetFixedSize)

        #: The heading, the prompt and the reason a value is refused.
        self.title_label = self._add_label("dialogTitle", title)
        self.label = self._add_label("dialogLabel", label)
        self.editor = editor
        #: ``value()``: the answer as it stands in the editor.
        self.value = value
        editor.setMinimumWidth(self.EDITOR_WIDTH[0])
        layout.addWidget(editor)
        self.error_label = self._add_label("dialogError", "")

        self.button_box = QtWidgets.QDialogButtonBox(
            QtWidgets.QDialogButtonBox.Ok | QtWidgets.QDialogButtonBox.Cancel
        )
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addSpacing(6)
        layout.addWidget(self.button_box)
        editor.setFocus()

        from uitk.themes.style_sheet import StyleSheet

        self._style_card(theme or StyleSheet.theme_of(parent, self.DEFAULT_THEME))

    def _add_label(self, name: str, text: str) -> QtWidgets.QLabel:
        """A line of the card, hidden while it has nothing to say."""
        label = QtWidgets.QLabel(text)
        label.setObjectName(name)
        label.setWordWrap(True)
        label.setVisible(bool(text))
        self.layout().addWidget(label)
        return label

    def ask(self) -> Any:
        """Open the card, wait, and answer with :attr:`value`, ``None`` when it
        was canceled. The dialog is released: build another to ask again."""
        # A slot's busy cursor stands aside for the field's and the buttons'.
        with CursorManager.suspend():
            accepted = self.exec_() == QtWidgets.QDialog.Accepted
        answer = self.value() if accepted else None
        self.deleteLater()
        return answer

    def showEvent(self, event) -> None:  # noqa: N802 -- Qt override
        # Before Qt's own placement, which stands aside for a moved dialog.
        if (
            not event.spontaneous()
            and not self.testAttribute(QtCore.Qt.WA_Moved)
            and Bootstrap.positions_windows()
        ):
            self._open_over_the_asker()
            self.setAttribute(QtCore.Qt.WA_Moved, True)
        super().showEvent(event)

    def _open_over_the_asker(self) -> None:
        """Center the card over the window that asks (the parent's, else the
        active one, else the screen the pointer is on), all of it on screen.

        Qt centers a dialog with no parent on the main screen, whichever one
        the person works on, and a host may leave it in that screen's corner.
        """
        parent = self.parentWidget()
        asker = parent.window() if parent else PopupWindow.active_window()
        if asker is not None and asker is not self and asker.isVisible():
            over = asker.frameGeometry()
        else:
            screen = (
                QtGui.QGuiApplication.screenAt(QtGui.QCursor.pos())
                or QtGui.QGuiApplication.primaryScreen()
            )
            over = screen.availableGeometry()
        self.adjustSize()
        box = QtCore.QRect(self.rect())
        box.moveCenter(over.center())
        self.move(box.topLeft())
        PopupPlacement.clamp_to_screen(self)

    def set_ready(self, ready: bool) -> None:
        """Whether OK (and Enter) may be pressed yet."""
        self.button_box.button(QtWidgets.QDialogButtonBox.Ok).setEnabled(bool(ready))

    def set_error(self, reason: str = "") -> None:
        """Say why the value is refused, under the field; ``""`` clears it."""
        self.error_label.setText(reason)
        self.error_label.setVisible(bool(reason))
        if isinstance(self.editor, LineEdit):
            if reason:
                self.editor.set_action_color("invalid")
            else:
                self.editor.reset_action_color()
        if self.isVisible():
            self.adjustSize()

    @classmethod
    def for_text(
        cls,
        title: str = "",
        label: str = "",
        text: str = "",
        parent: Optional[QtWidgets.QWidget] = None,
        placeholder: str = "",
        validate: Optional[Callable[[str], bool]] = None,
        error_text: str = "Invalid input.",
    ) -> "InputDialog":
        """A card asking for a line of text, *text* selected to be typed over;
        the answer is stripped.

        OK waits for a value *validate* accepts (any text but blank, without
        one). A refused value says *error_text*; an empty field is only
        unanswered, so it says nothing.
        """
        line = LineEdit()
        line.setText(text)
        line.setPlaceholderText(placeholder)
        line.selectAll()
        dialog = cls(line, lambda: line.text().strip(), title, label, parent)

        def check(value: str) -> None:
            valid = bool(validate(value) if validate is not None else value.strip())
            dialog.set_ready(valid)
            dialog.set_error("" if valid or not value.strip() else error_text)

        line.textChanged.connect(check)
        check(text)
        dialog._fit_width(line.fontMetrics().horizontalAdvance(text) + 24)
        return dialog

    @classmethod
    def for_number(
        cls,
        title: str = "",
        label: str = "",
        value: float = 0.0,
        parent: Optional[QtWidgets.QWidget] = None,
        minimum: float = -1e6,
        maximum: float = 1e6,
        decimals: int = 2,
    ) -> "InputDialog":
        """A card asking for a number from *minimum* to *maximum*, *value*
        selected to be typed over."""
        field = DoubleSpinBox()
        field.setDecimals(decimals)
        field.setRange(minimum, maximum)
        field.setValue(value)
        field.selectAll()
        return cls(field, field.value, title, label, parent)

    @classmethod
    def for_list(
        cls,
        items: Iterable,
        title: str = "",
        label: str = "",
        parent: Optional[QtWidgets.QWidget] = None,
        multi: bool = True,
        selected: Iterable = (),
    ) -> "InputDialog":
        """A card asking which of *items* (shown as their ``str``), *selected*
        ones to start with. A double-click answers; OK waits for a choice."""
        listing = QtWidgets.QListWidget()
        listing.setSelectionMode(
            QtWidgets.QAbstractItemView.ExtendedSelection
            if multi
            else QtWidgets.QAbstractItemView.SingleSelection
        )
        listing.addItems([str(item) for item in items])
        preselect = {str(item) for item in selected}
        for row in range(listing.count()):
            if listing.item(row).text() in preselect:
                listing.item(row).setSelected(True)

        dialog = cls(
            listing,
            lambda: [item.text() for item in listing.selectedItems()],
            title,
            label,
            parent,
        )
        listing.itemDoubleClicked.connect(dialog.accept)

        def check() -> None:
            dialog.set_ready(bool(listing.selectedItems()))

        listing.itemSelectionChanged.connect(check)
        check()
        dialog._fit_rows(listing)
        return dialog

    @classmethod
    def for_choice(
        cls,
        choices: Sequence[Tuple[Any, str, str]],
        title: str = "",
        label: str = "",
        parent: Optional[QtWidgets.QWidget] = None,
        current: Any = None,
        ok_text: str = "",
    ) -> "InputDialog":
        """A card asking which of *choices*, each ``(value, text, what it does)``:
        the chosen one's words stand under it. It opens on *current* (else the
        first), and answers the chosen value. *ok_text* names OK for the act."""
        box = ComboBox()
        for value, text, _note in choices:
            box.addItem(text, value)
        dialog = cls(box, lambda: box.currentData(), title, label, parent)
        #: What the chosen one does, under the choice.
        dialog.note_label = QtWidgets.QLabel()
        dialog.note_label.setObjectName("dialogNote")
        dialog.note_label.setWordWrap(True)
        dialog.layout().insertWidget(dialog.layout().indexOf(box) + 1, dialog.note_label)
        notes = [note for _value, _text, note in choices]

        def say(index: int) -> None:
            note = notes[index] if 0 <= index < len(notes) else ""
            dialog.note_label.setText(note)
            dialog.note_label.setVisible(bool(note))

        box.currentIndexChanged.connect(say)
        values = [value for value, _text, _note in choices]
        box.setCurrentIndex(values.index(current) if current in values else 0)
        say(box.currentIndex())
        if ok_text:
            dialog.button_box.button(QtWidgets.QDialogButtonBox.Ok).setText(ok_text)
        dialog._fit_width(max((box.fontMetrics().horizontalAdvance(text) for _v, text, _n in choices), default=0) + 48)
        return dialog

    def _fit_width(self, content: int) -> None:
        """Give the editor room for *content* px, within :attr:`EDITOR_WIDTH`."""
        low, high = self.EDITOR_WIDTH
        self.editor.setMinimumWidth(min(max(content, low), high))

    def _fit_rows(self, listing: QtWidgets.QListWidget) -> None:
        """Make *listing* as tall as its rows, between the two row limits."""
        self.ensurePolished()
        listing.ensurePolished()
        shown = min(max(listing.count(), self.MIN_ROWS), self.MAX_ROWS)
        row = listing.sizeHintForRow(0)
        if row <= 0:  # an empty list has no row to measure
            row = listing.fontMetrics().height() + 4
        frame = listing.height() - listing.viewport().height()
        listing.setFixedHeight(row * shown + max(frame, 2 * listing.frameWidth()))
        scroll_bar = listing.verticalScrollBar().sizeHint().width()
        self._fit_width(listing.sizeHintForColumn(0) + scroll_bar + 8)
