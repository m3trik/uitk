# !/usr/bin/python
# coding=utf-8
"""Unit tests for :class:`InputDialog`, the card behind
``Switchboard.input_dialog`` and ``list_input_dialog``.

Both were bare ``QDialog`` s wearing a copy of their parent's style sheet:
without a parent, the host's own white dialog; with one, no ground at all (the
sheet makes a ``QWidget`` transparent) and buttons padded by a pixel.

Run standalone: python -m tests.test_input_dialog
"""

import unittest
from unittest.mock import patch

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtGui, QtWidgets

from uitk.switchboard import Switchboard
from uitk.themes.style_sheet import StyleSheet
from uitk.widgets.input_dialog import InputDialog


class _AskCase(QtBaseTestCase):
    """Opens a dialog with its modal loop stubbed by *during*."""

    def _ask(self, call, during=None, accept=True):
        seen = {}

        def fake_exec(dialog):
            seen["dialog"] = self.track_widget(dialog)
            dialog.show()
            if during is not None:
                during(dialog)
            return QtWidgets.QDialog.Accepted if accept else QtWidgets.QDialog.Rejected

        with patch.object(QtWidgets.QDialog, "exec_", fake_exec):
            result = call()
        return result, seen["dialog"]

    @staticmethod
    def _ok(dialog):
        return dialog.button_box.button(QtWidgets.QDialogButtonBox.Ok)


