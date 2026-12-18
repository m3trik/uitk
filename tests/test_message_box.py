# !/usr/bin/python
# coding=utf-8
"""Unit tests for the MessageBox widget.

Covers two regressions:

1. ``setStandardButtons`` used ``str.capitalize()`` to "normalize" the button
   name before the mapping lookup. ``capitalize()`` lowercases every character
   after the first, so multi-word Qt StandardButton names — "RestoreDefaults",
   "YesToAll", "SaveAll", "NoToAll" — became "Restoredefaults" / "Yestoall" /
   ... which are absent from ``buttonMapping`` and silently resolved to
   ``NoButton``. The lookup is now case-insensitive against the real names.

2. ``move_`` ignored a QPoint location (despite the class docstring promising
   QPoint support) and always positioned relative to ``screens()[0]`` (the
   primary monitor). It now honors a passed QPoint and otherwise anchors to the
   screen under the cursor.

Run standalone: python -m tests.test_message_box
"""

import unittest
from unittest.mock import patch

from conftest import QtBaseTestCase, setup_qt_application

# Ensure QApplication exists before importing Qt widgets
app = setup_qt_application()

from qtpy import QtWidgets, QtCore

from uitk.widgets.messageBox import MessageBox


def _has_button(flags, button) -> bool:
    """True if *button* bit is set in the StandardButtons *flags* (binding-safe)."""
    return bool(int(flags) & int(button))


class TestMessageBoxBlur(QtBaseTestCase):
    """The box is a rounded card, and a window blur is a rectangle: it would
    frost past each corner."""

    def test_the_toast_never_blurs_even_when_the_theme_does(self):
        from uitk.themes.style_sheet import StyleSheet

        base = StyleSheet.themes["dark"]["WINDOW_BLUR"]
        self.addCleanup(StyleSheet.themes["dark"].__setitem__, "WINDOW_BLUR", base)
        StyleSheet.themes["dark"]["WINDOW_BLUR"] = "on"
        calls = []
        with patch(
            "uitk.themes.style_sheet.Bootstrap.set_blur",
            side_effect=lambda w, on=True: calls.append((w, on)),
        ):
            box = self.track_widget(MessageBox(theme="dark"))
        self.assertIn((box, False), calls)
        self.assertNotIn((box, True), calls)

    def test_a_restyle_wears_its_one_sheet(self):
        """The shared popup restyles on every message: it keeps one sheet,
        never one more per message."""
        from qtpy import QtCore

        from uitk.themes.style_sheet import StyleSheet

        box = self.track_widget(MessageBox(theme="dark"))
        for _ in range(3):
            box._apply_theme()
        sheets = box.findChildren(StyleSheet, "", QtCore.Qt.FindDirectChildrenOnly)
        self.assertEqual(len(sheets), 1)

    def test_a_fields_feedback_popup_never_blurs_either(self):
        """It registered the theme over the box's own, blur and all."""
        from uitk.themes.style_sheet import StyleSheet
        from uitk.widgets.doubleSpinBox import DoubleSpinBox

        base = StyleSheet.themes["dark"]["WINDOW_BLUR"]
        self.addCleanup(StyleSheet.themes["dark"].__setitem__, "WINDOW_BLUR", base)
        StyleSheet.themes["dark"]["WINDOW_BLUR"] = "on"
        calls = []
        field = self.track_widget(DoubleSpinBox())
        with patch(
            "uitk.themes.style_sheet.Bootstrap.set_blur",
            side_effect=lambda w, on=True: calls.append((w, on)),
        ):
            field.show_feedback("Step: <hl>0.1</hl>")
        box = field._feedback_box
        self.assertIn((box, False), calls)
        self.assertNotIn((box, True), calls)


