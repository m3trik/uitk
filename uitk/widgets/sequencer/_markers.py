# !/usr/bin/python
# coding=utf-8
"""MarkerItem — named marker on the timeline with drag and context menu."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, Optional

from qtpy import QtWidgets, QtGui, QtCore

if TYPE_CHECKING:
    from uitk.widgets.sequencer._sequencer import SequencerWidget
    from uitk.widgets.sequencer._timeline import TimelineView

from uitk.widgets.sequencer._data import (
    MarkerData,
    _RULER_HEIGHT,
    MenuUtils,
)
from uitk.widgets.sequencer._drag_tooltip import FrameTooltip
from uitk.widgets.sequencer._draggable import (
    DraggableItemMixin,
    HeldGeometryMixin,
    ItemRetirement,
)
from uitk.managers.cursor_manager import CursorManager

_MARKER_TRI_SIZE = 8  # size of the triangle pennant in pixels
_NOTE_PAD = 48  # the rect's room for the note label beside the head
_NOTE_X = _MARKER_TRI_SIZE / 2 + 2  # where the note label starts, from the marker's x


class MarkerItem(HeldGeometryMixin, DraggableItemMixin, QtWidgets.QGraphicsItem):
    """A named marker on the timeline: triangle at the ruler + dashed line."""

    def __init__(self, marker_data: MarkerData, timeline: "TimelineView"):
        super().__init__()
        self._data = marker_data
        self._timeline = timeline
        self._drag_active = False
        self._grab_armed = False
        self._drag_origin_x = 0.0
        self._drag_origin_time = 0.0
        self._drag_tooltip = FrameTooltip()
        self.setZValue(15)
        self.setAcceptHoverEvents(True)
        self.setFlag(QtWidgets.QGraphicsItem.ItemIsSelectable)
        self.setOpacity(marker_data.opacity)
        if marker_data.note:
            self.setToolTip(marker_data.note)
        self.sync()

    @property
    def marker_data(self) -> MarkerData:
        return self._data

    # -- geometry -----------------------------------------------------------

    def _layout_geometry(self) -> tuple:
        """``(x, bounds)``: the marker's scene x at the current zoom, and the
        rect it paints in."""
        x = self._timeline.time_to_x(self._data.time)
        # The note label paints to the right of the head glyph — the
        # rect must cover it or drags leave stale label pixels behind
        # (_note_label cuts the note to the room this leaves).
        note_pad = _NOTE_PAD if self._data.note else 0
        bounds = QtCore.QRectF(
            x - _MARKER_TRI_SIZE,
            0,
            _MARKER_TRI_SIZE * 2 + note_pad,
            10000,
        )
        return x, bounds

    def boundingRect(self) -> QtCore.QRectF:
        return self._geometry()[1]

    def shape(self) -> QtGui.QPainterPath:
        x = self._geometry()[0]
        path = QtGui.QPainterPath()
        path.addRect(x - _MARKER_TRI_SIZE, 0, _MARKER_TRI_SIZE * 2, _RULER_HEIGHT)
        return path

    # -- painting -----------------------------------------------------------

    _LINE_STYLES = {
        "dashed": QtCore.Qt.DashLine,
        "solid": QtCore.Qt.SolidLine,
        "dotted": QtCore.Qt.DotLine,
    }

    def paint(self, painter: QtGui.QPainter, option, widget=None):
        color = QtGui.QColor(self._data.color)
        x = self._geometry()[0]
        style = self._data.style

        painter.setRenderHint(QtGui.QPainter.Antialiasing)

        # Head glyph at the ruler
        if style == "diamond":
            half = _MARKER_TRI_SIZE / 2
            cy = _RULER_HEIGHT - _MARKER_TRI_SIZE / 2
            diamond = QtGui.QPolygonF(
                [
                    QtCore.QPointF(x, cy - half),
                    QtCore.QPointF(x + half, cy),
                    QtCore.QPointF(x, cy + half),
                    QtCore.QPointF(x - half, cy),
                ]
            )
            painter.setBrush(color)
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawPolygon(diamond)
        elif style == "line":
            painter.setPen(QtGui.QPen(color, 2))
            painter.drawLine(
                QtCore.QPointF(x, _RULER_HEIGHT - _MARKER_TRI_SIZE),
                QtCore.QPointF(x, _RULER_HEIGHT),
            )
        elif style == "bracket":
            bh = _MARKER_TRI_SIZE
            bw = 4
            painter.setPen(QtGui.QPen(color, 1.5))
            painter.setBrush(QtCore.Qt.NoBrush)
            painter.drawLine(
                QtCore.QPointF(x - bw, _RULER_HEIGHT - bh),
                QtCore.QPointF(x - bw, _RULER_HEIGHT),
            )
            painter.drawLine(
                QtCore.QPointF(x - bw, _RULER_HEIGHT),
                QtCore.QPointF(x + bw, _RULER_HEIGHT),
            )
            painter.drawLine(
                QtCore.QPointF(x + bw, _RULER_HEIGHT),
                QtCore.QPointF(x + bw, _RULER_HEIGHT - bh),
            )
        else:  # triangle (default)
            tri = QtGui.QPolygonF(
                [
                    QtCore.QPointF(x, _RULER_HEIGHT),
                    QtCore.QPointF(
                        x - _MARKER_TRI_SIZE / 2, _RULER_HEIGHT - _MARKER_TRI_SIZE
                    ),
                    QtCore.QPointF(
                        x + _MARKER_TRI_SIZE / 2, _RULER_HEIGHT - _MARKER_TRI_SIZE
                    ),
                ]
            )
            painter.setBrush(color)
            painter.setPen(QtCore.Qt.NoPen)
            painter.drawPolygon(tri)

        # Vertical line below ruler
        qt_line = self._LINE_STYLES.get(self._data.line_style)
        if qt_line is not None:
            pen = QtGui.QPen(color, 1, qt_line)
            painter.setPen(pen)
            scene_h = self._timeline._scene.height() if self._timeline._scene else 2000
            painter.drawLine(
                QtCore.QPointF(x, _RULER_HEIGHT),
                QtCore.QPointF(x, scene_h),
            )

        # Optional note label beside the head
        if self._data.note:
            painter.setPen(color)
            font = painter.font()
            font.setPointSize(7)
            painter.setFont(font)
            painter.drawText(
                QtCore.QPointF(x + _NOTE_X, _RULER_HEIGHT - 2),
                self._note_label(painter.fontMetrics()),
            )

    def _note_label(self, metrics: QtGui.QFontMetrics) -> str:
        """The note as painted beside the head: whole when it fits the room
        the rect leaves, else cut there with an ellipsis (the full note is
        the tooltip)."""
        room = _MARKER_TRI_SIZE + _NOTE_PAD - _NOTE_X
        return metrics.elidedText(self._data.note, QtCore.Qt.ElideRight, int(room))

    # -- hover --------------------------------------------------------------

    def hoverEnterEvent(self, event):
        if self._data.draggable:
            self.setCursor(QtCore.Qt.OpenHandCursor)
        super().hoverEnterEvent(event)

    def hoverLeaveEvent(self, event):
        self.unsetCursor()
        super().hoverLeaveEvent(event)

    # -- drag (horizontal only) ---------------------------------------------

    def mousePressEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self._data.draggable:
            self._drag_active = True
            self._grab_armed = False
            self._press_screen_pos = event.screenPos()
            self._drag_origin_x = event.scenePos().x()
            self._drag_origin_time = self._data.time
            event.accept()
        else:
            super().mousePressEvent(event)

    def _arm_grab(self, event) -> None:
        """Show the grab, now that the gesture is one.

        The closed hand and the floating frame label are what a DRAG looks
        like, and a press is not one until the pointer clears Qt's drag
        distance — advertising them at press made every plain click (and the
        first half of every double-click) flicker through a grab it never
        performed.  Same rule the clip body already keeps.
        """
        self._grab_armed = True
        CursorManager.push(self, QtCore.Qt.ClosedHandCursor)
        self._show_drag_tooltip(event.scenePos())

    def mouseMoveEvent(self, event):
        if not self._drag_active:
            return super().mouseMoveEvent(event)
        if not self._grab_armed:
            if not self._past_drag_threshold(event):
                event.accept()  # still a click, as far as anyone can tell
                return
            self._arm_grab(event)
        tl = self._timeline
        dx_time = tl.x_to_time(event.scenePos().x()) - tl.x_to_time(self._drag_origin_x)
        new_time = max(
            0.0, DraggableItemMixin.snap_time(self._drag_origin_time + dx_time, tl)
        )
        self._data.time = new_time
        self.sync()
        self.update()
        outside = self._cursor_outside_window()
        self.setCursor(
            QtCore.Qt.ForbiddenCursor if outside else QtCore.Qt.ClosedHandCursor
        )
        self._update_drag_tooltip(event.scenePos(), outside=outside)
        event.accept()

    def _is_drag_active(self) -> bool:
        return self._drag_active

    def _restore_drag_state(self) -> None:
        self._data.time = self._drag_origin_time
        self._drag_active = False
        self._grab_armed = False
        self.sync()
        CursorManager.pop(self)  # no-op when the grab never armed

    def mouseReleaseEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton and self._drag_active:
            armed = self._grab_armed
            self._drag_active = False
            self._grab_armed = False
            CursorManager.pop(self)  # no-op when the grab never armed
            self._hide_drag_tooltip()
            widget = self._timeline.parent_sequencer
            if armed and self._cursor_outside_window():
                widget.remove_marker(self._data.marker_id)
                event.accept()
                return
            self.sync()
            self.update()
            # Only emit on an actual move — a selection click otherwise
            # fires marker_moved with the unchanged time and consumers
            # rebuild their marker store and dirty their persistence.
            if abs(self._data.time - self._drag_origin_time) > 1e-6:
                widget.marker_moved.emit(self._data.marker_id, self._data.time)
            event.accept()
        else:
            super().mouseReleaseEvent(event)

    def _cursor_outside_window(self) -> bool:
        """True when the global cursor is outside the sequencer's top-level window."""
        try:
            win = self._timeline.parent_sequencer.window()
            return not win.frameGeometry().contains(QtGui.QCursor.pos())
        except Exception:
            return False

    def mouseDoubleClickEvent(self, event):
        if event.button() == QtCore.Qt.LeftButton:
            self.contextMenuEvent(event)
        else:
            super().mouseDoubleClickEvent(event)

    # -- drag tooltip -------------------------------------------------------

    def _show_drag_tooltip(self, scene_pos):
        self._drag_tooltip.show(
            self.scene(),
            scene_pos,
            label=FrameTooltip.format_frame(self._data.time),
            color=self._data.color,
        )

    def _update_drag_tooltip(self, scene_pos, outside: bool = False):
        if outside:
            self._drag_tooltip.update(scene_pos, label="delete", color="#e05050")
        else:
            self._drag_tooltip.update(
                scene_pos,
                label=FrameTooltip.format_frame(self._data.time),
                color=self._data.color,
            )

    def _hide_drag_tooltip(self):
        self._drag_tooltip.hide()

    # -- context menu -------------------------------------------------------

    def contextMenuEvent(self, event):
        widget = self._timeline.parent_sequencer
        menu = MenuUtils.styled_menu()

        # Inline note editor
        note_edit = QtWidgets.QLineEdit(self._data.note)
        note_edit.setPlaceholderText("Note")
        note_edit.setFixedWidth(140)
        note_action = QtWidgets.QWidgetAction(menu)
        note_action.setDefaultWidget(note_edit)
        menu.addAction(note_action)

        # Inline time editor. It shows one decimal, so it is applied only when
        # the text was edited: reading the shown text back moved a marker at
        # 10.25 to 10.2 whenever its menu was opened.
        shown_time = f"{self._data.time:.1f}"
        time_edit = QtWidgets.QLineEdit(shown_time)
        time_edit.setPlaceholderText("Time")
        time_edit.setFixedWidth(140)
        time_action = QtWidgets.QWidgetAction(menu)
        time_action.setDefaultWidget(time_edit)
        menu.addAction(time_action)

        menu.addSeparator()

        # Color picker: the colour shown as its swatch (a person reads a colour, not its hex).
        swatch = QtGui.QPixmap(14, 14)
        swatch.fill(QtGui.QColor(self._data.color))
        color_action = menu.addAction(QtGui.QIcon(swatch), "Color...")

        # Style submenu
        style_menu = menu.addMenu("Style")
        for s in ("triangle", "diamond", "line", "bracket"):
            a = style_menu.addAction(s.capitalize())
            a.setCheckable(True)
            a.setChecked(s == self._data.style)
            a.setData(s)

        # Line style submenu
        ls_menu = menu.addMenu("Line")
        for ls in ("dashed", "solid", "dotted", "none"):
            a = ls_menu.addAction(ls.capitalize())
            a.setCheckable(True)
            a.setChecked(ls == self._data.line_style)
            a.setData(ls)

        # Draggable toggle
        drag_action = menu.addAction("Draggable")
        drag_action.setCheckable(True)
        drag_action.setChecked(self._data.draggable)

        menu.addSeparator()
        remove_action = menu.addAction("Remove Marker")

        # Close the menu when Enter is pressed in either line edit
        note_edit.returnPressed.connect(menu.close)
        time_edit.returnPressed.connect(menu.close)

        chosen = menu.exec_(event.screenPos())
        if self.scene() is None:
            # A rebuild (keyframe debounce, store event, undo callback) ran
            # inside the menu's nested event loop and retired this marker.
            # ``marker_id`` is stale from here on: acting on it would edit or
            # DELETE whatever marker now carries that id, on an item Qt is
            # already finished with.  The clip and gap menus have always
            # returned here; this one did not.
            return
        if chosen == remove_action:
            # First, and alone: the inline edits below emit
            # ``marker_changed`` / ``marker_moved`` for a marker that is
            # about to stop existing, and consumers rebuild their store on
            # each one.
            widget.remove_marker(self._data.marker_id)
            return

        # Apply edits regardless of which action closed the menu
        new_note = note_edit.text()
        if new_note != self._data.note:
            self._data.note = new_note
            self.setToolTip(new_note)
            self.sync()  # the note label widens the rect
            widget.marker_changed.emit(self._data.marker_id)

        try:
            new_time = float(time_edit.text())
        except ValueError:
            new_time = self._data.time
        if time_edit.text() != shown_time and abs(new_time - self._data.time) > 1e-6:
            self._data.time = max(0.0, new_time)
            self.sync()
            widget.marker_moved.emit(self._data.marker_id, self._data.time)

        if chosen == color_action:
            # A marker colour is genuinely a one-shot pick, so this keeps the
            # popup rather than embedding an editor -- it just gets uitk's
            # picker instead of the platform dialog. Deliberately minimal
            # sections: a marker has no alpha and no use for an rgb row.
            from uitk.widgets.editors.color_editor import ColorEditorPopup

            c = ColorEditorPopup.get_color(
                self._data.color,
                parent=None,
                title="Marker Color",
                sections=("swatch", "hsv", "hex"),
                advanced=(),
            )
            # ``None`` is a cancelled pick (Escape) or one closed on the opening
            # colour, and the same colour spelled another way (``#E8A84A`` /
            # ``#e8a84a``) is no change either: writing it emits
            # ``marker_changed``, which dirties the consumer's store.
            if c is not None and c.isValid() and c != QtGui.QColor(self._data.color):
                self._data.color = c.name()
                self.update()
                widget.marker_changed.emit(self._data.marker_id)
        elif chosen == drag_action:
            self._data.draggable = drag_action.isChecked()
            widget.marker_changed.emit(self._data.marker_id)
        elif chosen is not None and chosen.parent() == style_menu:
            self._data.style = chosen.data()
            self.sync()
            widget.marker_changed.emit(self._data.marker_id)
        elif chosen is not None and chosen.parent() == ls_menu:
            self._data.line_style = chosen.data()
            self.update()
            widget.marker_changed.emit(self._data.marker_id)