class TestInputDialogLook(_AskCase):
    """One look for every quick question, whoever asks it."""

    def _ground(self, dialog):
        return dialog.grab().toImage().pixelColor(6, dialog.height() // 2).getRgb()[:3]

    def _menu_ground(self, theme):
        return StyleSheet._parse_color(StyleSheet.themes[theme]["MENU_BACKGROUND"])[:3]

    def test_no_parent_is_the_same_card(self):
        _, dialog = self._ask(lambda: Switchboard.input_dialog("Rename", "Name:", "a"))
        self.assertEqual(self._ground(dialog), self._menu_ground("dark"))
        self.assertTrue(dialog.windowFlags() & QtCore.Qt.FramelessWindowHint)

    def test_it_stays_above_the_host(self):
        """An unparented modal dialog behind its host is a host that hangs."""
        _, dialog = self._ask(lambda: Switchboard.input_dialog("Rename", "Name:", "a"))
        self.assertTrue(dialog.windowFlags() & QtCore.Qt.WindowStaysOnTopHint)
        self.assertEqual(
            dialog.windowFlags() & QtCore.Qt.WindowType_Mask, QtCore.Qt.Dialog
        )

    def test_it_wears_the_theme_of_the_window_that_asked(self):
        host = self.track_widget(QtWidgets.QWidget())
        StyleSheet(host).set(theme="high-contrast")
        inner = QtWidgets.QWidget(host)
        _, dialog = self._ask(
            lambda: Switchboard.input_dialog("Rename", "Name:", "a", parent=inner)
        )
        self.assertEqual(self._ground(dialog), self._menu_ground("high-contrast"))

    def test_the_heading_is_on_the_card(self):
        """Frameless, so the title has no title bar to be read in."""
        _, dialog = self._ask(
            lambda: Switchboard.input_dialog("Rename Scene", "New name:", "a")
        )
        shown = [w.text() for w in dialog.findChildren(QtWidgets.QLabel) if w.isVisible()]
        self.assertEqual(shown, ["Rename Scene", "New name:"])
        self.assertEqual(dialog.windowTitle(), "Rename Scene")

    def test_the_field_is_ready_to_type_over(self):
        _, dialog = self._ask(lambda: Switchboard.input_dialog("Rename", "Name:", "old"))
        self.assertIs(dialog.focusWidget(), dialog.editor)
        self.assertEqual(dialog.editor.selectedText(), "old")


class TestInputDialogValidation(_AskCase):
    @staticmethod
    def _no_spaces(text):
        return bool(text) and " " not in text

    def _ask_name(self, text="", during=None, **kwargs):
        return self._ask(
            lambda: Switchboard.input_dialog(
                "New Name", "Name:", text, validate=self._no_spaces,
                error_text="No spaces.", **kwargs,
            ),
            during,
        )

    def test_a_refused_value_says_why_and_marks_the_field(self):
        def during(dialog):
            dialog.editor.setText("a b")
            self.assertFalse(self._ok(dialog).isEnabled())
            self.assertTrue(dialog.error_label.isVisible())
            self.assertEqual(dialog.error_label.text(), "No spaces.")
            self.assertEqual(dialog.editor.property("actionState"), "invalid")
            dialog.editor.setText("ab")
            self.assertTrue(self._ok(dialog).isEnabled())
            self.assertFalse(dialog.error_label.isVisible())
            self.assertIsNone(dialog.editor.property("actionState"))

        result, _ = self._ask_name(during=during)
        self.assertEqual(result, "ab")

    def test_an_empty_field_is_not_an_error_yet(self):
        """A new name opened already complaining about what nobody had typed."""

        def during(dialog):
            self.assertFalse(self._ok(dialog).isEnabled())
            self.assertFalse(dialog.error_label.isVisible())

        self._ask_name(during=during)

    def test_the_card_grows_for_the_reason_and_shrinks_back(self):
        def during(dialog):
            before = dialog.height()
            dialog.editor.setText("a b")
            self.assertGreater(dialog.height(), before)
            dialog.editor.setText("ab")
            self.assertEqual(dialog.height(), before)

        self._ask_name("ok", during=during)

    def test_without_a_validator_any_text_will_do(self):
        def during(dialog):
            self.assertFalse(self._ok(dialog).isEnabled())
            dialog.editor.setText(" a b ")
            self.assertTrue(self._ok(dialog).isEnabled())

        result, _ = self._ask(
            lambda: Switchboard.input_dialog("Name", "Name:"), during
        )
        self.assertEqual(result, "a b")

    def test_cancel_answers_none(self):
        result, _ = self._ask(
            lambda: Switchboard.input_dialog("Name", "Name:", "a"), accept=False
        )
        self.assertIsNone(result)


class TestListInputCard(_AskCase):
    def _ask_list(self, count, during=None, **kwargs):
        items = [f"material_{i}" for i in range(count)]
        return self._ask(
            lambda: Switchboard.list_input_dialog(items, "Pick", "Materials:", **kwargs),
            during,
        )

    def test_the_list_is_as_tall_as_its_rows(self):
        """Eight rows sat in a list tall enough for twelve."""

        def during(dialog):
            listing = dialog.editor
            row = listing.sizeHintForRow(0)
            spare = listing.viewport().height() - row * listing.count()
            self.assertTrue(0 <= spare < row, spare)
            self.assertFalse(listing.verticalScrollBar().isVisible())

        self._ask_list(6, during)

    def test_a_long_list_scrolls(self):
        def during(dialog):
            listing = dialog.editor
            rows = listing.viewport().height() / listing.sizeHintForRow(0)
            self.assertLessEqual(rows, InputDialog.MAX_ROWS + 1)

        self._ask_list(200, during)

    def test_choosing_a_row_does_not_move_its_text(self):
        """A chosen row's border pushed its text right of the others', seen on
        a scaled display in a theme with borders (light)."""
        host = self.track_widget(QtWidgets.QWidget())
        StyleSheet(host).set(theme="light")

        def left_edge(listing, row):
            """The first column of *row* its text is drawn in, at 2x."""
            view = listing.viewport()
            image = QtGui.QImage(view.size() * 2, QtGui.QImage.Format_RGB32)
            image.setDevicePixelRatio(2)
            view.render(image)
            rect = listing.visualItemRect(listing.item(row))
            rows = range(2 * rect.top() + 4, 2 * rect.bottom() - 3)
            return next(
                x
                for x in range(image.width())
                if any(image.pixelColor(x, y).lightness() > 200 for y in rows)
            )

        def during(dialog):
            listing = dialog.editor
            plain = left_edge(listing, 1)
            listing.item(1).setSelected(True)
            self.assertEqual(left_edge(listing, 1), plain)

        self._ask_list(3, during, parent=host)

    def test_ok_waits_for_a_choice(self):
        def during(dialog):
            self.assertFalse(self._ok(dialog).isEnabled())
            dialog.editor.item(1).setSelected(True)
            self.assertTrue(self._ok(dialog).isEnabled())

        result, _ = self._ask_list(3, during)
        self.assertEqual(result, ["material_1"])


class TestChoiceInputCard(_AskCase):
    """One of several choices, each saying what it does, under an OK named for the act."""

    CHOICES = (
        ("rig", "Transfer the rig", "Rebuilt there; keys as set."),
        ("bake", "Bake to keys", "Every frame keyed."),
        ("raw", "Send raw", "The nodes, their logic lost."),
    )

    def _ask_choice(self, during=None, accept=True, **kwargs):
        return self._ask(
            lambda: InputDialog.for_choice(self.CHOICES, "Send", "Rig:", **kwargs).ask(),
            during,
            accept,
        )[0]

    def test_it_opens_on_the_current_choice_and_says_what_it_does(self):
        def during(dialog):
            self.assertEqual(dialog.editor.currentText(), "Bake to keys")
            self.assertEqual(dialog.note_label.text(), "Every frame keyed.")
            dialog.editor.setCurrentIndex(2)
            self.assertEqual(dialog.note_label.text(), "The nodes, their logic lost.")
            self.assertEqual(self._ok(dialog).text(), "Send")

        self.assertEqual(self._ask_choice(during, current="bake", ok_text="Send"), "raw")

    def test_it_opens_on_the_first_and_cancel_is_none(self):
        self.assertEqual(self._ask_choice(current="gone"), "rig")
        self.assertIsNone(self._ask_choice(accept=False))


class TestNumberInputCard(_AskCase):
    """The number twin, and ``ask`` itself, for a widget with no Switchboard."""

    def _ask_number(self, during=None, accept=True, **kwargs):
        return self._ask(
            lambda: InputDialog.for_number(
                "Go to Frame", "Frame:", 12.5, minimum=0, maximum=100, **kwargs
            ).ask(),
            during,
            accept,
        )[0]

    def test_it_opens_on_the_value_ready_to_type_over(self):
        def during(dialog):
            self.assertEqual(dialog.editor.lineEdit().selectedText(), "12.5")
            self.assertTrue(self._ok(dialog).isEnabled())

        self.assertEqual(self._ask_number(during), 12.5)

    def test_it_is_the_same_field_the_text_card_has(self):
        """One edge around it, the focused field's: a spin box is a frame
        around a line edit, and either could draw its own."""

        def edge(dialog):
            dialog.editor.setFocus()
            image = dialog.grab().toImage()
            field = dialog.editor.geometry()
            middle = field.center().y()
            return [
                image.pixelColor(field.left() + x, middle).name() for x in range(4)
            ], field.height()

        seen = []
        self._ask_number(lambda dialog: seen.append(edge(dialog)))
        self._ask(
            lambda: InputDialog.for_text("Rename", "Name:", "a").ask(),
            lambda dialog: seen.append(edge(dialog)),
        )
        self.assertEqual(seen[0], seen[1])

    def test_it_answers_what_was_typed(self):
        def during(dialog):
            dialog.editor.lineEdit().setText("42.25")

        self.assertEqual(self._ask_number(during), 42.25)

    def test_it_keeps_to_its_range(self):
        self.assertEqual(self._ask_number(lambda d: d.editor.setValue(500)), 100)

    def test_cancel_is_none_not_zero(self):
        self.assertIsNone(self._ask_number(accept=False))

    def test_a_blank_text_is_told_from_a_cancel(self):
        """Where a blank is an answer (a marker's note), the caller can tell."""

        def ask(accept):
            return self._ask(
                lambda: InputDialog.for_text(
                    "Marker", "Note:", validate=lambda text: True
                ).ask(),
                accept=accept,
            )[0]

        self.assertEqual(ask(True), "")
        self.assertIsNone(ask(False))

    def test_the_dialog_is_released_once_answered(self):
        parent = self.track_widget(QtWidgets.QWidget())
        with patch.object(QtWidgets.QDialog, "exec_", lambda dialog: 0):
            InputDialog.for_number("Go", "Frame:", 1, parent=parent).ask()
        app.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)
        self.assertEqual(parent.findChildren(InputDialog), [])