class TestMessageBoxStandardButtons(QtBaseTestCase):
    """setStandardButtons must resolve multi-word names, case-insensitively."""

    def _make(self):
        # theme=None skips StyleSheet registration — keeps the test light and
        # independent of the theme engine.
        return self.track_widget(MessageBox(theme=None))

    def test_multiword_restore_defaults_resolves(self):
        """'RestoreDefaults' must set the RestoreDefaults bit (was dropped)."""
        w = self._make()
        w.setStandardButtons("RestoreDefaults")
        self.assertTrue(
            _has_button(w.standardButtons(), QtWidgets.QMessageBox.RestoreDefaults)
        )

    def test_multiword_yes_to_all_resolves(self):
        """'YesToAll' must set the YesToAll bit (was dropped by capitalize())."""
        w = self._make()
        w.setStandardButtons("YesToAll")
        self.assertTrue(
            _has_button(w.standardButtons(), QtWidgets.QMessageBox.YesToAll)
        )

    def test_multiword_save_all_resolves(self):
        w = self._make()
        w.setStandardButtons("SaveAll")
        self.assertTrue(_has_button(w.standardButtons(), QtWidgets.QMessageBox.SaveAll))

    def test_single_word_still_resolves(self):
        """A simple name like 'Ok' must still work."""
        w = self._make()
        w.setStandardButtons("Ok")
        self.assertTrue(_has_button(w.standardButtons(), QtWidgets.QMessageBox.Ok))

    def test_lowercase_input_resolves(self):
        """Lookup is case-insensitive: 'restoredefaults' resolves too."""
        w = self._make()
        w.setStandardButtons("restoredefaults")
        self.assertTrue(
            _has_button(w.standardButtons(), QtWidgets.QMessageBox.RestoreDefaults)
        )

    def test_multiple_multiword_buttons_combine(self):
        """Several names OR together into one StandardButtons flag."""
        w = self._make()
        w.setStandardButtons("YesToAll", "NoToAll")
        flags = w.standardButtons()
        self.assertTrue(_has_button(flags, QtWidgets.QMessageBox.YesToAll))
        self.assertTrue(_has_button(flags, QtWidgets.QMessageBox.NoToAll))

    def test_a_name_qt_has_no_button_for_becomes_a_labelled_button(self):
        """A confirmation asking for ("Fix", "Cancel") used to render a
        Cancel-only box -- the unknown name was dropped (live-caught in the
        tentacle scene panel), later with a console warning. Any other name
        is now a button wearing that label, beside the standard ones, so a
        prompt can say what each answer DOES ("Override All").
        Changed: 2026-10-04
        """
        w = self._make()
        w.setStandardButtons("Override All", "Override", "Cancel")
        self.assertTrue(_has_button(w.standardButtons(), QtWidgets.QMessageBox.Cancel))
        labels = [b.text().replace("&", "") for b in w.buttons()]
        self.assertIn("Override All", labels)
        self.assertIn("Override", labels)
        # Re-setting replaces them rather than piling up a second pair.
        w.setStandardButtons("Fix", "Cancel")
        labels = sorted(b.text().replace("&", "") for b in w.buttons())
        self.assertEqual(labels, ["Cancel", "Fix"])

    def test_a_labelled_button_answers_with_its_label(self):
        """``exec_`` answers with the clicked button's name: Qt's own name for
        a standard button, the label for any other. Driven by a click queued
        into the modal loop, so the test never blocks on it."""
        w = self._make()
        w.setStandardButtons("Override All", "Override", "Cancel")
        target = next(b for b in w.buttons() if b.text() == "Override")
        QtCore.QTimer.singleShot(0, target.click)
        self.assertEqual(w.exec_(), "Override")
        cancel = w.button(QtWidgets.QMessageBox.Cancel)
        QtCore.QTimer.singleShot(0, cancel.click)
        self.assertEqual(w.exec_(), "Cancel")

    def test_the_default_button_is_chosen_by_name(self):
        """Enter answers the default -- for a prompt that can override a
        safety check that must be the safe answer, not whichever button Qt
        found first."""
        w = self._make()
        w.setStandardButtons("Override All", "Override", "Cancel")
        w.set_default_button("Cancel")
        self.assertIs(w.defaultButton(), w.button(QtWidgets.QMessageBox.Cancel))
        w.set_default_button("Override")
        self.assertEqual(w.defaultButton().text(), "Override")
        with self.assertRaises(ValueError):
            w.set_default_button("Nope")

    def test_accepts_enum_value(self):
        """A real StandardButton enum still passes through."""
        w = self._make()
        w.setStandardButtons(QtWidgets.QMessageBox.Ok)
        self.assertTrue(_has_button(w.standardButtons(), QtWidgets.QMessageBox.Ok))


