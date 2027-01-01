# !/usr/bin/python
# coding=utf-8
"""What a panel shows, read as the person before it reads it.

The windows it has open, bottom first; the widget a name or the words on it
mean; the row of a list, a menu or a tab row, and where to click it. Nothing
here acts: :class:`uitk.testing.PanelStage` does, and a recorder that plays a
real session shares this half.
"""

import difflib

from qtpy import QtCore, QtGui, QtWidgets, shiboken

Qt = QtCore.Qt


class StageError(AssertionError):
    """A step could not be taken as a person would take it; says what was there instead."""


class _PanelReaderInternal:
    """How windows are told apart and ranked, and rows walked."""

    #: What is read on a widget, the first that says something.
    _WORDS = ("text", "title", "currentText", "placeholderText")

    @classmethod
    def _owners(cls, window) -> list:
        """The windows *window* was opened from, the nearest first."""
        owners, parent = [], window.parentWidget()
        while parent is not None and len(owners) < 16:
            owners.append(cls.identity(parent.window()))
            parent = parent.window().parentWidget()
        return owners

    @staticmethod
    def _plain(text: str) -> str:
        """*text* without its markup, its mnemonic and a menu row's shortcut."""
        if "<" in text:
            text = QtGui.QTextDocumentFragment.fromHtml(text).toPlainText()
        return text.partition("\t")[0].replace("&", "").strip()

    @classmethod
    def _cells(cls, view, parent):
        """``(text, index)`` of each cell of *view* under *parent*, in reading order."""
        model = view.model()
        for row in range(model.rowCount(parent)):
            for column in range(model.columnCount(parent)):
                index = model.index(row, column, parent)
                yield str(index.data() or ""), index
            yield from cls._cells(view, model.index(row, 0, parent))

    @classmethod
    def _rows(cls, widget) -> list:
        """``(text, place)`` of each row of *widget*: a tab's number, a menu's action
        or a model index. Empty for a widget that has none."""
        if isinstance(widget, QtWidgets.QTabBar):
            shown = filter(widget.isTabVisible, range(widget.count()))
            return [(cls._plain(widget.tabText(i)), i) for i in shown]
        if isinstance(widget, QtWidgets.QMenu):
            shown = [a for a in widget.actions() if a.isVisible() and a.text()]
            return [(cls._plain(action.text()), action) for action in shown]
        if isinstance(widget, QtWidgets.QComboBox):
            root, column = widget.rootModelIndex(), widget.modelColumn()
            return [
                (widget.itemText(i), widget.model().index(i, column, root))
                for i in range(widget.count())
            ]
        if isinstance(widget, QtWidgets.QAbstractItemView):
            return list(cls._cells(widget, widget.rootIndex()))
        return []