class TestInputDialogPlacement(_AskCase):
    """It opens over what asked. With no parent named, Qt took the middle of the
    main screen, another monitor than the panel's, and in Maya its corner."""

    def setUp(self):
        super().setUp()
        self.window = self.track_widget(QtWidgets.QMainWindow())
        self.window.setGeometry(330, 60, 420, 300)
        self.window.show()

    def _asked(self, active=None, **kwargs):
        with patch.object(
            QtWidgets.QApplication, "activeWindow", new=staticmethod(lambda: active)
        ):
            _, dialog = self._ask(
                lambda: Switchboard.input_dialog("Rename", "Name:", "a", **kwargs)
            )
        return dialog.frameGeometry()

    def _assert_centered(self, box, over):
        offset = box.center() - over.center()
        self.assertLessEqual(max(abs(offset.x()), abs(offset.y())), 1, (box, over))

    def test_it_opens_over_the_window_that_asked(self):
        other = self.track_widget(QtWidgets.QWidget())
        other.setGeometry(0, 400, 200, 200)
        box = self._asked(parent=self.window, active=other)
        self._assert_centered(box, self.window.frameGeometry())

    def test_with_no_parent_it_opens_over_the_active_window(self):
        self._assert_centered(self._asked(active=self.window), self.window.frameGeometry())

    def test_with_no_window_at_all_it_opens_mid_screen(self):
        area = QtWidgets.QApplication.primaryScreen().availableGeometry()
        self._assert_centered(self._asked(), area)

    def test_it_stays_on_the_screen(self):
        area = QtWidgets.QApplication.primaryScreen().availableGeometry()
        self.window.setGeometry(area.right() - 60, area.top(), 420, 40)
        self.assertTrue(area.contains(self._asked(active=self.window)))

    def test_a_place_the_caller_chose_is_kept(self):
        dialog = self.track_widget(InputDialog.for_text("Rename", "Name:", "a"))
        dialog.move(37, 41)
        dialog.show()
        self.assertEqual(dialog.pos(), QtCore.QPoint(37, 41))