class TestMessageBoxNamedButton(QtBaseTestCase):
    """A button is reached by the name it was asked for."""

    def _box(self, *buttons):
        box = self.track_widget(MessageBox())
        box.setStandardButtons(*buttons)
        return box

    def test_by_name_and_by_label(self):
        box = self._box("Free it (locked)", "Cancel")
        self.assertEqual(box.button_named("Free it (locked)").text(), "Free it (locked)")
        self.assertIs(
            box.button_named("cancel"), box.button(QtWidgets.QMessageBox.Cancel)
        )

    def test_a_name_the_box_lacks_is_refused(self):
        with self.assertRaises(ValueError):
            self._box("Cancel").button_named("Yes")

    def test_an_ampersand_in_a_label_is_shown_not_a_key(self):
        box = self._box("Clear & assign", "Cancel")
        button = box.button_named("Clear & assign")
        self.assertEqual(button.text(), "Clear && assign")  # how Qt writes one &
        self.assertTrue(button.shortcut().isEmpty())


class TestMessageBoxMove(QtBaseTestCase):
    """move_ must honor a QPoint and use the relevant (not primary) screen."""

    def _make(self):
        return self.track_widget(MessageBox(theme=None))

    def test_move_honors_qpoint(self):
        """A QPoint location must be applied verbatim (was ignored)."""
        w = self._make()
        target = QtCore.QPoint(321, 654)
        with patch.object(w, "move") as mock_move:
            w.move_(target)
        mock_move.assert_called_once_with(target)

    def test_every_named_location_is_wholly_on_the_screen(self):
        """``bottomRight`` and ``bottomLeft`` placed the box's CENTER at the
        screen's edge, so half of it hung past the screen; each corner now
        keeps one margin from its two edges."""
        from qtpy import QtGui

        w = self._make()
        w.setText("Exported 12 objects to the scene folder.")
        w.show()
        screen = (
            QtWidgets.QApplication.screenAt(QtGui.QCursor.pos())
            or QtWidgets.QApplication.primaryScreen()
        )
        area, margin = screen.availableGeometry(), MessageBox.EDGE_MARGIN
        for location in ("topMiddle", "topLeft", "bottomLeft", "bottomRight", "middle"):
            w.move_(location)
            self.assertTrue(area.contains(w.geometry()), location)
        w.move_("bottomRight")
        self.assertEqual(w.geometry().right(), area.right() - margin)
        self.assertEqual(w.geometry().bottom(), area.bottom() - margin)
        w.move_("topLeft")
        self.assertEqual(w.pos(), area.topLeft() + QtCore.QPoint(margin, margin))
        w.move_("topMiddle")
        self.assertLessEqual(abs(w.geometry().center().x() - area.center().x()), 1)

    def test_move_unrecognized_location_does_not_raise(self):
        """An unknown string falls through to the centered default."""
        w = self._make()
        with patch.object(w, "move") as mock_move:
            w.move_("nonsense")
        mock_move.assert_called_once()
        self.assertIsInstance(mock_move.call_args[0][0], QtCore.QPoint)


# -----------------------------------------------------------------------------
# Main
# -----------------------------------------------------------------------------


