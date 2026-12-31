# !/usr/bin/python
# coding=utf-8
import logging
import re
import time
from contextlib import contextmanager, nullcontext
from typing import Optional, Union
from qtpy import QtWidgets, QtCore, QtGui
from uitk.events import EventFactoryFilter
from uitk.switchboard import Signals
from uitk.widgets.mixins.attributes import AttributesMixin
from uitk.widgets.mixins.text import RichText, TextOverlay
from uitk.widgets.mixins.menu_mixin import MenuMixin
from uitk.widgets.mixins.option_box_mixin import OptionBoxMixin
from uitk.widgets.mixins.tooltip_mixin import TooltipPresenter
from uitk.widgets.overflow_indicator import OverflowIndicator
from uitk.themes.style_sheet import StyleSheet

logger = logging.getLogger(__name__)


class CustomStyle(QtWidgets.QProxyStyle):
    """Fusion-based proxy style for ComboBox: focus, popup and row-metric fixes.

    The label is NOT this style's to compose: a combo's label paints the
    option's ``currentText``, and once a stylesheet styles the box Qt draws it
    without consulting the proxy at all. :meth:`AlignedComboBox.paintEvent`
    writes the text into the option instead.

    Attributes:
        combo_box: Reference to the AlignedComboBox using this style.
    """

    def __init__(self, style):
        super().__init__(style)
        self.combo_box = None  # Initialize to None, will be set later

    @staticmethod
    def _strip_focus_state_for_combobox(control, opt):
        # Native Windows style paints a blue focus border on CC_ComboBox
        # whenever State_HasFocus is set; QSS `outline: none` doesn't suppress
        # it. Clear the flag before delegating to the base style.
        #
        # Mutate in place rather than copy (`QStyleOptionComboBox(opt)`): the
        # option Qt hands to `drawComplexControl` is statically typed
        # `QStyleOptionComplex`, and PySide6's strict copy-ctor rejects that
        # base type (`TypeError: ... called with wrong argument types:
        # (QStyleOptionComplex)`) — PySide2 silently accepted it. `QComboBox`
        # builds the option fresh per paint (`initStyleOption`), so clearing a
        # flag on it has no cross-call side effects.
        if control == QtWidgets.QStyle.CC_ComboBox:
            opt.state &= ~QtWidgets.QStyle.State_HasFocus
        return opt

    def drawComplexControl(self, control, opt, painter, widget=None):
        opt = self._strip_focus_state_for_combobox(control, opt)
        super().drawComplexControl(control, opt, painter, widget)

    def styleHint(self, hint, option=None, widget=None, returnData=None):
        # Force list-view (not menu-style) popup rendering. With Fusion's
        # default SH_ComboBox_Popup == 1, Qt installs a menu-item delegate
        # that reserves a ~12px checkmark column on every item; the column
        # is what shifts text right on hover/selected. Returning 0 keeps
        # plain QStyledItemDelegate rendering — items render edge-to-edge.
        if hint == QtWidgets.QStyle.SH_ComboBox_Popup:
            return 0
        return super().styleHint(hint, option, widget, returnData)

    def pixelMetric(self, metric, option=None, widget=None):
        # Fusion's QStyledItemDelegate.sizeHint adds PM_FocusFrameVMargin
        # (typically 1px each side = +2px vertical) on top of QSS padding,
        # making rows appear taller than the QSS-configured 1px padding
        # intends. We don't paint a native focus frame on popup items, so
        # zeroing this lets QSS padding fully define row height.
        if metric == QtWidgets.QStyle.PM_FocusFrameVMargin:
            return 0
        return super().pixelMetric(metric, option, widget)


class AlignedComboBox(QtWidgets.QComboBox):
    """ComboBox with header text and alignment support.

    Extends QComboBox to support:
    - Header text displayed when no item is selected
    - Custom text alignment for headers
    - Stylesheet-aware padding for proper text positioning

    Attributes:
        header_text (str): Text displayed when currentIndex is -1.
        header_alignment (Qt.Alignment): Alignment for header text.
        has_header (bool): Whether row 0 is a header *item* (see
            :meth:`ComboBox.add_header`) rather than painted placeholder text.
    """

    # Not a Designer widget-box entry: an internal painting helper for ComboBox's
    # popup, not a standalone widget.
    designer_spec = {"visible": False}

    # Only ``ComboBox`` ever inserts a header row, but ``paintEvent`` reads this
    # off every AlignedComboBox — so the base has to carry the default or a bare
    # instance dies on first draw.
    has_header = False

    def __init__(self, parent=None):
        super().__init__(parent)
        self.header_text = None
        self.header_alignment = QtCore.Qt.AlignCenter

        # Wrap Fusion rather than the app style. Windows 11's native style
        # paints a blue accent border on focus and has unreliable :hover
        # delivery to combobox popup items — neither suppressible from QSS.
        # Fusion respects QSS faithfully; the visible chrome (drop-down arrow,
        # frame) is already QSS-painted so swapping the base is cosmetically
        # transparent.
        base_style = QtWidgets.QStyleFactory.create("Fusion") or self.style()
        self.custom_style = CustomStyle(base_style)
        self.custom_style.combo_box = self  # Set the combo_box reference here
        self.setStyle(self.custom_style)

    def setHeaderText(self, text):
        """Set the header text displayed when no item is selected.

        Parameters:
            text (str): The header text to display.
        """
        self.header_text = text
        self.update()

    def setHeaderAlignment(self, alignment):
        """Set the alignment for header text.

        Parameters:
            alignment (str): One of 'left', 'right', or 'center'.
        """
        if alignment == "left":
            self.header_alignment = QtCore.Qt.AlignLeft
        elif alignment == "right":
            self.header_alignment = QtCore.Qt.AlignRight
        elif alignment == "center":
            self.header_alignment = QtCore.Qt.AlignHCenter
        else:
            self.header_alignment = QtCore.Qt.AlignLeft
        self.update()

    def get_stylesheet_property(self, property_name):
        """Extract a numeric property value from the widget's stylesheet.

        Parameters:
            property_name (str): The CSS property name to extract.

        Returns:
            int: The property value, or 0 if not found.
        """
        stylesheet = self.styleSheet()
        match = re.search(rf"{property_name} *: *(\d+)", stylesheet)
        if match:
            return int(match.group(1))
        return 0

    def format_current_display_text(self, text: str) -> str:
        """Compose the text painted for the *current* selection only.

        Wraps the item's text with :attr:`current_text_prefix` (left) and
        :attr:`current_text_suffix` (right) for the collapsed-combo paint,
        leaving ``itemText`` / item data and the dropdown popup items
        untouched. Read via ``getattr`` so a bare :class:`AlignedComboBox`
        (which defines neither adornment) returns the text unchanged.
        """
        prefix = getattr(self, "current_text_prefix", "")
        if prefix:
            text = f"{prefix}{text}"
        suffix = getattr(self, "current_text_suffix", "")
        if suffix:
            text = f"{text}{suffix}"
        return text

    def paintEvent(self, event):
        """Paint the box and its label -- adorned -- then any header text.

        ``QComboBox::paintEvent``, restated so the label is composed here: the
        label is drawn from the option's ``currentText``, and under a stylesheet
        Qt draws it without asking the widget's style, so the option is the one
        place :meth:`format_current_display_text` can reliably reach the pixels.
        An editable combo paints its line edit instead, and a placeholder takes
        the placeholder palette, exactly as Qt does.
        """
        painter = QtWidgets.QStylePainter(self)
        painter.setPen(self.palette().color(QtGui.QPalette.Text))
        opt = QtWidgets.QStyleOptionComboBox()
        self.initStyleOption(opt)
        painter.drawComplexControl(QtWidgets.QStyle.CC_ComboBox, opt)
        index = self.currentIndex()
        if index < 0 and self.placeholderText():
            palette = opt.palette
            palette.setBrush(QtGui.QPalette.ButtonText, palette.placeholderText())
            opt.palette = palette
            opt.currentText = self.placeholderText()
        elif not self.isEditable() and index - (1 if self.has_header else 0) >= 0:
            # Display-only: itemText / item data and the popup stay untouched.
            opt.currentText = self.format_current_display_text(opt.currentText)
        painter.drawControl(QtWidgets.QStyle.CE_ComboBoxLabel, opt)
        painter.end()

        # Then the header text, over an empty selection.
        if self.header_text and self.currentIndex() == -1:
            painter = QtGui.QPainter(self)

            # Get the text color from the stylesheet
            color = self.palette().color(QtGui.QPalette.Text)
            painter.setPen(color)

            # Retrieve padding from the stylesheet
            left_padding = self.get_stylesheet_property("padding-left")
            right_padding = self.get_stylesheet_property("padding-right")
            top_padding = self.get_stylesheet_property("padding-top")
            bottom_padding = self.get_stylesheet_property("padding-bottom")

            # Add extra left padding for header text (4px)
            header_left_padding = 4
            rect = self.rect().adjusted(
                left_padding + header_left_padding,
                top_padding,
                -right_padding,
                -bottom_padding,
            )

            alignment = self.header_alignment
            painter.drawText(rect, alignment | QtCore.Qt.AlignVCenter, self.header_text)
            painter.end()


