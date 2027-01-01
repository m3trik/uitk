# !/usr/bin/python
# coding=utf-8
"""One row of a parameter panel: a label in the label column, a control beside it.

The registry's own rows (``_param_rows``), the Output Dir row (``_output_dir``)
and any row a panel adds of its own (:meth:`uitk.bridge.ParamPanelSlots.label_row`)
are built here, so they line up.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Callable, Optional

from qtpy import QtCore, QtWidgets

if TYPE_CHECKING:  # annotation only; the facade imports this module
    from uitk.bridge.slots import ParamPanelSlots


class _LabelRow(object):
    """A row's widgets, built but not yet placed: the caller inserts :attr:`widget`.

    Attributes:
        widget: The row.
        label: Its label, as wide as the panel's ``LABEL_MIN_WIDTH``.
    """

    #: One input line's height.
    LINE_HEIGHT = 19

    def __init__(
        self, panel: "ParamPanelSlots", text: str, parent: Optional[QtWidgets.QWidget] = None
    ) -> None:
        self.widget = QtWidgets.QWidget(panel.ui.grp_process if parent is None else parent)
        hbox = QtWidgets.QHBoxLayout(self.widget)
        hbox.setContentsMargins(0, 0, 0, 0)
        hbox.setSpacing(2)
        self.label = QtWidgets.QLabel(text, self.widget)
        self.label.setMinimumWidth(panel.LABEL_MIN_WIDTH)
        self.label.setAlignment(QtCore.Qt.AlignRight | QtCore.Qt.AlignVCenter)
        hbox.addWidget(self.label)

    def add(self, control: QtWidgets.QWidget, stretch: int = 1) -> None:
        """Add *control* after what the row holds, taking the space left
        (``stretch=0``: its own width)."""
        self.widget.layout().addWidget(control, stretch)

    def add_line(self, placeholder: str = "", tooltip: str = "", text: str = "") -> QtWidgets.QLineEdit:
        """Add a one-line text field."""
        edit = QtWidgets.QLineEdit(text, self.widget)
        edit.setPlaceholderText(placeholder)
        edit.setFixedHeight(self.LINE_HEIGHT)
        edit.setToolTip(tooltip)
        self.add(edit)
        return edit

    def add_button(self, text: str, handler: Callable[..., None]) -> QtWidgets.QPushButton:
        """Add a button as high as the line (``"..."``: the narrow browse button)."""
        button = QtWidgets.QPushButton(text, self.widget)
        button.setFixedHeight(self.LINE_HEIGHT)
        if text == "...":
            button.setFixedWidth(22)
        button.clicked.connect(handler)
        self.add(button, 0)
        return button