class TestMessageBoxPromptFlags(QtBaseTestCase):
    """A buttoned, exec_()d box must be answerable.

    ``__init__`` applied one flag set to both of the widgets this class is:
    the passive toast (must never steal focus) and the interactive prompt
    (useless unless it can take focus). ``exec_()`` makes the box app-modal,
    so the toast flags produced a dialog that HALTED the host DCC while
    refusing every keypress meant to answer it -- and ``autoClose`` skips
    buttoned boxes, so nothing else dismissed it either.

    Asserted through ``as_prompt`` rather than ``exec_`` on purpose: exec_
    enters a modal event loop, and a test that spins one to read a window
    flag hangs the suite exactly the way the bug hangs Blender.
    """

    def test_toast_refuses_focus_by_default(self):
        """The passive path is unchanged -- a toast must not steal focus."""
        box = MessageBox()
        self.assertTrue(
            bool(box.windowFlags() & QtCore.Qt.WindowDoesNotAcceptFocus),
            "a passive toast must keep WindowDoesNotAcceptFocus",
        )
        self.assertEqual(box.windowModality(), QtCore.Qt.NonModal)

    def test_prompt_can_take_focus(self):
        """The regression: an answerable dialog cannot refuse the keyboard."""
        box = MessageBox()
        box.setStandardButtons("Yes", "No")
        box.as_prompt()
        self.assertFalse(
            bool(box.windowFlags() & QtCore.Qt.WindowDoesNotAcceptFocus),
            "an exec_()d prompt blocks the host, so refusing focus makes it "
            "unanswerable -- there is no other way to dismiss it",
        )

    def test_prompt_is_findable_over_the_host(self):
        """Qt.Tool need not appear in the task bar or above the host window."""
        box = MessageBox()
        box.as_prompt()
        # Qt.Tool is a COMPOSITE (Popup|Dialog), so `flags & Qt.Tool` is truthy
        # for any plain QDialog. The window TYPE is the only honest test.
        self.assertNotEqual(
            box.windowFlags() & QtCore.Qt.WindowType_Mask,
            QtCore.Qt.Tool,
            "a modal prompt must be findable -- a Tool window blocking the "
            "session that the user cannot locate is the same hang",
        )

    def test_prompt_modality_matches_what_exec_actually_does(self):
        """exec_() is app-modal; NonModal was a standing contradiction."""
        box = MessageBox()
        box.as_prompt()
        self.assertEqual(box.windowModality(), QtCore.Qt.ApplicationModal)

    def test_prompt_keeps_the_styled_look(self):
        """The fix is scoped to answerability, not appearance.

        Frameless + always-on-top are the styling and neither blocks an
        answer, so they stay -- pinned so a later "make it a real dialog"
        sweep is a deliberate choice rather than a silent restyle.
        """
        box = MessageBox()
        box.as_prompt()
        flags = box.windowFlags()
        self.assertTrue(bool(flags & QtCore.Qt.FramelessWindowHint))
        self.assertTrue(bool(flags & QtCore.Qt.WindowStaysOnTopHint))

    def test_as_prompt_is_idempotent(self):
        """exec_() calls it every time; a re-shown box must not drift."""
        box = MessageBox()
        first = box.as_prompt().windowFlags()
        self.assertEqual(box.as_prompt().windowFlags(), first)

    def test_parented_prompt_is_a_top_level_dialog_not_a_child_widget(self):
        """A hints-only flag set silently demotes a PARENTED box to Qt.Widget.

        Qt derives the window type from the flags; with no type bit and a
        parent it resolves to Qt.Widget, i.e. an embedded child rather than a
        window -- which would be worse than the bug being fixed, since the
        production path (``sb.message_box`` -> ``MessageBox(self.parent())``)
        ALWAYS passes a parent. Asserted parented on purpose: unparented, the
        same flags resolve to Qt.Window and the defect is invisible.
        """
        host = QtWidgets.QWidget()
        box = MessageBox(host)
        box.as_prompt()
        self.assertEqual(
            box.windowFlags() & QtCore.Qt.WindowType_Mask,
            QtCore.Qt.Dialog,
            "a parented prompt must stay a top-level Dialog",
        )
        self.assertTrue(box.isWindow(), "the prompt must be a window")