class _CurrentItemIndicatorDelegate(QtWidgets.QStyledItemDelegate):
    """Paints a left-edge accent strip on the combobox's current item.

    Replaces the menu-style checkmark column that ``SH_ComboBox_Popup``
    suppressed (the column shifted text right on hover). The strip is
    rendered on top of the standard item paint, so item geometry is
    unchanged across all states.

    Color is sourced from the theme's ``BUTTON_CHECKED`` token (the same
    accent used elsewhere for "this is the active selection"), with a
    hardcoded orange fallback if the theme can't be resolved.
    """

    _STRIP_WIDTH = 4
    _FALLBACK_COLOR = QtGui.QColor(165, 135, 110)  # matches BUTTON_CHECKED

    def __init__(self, combo_box):
        super().__init__(combo_box.view())
        self._combo = combo_box
        self._strip_color = self._resolve_strip_color()
        self._row_height = self._resolve_row_height()

    def _resolve_strip_color(self):
        """Resolve BUTTON_CHECKED for the combo's active theme, fall back
        to ``_FALLBACK_COLOR`` if the theme can't be inferred or parsed."""
        try:
            from uitk.themes.style_sheet import StyleSheet

            theme = self._resolve_active_theme()
            color_str = StyleSheet.get_variable("BUTTON_CHECKED", theme=theme)
            if color_str:
                parsed = self._parse_color(color_str)
                if parsed is not None and parsed.isValid():
                    return parsed
        except Exception:
            pass
        return self._FALLBACK_COLOR

    def _resolve_active_theme(self):
        """Walk up the combobox's parent chain to find the nearest widget
        registered with ``StyleSheet`` and return its theme."""
        from uitk.themes.style_sheet import StyleSheet

        widget = self._combo
        while widget is not None:
            if widget in StyleSheet._widget_configs:
                return StyleSheet._widget_configs[widget].get("theme", "light")
            widget = widget.parent()
        return "light"

    def _resolve_row_height(self):
        """Resolve the ``COMBOBOX_ITEM_HEIGHT`` token (px) for the combo's
        active theme. Returns the integer height, or ``None`` if the token
        can't be read — in which case ``sizeHint`` leaves rows at their
        natural height."""
        try:
            from uitk.themes.style_sheet import StyleSheet

            return StyleSheet.get_variable_px(
                "COMBOBOX_ITEM_HEIGHT", theme=self._resolve_active_theme()
            )
        except Exception:
            return None

    @staticmethod
    def _parse_color(color_str):
        """Parse a CSS ``rgb()``/``rgba()`` string into a ``QColor``."""
        m = re.match(
            r"rgba?\((\d+)\s*,\s*(\d+)\s*,\s*(\d+)(?:\s*,\s*(\d+))?\)",
            color_str.strip(),
        )
        if m:
            r, g, b, a = m.groups()
            return QtGui.QColor(int(r), int(g), int(b), int(a) if a else 255)
        c = QtGui.QColor(color_str)
        return c if c.isValid() else None

    def sizeHint(self, option, index):
        # Force popup rows to COMBOBOX_ITEM_HEIGHT. QSS ``min-height`` is only
        # a floor, so a large UI font or the combobox's icon-size reservation
        # (AdjustToMinimumContentsLengthWithIcon reserves the icon height per
        # row) otherwise inflates rows past the configured height. An explicit
        # per-row hint is respected as-is — WidgetComboBox rows that embed a
        # taller widget set Qt.SizeHintRole via _apply_uniform_height.
        explicit = index.data(QtCore.Qt.SizeHintRole)
        if isinstance(explicit, QtCore.QSize) and explicit.isValid():
            return explicit
        base = super().sizeHint(option, index)
        if self._row_height is None:
            return base
        return QtCore.QSize(base.width(), self._row_height)

    def _is_embedded_row(self, index) -> bool:
        """True when *index*'s row hosts an embedded widget (WidgetComboBox)."""
        view = self._combo.view()
        return view is not None and view.indexWidget(index) is not None

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        # An embedded-widget row's visual content IS the widget — the item's
        # display text exists for programmatic consumers (get_item_text,
        # restore-by-text, the closed combo's line) and must never be painted
        # under it. It always was painted; a full-width opaque field just
        # happened to cover it, so any row whose widget leaves a transparent
        # strip (a row caption, a narrow checkbox) showed the raw item text
        # ghosting through (live-Maya screenshot: "Scope" over "export_vi…").
        if self._is_embedded_row(index):
            option.text = ""
            option.features &= ~QtWidgets.QStyleOptionViewItem.HasDisplay

    def _cell_columns(self):
        """``[(cell spec, width), ...]`` the combo measured for this popup."""
        return getattr(self._combo, "_cell_columns", None) or []

    def paint(self, painter, option, index):
        # Suppress hover/selection bg only for rows that host an embedded
        # widget (WidgetComboBox). With uniform-height rows + AlignVCenter,
        # a shorter embedded widget leaves a gap above/below where the row's
        # BUTTON_HOVER bg would otherwise show as a blue frame. Text-only
        # rows keep the full hover styling.
        cells = index.data(ComboBox.CellsRole)
        columns = self._cell_columns() if isinstance(cells, dict) else []
        if self._is_embedded_row(index):
            paint_opt = QtWidgets.QStyleOptionViewItem(option)
            paint_opt.state &= ~QtWidgets.QStyle.State_MouseOver
            paint_opt.state &= ~QtWidgets.QStyle.State_Selected
            super().paint(painter, paint_opt, index)
        elif columns:
            # A cell row paints as columns: the base pass draws the row's
            # background (hover/selection) with the joined text suppressed,
            # then each cell lands at its column so the popup reads as a
            # table while the closed combo still shows the joined line.
            paint_opt = QtWidgets.QStyleOptionViewItem(option)
            self.initStyleOption(paint_opt, index)
            paint_opt.text = ""
            paint_opt.features &= ~QtWidgets.QStyleOptionViewItem.HasDisplay
            style = (
                paint_opt.widget.style()
                if paint_opt.widget
                else QtWidgets.QApplication.style()
            )
            style.drawControl(
                QtWidgets.QStyle.CE_ItemViewItem, paint_opt, painter, paint_opt.widget
            )
            self._paint_cells(painter, paint_opt, cells, columns)
        else:
            super().paint(painter, option, index)

        if index.row() == self._combo.currentIndex():
            painter.save()
            painter.setPen(QtCore.Qt.NoPen)
            painter.setBrush(self._strip_color)
            rect = option.rect
            painter.drawRect(rect.x(), rect.y(), self._STRIP_WIDTH, rect.height())
            painter.restore()

    def _paint_cells(self, painter, option, cells, columns):
        painter.save()
        role = (
            QtGui.QPalette.HighlightedText
            if option.state & QtWidgets.QStyle.State_Selected
            else QtGui.QPalette.Text
        )
        painter.setPen(option.palette.color(role))
        metrics = painter.fontMetrics()
        x = option.rect.x() + self._STRIP_WIDTH + ComboBox.CELL_INSET
        top, height = option.rect.y(), option.rect.height()
        for spec, width in columns:
            text = ComboBox.format_cell(spec, cells.get(spec["key"]))
            text = metrics.elidedText(text, QtCore.Qt.ElideRight, width)
            align = QtCore.Qt.AlignVCenter | (
                QtCore.Qt.AlignRight
                if spec.get("kind") in ("int", "float")
                else QtCore.Qt.AlignLeft
            )
            painter.drawText(QtCore.QRect(x, top, width, height), align, text)
            x += width + ComboBox.CELL_GAP
        painter.restore()


class _PopupItemClickCommitter(QtCore.QObject):
    """Commit a deliberate item click in a ``ComboBox`` popup even inside
    QComboBox's ``blockMouseReleaseTimer`` window.

    ``QComboBoxPrivateContainer`` swallows the mouse-release that would select a
    row for ``QApplication.doubleClickInterval()`` (~400 ms) after the popup
    opens, so the *opening* click's release doesn't instantly pick the row under
    the cursor. In a fast workflow — e.g. an option-box combo opened during a
    marking-menu gesture, where the user clicks a row within that window — the
    first item click is silently dropped: the press registers and the row
    highlights, but the release never commits and the popup just sits open
    (confirmed live: ``view pressed`` fires with no following ``activated``).

    A press AND release on the *same valid row of the popup list* is an
    unambiguous selection — unlike the opening click, whose press lands on the
    combo, not the list. This filter (installed on the view's viewport, so it
    runs before ``QComboBoxPrivateContainer``'s own filter) commits such a click
    and consumes the event, bypassing the timer. The opening click (no preceding
    list-press) and drag-to-select still fall through to Qt unchanged.
    """

    def __init__(self, combo):
        super().__init__(combo)
        self._combo = combo
        self._armed = False

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QtCore.QEvent.Show:
            # Fresh popup session — drop any press left armed by a previous one
            # (e.g. a press then drag-off/Esc that never released on the list),
            # so the next opening click can't be mistaken for a selection.
            self._armed = False
            return False
        if etype == QtCore.QEvent.MouseButtonPress:
            if event.button() == QtCore.Qt.LeftButton:
                # Arm only when the press lands on a real selectable row. A press
                # on empty space / a disabled row — or the opening click, which
                # lands on the combo rather than the list viewport — must never be
                # mistaken for a selection (matches "press AND release on the same
                # valid row" above).
                self._armed = self._valid_row_at(event.pos()) is not None
            return False
        if (
            etype == QtCore.QEvent.MouseButtonRelease
            and event.button() == QtCore.Qt.LeftButton
        ):
            armed, self._armed = self._armed, False
            if armed:
                row = self._valid_row_at(event.pos())
                if row is not None:
                    try:
                        self._combo.hidePopup()
                        self._combo.setCurrentIndex(row)
                        try:  # activated overload differs across PySide2/6
                            self._combo.activated[int].emit(row)
                        except Exception:
                            pass
                        return True  # consume; bypass the block timer
                    except RuntimeError:
                        pass
        return False

    def _valid_row_at(self, pos):
        """Row under *pos* in the popup list if it's a real, selectable item; else None."""
        try:
            index = self._combo.view().indexAt(pos)
        except RuntimeError:
            return None
        flags = index.flags()
        if (
            index.isValid()
            and (flags & QtCore.Qt.ItemIsEnabled)
            and (flags & QtCore.Qt.ItemIsSelectable)
        ):
            return index.row()
        return None


