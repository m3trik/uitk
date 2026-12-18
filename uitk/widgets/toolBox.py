# !/usr/bin/python
# coding=utf-8
from qtpy import QtWidgets, QtCore, QtGui
from uitk._bootstrap import Bootstrap
from uitk.widgets._layout_items import _LayoutItems
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.size_grip import SizeGripMixin
from uitk.widgets.separator import Separator


class HoverSwitcher(QtCore.QObject):
    """Helper class to handle hover switching logic for ToolBox."""

    def __init__(self, toolbox):
        super().__init__(toolbox)
        self.toolbox = toolbox
        self._previous_index = -1

        # Install event filter
        self.toolbox.installEventFilter(self)
        self.toolbox.currentChanged.connect(self._adjust_cursor_position)

    def eventFilter(self, obj, event):
        """Handle mouse move events for hover switching."""
        if obj == self.toolbox:
            if event.type() == QtCore.QEvent.MouseMove:
                # Check if mouse is over any of the tab buttons
                for child in self.toolbox.children():
                    if isinstance(child, QtWidgets.QAbstractButton):
                        # Map global pos to button pos
                        btn_pos = child.mapFromGlobal(QtGui.QCursor.pos())
                        if child.rect().contains(btn_pos):
                            # Find which index this button corresponds to
                            for i in range(self.toolbox.count()):
                                if self.toolbox.itemText(i) == child.text():
                                    if self.toolbox.currentIndex() != i:
                                        self.toolbox.setCurrentIndex(i)
                                    break
        return False

    def _adjust_cursor_position(self, index):
        """Adjust cursor position if moving down and cursor falls outside content."""
        # If we moved up (index < previous_index), we don't need to move cursor
        # because the content will be below the cursor.
        if index > self._previous_index:
            widget = self.toolbox.currentWidget()
            if widget:
                QtCore.QTimer.singleShot(
                    50, lambda: self._ensure_cursor_in_widget(widget)
                )

        self._previous_index = index

    def _ensure_cursor_in_widget(self, widget):
        # Native Wayland forbids warping the pointer (and reports no global
        # position to clamp against): the page switch stands on its own there.
        if not Bootstrap.positions_windows():
            return
        if widget and widget.isVisible():
            # Get global rect
            top_left = widget.mapToGlobal(QtCore.QPoint(0, 0))
            bottom_right = widget.mapToGlobal(
                QtCore.QPoint(widget.width(), widget.height())
            )
            global_rect = QtCore.QRect(top_left, bottom_right)

            cursor_pos = QtGui.QCursor.pos()

            if not global_rect.contains(cursor_pos):
                x = cursor_pos.x()
                y = cursor_pos.y()

                # Clamp to inside with small padding
                padding = 10

                if x < global_rect.left():
                    x = global_rect.left() + padding
                elif x > global_rect.right():
                    x = global_rect.right() - padding

                if y < global_rect.top():
                    y = global_rect.top() + padding
                elif y > global_rect.bottom():
                    y = global_rect.bottom() - padding

                QtGui.QCursor.setPos(x, y)


class ToolBoxHeader(Separator):
    """A ToolBox tab drawn as a rule header: a disclosure caption whose rule
    runs to the edge, lit while its page is open or the pointer is over it,
    muted otherwise (the theme's ``ToolBoxHeader[lit]`` rules color the
    caption; the rule and the chevron take the caption's color). The tab
    under it takes the click: the header only draws.
    """

    #: The rule's alpha (0-255) while lit, and while muted: an open page's
    #: rule reads as the line its content hangs from.
    LIT_RULE_ALPHA = 150
    MUTED_RULE_ALPHA = 45

    def __init__(self, parent=None, title: str = ""):
        self._lit = False
        super().__init__(parent, title=title, checkable=True)
        self.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents, True)
        self.setProperty("lit", False)

    @property
    def _RULE_ALPHA(self) -> int:  # read by Separator.paintEvent
        return self.LIT_RULE_ALPHA if self._lit else self.MUTED_RULE_ALPHA

    def isLit(self) -> bool:
        """Whether the caption is lit (its page open, or the pointer over it)."""
        return self._lit

    def setLit(self, value: bool) -> None:
        """Light or mute the caption, its chevron and its rule."""
        value = bool(value)
        if value == self._lit:
            return
        self._lit = value
        self.setProperty("lit", value)  # the theme's selector
        self._repolish()
        self.update()