class TestMessageBoxLinks(QtBaseTestCase):
    """An address in a dialog is a link its label opens -- where to install a
    missing tool, above all, which was text to copy by hand."""

    def test_an_address_in_the_text_opens_in_the_browser(self):
        url = "https://example.test/install"
        box = self.track_widget(MessageBox(theme=None))
        box.setText(f"Install it from {url}.")
        label = box.findChild(QtWidgets.QLabel, "qt_msgbox_label")
        self.assertIn(f'<a href="{url}">{url}</a>.', label.text())
        self.assertTrue(label.openExternalLinks())
        self.assertTrue(label.textInteractionFlags() & QtCore.Qt.LinksAccessibleByMouse)


class TestMessageBoxAutoTimeout(QtBaseTestCase):
    """``timeout="auto"`` keeps a toast up long enough to read its text, and
    never longer than a few seconds -- the full text is in the log anyway."""

    def _make(self, **kwargs):
        return self.track_widget(MessageBox(theme=None, **kwargs))

    def test_longer_text_stays_up_longer(self):
        short = MessageBox.reading_time("Done.")
        longer = MessageBox.reading_time("Exported 12 objects to the scene folder.")
        self.assertLess(short, longer)

    def test_reading_time_is_clamped_to_a_few_seconds(self):
        low, high = MessageBox.AUTO_TIMEOUT_RANGE
        self.assertLessEqual(high, 5.0, "a toast must leave within a few seconds")
        self.assertEqual(MessageBox.reading_time(""), low)
        self.assertEqual(MessageBox.reading_time("word " * 500), high)

    def test_reading_time_counts_the_visible_text_not_the_markup(self):
        self.assertEqual(
            MessageBox.reading_time("<font color='red'><b>Done.</b></font>"),
            MessageBox.reading_time("Done."),
        )

    def test_auto_starts_the_timer_for_the_reading_time(self):
        box = self._make(timeout="auto")
        box.setText("Exported 12 objects to the scene folder.")
        box.show()
        self.assertTrue(box.menu_timer.isActive())
        expected = MessageBox.reading_time(box.text())
        self.assertEqual(box.menu_timer.interval(), round(expected * 1000))

    def test_new_text_on_a_showing_toast_is_timed_afresh(self):
        """``sb.message_box`` reuses one passive box; ``show()`` on a visible
        widget sends no showEvent, so a second message inherited what was left
        of the first one's time."""
        box = self._make(timeout="auto")
        box.setText("Done.")
        box.show()
        box.setText("A much longer message that needs more time to read. " * 2)
        self.assertEqual(
            box.menu_timer.interval(),
            round(MessageBox.reading_time(box.text()) * 1000),
        )

    def test_new_text_on_a_showing_toast_is_placed_afresh(self):
        """The same missing showEvent skipped ``move_``: a longer second
        message grew rightward from where the first was centered."""
        box = self._make(timeout="auto")
        box.setText("Done.")
        box.show()
        box.setText("A much longer message that needs more time to read. " * 2)
        with patch.object(box, "move") as mock_move:
            box.move_(box.location)
        self.assertEqual(box.pos(), mock_move.call_args[0][0])

    def test_a_box_with_buttons_never_closes_itself(self):
        """Buttons that are ALL labeled are no standard button, and the
        auto-close took that for a toast: ``sb.message_box`` times every box
        ``"auto"``, so the WebXR panel's ("Open Page", "Not Now") offer closed
        itself after a few seconds and answered None.
        Fixed: 2026-10-04
        """
        box = self._make(timeout="auto")
        box.setStandardButtons("Open Page", "Not Now")
        box.setText("Open the preview page?")
        box.show()
        self.assertFalse(box.menu_timer.isActive(), "a prompt waits for its answer")
        box.autoClose()  # what the timer would call
        self.assertTrue(box.isVisible())

    def test_a_toast_still_closes_itself(self):
        box = self._make(timeout="auto")
        box.setText("Done.")
        box.show()
        self.assertTrue(box.menu_timer.isActive())
        box.autoClose()
        self.assertFalse(box.isVisible())

    def test_zero_timeout_never_auto_closes(self):
        """0 meant "no timeout" to ``__init__`` but was assigned verbatim by
        ``sb.message_box``, so the timer started at 0 ms and closed the box
        on the next event-loop turn."""
        box = self._make()
        box.timeout = 0
        box.setText("Stays until dismissed.")
        box.show()
        self.assertIsNone(box.timeout)
        self.assertFalse(box.menu_timer.isActive())

    def test_an_unknown_timeout_word_is_rejected(self):
        box = self._make()
        with self.assertRaises(ValueError):
            box.timeout = "soon"