class TestDialogCardDrag(_AskCase):
    """Frameless, so the card itself is what moves it."""

    def test_the_card_is_dragged_by_its_ground(self):
        def during(dialog):
            start = dialog.pos()
            origin = dialog.mapToGlobal(QtCore.QPoint(4, 4))
            for kind, offset, buttons in (
                (QtCore.QEvent.MouseButtonPress, 0, QtCore.Qt.LeftButton),
                (QtCore.QEvent.MouseMove, 40, QtCore.Qt.LeftButton),
                (QtCore.QEvent.MouseButtonRelease, 40, QtCore.Qt.NoButton),
            ):
                at = QtCore.QPointF(origin + QtCore.QPoint(offset, offset))
                local = QtCore.QPointF(dialog.mapFromGlobal(at.toPoint()))
                button = (
                    QtCore.Qt.NoButton
                    if kind == QtCore.QEvent.MouseMove
                    else QtCore.Qt.LeftButton
                )
                event = QtGui.QMouseEvent(
                    kind, local, at, button, buttons, QtCore.Qt.NoModifier
                )
                QtWidgets.QApplication.sendEvent(dialog, event)
            self.assertEqual(dialog.pos(), start + QtCore.QPoint(40, 40))

        self._ask(lambda: Switchboard.input_dialog("Name", "Name:", "a"), during)


if __name__ == "__main__":
    unittest.main(verbosity=2)
