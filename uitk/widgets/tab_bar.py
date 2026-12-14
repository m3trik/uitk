# !/usr/bin/python
# coding=utf-8
"""A row of tabs naming a panel's modes: every mode on screen, one click to switch."""

from typing import Hashable, Optional, Tuple

from qtpy import QtCore, QtWidgets

from uitk.widgets.mixins.attributes import AttributesMixin


class TabBar(QtWidgets.QTabBar, AttributesMixin):
    """A row of tabs, each naming one of a panel's modes.

    A combo box shows one mode and takes two clicks to reach another; a tab
    row shows them all and takes one. It is the picker for the two to four
    fixed modes of a panel; a long or computed list stays a combo box's.

    Each tab carries a *key* (its label where none is given). The key is the
    bar's value: what it saves and restores (the ``state_value`` protocol), so
    a tab row that is reordered or relabeled reopens on the mode a user left,
    and what :meth:`FieldVisibility.bind` reads to show that mode's fields::

        tabs.add_tab("Bake", "bake")
        tabs.add_tab("Manage", "manage")
        fields.define("bake", [...]).define("manage", [...]).bind(tabs)

    It holds no pages: a ``QTabWidget`` stacks them, and a stack is as tall as
    its tallest page. What a tab shows is the caller's.
    """

    # Qt Designer widget-box entry.
    designer_spec = {"icon": "layout", "object_name": "tabs", "size": (200, 19)}

    #: The current tab changed: its key. The bar's value on a signal, as
    #: ``currentChanged`` carries only an index, which names another tab once
    #: the row gains or reorders one.
    key_changed = QtCore.Signal(object)
    #: The signal persistence and a slot named for the bar are wired to.
    state_signal = "key_changed"

    def __init__(self, parent: Optional[QtWidgets.QWidget] = None, **kwargs):
        super().__init__(parent)
        self.currentChanged.connect(self._announce_key)
        # A mode row, not a document's tabs: no base line under it, no scroll
        # arrows (a row that does not fit elides its labels), tabs sharing the
        # row's whole width.
        self.setDrawBase(False)
        self.setUsesScrollButtons(False)
        self.setExpanding(True)
        self.setElideMode(QtCore.Qt.ElideRight)
        self.setSizePolicy(QtWidgets.QSizePolicy.Expanding, QtWidgets.QSizePolicy.Fixed)
        self.set_attributes(self, **kwargs)

    # ------------------------------------------------------------------
    # Tabs and their keys
    # ------------------------------------------------------------------

    def add_tab(self, label: str, key: Hashable = None, tooltip: str = "") -> int:
        """Add a tab; return its index.

        Parameters:
            label: The tab's text.
            key: What the tab is called in code and in saved state; the label
                when ``None``.
            tooltip: What the mode is for, shown on hover.
        """
        # A bar's first tab becomes current as it is added, before it holds
        # its key: announced once the tab is whole, never by its label.
        before = self.currentIndex()
        blocked = self.blockSignals(True)
        try:
            index = self.addTab(label)
            if key is not None:
                self.setTabData(index, key)
            if tooltip:
                self.setTabToolTip(index, tooltip)
        finally:
            self.blockSignals(blocked)
        if self.currentIndex() != before:
            self.currentChanged.emit(self.currentIndex())
        return index

    def _announce_key(self, index: int) -> None:
        """Announce the current tab by its key; an emptied bar announces nothing."""
        if 0 <= index < self.count():
            self.key_changed.emit(self.key(index))

    def key(self, index: int) -> Hashable:
        """The key of the tab at *index* (its label where it was given none),
        or ``None`` when there is no such tab."""
        if not 0 <= index < self.count():
            return None
        data = self.tabData(index)
        return self.tabText(index) if data is None else data

    def keys(self) -> Tuple[Hashable, ...]:
        """Every tab's key, in tab order."""
        return tuple(self.key(index) for index in range(self.count()))

    def current_key(self) -> Hashable:
        """The current tab's key; ``None`` while the bar has no tab."""
        return self.key(self.currentIndex())

    def set_current_key(self, key: Hashable) -> bool:
        """Make the tab called *key* current; False when no tab is."""
        keys = self.keys()
        if key not in keys:
            return False
        self.setCurrentIndex(keys.index(key))
        return True

    # ------------------------------------------------------------------
    # The bar's value (uitk's ``state_value`` protocol)
    # ------------------------------------------------------------------

    def state_value(self) -> Hashable:
        """The current tab's key: what is saved, and what a mode is named by."""
        return self.current_key()

    def set_state_value(self, value) -> bool:
        """Open on the tab a saved *value* names; a key no tab carries any
        longer leaves the bar where it is (False)."""
        return self.set_current_key(value)

    # ------------------------------------------------------------------
    # Size
    # ------------------------------------------------------------------

    def tabSizeHint(self, index: int) -> QtCore.QSize:
        """A tab as tall as a bar of fixed height: a style sizes a tab to its
        text, which left a strip of the row's ground under every tab."""
        hint = super().tabSizeHint(index)
        fixed = self.minimumHeight()
        if fixed and fixed == self.maximumHeight():
            hint.setHeight(fixed)
        return hint

    def minimumSizeHint(self) -> QtCore.QSize:
        """As narrow as its host: the labels elide before the row forces a
        panel wider than its other rows ask."""
        return QtCore.QSize(0, super().minimumSizeHint().height())