class TestMessageBoxCard(QtBaseTestCase):
    """The box is ONE card: its message and its buttons on one ground. Before,
    the message was a plate and the buttons floated loose beneath it, each
    bigger than the message, with the viewport showing between them."""

    def _shown(self, *buttons, text="Overwrite 12 textures?", **kwargs):
        box = self.track_widget(MessageBox(theme="dark", **kwargs))
        box.setStandardButtons(*buttons)
        box.setText(text)
        if buttons:
            box.as_prompt()
        box.show()
        return box

    @staticmethod
    def _pixel(box, x, y):
        return box.grab().toImage().pixelColor(x, y)

    def test_the_buttons_sit_on_the_messages_ground(self):
        from qtpy import QtGui
        from uitk.themes.style_sheet import StyleSheet

        box = self._shown("Yes", "No")
        ground = StyleSheet._parse_color(StyleSheet.themes["dark"]["MENU_BACKGROUND"])
        yes = box.button(QtWidgets.QMessageBox.Yes)
        beside = yes.mapTo(box, QtCore.QPoint(-4, yes.height() // 2))
        self.assertEqual(
            self._pixel(box, beside.x(), beside.y()).getRgb(),
            QtGui.QColor(*ground[:3]).getRgb(),
        )

    def test_the_switchboards_toast_is_as_solid_as_a_prompt(self):
        """It asked for a 75% ground by default, which read as see-through
        over a viewport."""
        from uitk import Switchboard
        from uitk.themes.style_sheet import StyleSheet

        sb = Switchboard()
        sb.message_box("Saved")
        box = self.track_widget(sb._dialogs.popup)
        ground = StyleSheet._parse_color(StyleSheet.themes["dark"]["MENU_BACKGROUND"])
        pixel = self._pixel(box, 5, box.height() // 2).getRgb()
        self.assertEqual(pixel, (*ground[:3], 255))

    def test_the_corners_are_rounded(self):
        box = self._shown("Ok")
        self.assertEqual(self._pixel(box, 0, 0).alpha(), 0)

    def test_the_cards_shadow_follows_its_corners(self):
        from uitk.themes.style_sheet import StyleSheet

        box = self._shown("Ok")
        radius = StyleSheet.get_variable_px("DIALOG_RADIUS", "dark")
        self.assertGreater(radius, 0)
        _color, size, corner = StyleSheet.window_shadow(box)
        self.assertGreater(size, 0)
        self.assertEqual(corner, radius)

    def test_a_button_is_no_bigger_than_the_message(self):
        """10 px of padding and 6 px of margin made each button 35 px tall
        beside a 23 px line of text."""
        box = self._shown("Yes", "No")
        self.assertLessEqual(box.button(QtWidgets.QMessageBox.Yes).height(), 28)

    def test_the_buttons_stay_in_the_card(self):
        box = self._shown("Yes", "No", "Cancel")
        label = box.findChild(QtWidgets.QLabel, "qt_msgbox_label")
        left = label.mapTo(box, QtCore.QPoint(0, 0)).x()
        last = max(b.mapTo(box, b.rect().topRight()).x() for b in box.buttons())
        self.assertLessEqual(abs((box.width() - 1 - last) - left), 2, "one margin")

    def test_a_row_of_long_labels_is_shown_whole(self):
        """The row may shrink to its buttons' least width, so a short message
        over long labels cropped every one."""
        labels = ("Clear conflicting & assign", "Assign & free the binding")
        box = self._shown(*labels, "Cancel", text="Conflict")
        for label in labels:
            button = box.button_named(label)
            self.assertGreaterEqual(button.width(), button.sizeHint().width(), label)
            self.assertTrue(
                box.rect().contains(
                    QtCore.QRect(button.mapTo(box, QtCore.QPoint()), button.size())
                ),
                label,
            )

    def test_the_button_enter_answers_is_the_filled_one(self):
        box = self._shown("Overwrite All", "Cancel", "Ok")
        box.set_default_button("Cancel")

        def ground(button):
            at = button.mapTo(box, QtCore.QPoint(6, button.height() // 2))
            return self._pixel(box, at.x(), at.y()).getRgb()

        cancel = box.button(QtWidgets.QMessageBox.Cancel)
        ok = box.button(QtWidgets.QMessageBox.Ok)
        self.assertNotEqual(ground(cancel), ground(ok))

    def test_a_standard_button_shows_no_underline_and_keeps_its_key(self):
        box = self._shown("Yes", "No")
        yes = box.button(QtWidgets.QMessageBox.Yes)
        self.assertEqual(yes.text(), "Yes")
        self.assertFalse(yes.shortcut().isEmpty(), "Alt+Y, and Y alone, still answer")

    def test_a_long_message_wraps_to_the_width_its_lines_need(self):
        """Qt gives every wrapped message its limit's full width, which left a
        word alone on the last line and a band of nothing beside it."""
        text = "Select a mesh and unwrap it before you bake the maps again. " * 2
        box = self._shown(text=text)
        label = box.findChild(QtWidgets.QLabel, "qt_msgbox_label")
        self.assertTrue(label.wordWrap())
        self.assertGreater(
            label.heightForWidth(label.width() - 2), label.height(), "no narrower"
        )
        self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))

    def test_a_background_is_the_cards(self):
        box = self.track_widget(MessageBox(theme="dark"))
        box.setText("Saved", background="rgb(10,20,30)")
        box.show()
        self.assertEqual(
            self._pixel(box, 5, box.height() // 2).getRgb()[:3], (10, 20, 30)
        )
        box.setText("Saved")  # the next message wears the theme's again
        self.assertNotEqual(
            self._pixel(box, 5, box.height() // 2).getRgb()[:3], (10, 20, 30)
        )

    def test_a_link_wears_the_themes_link_color(self):
        """Qt's own pure blue reads 1.6:1 on the dark card."""
        from qtpy import QtGui
        from uitk.themes.style_sheet import StyleSheet

        box = self._shown(text="See https://example.test/install")
        want = StyleSheet._parse_color(StyleSheet.themes["dark"]["LINK_COLOR"])[:3]
        image = box.grab().toImage()
        seen = {
            image.pixelColor(x, y).getRgb()[:3]
            for x in range(image.width())
            for y in range(image.height())
        }
        self.assertNotIn(QtGui.QColor("blue").getRgb()[:3], seen)
        self.assertIn(want, seen)


class TestMessageBoxEscape(QtBaseTestCase):
    """Esc leaves any prompt. Qt ignores it on a box with no button it knows to
    mean "no", and a labeled one ("Not Now") is never that."""

    def _answer_to(self, key, *buttons, default=None):
        from qtpy import QtTest

        box = self.track_widget(MessageBox(theme=None))
        box.setStandardButtons(*buttons)
        box.setText("Open the preview page?")
        if default:
            box.set_default_button(default)

        def press():
            QtTest.QTest.keyClick(box, key)
            if box.isVisible():  # never leave the modal loop spinning
                box.done(99)

        QtCore.QTimer.singleShot(0, press)
        return box.exec_(), box.result()

    def test_escape_leaves_a_prompt_of_labeled_buttons_unanswered(self):
        answer, result = self._answer_to(QtCore.Qt.Key_Escape, "Open Page", "Not Now")
        self.assertNotEqual(result, 99, "Esc did nothing")
        self.assertIsNone(answer)

    def test_escape_still_answers_the_button_that_means_no(self):
        answer, _ = self._answer_to(QtCore.Qt.Key_Escape, "Yes", "No")
        self.assertEqual(answer, "No")
        answer, _ = self._answer_to(QtCore.Qt.Key_Escape, "Overwrite All", "Cancel")
        self.assertEqual(answer, "Cancel")

    def test_a_reused_box_does_not_repeat_its_last_answer(self):
        from qtpy import QtTest

        box = self.track_widget(MessageBox(theme=None))
        box.setStandardButtons("Open Page", "Not Now")
        go = next(b for b in box.buttons() if b.text() == "Open Page")
        QtCore.QTimer.singleShot(0, go.click)
        self.assertEqual(box.exec_(), "Open Page")
        QtCore.QTimer.singleShot(
            0, lambda: QtTest.QTest.keyClick(box, QtCore.Qt.Key_Escape)
        )
        self.assertIsNone(box.exec_())


class TestMessageBoxPointer(QtBaseTestCase):
    """A toast waits while the pointer rests on it, and a click sends it away."""

    def _toast(self):
        box = self.track_widget(MessageBox(theme=None, timeout="auto"))
        box.setText("Exported 12 objects to the scene folder.")
        box.show()
        return box

    def test_the_pointer_holds_a_toast_and_leaving_lets_it_go(self):
        from qtpy import QtGui

        box = self._toast()
        box._under_pointer = False  # wherever the test machine's pointer rests
        enter = QtGui.QEnterEvent(QtCore.QPointF(), QtCore.QPointF(), QtCore.QPointF())
        QtWidgets.QApplication.sendEvent(box, enter)
        self.assertFalse(box.menu_timer.isActive(), "held while it is read")
        QtWidgets.QApplication.sendEvent(box, QtCore.QEvent(QtCore.QEvent.Leave))
        self.assertTrue(box.menu_timer.isActive())

    def test_a_toast_shown_under_a_resting_pointer_is_not_held(self):
        """It would never leave: nobody is reading it, the hand is elsewhere."""
        from qtpy import QtGui

        box = self._toast()
        box._under_pointer = True
        enter = QtGui.QEnterEvent(QtCore.QPointF(), QtCore.QPointF(), QtCore.QPointF())
        QtWidgets.QApplication.sendEvent(box, enter)
        self.assertTrue(box.menu_timer.isActive())

    def test_a_click_sends_a_toast_away(self):
        from qtpy import QtTest

        box = self._toast()
        QtTest.QTest.mouseClick(box, QtCore.Qt.LeftButton)
        self.assertFalse(box.isVisible())

    def test_a_click_never_answers_a_prompt(self):
        from qtpy import QtTest

        box = self.track_widget(MessageBox(theme=None))
        box.setStandardButtons("Yes", "No")
        box.setText("Delete 3 objects?")
        box.as_prompt().show()
        QtTest.QTest.mouseClick(box, QtCore.Qt.LeftButton, pos=QtCore.QPoint(3, 3))
        self.assertTrue(box.isVisible())

    def test_a_new_message_stops_the_last_ones_fade(self):
        box = self._toast()
        box._fade_away()
        box.setText("Done.")
        self.assertEqual(box.windowOpacity(), 1.0)
        self.assertTrue(box.isVisible())
        self.assertTrue(box.menu_timer.isActive())


if __name__ == "__main__":
    unittest.main(verbosity=2)
