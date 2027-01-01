# !/usr/bin/python
# coding=utf-8
"""Regression tests for the base uitk ComboBox widget."""

import re
import unittest

from conftest import QtBaseTestCase, QtWait, setup_qt_application

app = setup_qt_application()

from qtpy import QtWidgets, QtCore  # noqa: E402
from qtpy.QtTest import QTest  # noqa: E402


class SetEditableNoneSafety(QtBaseTestCase):
    """``setEditable(False)`` on a non-editable combo must not AttributeError.

    Background: pyside6-uic-generated setupUi calls setEditable(False)
    explicitly when a .ui declares ``<property name="editable"><bool>false</bool></property>``.
    QComboBox.lineEdit() returns None when the combo is not editable, so the
    previous code raised on ``lineEdit.text()``. See
    [comboBox.py](uitk/uitk/widgets/comboBox.py).
    """

    def test_set_editable_false_on_default_combo_does_not_raise(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        # Default state: editable is False, lineEdit() is None. The call
        # must be a no-op rather than crash.
        combo.setEditable(False)

    def test_set_editable_true_then_false_round_trip(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("alpha")
        combo.setEditable(True)
        # Now lineEdit() returns a real QLineEdit
        self.assertIsNotNone(combo.lineEdit())
        combo.setEditable(False)
        # And we can flip again without issue
        combo.setEditable(False)


class FocusOutPopupKeepsEditing(QtBaseTestCase):
    """A popup taking focus must not tear down an editable combo's line edit.

    Right-clicking an editable combo makes QComboBox::contextMenuEvent forward the
    event to its internal QLineEdit, which opens its standard context menu. That
    popup steals focus, so focusOutEvent runs *nested inside* Qt's delivery to the
    line edit. Exiting edit mode there makes Qt delete the line edit mid-delivery;
    the stack then unwinds into freed memory — an access violation that takes the
    whole host process down (Blender 5.1 / Qt 6.11).

    Losing focus to a popup also isn't the end of editing: the user right-clicked
    to Cut/Copy/Paste and is still typing. See
    [comboBox.py](uitk/uitk/widgets/comboBox.py).
    """

    def _editable_combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("Material")
        combo.setEditable(True)
        return combo

    def _send_focus_out(self, combo, reason):
        from qtpy import QtCore, QtGui, QtWidgets

        QtWidgets.QApplication.sendEvent(
            combo, QtGui.QFocusEvent(QtCore.QEvent.FocusOut, reason)
        )

    def test_popup_focus_out_keeps_line_edit_alive(self):
        from qtpy import QtCore

        combo = self._editable_combo()
        self._send_focus_out(combo, QtCore.Qt.PopupFocusReason)

        self.assertTrue(
            combo.isEditable(),
            "a popup grabbing focus must not exit edit mode (deleting the line "
            "edit mid-event delivery crashes the host)",
        )
        self.assertIsNotNone(combo.lineEdit())

    def test_real_focus_out_still_exits_edit_mode(self):
        from qtpy import QtCore

        combo = self._editable_combo()
        self._send_focus_out(combo, QtCore.Qt.MouseFocusReason)

        self.assertFalse(
            combo.isEditable(),
            "clicking away is a genuine focus loss and must still commit/exit",
        )


class SetAsCurrentBlockSignalsSafety(QtBaseTestCase):
    """setAsCurrent(blockSignals=True) must restore the prior block state via
    try/finally — an exception (e.g. strict miss) previously left the combo
    permanently signal-dead, and it force-unblocked instead of restoring.
    """

    def test_restores_block_state_on_strict_miss(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("a", 1)
        self.assertFalse(combo.signalsBlocked())

        with self.assertRaises(ValueError):
            combo.setAsCurrent("missing", blockSignals=True, strict=True)

        self.assertFalse(
            combo.signalsBlocked(), "signals must be restored after the raise"
        )

    def test_preserves_caller_prior_block(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("a", 1)
        combo.addItem("b", 2)

        combo.blockSignals(True)  # caller's own blocked scope
        combo.setAsCurrent("b", blockSignals=True)
        self.assertTrue(combo.signalsBlocked(), "prior blocked state must be preserved")
        combo.blockSignals(False)


class ReadMethodsDoNotToggleSignalBlock(QtBaseTestCase):
    """currentData/currentText are pure reads and must not touch signal block
    state — previously decorated with @Signals.blockSignals, they would unblock
    signals when called inside a caller's already-blocked scope.
    """

    def test_read_methods_preserve_block_state(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("a", 1)

        combo.blockSignals(True)
        _ = combo.currentData()
        _ = combo.currentText()
        self.assertTrue(
            combo.signalsBlocked(), "reads must not unblock a caller's block"
        )

        combo.blockSignals(False)
        _ = combo.currentData()
        _ = combo.currentText()
        self.assertFalse(combo.signalsBlocked())


class ItemsPreservesFalsyData(QtBaseTestCase):
    """``ComboBox.items`` must not drop falsy-but-valid item data.

    Regression: ``itemData(i) if itemData(i) else itemText(i)`` replaced data
    of 0 / '' / False / [] with the display text. Only a genuine absence of
    data (Qt returns None) should fall back to the text.
    """

    def test_zero_and_empty_data_returned_verbatim(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("zero", 0)
        combo.addItem("false", False)
        combo.addItem("empty", "")
        combo.addItem("no-data")  # no UserRole data -> falls back to text
        combo.addItem("real", "payload")

        self.assertEqual(combo.items, [0, False, "", "no-data", "payload"])


class CustomStyleFocusStateStripping(QtBaseTestCase):
    """``CustomStyle._strip_focus_state_for_combobox`` must clear
    ``State_HasFocus`` for ``CC_ComboBox`` so the native Windows style
    doesn't paint a blue focus border on top of the QSS-styled combobox
    after click/leave. The visual paint can only be observed on Windows;
    here we lock the option-prep contract that ``drawComplexControl``
    delegates to."""

    def test_focus_state_stripped_for_cc_combobox(self):
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import CustomStyle

        opt = QtWidgets.QStyleOptionComboBox()
        opt.state = QtWidgets.QStyle.State_HasFocus | QtWidgets.QStyle.State_Enabled

        prepared = CustomStyle._strip_focus_state_for_combobox(
            QtWidgets.QStyle.CC_ComboBox, opt
        )

        self.assertFalse(
            bool(prepared.state & QtWidgets.QStyle.State_HasFocus),
            "State_HasFocus must be stripped before the native style paints",
        )
        self.assertTrue(
            bool(prepared.state & QtWidgets.QStyle.State_Enabled),
            "Other state flags must be preserved",
        )

    def test_focus_state_preserved_for_non_combobox_controls(self):
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import CustomStyle

        opt = QtWidgets.QStyleOptionComboBox()
        opt.state = QtWidgets.QStyle.State_HasFocus

        # CC_Slider should pass through untouched — we only strip for combobox.
        prepared = CustomStyle._strip_focus_state_for_combobox(
            QtWidgets.QStyle.CC_Slider, opt
        )

        self.assertTrue(
            bool(prepared.state & QtWidgets.QStyle.State_HasFocus),
            "Non-combobox controls must keep their focus state",
        )
        self.assertIs(
            prepared,
            opt,
            "Non-combobox path must return the original option unchanged",
        )

    def test_strips_focus_on_base_complex_option_without_raising(self):
        """Regression (PySide6): ``drawComplexControl`` receives the option
        statically typed as the base ``QStyleOptionComplex``. The old copy
        (``QStyleOptionComboBox(opt)``) raised ``TypeError: ... called with
        wrong argument types: (QStyleOptionComplex)`` under PySide6 (PySide2
        accepted it), crashing every combobox paint. The flag is now cleared
        in place, which works for either option type."""
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import CustomStyle

        opt = QtWidgets.QStyleOptionComplex()
        opt.state = QtWidgets.QStyle.State_HasFocus | QtWidgets.QStyle.State_Enabled

        prepared = CustomStyle._strip_focus_state_for_combobox(
            QtWidgets.QStyle.CC_ComboBox, opt
        )

        self.assertFalse(
            bool(prepared.state & QtWidgets.QStyle.State_HasFocus),
            "State_HasFocus must be stripped even from a base QStyleOptionComplex",
        )
        self.assertTrue(
            bool(prepared.state & QtWidgets.QStyle.State_Enabled),
            "Other state flags must be preserved",
        )


class ComboBoxStyleConfiguration(QtBaseTestCase):
    """Lock the Win11-avoidance setup. Win11's native style paints a blue
    focus border outside QSS control and delivers ``:hover`` events to
    popup items unreliably; we sidestep both by wrapping Fusion. If a
    future refactor reverts this thinking it's cosmetic, these tests fail."""

    def test_proxy_wraps_fusion_not_app_style(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        # The proxy's base style metadata identifies it as Fusion. We check
        # objectName because Fusion sets it on construction; falling back to
        # the app style would yield e.g. "windows11" / "windowsvista".
        base = combo.custom_style.baseStyle()
        self.assertEqual(
            base.objectName().lower(),
            "fusion",
            f"CustomStyle must wrap Fusion; got {base.objectName()!r}",
        )

    def test_show_popup_propagates_proxy_style_and_mouse_tracking(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b", "c"])
        combo.show()
        try:
            combo.showPopup()
            view = combo.view()
            self.assertIs(
                view.style(),
                combo.custom_style,
                "Popup view must share the Fusion-based proxy so item :hover "
                "fires reliably and no native focus border is painted",
            )
            self.assertTrue(
                view.hasMouseTracking(),
                "Popup view must have mouseTracking enabled so QSS "
                "::item:hover triggers on every row, not just clicked ones",
            )
        finally:
            combo.hidePopup()

    def test_the_popup_shows_its_widest_item_whole(self):
        """The list fits its items -- delegate, style and the view's frame
        counted -- not the box: a box sized to its text (AdjustToContents)
        opened a list as wide as itself, its frame eating the room the
        widest item needed (the Lightmap Baker footer's Select clipped
        "Untracked" in Maya). Added: 2026-10-23"""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems(["Select…", "Changed", "Split", "Untracked", "Missing", "All"])
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        # A themed list: padded items in a bordered frame, as uitk's QSS draws it.
        combo.setStyleSheet(
            "QComboBox QAbstractItemView { border: 3px solid gray; }"
            "QComboBox QAbstractItemView::item { padding: 0px 10px; }"
        )
        combo.show()
        for attempt in ("first", "again"):
            try:
                combo.showPopup()
                view = combo.view()
                self.assertGreaterEqual(
                    view.viewport().width(), view.sizeHintForColumn(0), attempt
                )
            finally:
                combo.hidePopup()

    def test_current_item_indicator_delegate_installed(self):
        """``SH_ComboBox_Popup == 0`` killed the menu-style checkmark; we
        replace it with a custom delegate that paints a left-edge accent
        strip. Without the delegate, users have no visual cue which row
        is the active selection."""
        from uitk.widgets.comboBox import ComboBox, _CurrentItemIndicatorDelegate

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b", "c"])
        combo.show()
        try:
            combo.showPopup()
            self.assertIsInstance(
                combo.view().itemDelegate(),
                _CurrentItemIndicatorDelegate,
                "Popup view must use the current-item indicator delegate",
            )
        finally:
            combo.hidePopup()


class ComboBoxPopupRowHeight(QtBaseTestCase):
    """Popup rows must equal ``COMBOBOX_ITEM_HEIGHT`` exactly.

    Regression: the token was applied as ``min-height`` while the item rules
    kept 1px top/bottom padding, which Qt adds on top of the content
    min-height — so rows rendered 2px taller than configured (21px vs 19px).
    Vertical item padding is now zero, making the token the true row height.
    """

    def setUp(self):
        super().setUp()
        from uitk.themes.style_sheet import StyleSheet

        StyleSheet.reset_overrides()

    def tearDown(self):
        from uitk.themes.style_sheet import StyleSheet

        StyleSheet.reset_overrides()
        super().tearDown()

    def _row_height(self, theme="light"):
        from uitk.widgets.comboBox import ComboBox, _CurrentItemIndicatorDelegate
        from uitk.themes.style_sheet import StyleSheet

        combo = self.track_widget(ComboBox())
        StyleSheet().set(combo, theme=theme)
        combo.addItems(["a", "b", "c"])
        # Mirror showPopup()'s style + delegate install (offscreen showPopup
        # is flaky); the QSS-driven row height is governed by these alone.
        view = combo.view()
        view.setStyle(combo.custom_style)
        view.setItemDelegate(_CurrentItemIndicatorDelegate(combo))
        return view.sizeHintForRow(0)

    def test_default_row_height_equals_token(self):
        from uitk.themes.style_sheet import StyleSheet

        token = int(
            StyleSheet.get_variable("COMBOBOX_ITEM_HEIGHT", theme="light").rstrip("px")
        )
        self.assertEqual(self._row_height("light"), token)

    def test_row_height_tracks_token_without_padding_inflation(self):
        """A custom height well above the font floor must be matched exactly,
        not exceeded by a constant padding offset (the +2px bug)."""
        from uitk.themes.style_sheet import StyleSheet

        StyleSheet.set_variable("COMBOBOX_ITEM_HEIGHT", "30px", theme="light")
        self.assertEqual(self._row_height("light"), 30)

    def test_row_height_clamps_down_with_large_font(self):
        """QSS ``min-height`` is only a floor; the delegate must force the row
        height DOWN when the natural row (large UI font / the combobox's icon
        reservation) would exceed the token. Regression: dropdown rows
        rendered taller than ``COMBOBOX_ITEM_HEIGHT``."""
        from qtpy import QtGui, QtWidgets
        from uitk.themes.style_sheet import StyleSheet

        app = QtWidgets.QApplication.instance()
        prev_font = app.font()
        big = QtGui.QFont(prev_font)
        big.setPointSize(20)
        app.setFont(big)
        try:
            token = int(
                StyleSheet.get_variable("COMBOBOX_ITEM_HEIGHT", theme="light").rstrip(
                    "px"
                )
            )
            # The font alone would otherwise produce a taller row.
            self.assertGreater(QtGui.QFontMetrics(big).height(), token)
            self.assertEqual(self._row_height("light"), token)
        finally:
            app.setFont(prev_font)

    def test_explicit_row_size_hint_is_respected(self):
        """A row carrying an explicit ``Qt.SizeHintRole`` (WidgetComboBox rows
        embed a taller widget via ``_apply_uniform_height``) keeps its height;
        the token only governs plain text rows."""
        from qtpy import QtCore, QtWidgets
        from uitk.widgets.comboBox import ComboBox, _CurrentItemIndicatorDelegate
        from uitk.themes.style_sheet import StyleSheet

        combo = self.track_widget(ComboBox())
        StyleSheet().set(combo, theme="light")
        combo.addItems(["a", "b"])
        combo.model().item(1).setSizeHint(QtCore.QSize(80, 40))
        deleg = _CurrentItemIndicatorDelegate(combo)
        opt = QtWidgets.QStyleOptionViewItem()
        token = int(
            StyleSheet.get_variable("COMBOBOX_ITEM_HEIGHT", theme="light").rstrip("px")
        )
        self.assertEqual(deleg.sizeHint(opt, combo.model().index(1, 0)).height(), 40)
        self.assertEqual(deleg.sizeHint(opt, combo.model().index(0, 0)).height(), token)


class ActivateHostWindowBeforePopup(QtBaseTestCase):
    """``showPopup`` activates a non-active host window first, so the first click
    in the popup selects an item instead of being swallowed activating the window.

    Bug (2026-06-21): combos in option-box / dropdown menus
    (``Qt.Tool | WA_ShowWithoutActivating``) and DCC-hosted panels are commonly
    shown without activation; on Windows the first click into their popup
    re-activated the host window instead of selecting a row — the "I clicked a
    value but nothing happened; I had to re-focus the window / reopen the list"
    symptom. These assert the deterministic product behavior (``activateWindow``
    is / isn't called) rather than the OS focus outcome, which is unreliable under
    the offscreen QPA.
    """

    def _combo_with_fake_window(self, *, active):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        self.calls = []
        self.fake_window = type(
            "FakeWindow",
            (),
            {
                "isActiveWindow": lambda _self: active,
                "activateWindow": lambda _self: self.calls.append(1),
            },
        )()
        combo.window = lambda: self.fake_window
        return combo

    def test_activates_when_host_inactive(self):
        combo = self._combo_with_fake_window(active=False)
        combo._activate_host_window()
        self.assertEqual(self.calls, [1], "must activate a non-active host window")

    def test_noop_when_host_active(self):
        combo = self._combo_with_fake_window(active=True)
        combo._activate_host_window()
        self.assertEqual(self.calls, [], "must not churn focus when already active")

    def test_no_window_is_safe(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.window = lambda: None
        combo._activate_host_window()  # must not raise

    def test_a_view_replaced_while_activating_is_not_touched(self):
        """Activating the host runs the host's code, which may swap the popup's
        view (``setView`` deletes the old one): the popup is set up on the view
        in place after it, never on the one read before.

        Bug (2026-09-28, Maya): ``showPopup`` read ``view()`` first, activated
        the host, then attached the overflow arrows to that view --
        ``RuntimeError: Internal C++ object (QListView) already deleted``.
        """
        from uitk.widgets.overflow_indicator import OverflowIndicator

        combo = self._combo_with_fake_window(active=False)
        combo.addItems(["a", "b"])
        combo.show()
        replaced = []

        def activate(_self):
            replaced.append(QtWidgets.QListView())
            combo.setView(replaced[-1])

        type(self.fake_window).activateWindow = activate
        try:
            combo.showPopup()  # raised before the fix
            self.assertIs(combo.view(), replaced[0])
            self.assertIsNotNone(OverflowIndicator.of(replaced[0]))
        finally:
            combo.hidePopup()


class SetCurrentIndexNegativePreservesBlockState(QtBaseTestCase):
    """``setCurrentIndex(index<0)`` must RESTORE the caller's prior blockSignals
    state, not force-unblock.

    Pre-existing latent bug: the override unconditionally called
    ``blockSignals(False)`` after a negative-index reset, so a header reset nested
    inside an outer ``blockSignals(True)`` (populate / restore batch) silently
    unblocked signals for the rest of that batch — letting transient changes fire
    slots / persist state. The fix mirrors the ``_silenced`` save/restore.
    """

    def _combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add(["a", "b"])  # add() is @blockSignals → leaves signals unblocked
        return combo

    def test_preserves_blocked_true(self):
        combo = self._combo()
        combo.blockSignals(True)
        combo.setCurrentIndex(-1)
        self.assertTrue(
            combo.signalsBlocked(), "must preserve the caller's blockSignals(True)"
        )
        combo.blockSignals(False)

    def test_preserves_blocked_false(self):
        combo = self._combo()
        combo.setCurrentIndex(-1)  # prior state is unblocked
        self.assertFalse(combo.signalsBlocked())


class WheelSelects(QtBaseTestCase):
    """``wheel_selects``: a mouse wheel over the closed combo steps its item
    (Qt's own) -- unless turned off, for a combo whose rows are actions run on
    a pick, where a wheel passing over it ran one unseen (the Shot Manifest's
    view row, 2026-10-12).  Off, the wheel goes on to the parent."""

    def _wheel(self, widget, delta=-120):
        from qtpy import QtGui

        event = QtGui.QWheelEvent(
            QtCore.QPointF(5, 5),
            QtCore.QPointF(5, 5),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, delta),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
            QtCore.Qt.NoScrollPhase,
            False,
        )
        QtWidgets.QApplication.sendEvent(widget, event)
        return event

    def _combo(self, parent=None):
        from uitk.widgets.comboBox import ComboBox

        combo = ComboBox(parent)
        if parent is None:
            self.track_widget(combo)
        combo.add(["a", "b"], header="Pick")
        return combo

    def test_on_by_default_a_wheel_steps_the_item(self):
        combo = self._combo()
        self.assertTrue(combo.wheel_selects)
        picked = []
        combo.currentIndexChanged.connect(picked.append)
        self._wheel(combo)
        self.assertEqual(picked[:1], [0])

    def test_off_the_wheel_picks_nothing_and_reaches_the_parent(self):
        class Parent(QtWidgets.QWidget):
            wheels = 0

            def wheelEvent(self, event):
                Parent.wheels += 1

        parent = self.track_widget(Parent())
        combo = self._combo(parent)
        combo.wheel_selects = False
        picked = []
        combo.currentIndexChanged.connect(picked.append)
        event = self._wheel(combo)
        self.assertEqual(picked, [])
        self.assertEqual(combo.currentIndex(), -1)
        self.assertFalse(event.isAccepted())


class WheelSelectsKeepsTheWheelsFocus(QtBaseTestCase):
    """Off, ``wheel_selects`` also takes the focus a wheel gives: Qt's combo
    takes it on a wheel (``WheelFocus``), and a later arrow key stepped the
    combo it had only been scrolled past -- the same unseen pick.  Restored
    when turned back on.

    Bug: Key_Down on a closed combo with ``wheel_selects`` off, focused by a
    wheel, emitted ``currentIndexChanged``.
    Fixed: 2026-10-13
    """

    def test_off_a_wheel_gives_no_focus_and_on_restores_it(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        before = combo.focusPolicy()
        self.assertEqual(before, QtCore.Qt.WheelFocus)
        combo.wheel_selects = False
        self.assertFalse(combo.wheel_selects)
        self.assertEqual(combo.focusPolicy(), QtCore.Qt.StrongFocus)
        combo.wheel_selects = False  # again: the policy before is kept
        combo.wheel_selects = True
        self.assertEqual(combo.focusPolicy(), before)

    def test_a_custom_policy_is_restored(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.setFocusPolicy(QtCore.Qt.ClickFocus)
        combo.wheel_selects = False
        self.assertEqual(combo.focusPolicy(), QtCore.Qt.ClickFocus, "no wheel in it")
        combo.wheel_selects = True
        self.assertEqual(combo.focusPolicy(), QtCore.Qt.ClickFocus)


class DoubleClickBodyStartsRename(QtBaseTestCase):
    """Double-clicking the combo BODY enters edit mode (``rename_on_double_click``).

    The gesture is driven at the *window* level (``QTest`` ``QWindow``
    overloads -> ``QWindowSystemInterface`` -> ``QGuiApplication``), which is
    the only synthetic path that models what a real mouse does: the first
    press opens the popup, and from then on Qt routes the gesture's later
    events to the popup, never to the combo. Qt >= 6.8 forwards the second
    press to the popup as a plain press and never synthesises a double-click
    at all; Qt <= 6.7 delivers a ``MouseButtonDblClick`` to the popup
    container. Neither ever reaches ``ComboBox.mouseDoubleClickEvent`` — and
    ``QTest.mouseDClick(viewport)`` (what the first cut of this test did)
    injects a bare double-click into the list, a path no real mouse can take
    because the first click on a row commits it and closes the popup.
    """

    def _shown_combo(self, rename_on_double_click=True):
        from qtpy import QtWidgets
        from qtpy.QtTest import QTest
        from uitk.widgets.comboBox import ComboBox

        host = self.track_widget(QtWidgets.QWidget())
        host.resize(300, 200)
        combo = ComboBox(host)
        combo.rename_on_double_click = rename_on_double_click
        combo.addItems(["a", "b", "c"])
        combo.move(10, 10)
        combo.resize(120, 24)
        host.show()
        QTest.qWaitForWindowExposed(host)
        # Active, not merely exposed: activation is asynchronous on a real
        # desktop, and focus bookkeeping differs for an inactive window —
        # start every gesture from the same state.
        host.activateWindow()
        QTest.qWaitForWindowActive(host)
        combo.setCurrentIndex(1)
        # A fresh synthetic clock for this gesture: the gestures pass delay=1,
        # so a first press came 1 ms after the previous test's last press at
        # the same screen spot and Qt read it as a double-click (a rename,
        # not the popup). A default-delay click on the host's empty corner
        # steps QTest's clock past the double-click interval.
        QTest.mouseClick(
            host.windowHandle(),
            QtCore.Qt.LeftButton,
            QtCore.Qt.NoModifier,
            QtCore.QPoint(290, 190),
        )
        return combo

    @staticmethod
    def _body_click(combo, delay=1):
        """One press+release on the combo body, at the window level.

        *delay* is passed explicitly: with the default ``-1`` QTest bumps its
        synthetic clock past the double-click interval after every release,
        precisely so consecutive clicks are NOT read as a double-click.
        """
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        window = combo.window().windowHandle()
        pos = combo.mapTo(combo.window(), combo.rect().center())
        QTest.mousePress(window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, delay)
        QTest.mouseRelease(
            window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, delay
        )

    def _double_click_body(self, combo):
        self._body_click(combo)
        self._body_click(combo)
        QtWait.pump()

    def test_first_press_opens_the_popup(self):
        """Pins the premise: press 1 of the gesture opens the popup, so the
        second click can only ever reach the popup, never the combo."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        combo = self._shown_combo()
        window = combo.window().windowHandle()
        pos = combo.mapTo(combo.window(), combo.rect().center())
        QTest.mousePress(window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, 1)
        self.assertTrue(combo.view().isVisible())
        QTest.mouseRelease(window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, 1)
        self.assertTrue(combo.view().isVisible(), "release must not close it")
        combo.hidePopup()

    def test_popup_opens_instantly_even_with_combo_animation_enabled(self):
        """A Windows desktop's ``UI_AnimateCombo`` rolls a QComboBox popup in
        over ~150 ms during which it is NOT a shown popup (no grab, no
        ``activePopupWidget``) — a fast second click would fall through to
        the combo and the popup would then open on top of the edit. The uitk
        combo suppresses the roll for its own ``showPopup`` and leaves the
        app setting exactly as it found it."""
        from qtpy import QtCore, QtWidgets
        from qtpy.QtTest import QTest

        app = QtWidgets.QApplication.instance()
        general_was = app.isEffectEnabled(QtCore.Qt.UI_General)
        combo_was = app.isEffectEnabled(QtCore.Qt.UI_AnimateCombo)
        app.setEffectEnabled(QtCore.Qt.UI_General, True)
        app.setEffectEnabled(QtCore.Qt.UI_AnimateCombo, True)
        try:
            self.assertTrue(app.isEffectEnabled(QtCore.Qt.UI_AnimateCombo))
            combo = self._shown_combo()
            window = combo.window().windowHandle()
            pos = combo.mapTo(combo.window(), combo.rect().center())
            QTest.mousePress(window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, 1)
            self.assertTrue(
                combo.view().isVisible(), "popup must be shown synchronously"
            )
            self.assertIsNotNone(QtWidgets.QApplication.activePopupWidget())
            QTest.mouseRelease(
                window, QtCore.Qt.LeftButton, QtCore.Qt.NoModifier, pos, 1
            )
            self.assertTrue(
                app.isEffectEnabled(QtCore.Qt.UI_AnimateCombo),
                "the host app's effect setting must be restored",
            )
            combo.hidePopup()
        finally:
            app.setEffectEnabled(QtCore.Qt.UI_AnimateCombo, combo_was)
            app.setEffectEnabled(QtCore.Qt.UI_General, general_was)

    def test_double_click_on_the_body_enters_edit_mode(self):
        combo = self._shown_combo()
        self._double_click_body(combo)
        QtWait.until(
            combo.isEditable,
            "double-clicking the combo body never entered edit mode",
        )
        self.assertEqual(combo.lineEdit().text(), "b")
        self.assertEqual(
            combo.lineEdit().selectedText(), "b", "text pre-selected to retype"
        )
        self.assertFalse(combo.view().isVisible(), "the popup must be gone")

    def test_double_click_while_the_popup_is_open_enters_edit_mode(self):
        """Popup already open (a prior click): press 1 closes it and the
        double-click then lands on the combo itself."""
        combo = self._shown_combo()
        combo.showPopup()
        QtWait.until(lambda: combo.view().isVisible(), "popup never showed")
        self._double_click_body(combo)
        QtWait.until(combo.isEditable, "double-click over an open popup never renamed")
        self.assertFalse(combo.view().isVisible())

    def test_the_typed_name_commits_on_enter(self):
        """The whole gesture, keystrokes included — double-click, type, Enter."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        combo = self._shown_combo()
        self._double_click_body(combo)
        QtWait.until(combo.isEditable, "never entered edit mode")
        renamed = []
        combo.on_editing_finished.connect(renamed.append)

        line_edit = combo.lineEdit()
        QTest.keyClicks(line_edit, "b_renamed")  # replaces the pre-selected text
        QTest.keyClick(combo, QtCore.Qt.Key_Return)
        QtWait.pump()

        self.assertEqual(renamed, ["b_renamed"])
        self.assertEqual(combo.itemText(1), "b_renamed")
        self.assertFalse(combo.isEditable(), "Enter must leave edit mode")

    def test_two_slow_clicks_are_open_then_close_not_a_rename(self):
        """Outside the double-click interval the second click is the ordinary
        click-the-body-to-dismiss, and must not start a rename."""
        from qtpy import QtGui

        combo = self._shown_combo()
        interval = QtGui.QGuiApplication.styleHints().mouseDoubleClickInterval()
        self._body_click(combo, delay=1)
        self.assertTrue(combo.view().isVisible())
        self._body_click(combo, delay=interval + 50)
        QtWait.pump()
        self.assertFalse(combo.view().isVisible())
        self.assertFalse(combo.isEditable())

    def test_click_then_pick_a_row_is_a_plain_selection(self):
        """A fast click on a popup ROW after opening is a selection — the
        rename gesture is the body only."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        combo = self._shown_combo()
        self._body_click(combo)
        view = combo.view()
        rect = view.visualRect(combo.model().index(2, 0))
        QTest.mouseClick(view.viewport(), QtCore.Qt.LeftButton, pos=rect.center())
        QtWait.pump()
        self.assertEqual(combo.currentIndex(), 2)
        self.assertFalse(combo.isEditable())

    def test_opt_out_combo_never_enters_edit_mode(self):
        combo = self._shown_combo(rename_on_double_click=False)
        self._double_click_body(combo)
        QtWait.pump()
        self.assertFalse(combo.isEditable())

    def test_no_current_item_means_nothing_to_rename(self):
        combo = self._shown_combo()
        combo.setCurrentIndex(-1)
        self._double_click_body(combo)
        QtWait.pump()
        self.assertFalse(combo.isEditable())

    def test_replayed_second_click_does_not_disturb_the_edit(self):
        """Qt may re-post ("replay") the press that closed the popup to what
        is beneath once the popup is gone — the second click of the gesture,
        again, now landing on the fresh line edit, where a press drops the
        pre-selected text (seen as typed text APPENDING to the old name).
        Qt's own guard against it (``WA_NoMouseReplay``) has been seen not
        to hold — on Windows, with another GUI process active on the same
        desktop — so the combo recognizes the replay itself: same timestamp
        as the click it already acted on. A later, genuine press must still
        behave as a press."""
        from qtpy import QtCore, QtGui, QtWidgets

        combo = self._shown_combo()
        popup_presses = []

        class PopupPressSpy(QtCore.QObject):
            def eventFilter(self, obj, event):
                if event.type() == QtCore.QEvent.MouseButtonPress:
                    popup_presses.append(event.timestamp())
                return False

        spy = PopupPressSpy()
        container = combo.view().window()  # see ComboBox._ensure_popup_filters
        container.installEventFilter(spy)
        try:
            self._double_click_body(combo)
        finally:
            container.removeEventFilter(spy)
        QtWait.until(combo.isEditable, "never entered edit mode")
        self.assertEqual(len(popup_presses), 1, "the 2nd click lands on the popup")
        line_edit = combo.lineEdit()
        self.assertEqual(line_edit.selectedText(), "b")

        def press(timestamp):
            pos = QtCore.QPointF(line_edit.rect().center())
            event = QtGui.QMouseEvent(
                QtCore.QEvent.MouseButtonPress,
                pos,
                QtCore.QPointF(line_edit.mapToGlobal(pos.toPoint())),
                QtCore.Qt.LeftButton,
                QtCore.Qt.LeftButton,
                QtCore.Qt.NoModifier,
            )
            event.setTimestamp(timestamp)
            QtWidgets.QApplication.sendEvent(line_edit, event)

        press(popup_presses[0])  # the replay: same timestamp -> dropped
        self.assertEqual(line_edit.selectedText(), "b", "replay must not deselect")
        self.assertTrue(combo.isEditable())
        press(popup_presses[0] + 1000)  # a real later press -> ordinary press
        self.assertEqual(line_edit.selectedText(), "", "a genuine press deselects")


class ItemClickCommitsWithinBlockWindow(QtBaseTestCase):
    """A click on a popup row commits even within QComboBox's
    ``blockMouseReleaseTimer`` window (~``doubleClickInterval`` after open).

    Bug (live, option-box combo opened during a marking-menu gesture): the user
    clicks a row fast — within the window where ``QComboBoxPrivateContainer``
    blocks the *selecting* release so the opening click doesn't auto-pick a row.
    The first item click was silently dropped (press registered + row
    highlighted, but no commit; the popup just sat open). Reproduced headlessly:
    open via a real click, then click a row immediately -> ``currentIndex``
    unchanged. ``_PopupItemClickCommitter`` commits a deliberate press+release on
    a valid row, bypassing the timer, while the opening click and drag-select
    still fall through to Qt.
    """

    def _shown_combo(self):
        from qtpy import QtWidgets
        from qtpy.QtTest import QTest
        from uitk.widgets.comboBox import ComboBox

        host = self.track_widget(QtWidgets.QWidget())
        host.resize(300, 200)
        combo = ComboBox(host)
        combo.addItems(["a", "b", "c"])
        combo.move(10, 10)
        combo.resize(120, 24)
        host.show()
        QTest.qWaitForWindowExposed(host)
        combo.setCurrentIndex(0)
        return combo

    def _open(self, combo):
        """Click the combo open and WAIT for its popup — never skip on absence.

        A popup that never appears is the bug these tests exist to catch, so
        the wait is bounded and fails; it must not degrade into a skip that
        reads identically to a busy machine.
        """
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        QTest.mouseClick(combo, QtCore.Qt.LeftButton)
        QtWait.until(
            lambda: combo.view().isVisible(),
            "clicking the combo never displayed its popup",
        )
        return combo

    def _click_row(self, combo, row):
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        view = combo.view()
        rect = view.visualRect(combo.model().index(row, 0))
        QTest.mouseClick(view.viewport(), QtCore.Qt.LeftButton, pos=rect.center())
        QtWait.pump()

    def test_immediate_item_click_commits(self):
        combo = self._open(self._shown_combo())
        fired = []
        combo.activated.connect(fired.append)
        self._click_row(combo, 2)  # no wait -> inside the block-timer window
        self.assertEqual(combo.currentIndex(), 2, "a fast item click must still commit")
        self.assertEqual(fired, [2], "activated must fire on the bypassed selection")

    def test_opening_click_does_not_autoselect(self):
        """The fix must NOT turn the popup-opening click into a selection — only
        a press AND release that both land on the list commit."""
        combo = self._open(self._shown_combo())
        self.assertEqual(combo.currentIndex(), 0, "opening click must not select")
        self.assertTrue(combo.view().isVisible(), "popup must stay open")

    def test_popup_show_disarms_stale_press(self):
        """A press left armed by a prior popup session (press then drag-off/Esc,
        no release on the list) must be cleared when the popup re-opens, so the
        next *opening* click — whose release lands on the row under the cursor —
        isn't mistaken for a selection."""
        from qtpy import QtCore
        from uitk.widgets.comboBox import ComboBox, _PopupItemClickCommitter

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b", "c"])
        committer = _PopupItemClickCommitter(combo)
        committer._armed = True
        committer.eventFilter(None, QtCore.QEvent(QtCore.QEvent.Show))
        self.assertFalse(committer._armed, "popup Show must disarm a stale press")


class CurrentTextPrefixSuffix(QtBaseTestCase):
    """``current_text_prefix`` / ``current_text_suffix`` adorn the *painted*
    current selection only — never ``itemText`` / item data or the dropdown
    popup. Lets a label like ``"Target UI:  "`` ride on the current item in
    place of a separate ``QLabel`` while the popup and stored values stay clean.
    """

    def test_prefix_and_suffix_compose_display_only(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("polygons")
        combo.setCurrentIndex(0)
        combo.current_text_prefix = "Target UI:  "
        combo.current_text_suffix = " *"

        # The painted (display-only) text carries both adornments...
        self.assertEqual(
            combo.format_current_display_text(combo.itemText(0)),
            "Target UI:  polygons *",
        )
        # ...while the model value the editor reads stays untouched, so
        # currentText()-driven lookups (populate / load / save) are unaffected.
        self.assertEqual(combo.itemText(0), "polygons")
        self.assertEqual(combo.currentText(), "polygons")

    def test_prefix_does_not_touch_item_text_or_data(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("Polygons", "polygons")  # display text, item data
        combo.setCurrentIndex(0)
        combo.current_text_prefix = "Target UI:  "

        self.assertEqual(combo.itemText(0), "Polygons")
        self.assertEqual(combo.itemData(0), "polygons")

    def test_the_affixes_widen_the_combo(self):
        """Qt measured the items alone: the Shot Manifest's "Edits:  " prefix
        was painted past the box and its item cut ("Keep All Ec"). Fixed:
        2026-11-25 -- the size hints add the affixes' text."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("Keep All Edits")
        bare, bare_min = combo.sizeHint().width(), combo.minimumSizeHint().width()
        combo.current_text_prefix = "Edits:  "
        combo.current_text_suffix = " *"
        extra = combo.fontMetrics().horizontalAdvance("Edits:   *")
        self.assertEqual(combo.sizeHint().width(), bare + extra)
        self.assertEqual(combo.minimumSizeHint().width(), bare_min + extra)

    def test_no_adornments_returns_text_unchanged(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        self.assertEqual(combo.format_current_display_text("polygons"), "polygons")

    def test_setter_is_idempotent_and_normalizes_none(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.current_text_prefix = None  # normalizes to ""
        self.assertEqual(combo.current_text_prefix, "")
        combo.current_text_prefix = "Target UI:  "
        self.assertEqual(combo.current_text_prefix, "Target UI:  ")

    def test_base_aligned_combobox_has_no_adornments(self):
        """``format_current_display_text`` lives on the base so the base's
        ``paintEvent`` can call it for either class; a bare ``AlignedComboBox``
        (no prefix/suffix attrs) must return the text unchanged via getattr."""
        from uitk.widgets.comboBox import AlignedComboBox

        combo = self.track_widget(AlignedComboBox())
        self.assertEqual(combo.format_current_display_text("x"), "x")

    def test_base_aligned_combobox_paints(self):
        """The same bare-``AlignedComboBox`` contract, all the way through a paint.

        The label paint (``AlignedComboBox.paintEvent``) reads ``has_header``
        off the combo it paints, but only ``ComboBox.__init__`` ever set it -- so
        painting a bare base instance raised AttributeError. Rendering is the
        only way to catch it: constructing one is fine, it dies on first draw.
        """
        from qtpy import QtGui
        from uitk.widgets.comboBox import AlignedComboBox

        combo = self.track_widget(AlignedComboBox())
        combo.addItem("x")
        combo.resize(120, 24)
        combo.render(QtGui.QPixmap(combo.size()))  # must not raise

    @staticmethod
    def _painted(combo):
        """The combo as it paints: the only honest test of an adornment."""
        from qtpy import QtGui

        pixmap = QtGui.QPixmap(combo.size())
        pixmap.fill(QtCore.Qt.black)
        combo.render(pixmap)
        return pixmap.toImage()

    def _assert_adornments_paint(self, stylesheet):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        if stylesheet:
            combo.setStyleSheet(stylesheet)
        combo.addItem("quest")
        combo.setCurrentIndex(0)
        combo.resize(200, 22)
        bare = self._painted(combo)

        combo.current_text_suffix = "  ****"
        self.assertNotEqual(self._painted(combo), bare, "suffix never painted")
        combo.current_text_suffix = ""
        self.assertEqual(self._painted(combo), bare, "suffix outlived its reset")

        combo.current_text_prefix = "Preset:  "
        self.assertNotEqual(self._painted(combo), bare, "prefix never painted")

    def test_adornments_reach_the_pixels_under_a_stylesheet(self):
        """REGRESSION (2026-09-22): the adornments were composed and never drawn.

        The style wrote them to ``opt.text`` -- a field a combo's label does not
        read (it paints ``currentText``) -- and once a stylesheet styles the
        box, Qt paints that label without consulting the proxy style at all.
        Seen live on the Lightmap Baker's preset combo: ``is_modified()`` True,
        ``current_text_suffix == " *"``, and the box still read a bare "quest".
        Every string-level test above passed the whole time.
        """
        self._assert_adornments_paint(
            "QComboBox { border: 1px solid #555555; padding: 1px 4px; }"
        )

    def test_adornments_reach_the_pixels_without_a_stylesheet(self):
        """The same contract through the proxy style's own label path."""
        self._assert_adornments_paint(None)


class OpenBoxDistinctFromView(QtBaseTestCase):
    """While the popup is open, the closed-box background (``QComboBox:on``)
    must differ from the popup view background (``QComboBox QAbstractItemView``).

    Both previously resolved to ``{WIDGET_BACKGROUND}``, so the box and the open
    dropdown shared one color and read as a single block. ``:on`` now reuses the
    hover background to stay visually distinct. Asserts the resolved colors —
    not which token is used — so the contract survives a token rename.
    """

    def setUp(self):
        super().setUp()
        from uitk.themes.style_sheet import StyleSheet

        StyleSheet.reset_overrides()

    def tearDown(self):
        from uitk.themes.style_sheet import StyleSheet

        StyleSheet.reset_overrides()
        super().tearDown()

    @staticmethod
    def _background(qss, selector):
        block = re.search(re.escape(selector) + r"\s*\{[^}]*\}", qss)
        assert block, f"selector {selector!r} not found in stylesheet"
        bg = re.search(r"background-color:\s*([^;]+);", block.group(0))
        assert bg, f"no background-color in {selector!r} block"
        return bg.group(1).strip()

    def test_open_box_background_differs_from_view(self):
        from uitk.widgets.comboBox import ComboBox
        from uitk.themes.style_sheet import StyleSheet

        for theme in ("light", "dark"):
            combo = self.track_widget(ComboBox())
            StyleSheet().set(combo, theme=theme)
            qss = combo.styleSheet()
            on_bg = self._background(qss, "QComboBox:on")
            view_bg = self._background(qss, "QComboBox QAbstractItemView")
            self.assertNotEqual(
                on_bg,
                view_bg,
                f"[{theme}] open combobox must not share the view background "
                f"(both resolved to {on_bg})",
            )


class SetAsCurrentByText(QtBaseTestCase):
    """``setAsCurrent(text)`` must select by the item's DISPLAY TEXT even when the item
    carries non-string DATA.

    Regression: ``self.items`` yields each item's *data* when present, so for a
    ``add({name: obj})`` combo (e.g. tentacle's Blender materials list, where the data
    is the material object) a name string was never found and ``setAsCurrent`` silently
    fell back to index 0 — the "press Get and the combobox shows the wrong material" bug.
    The string branch now falls back to matching ``itemText``/``richText``.
    """

    class _Obj:
        def __init__(self, name):
            self.name = name

    def _data_combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        self._objs = {n: self._Obj(n) for n in ("Alpha", "Beta", "Gamma")}
        combo.add(self._objs, clear=True)  # text=name, data=object
        return combo

    def test_setAsCurrent_by_name_on_object_data_combo(self):
        combo = self._data_combo()
        combo.setCurrentIndex(0)
        combo.setAsCurrent("Beta")
        self.assertEqual(combo.currentText(), "Beta")
        self.assertIs(combo.currentData(), self._objs["Beta"])

    def test_setAsCurrent_by_data_value_still_matches(self):
        # A string that IS the item data (string-data / no-data combos) keeps working.
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add(
            ["weighted", "instance", "linked"], clear=True
        )  # data falsy -> items == texts
        combo.setAsCurrent("instance")
        self.assertEqual(combo.currentText(), "instance")

    def test_setAsCurrent_by_index(self):
        combo = self._data_combo()
        combo.setAsCurrent(2)
        self.assertEqual(combo.currentText(), "Gamma")

    def test_setAsCurrent_not_found_falls_back(self):
        combo = self._data_combo()
        combo.setCurrentIndex(1)
        combo.setAsCurrent("Missing", fallback_index=0)
        self.assertEqual(combo.currentIndex(), 0)

    def test_setAsCurrent_strict_raises_when_absent(self):
        combo = self._data_combo()
        with self.assertRaises(ValueError):
            combo.setAsCurrent("Missing", strict=True)


class EditCommitPersistsTypedText(QtBaseTestCase):
    """Finishing an inline edit (Enter) must commit the typed text into the
    CURRENT item.

    Regression: ``setEditable(False)`` handed the typed text to the fixed
    ``setCurrentText`` override, which re-selects by text and therefore no-ops
    when no item matches the NEW text — so the rename a user typed never
    reached the item and the combo kept displaying the old name (tentacle's
    "material rename doesn't update the combobox" bug). Item DATA must stay
    untouched (it's the caller's to update via ``on_editing_finished``), and a
    signal-less exit (focus-out) is a cancel, not a commit.
    """

    def _editing_combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        self.data = object()
        combo.addItem("mat_old", self.data)
        combo.addItem("other", "other_data")
        combo.setCurrentIndex(0)
        combo.setEditable(True)
        combo.lineEdit().setText("mat_new")
        return combo

    def test_commit_updates_current_item_text(self):
        combo = self._editing_combo()
        combo.setEditable(False)

        self.assertEqual(combo.itemText(0), "mat_new")
        self.assertEqual(combo.currentIndex(), 0, "commit must not move selection")
        self.assertEqual(combo.currentText(), "mat_new")

    def test_commit_preserves_item_data(self):
        combo = self._editing_combo()
        combo.setEditable(False)

        self.assertIs(
            combo.itemData(0),
            self.data,
            "the edit renames the display text only; data is the caller's",
        )

    def test_commit_emits_on_editing_finished_with_typed_text(self):
        combo = self._editing_combo()
        fired = []
        combo.on_editing_finished.connect(fired.append)
        combo.setEditable(False)

        self.assertEqual(fired, ["mat_new"])

    def _record_enter(self, combo):
        """Press a real Enter in *combo*'s line edit; return what it emitted."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        seen = []
        combo.activated[int].connect(lambda i: seen.append(("activated", i)))
        combo.on_editing_finished.connect(lambda t: seen.append(("finished", t)))
        QTest.keyClick(combo.lineEdit(), QtCore.Qt.Key_Return)
        return seen

    def test_a_real_enter_in_a_rename_session_commits_and_picks_nothing(self):
        """REGRESSION (2026-11-27, demo recording): a real Enter reached Qt's
        own line-edit handling first, which appended the typed text as a NEW
        item, made it current and emitted ``activated`` -- a pick nobody made,
        ahead of the commit (a preset combo loaded the unsaved name and warned
        "Preset not found"). In a rename session (``commit_on_enter``) Enter is
        the commit, and only the commit."""
        from qtpy import QtCore
        from qtpy.QtTest import QTest
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("mat_old", object())
        combo.addItem("other", "other_data")
        combo.setCurrentIndex(0)
        combo.setEditable(True, commit_on_enter=True)
        combo.lineEdit().setText("mat_new")
        seen = []
        combo.activated[int].connect(lambda i: seen.append(("activated", i)))
        combo.currentIndexChanged.connect(lambda i: seen.append(("index", i)))
        combo.on_editing_finished.connect(lambda t: seen.append(("finished", t)))
        QTest.keyClick(combo.lineEdit(), QtCore.Qt.Key_Return)

        self.assertEqual(seen, [("finished", "mat_new")])
        self.assertEqual(combo.count(), 2, "no item appended")
        self.assertEqual(combo.itemText(0), "mat_new")
        self.assertEqual(combo.currentIndex(), 0)
        self.assertFalse(combo.isEditable())

    def test_a_plain_editable_combo_keeps_qts_enter(self):
        """Without the opt-in, Enter is Qt's (review 2026-11-27): the typed
        text is appended and picked, as a combo made editable through Qt's
        ``editable`` property (a ``.ui`` loader) behaves too."""
        from uitk.widgets.comboBox import ComboBox

        for route in ("setEditable", "property"):
            with self.subTest(route=route):
                combo = self.track_widget(ComboBox())
                combo.addItems(["a", "b", "c"])
                combo.setCurrentIndex(0)
                if route == "property":
                    combo.setProperty("editable", True)
                else:
                    combo.setEditable(True)
                combo.lineEdit().setText("xyz")
                seen = self._record_enter(combo)
                self.assertEqual(seen[0], ("activated", 3), seen)
                self.assertEqual(
                    [combo.itemText(i) for i in range(combo.count())],
                    ["a", "b", "c", "xyz"],
                )

    def test_a_rename_session_keeps_its_text_through_the_keys_that_step(self):
        """Up, Down, PageUp, PageDown and the wheel step a combo's item -- in
        a rename session that replaced the typed name with the next item's and
        emitted ``activated`` (review 2026-11-27, measured): a preset combo
        loaded that preset and dropped the Save. A session's text is edited,
        never stepped; the wheel goes to the parent, as over a line edit."""
        from qtpy import QtCore, QtGui, QtWidgets
        from qtpy.QtTest import QTest
        from uitk.widgets.comboBox import ComboBox

        def session():
            combo = self.track_widget(ComboBox())
            combo.addItems(["a", "b", "c"])
            combo.setCurrentIndex(0)
            combo.setEditable(True, commit_on_enter=True)
            combo.lineEdit().setText("typed")
            seen = []
            combo.activated[int].connect(seen.append)
            return combo, seen

        for key in ("Key_Down", "Key_Up", "Key_PageDown", "Key_PageUp"):
            with self.subTest(key=key):
                combo, seen = session()
                QTest.keyClick(combo.lineEdit(), getattr(QtCore.Qt, key))
                self.assertEqual((seen, combo.lineEdit().text()), ([], "typed"))
                self.assertEqual(combo.currentIndex(), 0)
        combo, seen = session()
        center = QtCore.QPointF(combo.rect().center())
        wheel = QtGui.QWheelEvent(
            center,
            QtCore.QPointF(combo.mapToGlobal(combo.rect().center())),
            QtCore.QPoint(0, 0),
            QtCore.QPoint(0, -120),
            QtCore.Qt.NoButton,
            QtCore.Qt.NoModifier,
            QtCore.Qt.NoScrollPhase,
            False,
        )
        QtWidgets.QApplication.sendEvent(combo, wheel)
        self.assertEqual((seen, combo.lineEdit().text()), ([], "typed"))
        self.assertFalse(wheel.isAccepted(), "the wheel goes on to the parent")

    def test_begin_rename_is_a_rename_session(self):
        """The double-click rename's Enter commits into the current item."""
        from qtpy import QtWidgets
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b"])
        combo.setCurrentIndex(0)
        combo.begin_rename()
        QtWidgets.QApplication.processEvents()
        combo.lineEdit().setText("renamed")
        self.assertEqual(self._record_enter(combo), [("finished", "renamed")])
        self.assertEqual([combo.itemText(i) for i in range(2)], ["renamed", "b"])

    def test_signal_less_exit_cancels_instead_of_committing(self):
        """``emit_signal=False`` is the focus-out / programmatic exit path —
        the typed text is discarded and the item keeps its name."""
        combo = self._editing_combo()
        combo.setEditable(False, emit_signal=False)

        self.assertEqual(combo.itemText(0), "mat_old")
        self.assertEqual(combo.currentIndex(), 0)

    def test_commit_with_unchanged_text_is_a_noop_rename(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("alpha", 1)
        combo.setCurrentIndex(0)
        combo.setEditable(True)  # line edit seeded with "alpha"
        combo.setEditable(False)

        self.assertEqual(combo.itemText(0), "alpha")
        self.assertEqual(combo.itemData(0), 1)

    def test_empty_text_is_emitted_but_never_committed(self):
        """Clearing the line edit and pressing Enter is a canceled rename:
        the signal still fires (callers use it to react/veto) but a blank
        item row is never valid, so the item keeps its name."""
        combo = self._editing_combo()
        combo.lineEdit().setText("")
        fired = []
        combo.on_editing_finished.connect(fired.append)
        combo.setEditable(False)

        self.assertEqual(fired, [""])
        self.assertEqual(combo.itemText(0), "mat_old")

    def test_handler_reentering_setEditable_false_does_not_reemit(self):
        """A handler that calls ``setEditable(False)`` from inside the
        ``on_editing_finished`` emission (mayatk/blendertk shader_templates'
        'name unchanged' branch does exactly this) must not re-emit — there is
        no editing session left to finish. Previously this recursed until
        RecursionError, crashing the host DCC on an unchanged-name commit."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("alpha")
        combo.setCurrentIndex(0)
        combo.setEditable(True)

        calls = []

        def handler(text):
            calls.append(text)
            if len(calls) > 5:  # cap: report a failure, don't blow the stack
                return
            combo.setEditable(False)

        combo.on_editing_finished.connect(handler)
        combo.setEditable(False)

        self.assertEqual(calls, ["alpha"], "nested exit must not re-emit")

    def test_setEditable_false_on_non_editable_combo_does_not_emit(self):
        """No editing session -> nothing finished. uic-generated setupUi calls
        setEditable(False) on construction; that must not fire the signal."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("alpha")
        fired = []
        combo.on_editing_finished.connect(fired.append)
        combo.setEditable(False)

        self.assertEqual(fired, [])


class PrefixOnlyFormatsWhatTheCallerOmitted(QtBaseTestCase):
    """``add(..., prefix=)`` may correct data/labels it INVENTED, never supplied ones.

    Two corrections ride on ``prefix``: the raw token is title-cased for display,
    and it is stored as the item's data. Both exist for the convenience form
    ``add(["ease_in", ...], prefix=...)``, where the caller gave labels only.
    Keyed off ``data is None`` they also fired on explicit ``(label, None)``
    pairs -- so a deliberate "no choice" row came back from ``currentData()`` as
    its own label, and a caller testing for None acted on a fake selection.
    """

    def test_an_explicit_none_survives_the_prefix_form(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add(
            [("Keep Current Type", None), ("Stingray PBS", "StingrayPBS")],
            prefix="Shader:",
        )
        self.assertIsNone(combo.itemData(0), "explicit None was rewritten to the label")
        self.assertEqual(combo.itemData(1), "StingrayPBS")

    def test_a_supplied_label_is_not_title_cased(self):
        """The caller already chose the display text; ``.title()`` only mangles it."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add([("Stingray PBS", 1), ("q95", 2), ("R (inv)", 3)], prefix="Fmt:")
        shown = [combo.itemText(i).split("\t")[-1] for i in range(combo.count())]
        self.assertEqual(shown, ["Stingray PBS", "q95", "R (inv)"])

    def test_the_convenience_form_still_formats_and_stores_the_token(self):
        """The behavior the substitution exists for must be untouched."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add(["ease_in", "ease_out"], prefix="Interpolation:")
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())],
            ["Interpolation:\tEase In", "Interpolation:\tEase Out"],
        )
        self.assertEqual(
            [combo.itemData(i) for i in range(combo.count())], ["ease_in", "ease_out"]
        )

    def test_a_plain_list_without_prefix_still_stores_no_data(self):
        """label-as-data belongs to the prefix form alone -- widening it would
        change ``currentData()`` for every plain ``add([...])`` caller."""
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.add(["alpha", "beta"])
        self.assertEqual(
            [combo.itemData(i) for i in range(combo.count())], [None, None]
        )


class PopupOverflowArrows(QtBaseTestCase):
    """The popup view carries the shared ``OverflowIndicator``: an arrow at
    the bottom while rows lie below, at the top while rows are scrolled out
    above, neither when the list fits."""

    def _open(self, items=40, visible=10):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems([f"item {i}" for i in range(items)])
        combo.setMaxVisibleItems(visible)
        combo.show()
        combo.showPopup()
        return combo

    def test_the_popup_marks_its_cropped_edges(self):
        from uitk.widgets.overflow_indicator import OverflowIndicator

        combo = self._open()
        try:
            view = combo.view()
            ind = OverflowIndicator.of(view)
            self.assertIsNotNone(ind, "showPopup attaches the shared indicator")
            QtWait.until(
                lambda: ind.shown_edges == ("bottom",),
                "opened at the first row: only the bottom arrow",
            )
            self.assertEqual(ind.geometry(), view.viewport().geometry())
            view.scrollToBottom()
            QtWait.until(
                lambda: ind.shown_edges == ("top",), "at the end: only the top arrow"
            )
        finally:
            combo.hidePopup()

    def test_a_list_that_fits_shows_no_arrow(self):
        from uitk.widgets.overflow_indicator import OverflowIndicator

        combo = self._open(items=5, visible=10)
        try:
            ind = OverflowIndicator.of(combo.view())
            QtWait.pump()
            self.assertEqual(ind.shown_edges, ())
            self.assertFalse(ind.isVisible())
        finally:
            combo.hidePopup()

    def test_one_indicator_across_reopenings(self):
        from uitk.widgets.overflow_indicator import OverflowIndicator

        combo = self._open()
        first = OverflowIndicator.of(combo.view())
        combo.hidePopup()
        self.assertFalse(first.isVisible(), "hidden along with the popup")
        combo.showPopup()
        try:
            self.assertIs(OverflowIndicator.of(combo.view()), first)
            QtWait.until(
                lambda: first.isVisible() and first.shown_edges == ("bottom",),
                "the overlay did not come back with the reopened popup",
            )
        finally:
            combo.hidePopup()


class CellRows(QtBaseTestCase):
    """A row made of cells: joined display text, per-cell values, an inline
    editor with one field per cell that reports only what changed."""

    SPEC = [
        {"key": "name", "label": "Name"},
        {"key": "start", "label": "Start", "kind": "int", "format": "{:.0f}"},
        {"key": "end", "label": "End", "kind": "int", "format": "{:.0f}"},
        {"key": "description", "label": "Description"},
    ]
    FORMAT = "{name}  [{start:.0f}-{end:.0f}]  {description}"

    def _combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.set_cells(self.SPEC, cell_format=self.FORMAT)
        combo.add_cells({"name": "Shot A", "start": 10, "end": 50}, data=7)
        combo.add_cells(
            {"name": "Shot B", "start": 60, "end": 120, "description": "wide"}, 8
        )
        return combo

    def test_display_text_comes_from_the_row_format(self):
        combo = self._combo()
        self.assertEqual(combo.itemText(0), "Shot A  [10-50]")
        self.assertEqual(combo.itemText(1), "Shot B  [60-120]  wide")
        self.assertEqual(combo.itemData(1), 8, "UserRole data untouched")
        self.assertEqual(combo.item_cells(0)["start"], 10)
        self.assertIsNone(combo.item_cells(5))

    def test_the_editor_lines_its_cells_up_with_the_painted_columns(self):
        """Every text cell sharing the surplus blew the FIRST one up to half
        the combo: a two-character name in a field wide enough for a sentence,
        with the next cell a combo-width away from it."""
        combo = self._combo()
        combo.resize(600, 24)
        combo.begin_cell_edit(0)
        QtWait.pump()
        editor = combo._cell_editor
        self.assertIsNotNone(editor, "double-click opens the cell editor")
        try:
            name = editor._fields["name"]
            desc = editor._fields["description"]
            self.assertLess(
                name.maximumWidth(),
                combo.width() // 3,
                "the name column is capped at its content, not the surplus",
            )
            self.assertLessEqual(name.width(), name.maximumWidth())
            self.assertGreater(
                desc.width(),
                name.width(),
                "the last cell is the one that absorbs what is left over",
            )
        finally:
            combo._end_cell_edit()

    def test_an_explicit_stretch_still_wins(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.set_cells(
            [{"key": "a", "label": "A", "stretch": 3}, {"key": "b", "label": "B"}]
        )
        combo.add_cells({"a": "x", "b": "y"})
        combo.resize(400, 24)
        combo.begin_cell_edit(0)
        QtWait.pump()
        editor = combo._cell_editor
        try:
            field = editor._fields["a"]
            self.assertEqual(field.maximumWidth(), 16777215, "left uncapped")
        finally:
            combo._end_cell_edit()

    def test_default_join_without_a_format(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.set_cells(["a", {"key": "n", "kind": "int", "format": "{:03d}"}])
        combo.add_cells({"a": "x", "n": 5})
        self.assertEqual(combo.itemText(0), "x  005")

    def test_set_item_cells_merges_and_refreshes_the_text(self):
        combo = self._combo()
        combo.set_item_cells(0, {"end": 55})
        self.assertEqual(combo.item_cells(0)["end"], 55)
        self.assertEqual(combo.item_cells(0)["name"], "Shot A")
        self.assertEqual(combo.itemText(0), "Shot A  [10-55]")

    def test_the_editor_has_a_field_per_cell(self):
        combo = self._combo()
        combo.show()
        combo.setCurrentIndex(1)
        combo._begin_cell_edit()
        self.assertTrue(combo.cell_editing)
        fields = combo._cell_editor._fields
        self.assertIsInstance(fields["name"], QtWidgets.QLineEdit)
        self.assertIsInstance(fields["start"], QtWidgets.QSpinBox)
        self.assertEqual(fields["start"].value(), 60)
        self.assertEqual(fields["description"].text(), "wide")
        combo._end_cell_edit()
        self.assertFalse(combo.cell_editing)

    def test_the_focus_is_watched_only_while_a_row_is_edited(self):
        """Maya's Qt kept one watch on the application for every edit.
        Added: 2026-12-30"""
        combo = self._combo()
        combo.show()
        for _ in range(2):
            combo._begin_cell_edit()
            combo._end_cell_edit()
        heard = []

        class Editor:  # what a watch still there would ask
            def isAncestorOf(self, new):
                heard.append(new)
                return True

        combo._cell_editor = Editor()
        QtWidgets.QApplication.instance().focusChanged.emit(None, combo)
        combo._cell_editor = None
        self.assertEqual(heard, [])

    def test_commit_reports_only_the_changed_cells(self):
        combo = self._combo()
        combo.show()
        combo.setCurrentIndex(0)
        got = []
        combo.on_cells_edited.connect(lambda i, cells: got.append((i, cells)))
        combo._begin_cell_edit()
        editor = combo._cell_editor
        editor._fields["end"].setValue(70)
        editor._fields["name"].setText("Shot A")  # unchanged
        editor.committed.emit(editor.values())
        self.assertEqual(got, [(0, {"end": 70})])
        self.assertEqual(combo.itemText(0), "Shot A  [10-70]")
        self.assertFalse(combo.cell_editing)

    def test_an_unchanged_commit_is_silent(self):
        combo = self._combo()
        combo.show()
        got = []
        combo.on_cells_edited.connect(lambda i, cells: got.append(cells))
        combo._begin_cell_edit()
        editor = combo._cell_editor
        editor.committed.emit(editor.values())
        self.assertEqual(got, [])

    def test_escape_cancels(self):
        from qtpy import QtGui

        combo = self._combo()
        combo.show()
        combo._begin_cell_edit()
        editor = combo._cell_editor
        editor._fields["end"].setValue(99)
        QtWidgets.QApplication.sendEvent(
            editor._fields["end"],
            QtGui.QKeyEvent(
                QtCore.QEvent.KeyPress, QtCore.Qt.Key_Escape, QtCore.Qt.NoModifier
            ),
        )
        self.assertFalse(combo.cell_editing)
        self.assertEqual(combo.item_cells(0)["end"], 50, "nothing committed")

    def test_begin_rename_routes_cell_rows_to_the_cell_editor(self):
        combo = self._combo()
        combo.show()
        combo.begin_rename()
        QtWait.until(lambda: combo.cell_editing, "cell editor never opened")
        self.assertFalse(combo.isEditable(), "not the single-line rename")
        combo._end_cell_edit()

    def test_columns_are_measured_per_cell(self):
        combo = self._combo()
        columns = combo._measure_cell_columns()
        self.assertEqual(
            [spec["key"] for spec, _w in columns],
            ["name", "start", "end", "description"],
        )
        fm = combo.view().fontMetrics()
        self.assertEqual(columns[0][1], fm.horizontalAdvance("Shot A"))
        self.assertEqual(columns[3][1], fm.horizontalAdvance("Description"))

    def test_a_plain_combo_has_no_cells(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItem("plain")
        self.assertIsNone(combo.item_cells(0))
        self.assertEqual(combo._measure_cell_columns(), [])


class PopupKeepsItsViewValid(QtBaseTestCase):
    """A combo nothing else holds opens its popup, and the view it handed out
    stays valid. On PySide 6.5.3 (Maya 2025), a collected wrapper of the
    view's C++-made container invalidated the live view's: the first
    ``showPopup`` raised "already deleted" from ``view.viewport()``. Red on
    6.5.3 only (6.10 never invalidates it)."""

    def test_a_lone_combo_opens_and_its_view_stays_valid(self):
        import gc

        from qtpy import shiboken
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b"])
        view = combo.view()
        combo.show()
        combo.showPopup()
        combo.hidePopup()
        gc.collect()
        self.assertTrue(shiboken.isValid(view))
        view.viewport()


class TouchedItemsNeverDangle(QtBaseTestCase):
    """A row's item wrapped from Python (``model().item(row)``, how a row is
    disabled or given a font or tooltip) never outlives the row as a wrapper
    over freed memory.

    ``QComboBox.clear`` / ``removeItem`` delete the model's items natively, and
    shiboken never hears of a ``QStandardItem`` made in C++ dying: no QObject,
    no wrapper class. Its wrapper stays registered at the freed address, and a
    C++ object later allocated there comes back to Python as that item. Maya
    2025's PySide 6.5.3 keeps every such wrapper alive itself (the model's
    wrapper holds it), so each refill left more: a posted ``QEvent`` reached an
    event filter as a ``QStandardItem`` and its ``type()`` called through the
    event's vtable (Maya crashed opening the Shot Manifest's view combos, then
    its header menu, 2026-10-13). A reference held across a clear dangles on
    any version.
    """

    def _combo(self):
        from uitk.widgets.comboBox import ComboBox

        combo = self.track_widget(ComboBox())
        combo.addItems(["a", "b", "c", "d"])
        return combo

    def _assert_released(self, item) -> None:
        """*item*'s row is gone: its wrapper is invalidated with it, so reading
        it raises rather than reaching freed memory."""
        from qtpy import shiboken

        self.assertFalse(shiboken.isValid(item))
        with self.assertRaises(RuntimeError):
            item.text()

    @staticmethod
    def _registered_items() -> int:
        import gc

        from qtpy import shiboken
        from qtpy import QtGui

        gc.collect()
        return sum(
            type(w) is QtGui.QStandardItem
            for w in shiboken.Shiboken.getAllValidWrappers()
        )

    def test_an_item_held_across_clear_is_released_with_its_row(self):
        combo = self._combo()
        held = combo.model().item(2)
        combo.clear()
        self.assertEqual(combo.count(), 0)
        self._assert_released(held)

    def test_an_item_held_across_remove_item_is_released_with_its_row(self):
        combo = self._combo()
        held, kept = combo.model().item(1), combo.model().item(2)
        combo.removeItem(1)
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], list("acd"))
        self._assert_released(held)
        self.assertEqual(kept.text(), "c")  # only the removed row's item

    def test_refills_that_touch_their_rows_leave_no_wrapper_behind(self):
        """The Shot Manifest's view combos: refilled on each open, every row's
        enabled state set through its item. Red on PySide 6.5.3 only, where the
        model's wrapper kept each touched item's wrapper."""
        combo = self._combo()
        before = self._registered_items()
        for _ in range(3):
            combo.add(["a", "b", "c", "d"], header="Pick")
            for row in range(combo.count()):
                combo.model().item(row).setEnabled(row != 1)
        self.assertFalse(
            combo.model().flags(combo.model().index(1, 0)) & QtCore.Qt.ItemIsEnabled
        )
        combo.clear()
        self.assertEqual(self._registered_items(), before)


class SizedToItsContentsKeepsTheSizeItIsGiven(QtBaseTestCase):
    """A combo sized to its contents (``AdjustToContents``) fills the room its
    layout or its table cell gives it.

    20 ms after it is shown, and after each change of its items, Qt calls
    ``adjustSize()`` on it (``QComboBoxPrivateContainer::timerEvent``), whoever
    owns its width. A layout gave the width back only on its next
    ``LayoutRequest``, which Maya delivers up to half a second late: Telescope
    Rig, Substance Bridge and Game Shader opened with their combos cut to their
    text. In a table cell nothing gave it back until a column moved.
    Added: 2026-12-24
    """

    class _HoldLayoutRequests(QtCore.QObject):
        """Maya's late ``LayoutRequest``: here it never comes. On the
        application: a widget's layout reads the event before the widget's own
        filters do."""

        def eventFilter(self, obj, event):
            return event.type() == QtCore.QEvent.LayoutRequest

    CLASSES = ("ComboBox", "WidgetComboBox")

    @staticmethod
    def _settle():
        """Let Qt's own 20 ms resize come and go."""
        QTest.qWait(80)

    def _combo(self, name):
        import uitk

        combo = getattr(uitk, name)()
        combo.setSizeAdjustPolicy(QtWidgets.QComboBox.AdjustToContents)
        combo.addItems(["X", "Y"])
        return combo

    def test_a_layout_owns_its_width(self):
        for name in self.CLASSES:
            with self.subTest(name):
                row = self.track_widget(QtWidgets.QWidget())
                box = QtWidgets.QHBoxLayout(row)
                box.setContentsMargins(0, 0, 0, 0)
                combo = self._combo(name)
                box.addWidget(combo)
                row.resize(300, 30)
                row.show()
                hold = self._HoldLayoutRequests()
                app.installEventFilter(hold)
                self.addCleanup(app.removeEventFilter, hold)
                self._settle()
                self.assertLess(combo.sizeHint().width(), 200)
                self.assertEqual(combo.width(), 300, "as shown")
                combo.addItem("a longer item")
                self._settle()
                self.assertEqual(combo.width(), 300, "after its items changed")
                row.resize(260, 30)
                self.assertEqual(combo.width(), 260, "after its panel's resize")

    class _Flow(QtWidgets.QFrame):
        """A widget whose height follows its width, asked for from its
        ``resizeEvent``, in the middle of its layout's pass (a square
        ``ColorSwatch``, a ``DoubleSpinBox``)."""

        def __init__(self):
            super().__init__()
            self._height = 20

        def sizeHint(self):
            return QtCore.QSize(20, self._height)

        minimumSizeHint = sizeHint

        def resizeEvent(self, event):
            height = max(20, 12000 // max(1, self.width()))
            if height != self._height:
                self._height = height
                self.updateGeometry()

    def test_the_widgets_after_it_are_placed_where_their_layout_wants_them(self):
        """A widget above that asks for another height as it is resized makes the
        layout stale in the middle of its pass; the combo then asked for a pass
        inside that one, after which the first went on with the old places, and
        nothing was left to mend them. The first width gives the combo exactly
        its size hint, as Qt's own resize does."""
        for name in self.CLASSES:
            with self.subTest(name):
                page = self.track_widget(QtWidgets.QWidget())
                box = QtWidgets.QVBoxLayout(page)
                box.setContentsMargins(0, 0, 0, 0)
                combo = self._combo(name)
                after = QtWidgets.QPushButton("after")
                for widget in (self._Flow(), combo, after, QtWidgets.QTextEdit()):
                    box.addWidget(widget)
                    widget.setMinimumWidth(1)
                page.resize(300, 400)
                page.show()
                self._settle()
                fits = combo.sizeHint().width()
                self.assertLess(fits, 200)
                for width in (fits, 600, fits, 200, 420, 150, 151, 480):
                    page.resize(width, 400)
                    self._settle()
                    self.assertEqual(combo.width(), width)
                    placed = [w.geometry() for w in (combo, after)]
                    box.invalidate()
                    box.activate()
                    self.assertEqual(
                        placed, [w.geometry() for w in (combo, after)], f"{width} wide"
                    )

    def test_a_pass_of_its_layouts_own_is_left_alone(self):
        """Until the late ``LayoutRequest`` the widgets stand as the pass under
        way placed them, as around any other combo: a second pass inside it
        moved some of them only, which left a gap or put one over the other."""
        page = self.track_widget(QtWidgets.QWidget())
        box = QtWidgets.QVBoxLayout(page)
        combo, after = self._combo("ComboBox"), QtWidgets.QPushButton("after")
        for widget in (self._Flow(), combo, after, QtWidgets.QTextEdit()):
            box.addWidget(widget)
        page.resize(300, 400)
        page.show()
        self._settle()
        hold = self._HoldLayoutRequests()
        app.installEventFilter(hold)
        self.addCleanup(app.removeEventFilter, hold)
        for width in (600, 200):
            page.resize(width, 400)
            gap = after.y() - combo.geometry().bottom() - 1
            self.assertEqual(gap, box.spacing(), f"{width} wide")

    def test_a_table_cell_owns_its_width(self):
        for name in self.CLASSES:
            with self.subTest(name):
                table = self.track_widget(QtWidgets.QTableWidget(3, 2))
                table.setColumnWidth(0, 240)
                combos = [self._combo(name) for _ in range(3)]
                for row, combo in enumerate(combos):
                    table.setCellWidget(row, 0, combo)
                table.resize(500, 300)
                table.show()
                cell = table.visualRect(table.model().index(0, 0)).width()
                self._settle()
                self.assertLess(combos[0].sizeHint().width(), 200)
                self.assertEqual([c.width() for c in combos], [cell] * 3, "as shown")
                combos[1].addItem("a longer item")
                self._settle()
                self.assertEqual([c.width() for c in combos], [cell] * 3, "items")

    def test_on_its_own_it_still_fits_its_contents(self):
        """Placed by hand (a marking-menu page has no layout), Qt sizes it."""
        for name in self.CLASSES:
            with self.subTest(name):
                page = self.track_widget(QtWidgets.QWidget())
                page.resize(400, 100)
                combo = self._combo(name)
                combo.setParent(page)
                combo.setGeometry(10, 10, 300, 21)
                page.show()
                self._settle()
                self.assertEqual(combo.width(), combo.sizeHint().width())
                before = combo.width()
                combo.addItem("a much longer item than the others")
                self._settle()
                self.assertGreater(combo.width(), before)
                self.assertEqual(combo.width(), combo.sizeHint().width())


if __name__ == "__main__":
    unittest.main()
