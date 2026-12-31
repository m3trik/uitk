# !/usr/bin/python
# coding=utf-8
"""Unit tests for the LogPane widget: a panel's collapsible log.

``FormPanel`` and the parameter panels' one layout show the same pane, so its
look and its links are held here, once.
"""

import unittest

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtCore, QtGui, QtWidgets  # noqa: E402

from uitk.widgets.collapsableGroup import CollapsableGroup  # noqa: E402
from uitk.widgets.log_pane import LogPane  # noqa: E402


class TestLogPane(QtBaseTestCase):
    def _pane(self, **kwargs):
        return self.track_widget(LogPane(**kwargs))

    def test_it_is_a_collapsible_group_over_a_text_browser(self):
        pane = self._pane()
        self.assertIsInstance(pane, CollapsableGroup)
        self.assertIsInstance(pane.output, QtWidgets.QTextBrowser)
        self.assertEqual(pane.title(), "• • •")
        self.assertEqual(pane.alignment(), QtCore.Qt.AlignCenter)
        self.assertTrue(pane.font().bold())
        self.assertTrue(pane.output.isReadOnly())
        margins = pane.layout().contentsMargins()
        self.assertEqual(
            (margins.left(), margins.top(), margins.right(), margins.bottom()),
            (0, 0, 0, 0),
        )
        self.assertEqual(pane.layout().spacing(), 1)

    def test_the_style_sheet_reads_it_as_a_collapsible_group(self):
        """``style.qss`` keys the title's hover and the hidden indicator on it."""
        self.assertEqual(self._pane().property("class"), "CollapsableGroup")

    def test_collapsing_hides_the_log(self):
        pane = self._pane()
        pane.setChecked(False)
        self.assertTrue(pane.output.isHidden())
        pane.setChecked(True)
        self.assertFalse(pane.output.isHidden())

    def test_a_clicked_link_never_replaces_the_log(self):
        """A text browser follows a link it is given: an ``action://`` one it
        cannot open leaves the pane blank."""
        pane = self._pane()
        self.assertFalse(pane.output.openLinks())
        self.assertFalse(pane.output.openExternalLinks())

    def test_the_browsers_name_is_the_panels_to_give(self):
        """A form names the browser its Slots class reads (``txt000``)."""
        pane = self._pane(setOutputName="txt000")
        self.assertEqual(self._pane().output.objectName(), "output")
        self.assertEqual(pane.output.objectName(), "txt000")
        self.assertEqual(pane.property("outputName"), "txt000")
        self.assertIs(pane.findChild(QtWidgets.QTextBrowser, "txt000"), pane.output)

    def test_a_form_says_how_low_the_log_may_go(self):
        """On the text area, so the folded pane is still only its title."""
        pane = self._pane(setOutputMinimumHeight=140)
        self.assertEqual(self._pane().property("outputMinimumHeight"), 0)
        self.assertEqual(pane.property("outputMinimumHeight"), 140)
        self.assertEqual(pane.output.minimumHeight(), 140)
        self.assertEqual(pane.minimumHeight(), 0)
        pane.setChecked(False)
        self.assertLess(pane.sizeHint().height(), 140)

    def test_a_form_may_give_the_room_to_its_other_rows(self):
        """Lightmap Baker's map table: the log above its least height took 72 px
        of it at opening. A log alone in its form still fills it."""
        for yields in (False, True):
            with self.subTest(yields=yields):
                form = self.track_widget(QtWidgets.QWidget())
                rows = QtWidgets.QVBoxLayout(form)
                rows.setContentsMargins(0, 0, 0, 0)
                rows.setSpacing(0)
                above = QtWidgets.QTableWidget()
                above.setMinimumHeight(1)
                pane = self._pane(setOutputMinimumHeight=60)
                self.assertIs(pane.property("outputYields"), False)
                pane.setProperty("outputYields", yields)
                self.assertIs(pane.property("outputYields"), yields)
                rows.addWidget(above, 1)
                rows.addWidget(pane)
                form.resize(200, 300)
                form.show()
                QtWidgets.QApplication.processEvents()
                self.assertIs(pane.output.height() == 60, yields)
                above.hide()
                QtWidgets.QApplication.processEvents()
                self.assertGreater(pane.output.height(), 200)

    def test_a_form_may_do_without_the_scroll_bar(self):
        """A narrow panel's log scrolls by the wheel, the whole width its own."""
        off, needed = QtCore.Qt.ScrollBarAlwaysOff, QtCore.Qt.ScrollBarAsNeeded
        pane = self._pane()
        self.assertIs(pane.property("outputScrollBar"), True)
        self.assertEqual(pane.output.verticalScrollBarPolicy(), needed)
        pane.setProperty("outputScrollBar", False)
        self.assertIs(pane.property("outputScrollBar"), False)
        self.assertEqual(pane.output.verticalScrollBarPolicy(), off)
        pane.setProperty("outputScrollBar", True)
        self.assertEqual(pane.output.verticalScrollBarPolicy(), needed)

    def test_its_logger_writes_to_this_pane_alone(self):
        first, second = self._pane(), self._pane()
        first.logger.info("one")
        second.logger.info("two")
        self.assertIs(first.logger, first.logger)
        self.assertIn("one", first.output.toPlainText())
        self.assertNotIn("two", first.output.toPlainText())
        self.assertIn("two", second.output.toPlainText())
        self.assertNotIn("one", second.output.toPlainText())

    def test_clear_empties_the_log(self):
        pane = self._pane()
        pane.logger.info("one")
        pane.clear()
        self.assertEqual(pane.output.toPlainText(), "")

    def test_the_title_font_is_only_bold(self):
        """Everything but the weight still comes from the panel, as from a form."""
        host = self.track_widget(QtWidgets.QWidget())
        font = QtGui.QFont(host.font())
        font.setPointSize(host.font().pointSize() + 7)
        host.setFont(font)
        pane = LogPane(host)
        self.assertEqual(pane.font().pointSize(), font.pointSize())
        self.assertTrue(pane.font().bold())


if __name__ == "__main__":
    unittest.main()