class _MarkerSet:
    """The markers: their data and scene items, under ids handed out in order
    from 0 again after every clear."""

    def __init__(self, sequencer: "SequencerWidget"):
        self._sequencer = sequencer
        self.markers: Dict[int, MarkerData] = {}
        self.items: Dict[int, MarkerItem] = {}
        self.next_id = 0

    def add(
        self,
        time: float,
        note: str,
        color: Optional[str],
        draggable: bool,
        style: str,
        line_style: str,
        opacity: float,
        data: Optional[Dict[str, Any]],
    ) -> int:
        timeline = self._sequencer._timeline
        mid = self.next_id
        self.next_id += 1
        md = MarkerData(
            marker_id=mid,
            time=time,
            note=note,
            color=color or "#E8A84A",
            draggable=draggable,
            style=style,
            line_style=line_style,
            opacity=opacity,
            data=dict(data or {}),
        )
        self.markers[mid] = md
        item = MarkerItem(md, timeline)
        self.items[mid] = item
        timeline._scene.addItem(item)
        # Pin the new marker to the current viewport top (matches the
        # ruler/playhead pinning applied on every vertical scroll).
        timeline._sync_ruler_pos()
        return mid

    def add_at_playhead(self) -> None:
        sq = self._sequencer
        t = sq._timeline._scene.playhead.time
        mid = sq.add_marker(t)
        sq.marker_added.emit(mid, t)

    def remove(self, marker_id: int) -> None:
        existed = marker_id in self.markers
        self.markers.pop(marker_id, None)
        ItemRetirement.retire(self.items.pop(marker_id, None))
        if existed:
            self._sequencer.marker_removed.emit(marker_id)

    def clear(self) -> None:
        for mid in list(self.markers):
            ItemRetirement.retire(self.items.pop(mid, None))
        self.markers.clear()
        self.next_id = 0