#: Marks 'no item data was supplied' in :meth:`ComboBox.add`, which None cannot:
#: None is a legitimate data value (an explicit 'no choice' row).
_UNSET = object()


class _CellEditor(QtWidgets.QFrame):
    """Inline editor for a multi-cell row: one field per cell, laid over
    the combo's body, each on the column its value is painted in.

    The single-line rename edits the row's TEXT; a row that carries cells
    is a record, and each cell gets the editor its kind asks for (a line
    edit, a spin box) so a number is typed as a number.  Tab moves between
    cells, Return commits every cell at once, Escape cancels, and focus
    leaving the editor cancels too -- the same contract the plain rename
    keeps (``ComboBox.focusOutEvent``).
    """

    committed = QtCore.Signal(dict)
    cancelled = QtCore.Signal()

    def __init__(self, combo, spec, values, widths=None):
        super().__init__(combo)
        self.setObjectName("comboCellEditor")
        self.setAutoFillBackground(True)
        self.setFocusPolicy(QtCore.Qt.StrongFocus)
        layout = QtWidgets.QHBoxLayout(self)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(2)
        self._fields = {}
        self._kinds = {}
        widths = widths or {}
        last_key = spec[-1]["key"] if spec else None
        for cell in spec:
            key = cell["key"]
            kind = cell.get("kind", "text")
            value = values.get(key)
            if not cell.get("editable", True):
                field = QtWidgets.QLabel(ComboBox.format_cell(cell, value), self)
            elif kind == "int":
                field = QtWidgets.QSpinBox(self)
                field.setRange(
                    int(cell.get("min", -1000000)), int(cell.get("max", 1000000))
                )
                field.setValue(int(round(float(value or 0))))
            elif kind == "float":
                field = QtWidgets.QDoubleSpinBox(self)
                field.setDecimals(int(cell.get("decimals", 2)))
                field.setRange(
                    float(cell.get("min", -1e9)), float(cell.get("max", 1e9))
                )
                field.setValue(float(value or 0.0))
            else:
                field = QtWidgets.QLineEdit("" if value is None else str(value), self)
                field.setPlaceholderText(cell.get("label", key))
            field.setToolTip(cell.get("label", key))
            TooltipPresenter.manage(field)
            # Cells keep the column widths the collapsed row is painted with,
            # so double-clicking a row opens fields where its values already
            # are.  Sharing the surplus between every text cell instead (a
            # plain stretch of 1) inflated the FIRST one to half the combo:
            # a two-character name sat in a field wide enough for a sentence,
            # with the next cell pushed a combo-width away from it.  The last
            # cell absorbs what is left over -- something has to, and it is
            # the one whose content has no cell after it to crowd.
            width = widths.get(key)
            if "stretch" in cell:
                stretch = int(cell["stretch"])
            elif key == last_key:
                stretch = 1
            elif width is not None:
                # A CAP, not a pin.  These fields are Expanding, so the cap is
                # what holds one to its column; pinning the floor to match
                # would push the fields out of a combo too narrow for the
                # measured columns instead of letting them squeeze.
                field.setMaximumWidth(max(width, field.minimumSizeHint().width()))
                stretch = 0
            else:
                stretch = 1 if kind == "text" else 0
            layout.addWidget(field, stretch)
            field.installEventFilter(self)
            self._fields[key] = field
            self._kinds[key] = (kind, cell.get("editable", True))
        self.setGeometry(combo.rect())

    def values(self) -> dict:
        out = {}
        for key, field in self._fields.items():
            kind, editable = self._kinds[key]
            if not editable:
                continue
            if isinstance(field, QtWidgets.QAbstractSpinBox):
                out[key] = field.value()
            else:
                out[key] = field.text()
        return out

    def focus_first(self) -> None:
        for field in self._fields.values():
            if isinstance(field, (QtWidgets.QLineEdit, QtWidgets.QAbstractSpinBox)):
                field.setFocus(QtCore.Qt.OtherFocusReason)
                field.selectAll()
                return

    def eventFilter(self, obj, event):
        if event.type() == QtCore.QEvent.KeyPress:
            key = event.key()
            if key in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
                self.committed.emit(self.values())
                return True
            if key == QtCore.Qt.Key_Escape:
                self.cancelled.emit()
                return True
        return super().eventFilter(obj, event)