class PanelReader(_PanelReaderInternal):
    """Reads of a panel and of what it has open (see the module docstring)."""

    @classmethod
    def text(cls, widget) -> str:
        """The words a person reads on *widget*: its text, title, choice or hint."""
        for name in cls._WORDS:
            read = getattr(widget, name, None)
            try:
                value = read() if callable(read) else None
            except (TypeError, RuntimeError):  # another signature under the same name
                continue
            if isinstance(value, str) and value.strip():
                return cls._plain(value)
        return ""

    @classmethod
    def describe(cls, widget) -> str:
        """*widget* in a message: its name, its words, its class."""
        text = cls.text(widget)
        words = f" {text[:40]!r}" if text else ""
        return f"{widget.objectName() or '-'}{words} ({type(widget).__name__})"

    @staticmethod
    def identity(window) -> int:
        """What tells *window* from another: its C++ address (a host hands out a new
        wrapper for each lookup), or the object's own where it is no Qt one (a host's
        native window)."""
        try:
            return shiboken.getCppPointer(window)[0]
        except TypeError:
            return id(window)

    @classmethod
    def identities(cls, windows) -> list:
        """The :meth:`identity` of each of *windows* that has not been deleted."""
        return [cls.identity(window) for window in windows if shiboken.isValid(window)]

    @classmethod
    def stacked(cls, own, skip=(), strays=False) -> list:
        """The visible windows among *own* and what they opened, bottom first.

        *own* in its order, the dialogs those own, menus and lists (one opened
        from a menu over that menu), tips.

        Parameters:
            own: The windows to read, a panel's or several.
            skip: Windows never taken.
            strays: Also take a dialog nothing owns (a message box given no parent).
        """
        own, skip = cls.identities(own), cls.identities(skip)
        found = []
        for window in QtWidgets.QApplication.topLevelWidgets():
            key = cls.identity(window)
            if not window.isVisible() or key in skip or window.width() < 2:
                continue
            owners, kind = cls._owners(window), window.windowType()
            if key in own:
                rank = (0, own.index(key))
            elif kind == Qt.ToolTip:
                rank = (3, 0)
            elif kind == Qt.Popup:
                rank = (2, len(owners))
            elif strays or any(owner in own for owner in owners):
                rank = (1, len(owners))
            else:
                continue
            found.append((rank, len(found), window))
        return [window for *_order, window in sorted(found, key=lambda each: each[:2])]

    @classmethod
    def find(cls, name: str, windows) -> QtWidgets.QWidget:
        """The widget of *windows* (bottom first) that *name* means: an object
        name, else the words read on it. The topmost window's comes first, and
        one that shows before one that does not.

        Raises:
            StageError: No widget is called that, or several show those words;
                lists the nearest names there are.
        """
        every = []
        for window in reversed(windows):
            every += [window, *window.findChildren(QtWidgets.QWidget)]
        # Qt's own parts (a scroll area's viewport, a spin box's field) are no one's names.
        every = [w for w in every if not w.objectName().startswith("qt_")]
        named = [w for w in every if w.objectName() == name]
        found = named or [w for w in every if cls.text(w) == name]
        found = [w for w in found if w.isVisible()] or found
        # The words of a widget's own part (a label in its button) are that widget's.
        found = [
            w for w in found if not any(o is not w and o.isAncestorOf(w) for o in found)
        ]
        if len(found) == 1 or (named and found):
            return found[0]
        if found:
            raise StageError(
                f"{name!r} is on {len(found)} widgets, name one: {cls._list(found)}"
            )
        words = {}
        for widget in every:
            if widget.isVisible():
                for word in (widget.objectName(), cls.text(widget)):
                    words.setdefault(word, widget)
        words.pop("", None)
        near = [words[w] for w in difflib.get_close_matches(name, words, 5, 0.4)]
        listed = near or [w for w in every if w.isVisible() and cls.text(w)][:12]
        raise StageError(
            f"nothing is named or labeled {name!r}; "
            f"{'the nearest' if near else 'showing'}: {cls._list(listed)}"
        )

    @classmethod
    def _list(cls, widgets) -> str:
        return ", ".join(dict.fromkeys(map(cls.describe, widgets))) or "nothing"

    @classmethod
    def row(cls, widget, item: str):
        """``(widget to click, point on it)`` of the row *item* of *widget*: a tab
        row, a menu, a list, table or tree, or a combo whose list is open. A row
        out of sight is scrolled to.

        Raises:
            StageError: It has no such row (lists its rows), or it takes no click.
        """
        if isinstance(widget, QtWidgets.QTabWidget):
            widget = widget.tabBar()
        rows = cls._rows(widget)
        place = next((place for text, place in rows if text == item), None)
        if place is None:
            shown = [repr(text) for text, _place in rows if text][:20]
            raise StageError(
                f"{cls.describe(widget)} has no row {item!r}; "
                f"its rows: {', '.join(shown) or 'none'}"
            )
        if isinstance(place, int):
            live, at = widget.isTabEnabled(place), widget.tabRect(place).center()
        elif isinstance(widget, QtWidgets.QMenu):
            live, at = place.isEnabled(), widget.actionGeometry(place).center()
        else:
            live, at = bool(place.flags() & Qt.ItemIsEnabled), None
        if not live:
            raise StageError(f"the row {item!r} of {cls.describe(widget)} is disabled")
        if at is not None:
            return widget, at
        view = widget.view() if isinstance(widget, QtWidgets.QComboBox) else widget
        if view.visualRect(place).isEmpty():  # asked first: a tree's scrollTo opens branches
            raise StageError(f"the row {item!r} of {cls.describe(widget)} is not showing")
        view.scrollTo(place)
        rect, port = view.visualRect(place), view.viewport()
        # A row can be wider than the list that shows it: a point past its edge is no one's.
        return port, QtCore.QPoint(
            min(rect.center().x(), port.width() // 2), rect.center().y()
        )

    @staticmethod
    def middle(widget) -> QtCore.QPoint:
        """Where a person clicks *widget*: its middle, but the box itself of a check
        box or radio button wider than its words (beside them it takes no click)."""
        style, center = QtWidgets.QStyle, widget.rect().center()
        for kind, part in (
            (QtWidgets.QCheckBox, style.SE_CheckBoxIndicator),
            (QtWidgets.QRadioButton, style.SE_RadioButtonIndicator),
        ):
            if isinstance(widget, kind) and not widget.hitButton(center):
                option = QtWidgets.QStyleOptionButton()
                widget.initStyleOption(option)
                return widget.style().subElementRect(part, option, widget).center()
        return center