class ToolBox(QtWidgets.QToolBox, AttributesMixin):
    """A QToolBox that stands at the page it shows, its tabs rule headers.

    A stock QToolBox is as tall as its tallest page needs and keeps each page
    in a scroll area whose minimum is less than the page: a window fitted to
    it clips a tall page behind a scrollbar and pads a short one. This one's
    size hint, and its minimum, are its tabs plus the page showing, and its
    window follows when the page changes (:attr:`fit_window`).

    Each tab is drawn as a :class:`ToolBoxHeader` (:meth:`header`): uitk's
    disclosure separator, a caption and a rule rather than a filled bar, so
    the tabs read as the section lines a page hangs from. The open page's
    header is lit and points down; the others are muted, point right, and
    light while the pointer is over them.

    Attributes:
        switch_on_hover (bool): If True, tabs will switch when the mouse hovers over them.
        fit_window (bool): On a page change, stand the window at the new
            page's height (its width is kept). Turn it off where the window
            holds something built to grow (a table, a log) beside the box.
    """

    # Qt Designer widget-box entry. A container: pages are dropped into it.
    designer_spec = {"icon": "stack", "object_name": "toolBox", "size": (220, 160)}

    #: The tallest the box asks to be: a page past it scrolls.
    MAX_HEIGHT = 800

    #: A tab's height: a rule header and the gap above it.
    HEADER_HEIGHT = 22

    def __init__(self, parent=None, switch_on_hover=False, fit_window=True, **kwargs):
        super().__init__(parent)
        self._hovered = None  # the tab the pointer is over (before any page is added)
        self.switch_on_hover = switch_on_hover
        self.fit_window = fit_window
        self.set_attributes(**kwargs)

        self.currentChanged.connect(self._page_changed)
        self.currentChanged.connect(self._light)

        # Initialize hover switcher if enabled
        self._hover_switcher = None
        if self.switch_on_hover:
            self._hover_switcher = HoverSwitcher(self)

    # ------------------------------------------------------------ headers
    def header(self, index: int) -> "ToolBoxHeader | None":
        """The rule header drawn over page *index*'s tab, or None for no
        such page."""
        tab = self._tab(index)
        return tab.findChild(ToolBoxHeader) if tab is not None else None

    def _tab(self, index: int) -> "QtWidgets.QAbstractButton | None":
        """Page *index*'s tab: the button QToolBox lays out just above the
        scroll area that holds the page."""
        page = self.widget(index)
        area = self._area_of(page) if page is not None else None
        layout = self.layout()
        at = layout.indexOf(area) if area is not None and layout is not None else -1
        tab = _LayoutItems.widget_at(layout, at - 1) if at > 0 else None
        return tab if isinstance(tab, QtWidgets.QAbstractButton) else None

    def itemInserted(self, index: int) -> None:
        """Draw the new page's tab as a rule header."""
        super().itemInserted(index)
        tab = self._tab(index)
        if tab is not None and tab.findChild(ToolBoxHeader) is None:
            header = ToolBoxHeader(tab, title=self.itemText(index))
            tab.setFixedHeight(self.HEADER_HEIGHT)
            tab.setCursor(QtCore.Qt.PointingHandCursor)
            tab.installEventFilter(self)
            box = QtWidgets.QVBoxLayout(tab)
            box.setContentsMargins(0, 0, 0, 2)
            box.addStretch(1)
            box.addWidget(header)
        self._light()

    def itemRemoved(self, index: int) -> None:
        super().itemRemoved(index)
        self._light()

    def setItemText(self, index: int, text: str) -> None:
        """Rename page *index*'s tab, and its header."""
        super().setItemText(index, text)
        self._light()

    def eventFilter(self, watched, event) -> bool:
        """A tab's own drawing is its header's; the pointer over a tab
        lights its header."""
        kind = event.type()
        if kind == QtCore.QEvent.Paint and watched.findChild(ToolBoxHeader) is not None:
            return True
        if kind == QtCore.QEvent.Enter:
            self._hovered = watched
            self._light()
        elif kind == QtCore.QEvent.Leave and self._hovered is watched:
            self._hovered = None
            self._light()
        return super().eventFilter(watched, event)

    def _light(self, *_) -> None:
        """Each header named by its page, open and lit for the page showing,
        closed and muted (unless the pointer is over it) for the rest."""
        current = self.currentIndex()
        for index in range(self.count()):
            header = self.header(index)
            if header is None:
                continue
            if header.title != self.itemText(index):
                header.title = self.itemText(index)
            header.setChecked(index == current)
            header.setLit(index == current or header.parentWidget() is self._hovered)

    def _page_changed(self, *_) -> None:
        """The page showing changed: ask for its height, and have the window
        follow once the switch has settled."""
        self.updateGeometry()
        if self.fit_window:
            QtCore.QTimer.singleShot(0, self._fit_window)

    def _fit_window(self) -> None:
        """Stand the window at the height its content now asks for, and hold
        its maximum to what that content can take (a window of fixed rows is
        capped at them: the cap follows the page). A box deleted before this
        queued call runs skips it."""
        try:
            window = self.window()
            if (
                window is self
                or not window.isVisible()
                or window.isMaximized()
                or window.isFullScreen()
            ):
                return
            SizeGripMixin.sync_window_max_to_content(window)
            window.resize(window.width(), window.sizeHint().height())
        except RuntimeError:  # its C++ object (or its window's) is gone
            return

    def _fitted_height(self) -> int:
        """The tabs plus the page showing, at the page's own height."""
        tabs = [
            child
            for child in self.children()
            if isinstance(child, QtWidgets.QAbstractButton)
        ]
        height = sum(
            min(max(tab.sizeHint().height(), tab.minimumHeight()), tab.maximumHeight())
            for tab in tabs
        )
        shown = len(tabs)
        page = self.currentWidget()
        if page is not None:
            shown += 1
            content, area = self._content_and_area(page)
            layout = content.layout()
            if layout is not None:
                layout.activate()
            height += max(
                content.sizeHint().height(), content.minimumSizeHint().height()
            )
            if area is not None:  # Its frame and margins stand around the content.
                height += self._chrome(area)
        layout = self.layout()
        if layout is not None:
            margins = layout.contentsMargins()
            height += (
                max(shown - 1, 0) * max(layout.spacing(), 0)
                + margins.top()
                + margins.bottom()
            )
        height += self.frameWidth() * 2
        return min(height, self.MAX_HEIGHT)

    @classmethod
    def _content_and_area(cls, page) -> tuple:
        """A page's content and the scroll area around it: a page that is a
        scroll area holding a widget, that widget and the page; any other
        page, itself and the scroll area QToolBox keeps it in (None before
        it is added)."""
        inner = page.widget() if isinstance(page, QtWidgets.QScrollArea) else None
        if inner is not None:
            return inner, page
        return page, cls._area_of(page)

    @staticmethod
    def _area_of(page) -> "QtWidgets.QScrollArea | None":
        """The scroll area a page sits in, or None before it is added."""
        viewport = page.parentWidget()
        area = viewport.parentWidget() if viewport is not None else None
        return area if isinstance(area, QtWidgets.QScrollArea) else None

    @staticmethod
    def _chrome(area) -> int:
        """What a scroll area adds above and below its content: its margins
        (a frame's width is in them) and its viewport's."""
        margins = area.contentsMargins()
        inside = area.viewportMargins()
        return margins.top() + margins.bottom() + inside.top() + inside.bottom()

    def _fitted_width(self) -> int:
        """The least width every page shows whole at: a page wider than the
        box gets a horizontal scrollbar, which takes the height its rows
        need. The widest page's, whichever shows, so the width never jumps."""
        widest = 0
        for index in range(self.count()):
            content, area = self._content_and_area(self.widget(index))
            width = content.minimumSizeHint().width()
            if area is not None:
                margins = area.contentsMargins()
                inside = area.viewportMargins()
                width += (
                    margins.left() + margins.right() + inside.left() + inside.right()
                )
            widest = max(widest, width)
        layout = self.layout()
        if layout is not None:
            margins = layout.contentsMargins()
            widest += margins.left() + margins.right()
        return widest + self.frameWidth() * 2

    def sizeHint(self):
        """The tabs plus the page showing (see the class docstring)."""
        hint = super().sizeHint()
        return QtCore.QSize(
            max(hint.width(), self._fitted_width()), self._fitted_height()
        )

    def minimumSizeHint(self):
        """As tall as :meth:`sizeHint`, as wide as the widest page needs: a
        window cannot clip a page."""
        hint = super().minimumSizeHint()
        return QtCore.QSize(
            max(hint.width(), self._fitted_width()), self._fitted_height()
        )

    def add(self, widget, text, icon=None, **kwargs):
        """Add a widget as a new tab item.

        Parameters:
            widget (QWidget): The widget to add.
            text (str): The text to display on the tab.
            icon (QIcon, optional): The icon to display on the tab.
            **kwargs: Additional attributes to set on the widget.

        Returns:
            int: The index of the added item.
        """
        if icon:
            index = self.addItem(widget, icon, text)
        else:
            index = self.addItem(widget, text)

        self.set_attributes(widget, **kwargs)

        return index