class ComboBox(
    AlignedComboBox, MenuMixin, OptionBoxMixin, AttributesMixin, RichText, TextOverlay
):
    """QComboBox with automatic Menu and OptionBox integration.

    Features:
    - self.menu: Standalone menu (via MenuMixin)
    - self.option_box: OptionBox functionality (via OptionBoxMixin)
    - self.option_box.menu: Separate option box menu
    """

    before_popup_shown = QtCore.Signal()
    on_editing_finished = QtCore.Signal(str)
    on_item_deleted = QtCore.Signal(str)
    #: ``(index, {cell key: new value, ...})`` after an inline cell edit
    #: commits -- only the cells whose value actually changed.
    on_cells_edited = QtCore.Signal(int, dict)

    #: Item-data role holding a row's cells (``{key: value}``) -- see
    #: :meth:`set_cells` / :meth:`add_cells`.  Roles are per MODEL, and this
    #: combo's model uses only ``UserRole`` (the item data ``addItem``
    #: stores), so ``+1`` is its first free slot -- unrelated to the
    #: ``UserRole + N`` series other widgets define on their own models.
    CellsRole = QtCore.Qt.UserRole + 1
    #: Popup column geometry for cell rows (px).
    CELL_INSET = 4
    CELL_GAP = 12

    #: Opt-in: double-clicking the combo (its body, showing the current item)
    #: enters edit mode on that item, so renaming needs no menu command of its
    #: own. Off by default — most combos are pickers whose text is not the
    #: user's to rewrite. Mechanism: :meth:`_popup_mouseButtonPressEvent`.
    rename_on_double_click = False

    # Qt Designer widget-box entry.
    designer_spec = {"icon": "list", "object_name": "cmb"}

    # Class-level menu defaults (applied when menu is first accessed)
    _menu_defaults = {"hide_on_leave": True}

    def __init__(self, parent=None, editable=False, **kwargs):
        super().__init__(parent)
        self.restore_previous_index = False
        self.prev_index = -1
        # has_header / header_text come from AlignedComboBox.
        self._current_text_suffix = ""
        self._current_text_prefix = ""
        # (event timestamp ms, time.monotonic()) of the last left press on the
        # body — the first click of a possible double-click; see
        # _is_second_click_of_body_double_click.
        self._body_press_stamp = None
        # Timestamp of the second click once it has been acted on, so its
        # replay (see _is_replayed_second_click) is recognized and dropped.
        self._consumed_click_ts = None
        self._replay_guard = None  # EventFactoryFilter on the rename's line edit
        self._enter_commit_filter = None  # ... and on a rename session's, for Enter
        self._rename_session = False  # setEditable(..., commit_on_enter=True) open
        # Multi-cell rows: the cell spec (see set_cells), the row format that
        # joins a row's cells into its display text, the live inline editor.
        self._cell_spec = []
        self.cell_format = None
        self._cell_editor = None
        self._cell_focus_connection = None
        self._cell_edit_index = -1
        self._cell_columns = []
        # `self.editable = editable` (a plain attribute) never made the combo
        # editable — Qt properties aren't set by attribute assignment. Route
        # through the real setter; skip the signal on construction.
        if editable:
            self.setEditable(True, emit_signal=False)

        self.currentIndexChanged.connect(self.check_index)

        # OptionBox is also available via OptionBoxMixin
        # Users can access: self.option_box.menu, self.option_box.clear_option, etc.

        # Set maximum visible items to 40
        self.setMaxVisibleItems(40)

        self.setProperty("class", self.__class__.__name__)
        self.setSizeAdjustPolicy(
            QtWidgets.QComboBox.AdjustToMinimumContentsLengthWithIcon
        )
        self.set_attributes(**kwargs)

    @contextmanager
    def _silenced(self):
        """Block this combo's signals for the span of a structural mutation.

        Populating a combobox moves the current index off ``-1`` and fires
        ``currentIndexChanged``. When the combo is registered for state
        persistence, the switchboard *saves* on that signal — so a populate that
        runs before the widget's stored value is restored persists the transient
        default and clobbers the saved selection (the "combobox doesn't restore
        across sessions" bug). ``add()`` already avoids this via
        ``@Signals.blockSignals``; the structural overrides below extend the same
        protection to the Qt-native population API (``addItems``/``clear``/...).

        Saves and restores the previous blocked state, so nesting inside an
        already-blocked context (``add()``, ``init_slot``) never unblocks early.
        """
        was_blocked = self.blockSignals(True)
        try:
            yield
        finally:
            self.blockSignals(was_blocked)

    # Qt-native population mutates the current index as a side effect; wrap each
    # so the transient change can't fire slots or persist state mid-populate.
    # The single emit a caller actually wants (the restored/default value) still
    # arrives via the normal restore flow, matching add()'s behavior.
    def clear(self):
        with self._silenced():
            self._release_items()
            super().clear()

    def _release_items(self, first: int = 0, last: Optional[int] = None) -> None:
        """Delete the items of rows *first* to *last* (inclusive; to the end
        when None) of a ``QStandardItemModel`` through shiboken, before Qt
        removes the rows.

        Qt deletes a removed row's items natively, and shiboken never hears of
        an item made in C++ (``addItem``'s) dying: a wrapper minted by any
        ``model().item(row)`` stays registered at the freed address, and a C++
        object later allocated there comes back to Python as that item. PySide
        6.5.3 (Maya 2025) keeps each such wrapper alive itself, so every refill
        that touched its rows left more, until a posted event reached an event
        filter as a ``QStandardItem`` and crashed Maya. Taken out of the model
        and deleted by ``shiboken.delete``, each item's wrapper is invalidated
        with it: a reference a caller still holds raises ``RuntimeError``, as an
        item made in Python does, instead of reading freed memory. (A take
        alone leaves the item owned by no one.)

        The model's signals are held meanwhile: each take signals a data change,
        and a combo sized to its contents would re-measure every row on each.
        The removal that follows signals the change once.
        """
        model = self.model()
        if not isinstance(model, QtGui.QStandardItemModel):
            return
        if self.rootModelIndex().isValid():
            return  # the rows shown are a sub-item's, not the model's top level
        try:
            from qtpy import shiboken
        except ImportError:  # a binding without shiboken: no wrapper to strand
            return
        rows = model.rowCount()
        last = rows - 1 if last is None else min(last, rows - 1)
        was_blocked = model.blockSignals(True)
        try:
            for row in range(max(0, first), last + 1):
                for column in range(model.columnCount()):
                    item = model.takeItem(row, column)
                    if item is not None:
                        shiboken.delete(item)
        finally:
            model.blockSignals(was_blocked)

    def addItem(self, *args, **kwargs):
        with self._silenced():
            super().addItem(*args, **kwargs)

    def addItems(self, *args, **kwargs):
        with self._silenced():
            super().addItems(*args, **kwargs)

    def insertItem(self, *args, **kwargs):
        with self._silenced():
            super().insertItem(*args, **kwargs)

    def insertItems(self, *args, **kwargs):
        with self._silenced():
            super().insertItems(*args, **kwargs)

    @property
    def current_text_suffix(self) -> str:
        """Text appended to the *displayed* current selection only.

        Affects what the collapsed combo paints (see :meth:`paintEvent`), not
        ``itemText`` / item data — so a marker like
        ``" *"`` (unsaved edits) can be shown without corrupting the underlying
        name used for load/rename/delete. Setting it repaints.
        """
        return self._current_text_suffix

    @current_text_suffix.setter
    def current_text_suffix(self, value: str) -> None:
        value = value or ""
        if value != self._current_text_suffix:
            self._current_text_suffix = value
            self.updateGeometry()  # its width is in the size hints
            self.update()

    @property
    def current_text_prefix(self) -> str:
        """Text prepended to the *displayed* current selection only.

        The left-side twin of :attr:`current_text_suffix`: it changes what the
        collapsed combo paints (see :meth:`paintEvent`), not
        ``itemText`` / item data or the dropdown popup items. Lets a label such
        as ``"Target UI:  "`` ride on the current item in place of a separate
        ``QLabel``, keeping the popup clean. Setting it repaints.
        """
        return self._current_text_prefix

    @current_text_prefix.setter
    def current_text_prefix(self, value: str) -> None:
        value = value or ""
        if value != self._current_text_prefix:
            self._current_text_prefix = value
            self.updateGeometry()  # its width is in the size hints
            self.update()

    def setCurrentTextPrefix(self, value: str) -> None:
        """Qt-property setter for :attr:`current_text_prefix`."""
        self.current_text_prefix = value

    def _with_affixes(self, hint: QtCore.QSize) -> QtCore.QSize:
        """*hint* widened by the display affixes' text."""
        affixes = self._current_text_prefix + self._current_text_suffix
        if not affixes:
            return hint
        return QtCore.QSize(
            hint.width() + self.fontMetrics().horizontalAdvance(affixes), hint.height()
        )

    def sizeHint(self) -> QtCore.QSize:  # noqa: N802 -- Qt's name
        """Qt's, widened by the display affixes: Qt measures the items
        alone, so a prefix (``"Edits:  "``) was painted past the box's width
        and the item cut short."""
        return self._with_affixes(super().sizeHint())

    def minimumSizeHint(self) -> QtCore.QSize:  # noqa: N802 -- Qt's name
        """Qt's, widened by the display affixes (see :meth:`sizeHint`)."""
        return self._with_affixes(super().minimumSizeHint())

    def setCurrentTextSuffix(self, value: str) -> None:
        """Qt-property setter for :attr:`current_text_suffix`."""
        self.current_text_suffix = value

    # Qt-property mirrors of the two display affixes. Declared so the pair is
    # editable in Qt Designer and round-trips through a ``.ui`` file; the
    # snake_case properties above stay the Python-facing API. The ``set<Name>``
    # methods exist because ``pyside6-uic`` compiles a ``.ui`` property into a
    # call to one.
    currentTextPrefix = QtCore.Property(
        str, fget=lambda self: self.current_text_prefix, fset=setCurrentTextPrefix
    )
    currentTextSuffix = QtCore.Property(
        str, fget=lambda self: self.current_text_suffix, fset=setCurrentTextSuffix
    )

    @property
    def items(self):
        # `is not None`, not truthiness: falsy-but-valid data (0, '', False,
        # empty containers) must be returned as-is, not replaced by the text.
        # Qt returns None only when an item genuinely carries no UserRole data.
        return [
            self.itemData(i) if self.itemData(i) is not None else self.itemText(i)
            for i in range(self.count())
        ]

    def currentData(self):
        # Pure read — nothing to block. (Previously @Signals.blockSignals,
        # which was both pointless here and, because the decorator toggled the
        # block off on exit, could unblock signals if a caller invoked this
        # inside its own blocked scope.)
        return self.itemData(self.currentIndex())

    @Signals.blockSignals
    def setCurrentData(self, value):
        self.setItemData(self.currentIndex(), value)

    def currentText(self):
        # Pure read (see currentData) — no decorator.
        return self.richText(self.currentIndex())

    def _index_of_text(self, text):
        """Row of the first item whose rich OR plain display text equals ``text``, else ``None``.

        Qt's ``findText`` matches only the model's DisplayRole, so it misses items whose
        display is rich (HTML) text — the reason ``setCurrentText``/``setAsCurrent`` both need
        this. Shared by them so the rich/plain match logic lives in one place.
        """
        for i in range(self.count()):
            if self.richText(i) == text or self.itemText(i) == text:
                return i
        return None

    @Signals.blockSignals
    def setCurrentText(self, text):
        """Select the item whose rich or plain text matches *text*.

        Matches Qt's ``QComboBox.setCurrentText`` contract: the current
        index moves to the first item with the given text. The previous
        override called ``setRichText(text, currentIndex())`` which
        renamed item-0 in place and left the index untouched — silently
        dropping the selected item's data on every restore-by-text.
        """
        index = self._index_of_text(text)
        if index is not None:
            self.setCurrentIndex(index)
        else:
            super().setCurrentText(text)

    @Signals.blockSignals
    def setItemText(self, index, text):
        self.setRichText(text, index)

    def setAsCurrent(
        self,
        i: Union[str, int],
        blockSignals: bool = False,
        strict: bool = False,
        fallback_index: int = None,
    ) -> None:
        """Set the current item by value or index, with optional fallback if not found.

        Parameters:
            i (str|int): The item text or index to set as current.
            blockSignals (bool): Whether to block signals during the operation.
            strict (bool): If True, raise error if item is not found.
            fallback_index (int): Index to use if item is not found and strict is False.
                                Defaults to -1 if header is present, else 0.
        """
        # ``_silenced`` saves and restores the prior blocked state inside a
        # try/finally — so an exception mid-resolution can't leave the combo
        # signal-dead, and calling this from within an already-blocked scope
        # doesn't unblock early. When blockSignals is False, do not touch the
        # block state at all.
        with self._silenced() if blockSignals else nullcontext():
            index = None
            if isinstance(i, int):
                index = i if 0 <= i < self.count() else None
            elif isinstance(i, str):
                items = self.items
                try:
                    index = items.index(i)  # match the item's value (data-or-text)
                except ValueError:
                    # ``self.items`` yields each item's DATA when present (e.g. the material
                    # object for a ``{name: material}`` combo), so a plain string won't be found
                    # there even though it IS the item's display text — which the docstring
                    # promises callers may pass. Fall back to the display text so
                    # ``setAsCurrent(name)`` works for data-backed combos too, instead of
                    # silently defaulting to index 0.
                    index = self._index_of_text(i)
                if index is None and strict:
                    raise ValueError(
                        f"The item '{i}' was not found in ComboBox. "
                        f"Available items are {[str(item) for item in items]}."
                    )

            if index is None:
                index = fallback_index
                if index is None:
                    index = -1 if self.has_header else 0
                logger.warning(
                    "ComboBox: %r not found. Defaulting to index %s.", i, index
                )

            self.setCurrentIndex(index)

    def setCurrentIndex(self, index):
        # A negative index (header / no-selection reset) shouldn't fire slots or
        # persist state, so silence signals across it. ``_silenced`` saves and
        # restores the caller's prior blocked state, so a reset nested inside an
        # outer ``blockSignals(True)`` (e.g. a populate/restore batch) doesn't
        # leak signals for the remainder of that batch.
        if index < 0:
            with self._silenced():
                super().setCurrentIndex(index)
        else:
            super().setCurrentIndex(index)

    def check_index(self, index):
        if self.has_header and index != -1:
            clicked_item_text = self.itemText(index)
            self.setCurrentText(clicked_item_text)
            self.setCurrentIndex(-1)
        elif index == -1 and self.has_header:
            self.setEditText(self.header_text)

    @property
    def wheel_selects(self) -> bool:
        """Whether a mouse wheel over the closed combo steps its current item
        (Qt's own; on by default).

        Off for a combo whose rows are actions run on a pick: a wheel turned
        while passing over it ran one, unseen.  Off, the wheel goes on to the
        parent (a scroll area scrolls; the open list still scrolls), and the
        wheel no longer gives the combo focus (``WheelFocus`` loses its wheel:
        an arrow key pressed later stepped the combo it had only been
        scrolled past); on again, the focus policy it had comes back.
        Mechanism: :meth:`wheelEvent`.
        """
        return getattr(self, "_wheel_selects", True)

    @wheel_selects.setter
    def wheel_selects(self, on: bool) -> None:
        on = bool(on)
        if on == self.wheel_selects:
            return
        self._wheel_selects = on
        if on:
            before = getattr(self, "_focus_before_wheel", None)
            if before is not None:
                self.setFocusPolicy(before)
            self._focus_before_wheel = None
            return
        value = lambda policy: int(getattr(policy, "value", policy))  # noqa: E731
        policy = self.focusPolicy()
        self._focus_before_wheel = policy
        wheel = value(QtCore.Qt.WheelFocus) & ~value(QtCore.Qt.StrongFocus)
        self.setFocusPolicy(QtCore.Qt.FocusPolicy(value(policy) & ~wheel))

    def wheelEvent(self, event):
        """Step the current item (Qt's), unless :attr:`wheel_selects` is off
        or a rename session is open (``setEditable(..., commit_on_enter=True)``:
        stepping replaced its typed name): the wheel is then left unaccepted,
        for the parent."""
        if not self.wheel_selects or (self._rename_session and self.isEditable()):
            event.ignore()
            return
        super().wheelEvent(event)

    def mousePressEvent(self, event):
        if self._is_replayed_second_click(event):
            event.accept()  # already acted on; would only re-open the popup
            return
        # Stamp the body press: it is the first click of a possible
        # double-click, and the second one lands on the popup, not here.
        if event.button() == QtCore.Qt.LeftButton:
            self._body_press_stamp = self._press_stamp(event)
        super().mousePressEvent(event)

    def _is_replayed_second_click(self, event):
        """Is *event* Qt's replay of the second click we already acted on?

        When a press closes a popup, Qt may re-post ("replay") that press to
        whatever is beneath the popup once it is gone. Its own guard against
        that for a press on the combo (``WA_NoMouseReplay``, set by the popup
        container) is a process-global flag, and it has been seen armed
        anyway — on Windows, while another GUI process was active on the same
        desktop; the exact path that arms it was not pinned down. Replayed a
        beat after the click, the press lands on the just-created line edit
        (dropping the pre-selected text, so typing appends to the old name)
        or, earlier, on the combo (re-opening the popup). The replay keeps
        the original event's timestamp, which is what was recorded when the
        click was recognized — that is the whole test.
        """
        ts = self._consumed_click_ts
        return ts is not None and event.timestamp() == ts

    def _line_edit_mouseButtonPressEvent(self, line_edit, event):
        """Drop the replayed second click on the rename's line edit.

        Handler for the :class:`EventFactoryFilter` ``_begin_rename`` installs
        on the line edit (see :meth:`_is_replayed_second_click`).
        """
        return self._is_replayed_second_click(event)

    _line_edit_mouseButtonDblClickEvent = _line_edit_mouseButtonPressEvent

    def _inline_edit_keyPressEvent(self, line_edit, event):
        """Enter in a rename session commits it, and does nothing else.

        Handler for the :class:`EventFactoryFilter` ``setEditable(...,
        commit_on_enter=True)`` installs on the session's line edit. Left to
        the line edit, Qt's own Enter handling (``returnPressed``) first
        appends the typed text as a new item, makes it current and emits
        ``activated`` -- a pick nobody made, ahead of
        :attr:`on_editing_finished` (measured, PySide 6.10.1). Ending the edit
        from inside the line edit's own event is safe: Qt disposes of the line
        edit with ``deleteLater``. The keys with which Qt steps the item
        (:attr:`_STEP_KEYS`) are kept from it too: they replaced the typed
        name with the next item's and emitted ``activated`` (measured); the
        wheel is :meth:`wheelEvent`'s.
        """
        if event.key() in self._STEP_KEYS:
            return True
        if event.key() not in (QtCore.Qt.Key_Return, QtCore.Qt.Key_Enter):
            return False
        if self.isEditable():
            self.setEditable(False)
        return True

    #: The keys with which Qt steps a combo's current item while it is edited.
    _STEP_KEYS = (
        QtCore.Qt.Key_Up,
        QtCore.Qt.Key_Down,
        QtCore.Qt.Key_PageUp,
        QtCore.Qt.Key_PageDown,
    )

    def mouseDoubleClickEvent(self, event):
        # Reached only when no popup was open to swallow the gesture — e.g. the
        # popup WAS open and the first click dismissed it, so Qt delivers the
        # double-click here. With the popup open, the second click is caught on
        # the container instead (``_popup_mouseButtonPressEvent``). QComboBox's
        # default would just re-open the popup.
        if self._rename_gesture_applies(event):
            self._body_press_stamp = None
            self.begin_rename()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def _rename_gesture_applies(self, event):
        """Opted in, left button, and there is a current item to rename."""
        return (
            self.rename_on_double_click
            and event.button() == QtCore.Qt.LeftButton
            and self.currentIndex() >= 0
        )

    @staticmethod
    def _press_stamp(event):
        """(event timestamp in ms or None, monotonic seconds) for *event*.

        Event timestamps are the OS's — robust to a slow ``showPopup`` (a
        ``before_popup_shown`` handler repopulating a long list can outlast the
        double-click interval in wall-clock while the two clicks were still a
        double-click at the mouse). Some hand-built events carry timestamp 0;
        the monotonic clock is the fallback for those.
        """
        ts = event.timestamp()
        return (ts if ts else None, time.monotonic())

    def _popup_mouseButtonPressEvent(self, container, event):
        """Turn a double-click on the combo BODY into a rename while the popup is open.

        Handler for the :class:`EventFactoryFilter` ``_ensure_popup_filters``
        installs on the popup container. A non-editable combo opens its popup
        on the first press of the gesture, and from then on Qt routes every
        mouse event to the popup — so the second click never reaches the combo,
        and :meth:`mouseDoubleClickEvent` alone can't see the gesture. What the
        container receives for that second click depends on the Qt version:
        Qt >= 6.8 forwards a press aimed at another window straight to the
        popup and never synthesises a double-click at all; Qt <= 6.7 delivers
        a ``MouseButtonDblClick`` (Maya 2025 = Qt 6.5). Either way the
        container's own handler treats it as click-to-dismiss (hide the popup,
        ``WA_NoMouseReplay`` so the press is not replayed onto the combo —
        normally; :meth:`_is_replayed_second_click` covers when it is).

        Recognizes the second click — a left press or double-click over the
        combo's own rect within ``mouseDoubleClickInterval`` of the press that
        opened the popup — and starts the rename. Never consumes the event:
        the container's dismiss path is left intact (that is what closes the
        popup without replaying the press), and ``begin_rename`` is deferred
        anyway.
        """
        if self._is_second_click_of_body_double_click(event, container):
            self.begin_rename()
        return False

    _popup_mouseButtonDblClickEvent = _popup_mouseButtonPressEvent

    def _is_second_click_of_body_double_click(self, event, receiver):
        """Is *event* (a press/double-click delivered to the popup *receiver*)
        the second click of a double-click on this combo's body?

        True when the gesture applies (:meth:`_rename_gesture_applies`), the
        click is over this combo's rect, and it follows the body press that
        opened the popup within ``mouseDoubleClickInterval``. Consumes the
        stamp so a third click can't re-trigger.
        """
        if not self._rename_gesture_applies(event):
            return False
        stamp = self._body_press_stamp
        if stamp is None:
            return False
        try:
            global_pos = receiver.mapToGlobal(event.pos())
        except (AttributeError, RuntimeError):
            return False
        if not self.rect().contains(self.mapFromGlobal(global_pos)):
            return False
        ts_first, mono_first = stamp
        ts_now, mono_now = self._press_stamp(event)
        if ts_first is not None and ts_now is not None:
            elapsed_ms = ts_now - ts_first
        else:
            elapsed_ms = (mono_now - mono_first) * 1000.0
        interval = QtGui.QGuiApplication.styleHints().mouseDoubleClickInterval()
        if not (0 <= elapsed_ms < interval):
            return False
        self._body_press_stamp = None
        self._consumed_click_ts = ts_now
        return True

    def begin_rename(self):
        """Enter edit mode on the current item, text selected, ready to retype.

        The entry point behind ``rename_on_double_click`` and the way a slot
        starts a rename programmatically. Deferred by a zero-timer because the
        caller is usually inside the popup's own event delivery (the second
        click of the double-click, see ``_popup_mouseButtonPressEvent``):
        building the line edit there mutates the widget Qt is mid-delivery to,
        the mirror of the teardown crash ``focusOutEvent`` documents. One turn
        later the popup is gone and the combo owns its own state again.
        """
        if self._cell_spec and self.item_cells(self.currentIndex()) is not None:
            QtCore.QTimer.singleShot(0, self._begin_cell_edit)
            return
        QtCore.QTimer.singleShot(0, self._begin_rename)

    # -- multi-cell rows ------------------------------------------------------

    def set_cells(self, spec, cell_format=None) -> None:
        """Declare the cells a row of this combo is made of.

        Parameters:
            spec: One entry per cell, in column order: a ``dict`` with
                ``key`` (required), ``label``, ``kind`` (``"text"`` default,
                ``"int"``, ``"float"``), ``editable`` (default True),
                ``format`` (a ``str.format`` template for one value, e.g.
                ``"{:.0f}"``), spin-box ``min`` / ``max`` / ``decimals`` and
                a layout ``stretch`` -- or just the key string.
            cell_format: A ``str.format`` template over the cell keys that
                becomes the row's display text (what the closed combo shows
                and what ``itemText`` returns); ``None`` joins the cells with
                two spaces.  Missing keys format as empty.
        """
        normalized = []
        for cell in spec:
            if isinstance(cell, str):
                cell = {"key": cell}
            cell = dict(cell)
            cell.setdefault("label", cell["key"])
            cell.setdefault("kind", "text")
            normalized.append(cell)
        self._cell_spec = normalized
        self.cell_format = cell_format

    @property
    def cell_spec(self) -> list:
        return list(self._cell_spec)

    @staticmethod
    def format_cell(spec: dict, value) -> str:
        """One cell's display text per its spec (``format``), ``""`` for None."""
        if value is None:
            return ""
        fmt = spec.get("format")
        if fmt:
            try:
                return fmt.format(value)
            except (ValueError, TypeError):
                pass
        return str(value)

    def cell_text(self, cells: dict) -> str:
        """The display text a row with *cells* gets (see :meth:`set_cells`)."""
        if self.cell_format:

            class _Blank(dict):
                def __missing__(self, key):
                    return ""

            try:
                return self.cell_format.format_map(_Blank(cells)).rstrip()
            except (ValueError, TypeError):
                pass
        parts = []
        for spec in self._cell_spec or [{"key": k} for k in cells]:
            text = self.format_cell(spec, cells.get(spec["key"]))
            if text:
                parts.append(text)
        return "  ".join(parts)

    def add_cells(self, cells: dict, data=None) -> int:
        """Append a row made of *cells*; returns its index.

        *data* is the row's ``UserRole`` value exactly as ``addItem`` stores
        it (``currentData`` / ``items`` are unchanged); the cells live under
        :attr:`CellsRole`.
        """
        cells = dict(cells)
        self.addItem(self.cell_text(cells), data)
        index = self.count() - 1
        self.setItemData(index, cells, self.CellsRole)
        return index

    def item_cells(self, index: int):
        """The ``{key: value}`` cells of row *index*, or ``None``."""
        if index is None or index < 0 or index >= self.count():
            return None
        cells = self.itemData(index, self.CellsRole)
        return dict(cells) if isinstance(cells, dict) else None

    def set_item_cells(self, index: int, cells: dict) -> None:
        """Merge *cells* into row *index* and refresh its display text."""
        current = self.item_cells(index) or {}
        current.update(cells)
        with self._silenced():
            self.setItemData(index, current, self.CellsRole)
            self.setItemText(index, self.cell_text(current))

    def begin_cell_edit(self, index=None) -> None:
        """Open the inline cell editor on row *index* (the current row)."""
        if index is not None and index != self.currentIndex():
            self.setCurrentIndex(index)
        QtCore.QTimer.singleShot(0, self._begin_cell_edit)

    def _begin_cell_edit(self):
        try:
            if self._cell_editor is not None or self.isEditable():
                return
            index = self.currentIndex()
            cells = self.item_cells(index)
            if cells is None or not self._cell_spec:
                return
            self.hidePopup()
            # Measured here, not read off ``_cell_columns``: that is filled by
            # showPopup, and a row can be opened for editing (double-click)
            # without the list ever having been dropped down.
            widths = dict(
                (s["key"], w + self.CELL_INSET * 2)
                for s, w in self._measure_cell_columns()
            )
            editor = _CellEditor(self, self._cell_spec, cells, widths)
            editor.committed.connect(self._commit_cells)
            editor.cancelled.connect(self._end_cell_edit)
            self._cell_editor = editor
            self._cell_edit_index = index
            editor.show()
            editor.raise_()
            editor.focus_first()
            app = QtWidgets.QApplication.instance()
            if app is not None:
                self._cell_focus_connection = app.focusChanged.connect(
                    self._on_focus_changed_while_cell_editing
                )
        except RuntimeError:  # combo deleted between the click and the timer
            pass

    def _on_focus_changed_while_cell_editing(self, _old, new):
        editor = self._cell_editor
        if editor is None:
            return
        if new is None or new is editor or editor.isAncestorOf(new):
            return
        # Focus went elsewhere: a cancel, as the plain rename's focus-out is.
        self._end_cell_edit()

    def _commit_cells(self, values: dict) -> None:
        index = self._cell_edit_index
        before = self.item_cells(index) or {}
        self._end_cell_edit()

        def _norm(value):
            return "" if value is None else value  # an absent cell reads blank

        changed = {k: v for k, v in values.items() if _norm(before.get(k)) != v}
        if not changed:
            return
        self.set_item_cells(index, changed)
        self.on_cells_edited.emit(index, changed)

    def _end_cell_edit(self) -> None:
        editor = self._cell_editor
        if editor is None:
            return
        self._cell_editor = None
        self._cell_edit_index = -1
        if self._cell_focus_connection is not None:
            # By handle: by method, Maya's Qt (PySide 6.5) often refuses.
            QtCore.QObject.disconnect(self._cell_focus_connection)
            self._cell_focus_connection = None
        editor.hide()
        editor.setParent(None)
        editor.deleteLater()
        self.setFocus(QtCore.Qt.OtherFocusReason)

    @property
    def cell_editing(self) -> bool:
        """Whether the inline cell editor is open."""
        return self._cell_editor is not None

    def _measure_cell_columns(self) -> list:
        """``[(spec, width px), ...]`` sized to the widest value per column."""
        if not self._cell_spec:
            return []
        metrics = self.view().fontMetrics()
        widths = [metrics.horizontalAdvance(spec["label"]) for spec in self._cell_spec]
        for i in range(self.count()):
            cells = self.item_cells(i)
            if cells is None:
                continue
            for col, spec in enumerate(self._cell_spec):
                text = self.format_cell(spec, cells.get(spec["key"]))
                widths[col] = max(widths[col], metrics.horizontalAdvance(text))
        return list(zip(self._cell_spec, widths))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.sizeAdjustPolicy() == QtWidgets.QComboBox.AdjustToContents:
            hint = self.sizeHint().boundedTo(self.maximumSize())
            if self.size() == hint.expandedTo(self.minimumSize()):
                self._keep_given_size()
        if self._cell_editor is not None:
            self._cell_editor.setGeometry(self.rect())

    def _keep_given_size(self) -> None:
        """Have whatever places this combo, a layout or an item view's cell,
        size it again now; one placed by hand keeps the size Qt gave it.

        Qt resizes a combo sized to its contents to its size hint 20 ms after
        it is shown or its items change (``QComboBoxPrivateContainer::
        timerEvent`` calls ``adjustSize()``), though something else owns its
        size. A layout took the size back only on its next ``LayoutRequest``,
        which Maya delivers up to half a second late: the box stood cut to its
        text. A view's cell took it back only when a column moved. Done inside
        the resize, so the short box is never painted; the owner giving the
        size the combo already has sends no second resize.

        Called for a resize to the hint alone, the only one ``adjustSize()``
        makes: any other is the owner's. One to the hint can be the layout's
        too, in a pass that goes on placing the widgets after this one from
        before a neighbor changed its hint. So a layout that had to place again
        is left stale, and its ``LayoutRequest`` (Qt's resize always brings
        one) goes over them all.
        """
        parent = self.parentWidget()
        if parent is None:
            return
        layout = parent.layout()
        if layout is not None:
            if layout.activate():  # False unless something left it stale
                layout.update()
            return
        view = parent.parentWidget()
        if (
            not isinstance(view, QtWidgets.QAbstractItemView)
            or view.viewport() is not parent
        ):
            return
        index = view.indexAt(QtCore.QPoint(self.x(), self.geometry().center().y()))
        if index.isValid() and view.indexWidget(index) is self:
            option = QtWidgets.QStyleOptionViewItem()
            view.initViewItemOption(option)
            option.rect = view.visualRect(index)
            view.itemDelegateForIndex(index).updateEditorGeometry(self, option, index)

    def _begin_rename(self):
        try:
            if self.isEditable():  # already editing — don't restart / reselect
                return
            self.hidePopup()
            self.setEditable(True, commit_on_enter=True)
            line_edit = self.lineEdit()
            if line_edit is not None:
                # The replayed second click (see _is_replayed_second_click)
                # may land here rather than on the combo — a press on the
                # line edit would drop the selection just made. One filter
                # per combo; Qt recreates the line edit per edit session.
                if self._replay_guard is None:
                    self._replay_guard = self._mouse_press_filter("_line_edit_")
                self._replay_guard.install(line_edit)
                line_edit.selectAll()
                line_edit.setFocus(QtCore.Qt.OtherFocusReason)
        except RuntimeError:  # combo deleted between the click and the timer
            pass

    def focusOutEvent(self, event):
        # A popup taking focus is not the end of editing — the line edit's own
        # right-click menu (Cut/Copy/Paste) and this combo's Menu both raise one
        # while the user is still typing. Tearing down here is also a hard crash:
        # Qt reaches this nested inside its delivery to the line edit, so
        # setEditable(False) deletes that line edit mid-event and the stack unwinds
        # into freed memory (access violation — takes the host DCC down).
        # Genuine focus loss still exits edit mode below.
        if event.reason() != QtCore.Qt.PopupFocusReason and self.isEditable():
            # Exit edit mode without emitting a signal
            self.setEditable(False, emit_signal=False)  # Pass emit_signal as False
        super().focusOutEvent(event)

    @property
    def editable(self):
        """Whether the combo is editable (mirrors Qt's editable property).

        Provided so ``combo.editable = True`` behaves like ``setEditable(True)``
        instead of silently binding a dead instance attribute (Qt properties are
        not set by plain attribute assignment). ``ComboBox(editable=...)`` and
        this accessor are the two supported ways to toggle it.
        """
        return self.isEditable()

    @editable.setter
    def editable(self, value):
        self.setEditable(bool(value))

    def setEditable(self, editable, emit_signal=True, commit_on_enter=False):
        """Enter or leave edit mode.

        Leaving it with *emit_signal* commits the typed text into the current
        item and emits :attr:`on_editing_finished`; without it, it cancels.

        Parameters:
            editable: Enter (True) or leave (False) edit mode.
            emit_signal: On leaving, commit and emit (True) or cancel.
            commit_on_enter: On entering, open a rename session: Enter
                commits the typed text into the current item and does nothing
                else (:meth:`_inline_edit_keyPressEvent`). Without it Enter is
                Qt's: the typed text is appended or selected, made current and
                activated before the edit ends -- what a combo made editable
                through Qt's ``editable`` property (a ``.ui``) does too.
                ``setInsertPolicy(NoInsert)`` is no substitute: it stops the
                append, but Enter on an existing item's name still selects
                that item and emits ``activated`` (measured, PySide 6.10.1).
        """
        if editable:
            current_text = self.currentText()
            super().setEditable(True)
            lineEdit = self.lineEdit()
            lineEdit.setText(current_text)
            lineEdit.deselect()
            self._rename_session = bool(commit_on_enter)
            if commit_on_enter:
                # Qt makes a new line edit per edit session, so only this
                # session's Enter is caught (_inline_edit_keyPressEvent).
                if self._enter_commit_filter is None:
                    self._enter_commit_filter = EventFactoryFilter(
                        self,
                        forward_events_to=self,
                        event_name_prefix="_inline_edit_",
                        event_types={"KeyPress"},
                        propagate_to_children=True,
                    )
                self._enter_commit_filter.install(lineEdit)
            elif self._enter_commit_filter is not None:
                # Re-entered as Qt's own edit while a rename session's field is
                # still up (Qt keeps the one line edit): Enter is Qt's again.
                self._enter_commit_filter.uninstall(lineEdit)
        else:
            lineEdit = self.lineEdit()
            # QComboBox.lineEdit() returns None when the combo is not editable.
            # Fall back to currentText() so calling setEditable(False) on an
            # already-non-editable combo (e.g. from a .ui setting editable=False)
            # is a no-op rather than an AttributeError.
            was_editing = lineEdit is not None
            new_text = lineEdit.text() if was_editing else self.currentText()
            index = self.currentIndex()
            self._rename_session = False
            super().setEditable(False)
            # Only a real editing session commits/emits. setEditable(False) on
            # an already-non-editable combo has no edit to finish — that call
            # comes from uic-generated setupUi, or from a handler re-entering
            # from INSIDE the on_editing_finished emission (shader_templates'
            # rename flow), which previously re-emitted and recursed to
            # RecursionError.
            if emit_signal and was_editing:
                # Commit the typed text into the current item. setCurrentText
                # can't do this — it re-selects by text, which no-ops when no
                # item matches the NEW text, so the edit never reached the item
                # and the combo kept displaying the old name. Display text
                # only; item data stays the caller's to update via
                # on_editing_finished. Empty text is a cancelled rename: still
                # emitted (callers react to it) but never committed — a blank
                # item row is never valid.
                if new_text and index >= 0 and self.itemText(index) != new_text:
                    self.setItemText(index, new_text)
                self.on_editing_finished.emit(new_text)
            # emit_signal=False (focus-out / programmatic exit) is a cancel:
            # the combo reverts to displaying the current item's text on its
            # own once the line edit is gone.

    def force_header_display(self):
        if self.header_text:
            super().setCurrentIndex(-1)

    def add_header(self, text):
        self.insertItem(0, text)
        self.header_text = text
        self.has_header = True
        self.setCurrentIndex(-1)

    def add_single(self, item, data, ascending):
        if ascending:
            self.insertItem(0, item, data)
        else:
            self.addItem(item, data)

    @Signals.blockSignals
    def add(
        self,
        x,
        data=None,
        header=None,
        header_alignment="left",
        clear=True,
        restore_index=False,
        ascending=False,
        _recursion=False,
        prefix=None,
        **kwargs,
    ):
        self.restore_previous_index = restore_index
        if restore_index:
            self.prev_index = self.currentIndex()

        if not _recursion and clear:
            self.clear()

        if header:
            self.setHeaderText(header)
            self.setHeaderAlignment(header_alignment)
            self.has_header = True
        else:
            self.has_header = False

        def process_and_add(label, item_data=_UNSET):
            """Helper to process item before adding.

            ``item_data`` defaults to a SENTINEL, not to None. Under ``prefix``
            the convenience form -- ``add(["ease_in", ...], prefix=...)``, where
            the caller supplies labels only -- wants the raw token both
            title-cased for display AND kept as the item's data. Both of those
            correct a value the caller did NOT provide, so they must key off
            "data was omitted", never off "data is None":

            * ``("Keep Current Type", None)`` is an explicit "no choice" row, and
              rewriting its data to the LABEL hands a caller that tests for None
              a fake choice instead (measured: ``currentData()`` returned the
              string, so a "leave it alone" row acted like a real selection).
            * ``.title()`` on a label the caller wrote is equally presumptuous --
              it mangles anything not already Title Case ("Stingray PBS" ->
              "Stingray Pbs", "q95" -> "Q95", "R (inv)" -> "R (Inv)").

            Both corrections now apply only to the omitted-data form, which is
            the only one that asked for them.
            """
            display_text = str(label)
            supplied = item_data is not _UNSET
            # Omitted data stays None WITHOUT a prefix, exactly as before: the
            # label-as-data substitution has always been part of the prefix
            # convenience form, and widening it here would change what
            # `currentData()` returns for every plain `add([...])` caller.
            stored_data = item_data if supplied else None

            if prefix:
                if not supplied:
                    display_text = display_text.replace("_", " ").title()
                    stored_data = label
                display_text = f"{prefix}\t{display_text}"

            self.add_single(display_text, stored_data, ascending)

        # Handle list of (label, data) tuples
        if (
            isinstance(x, (list, tuple))
            and x
            and isinstance(x[0], (tuple, list))
            and len(x[0]) == 2
        ):
            for label, value in x:
                process_and_add(label, value)
        elif isinstance(x, dict):
            [process_and_add(k, v) for k, v in x.items()]
        elif isinstance(x, (list, tuple, set)):
            # An omitted `data` is what MARKS the convenience form, so it has to
            # reach `process_and_add` as the sentinel, not as None.
            [process_and_add(item, _UNSET if data is None else data) for item in x]
        elif isinstance(x, (zip, map)):
            [process_and_add(i, d) for i, d in x]
        elif isinstance(x, str):
            process_and_add(x, data)
        else:
            raise TypeError(
                f"Unsupported item type: '{type(x)}'. Expected str, list, tuple, set, map, zip, or dict."
            )

        self.restore_state = not self.has_header
        self.set_attributes(**kwargs)

        if not _recursion:
            if header or self.header_text:
                self.force_header_display()
            final_index = -1 if self.header_text else 0
            if restore_index and self.prev_index > -1:
                self.setCurrentIndex(self.prev_index)
                final_index = self.prev_index
            elif self.header_text:
                self.prev_index = -1
                final_index = -1
            self.currentIndexChanged.emit(final_index)

    def removeItem(self, index=None):
        if index is None:
            index = self.currentIndex()
        item_text = self.itemText(index)
        # Block only the removal itself (it churns currentIndexChanged), then
        # emit AFTER unblocking. Emitting under @Signals.blockSignals (as before)
        # swallowed the notification, and the signal name was wrong
        # (item_deleted vs the declared on_item_deleted) — so it never fired.
        was_blocked = self.signalsBlocked()
        self.blockSignals(True)
        try:
            self._release_items(index, index)
            super().removeItem(index)
        finally:
            self.blockSignals(was_blocked)
        self.on_item_deleted.emit(item_text)

    def _activate_host_window(self):
        """Activate the combo's top-level window before its popup opens.

        These combos commonly live in a window shown *without activation* —
        option-box / dropdown menus use ``Qt.Tool | WA_ShowWithoutActivating``,
        and a DCC-hosted panel may not be the foreground window. On Windows the
        **first click into a popup of a non-active window is consumed activating
        that window** instead of selecting the item — the "I clicked a value but
        nothing happened; I had to re-focus the window / reopen the list" symptom.
        Activating the host first makes the popup's click land on the item.

        Guarded on ``isActiveWindow`` so it's a no-op (no focus churn) whenever
        we're already active — which is the normal case.
        """
        window = self.window()
        if window is not None and not window.isActiveWindow():
            window.activateWindow()

    def showPopup(self):
        # Activate the host window first, so the first click in the popup
        # selects an item rather than being swallowed re-activating the window.
        # Before the view is read: activation runs the host's code, which may
        # replace the view (``setView`` deletes the old one).
        self._activate_host_window()
        view = self.view()
        # Popup view defaults vary by Qt version / platform style; force
        # both so QSS ``::item:hover`` fires reliably for every row.
        view.setMouseTracking(True)
        view.setStyle(self.custom_style)
        # Marker for the current selection (left-edge strip). Installed
        # once; setItemDelegate without replacing is a no-op so re-calling
        # is cheap, but caching keeps the delegate identity stable for
        # tests and inspection.
        if not isinstance(view.itemDelegate(), _CurrentItemIndicatorDelegate):
            view.setItemDelegate(_CurrentItemIndicatorDelegate(self))
        # Wide enough for the widest item, measured by the delegate and style
        # it is drawn with, plus the view's own frame and a scrollbar it shows:
        # a minimum of the items' width alone left a box sized to its text
        # (AdjustToContents) opening a list its frame clipped by that much.
        chrome = view.frameWidth() * 2
        if self.count() > self.maxVisibleItems():
            chrome += view.verticalScrollBar().sizeHint().width()
        view.setMinimumWidth(view.sizeHintForColumn(0) + chrome)
        self._cell_columns = self._measure_cell_columns()
        if self._cell_columns:
            total = self.CELL_INSET * 2 + _CurrentItemIndicatorDelegate._STRIP_WIDTH
            total += sum(w for _s, w in self._cell_columns)
            total += self.CELL_GAP * (len(self._cell_columns) - 1)
            view.setMinimumWidth(max(view.minimumWidth(), total + chrome))
        self._ensure_popup_filters(view)
        # Arrows at the popup's top/bottom edge while rows are scrolled out
        # of view past it. Attached here rather than in __init__ because a
        # subclass may swap the view (WidgetComboBox does); idempotent.
        OverflowIndicator.attach(view)
        # The dropdown floats over the window: the theme's shadow under it
        # (idempotent; a swapped view brings a new container).
        StyleSheet.cast_shadow(view.window())
        self.before_popup_shown.emit()
        with self._combo_animation_suppressed():
            super().showPopup()

    @staticmethod
    @contextmanager
    def _combo_animation_suppressed():
        """Open the popup instantly instead of Qt's ~150 ms slide-in.

        With ``Qt.UI_AnimateCombo`` on (a Windows desktop's "animate controls"
        default), ``QComboBox.showPopup`` hands the popup to ``QRollEffect``,
        which fakes it as shown but does NOT show it until the roll ends: for
        those ~150 ms there is no popup grab and no ``activePopupWidget``, so
        input in that window goes to whatever is beneath. That dead zone eats
        a fast click on a row, and it splits the double-click gesture behind
        ``rename_on_double_click`` (a fast second click reaches the combo
        while the popup is still rolling in — and then opens on top of the
        edit). The animation is cosmetic; the dead zone is not. Suppressed
        for the duration of the ``showPopup`` call only — the effect
        decision is made inside it — and restored bit-exactly, so the host
        app's setting is untouched.
        """
        app = QtWidgets.QApplication.instance()
        effect = QtCore.Qt.UI_AnimateCombo
        was_enabled = app is not None and app.isEffectEnabled(effect)
        if was_enabled:
            app.setEffectEnabled(effect, False)
        try:
            yield
        finally:
            if was_enabled:
                app.setEffectEnabled(effect, True)

    def _ensure_popup_filters(self, view):
        """Install the popup event filters on *view* (the one in place now).

        - :class:`_PopupItemClickCommitter` on the list viewport: lets a
          deliberate click on a row commit even inside QComboBox's
          ``blockMouseReleaseTimer`` window, so a fast click (e.g. an option-box
          combo opened mid marking-menu gesture, where the user clicks within
          ~``doubleClickInterval`` of the popup opening) isn't silently dropped.
        - :meth:`_popup_mouseButtonPressEvent` on the popup container: the
          second click of a double-click on the combo body lands there, not on
          the combo — this is what makes ``rename_on_double_click`` reachable.

        The container outlives a ``setView``, so its filter goes on once; the
        viewport's goes on every call, for a view swapped in since (Qt moves a
        filter already installed rather than adding it twice).

        The container is read as ``view.window()`` (Qt makes it a ``Popup``
        top-level), never ``parentWidget()`` or ``parent()``: on PySide 6.5.3
        (Maya 2025) the wrapper those mint for the C++-made container, once
        collected, invalidates the live view's own, so the view's next call
        raised "already deleted" and a lone combo's first popup never opened.
        Holding that wrapper instead outlives the container and crashes a
        later combo built at its address.
        """
        if getattr(self, "_item_click_filter", None) is None:
            self._item_click_filter = _PopupItemClickCommitter(self)
            self._body_double_click_filter = self._mouse_press_filter("_popup_")
            self._body_double_click_filter.install(view.window())
        view.viewport().installEventFilter(self._item_click_filter)

    def _mouse_press_filter(self, handler_prefix):
        """An :class:`EventFactoryFilter` routing press/double-click to
        ``<handler_prefix>mouseButtonPressEvent`` / ``...DblClickEvent`` here.

        ``propagate_to_children=True`` because the targets (popup container,
        line edit) are Qt-created: their Python wrappers are transient, so the
        filter's per-widget install registry (a WeakSet of wrappers) would not
        recognize them. The filter is only ever installed on those targets, so
        skipping that registry costs nothing.
        """
        return EventFactoryFilter(
            self,
            forward_events_to=self,
            event_name_prefix=handler_prefix,
            event_types={"MouseButtonPress", "MouseButtonDblClick"},
            propagate_to_children=True,
        )

    def keyPressEvent(self, event):
        if self.isEditable() and event.key() == QtCore.Qt.Key_Return:
            self.setEditable(False)

        super().keyPressEvent(event)


# -----------------------------------------------------------------------------

if __name__ == "__main__":
    import sys

    # return the existing QApplication object, or create a new one if none exists.
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)

    cmb = ComboBox(editable=True)
    cmb.add(["Item A", "Item B"], header="Items:", header_alignment="center")

    cmb.show()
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
