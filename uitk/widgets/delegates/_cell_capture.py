# !/usr/bin/python
# coding=utf-8
"""What the in-cell capture delegates share: an editor opened on demand, and the
value it captured handed to a slot once the edit is over.

The base of :class:`~uitk.widgets.delegates.shortcut_capture.ShortcutCaptureDelegate`
and :class:`~uitk.widgets.delegates.choice_capture.ChoiceCaptureDelegate`, which
add their editor.
"""

from __future__ import annotations

from qtpy import QtCore, QtWidgets


class _CellCaptureDelegate(QtWidgets.QStyledItemDelegate):
    """Item delegate whose editor captures one value for a cell.

    Emits ``captured(row, col, value)`` when the user commits one, deferred one
    event-loop tick so a slot may safely rebuild the view (e.g.
    ``setRowCount(0)``) without the editor being torn down mid-commit.
    """

    captured = QtCore.Signal(int, int, str)

    def _commit(self, editor) -> None:
        """Commit *editor*'s value and close it."""
        self.commitData.emit(editor)
        self.closeEditor.emit(editor, QtWidgets.QAbstractItemDelegate.NoHint)

    def _emit_captured(self, index, value: str) -> None:
        """Emit :attr:`captured` for *index* on the next event-loop tick (the
        two-argument ``singleShot``, which every Qt binding takes)."""
        row, col = index.row(), index.column()
        QtCore.QTimer.singleShot(0, lambda: self.captured.emit(row, col, value))

    def _install(self, table: QtWidgets.QTableWidget, column: int, on_capture) -> None:
        """Serve *column* of *table*.

        A double-click there opens the editor whatever the table's
        ``editTriggers``, on an item that carries ``Qt.ItemIsEditable``.

        Parameters:
            table: The table (or a compatible view).
            column: The column this delegate edits.
            on_capture: ``(row, col, value) -> None``, called per commit.
        """
        self.captured.connect(on_capture)
        table.setItemDelegateForColumn(column, self)

        def open_editor(row, col):
            if col != column:
                return
            item = table.item(row, col)
            if item is not None and (item.flags() & QtCore.Qt.ItemIsEditable):
                table.editItem(item)

        table.cellDoubleClicked.connect(open_editor)
