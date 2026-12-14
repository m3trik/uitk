# !/usr/bin/python
# coding=utf-8
"""LineEdit.prefix: a label inside the field, before its text.

A field that takes a list cannot be a spin box, and a label beside it is a
second widget. The prefix names the field in place, as a spin box's prefix and
a combo box's ``currentTextPrefix`` do, and is never part of the field's text.
"""

import unittest

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

from qtpy import QtGui, QtWidgets

from uitk.widgets.lineEdit import LineEdit


class TestLineEditPrefix(QtBaseTestCase):
    def _field(self, **kwargs):
        field = LineEdit(**kwargs)
        field.resize(260, 24)
        self.addCleanup(field.deleteLater)
        return field

    @staticmethod
    def _picture(field):
        image = QtGui.QImage(field.size(), QtGui.QImage.Format_ARGB32)
        image.fill(0)
        field.render(image)
        return image

    def test_a_field_has_no_prefix_until_one_is_set(self):
        field = self._field()
        self.assertEqual(field.prefix, "")
        self.assertEqual(field.textMargins().left(), 0)

    def test_the_prefix_is_never_part_of_the_text(self):
        field = self._field()
        field.setPrefix("Max Deviation %:")
        field.setText("0.5, 1")
        self.assertEqual(field.prefix, "Max Deviation %:")
        self.assertEqual(field.text(), "0.5, 1")
        self.assertEqual(field.value(), "0.5, 1")

    def test_the_text_starts_after_the_prefix(self):
        field = self._field()
        field.setPrefix("Max Deviation %:")
        wanted = field.fontMetrics().horizontalAdvance("Max Deviation %: ")
        self.assertEqual(field.textMargins().left(), wanted)

    def test_a_ui_file_sets_it_as_a_property(self):
        field = self._field()
        field.setProperty("prefix", "Targets:")
        self.assertEqual(field.prefix, "Targets:")
        self.assertGreater(field.textMargins().left(), 0)

    def test_a_keyword_sets_it(self):
        field = self._field(setPrefix="Targets:")
        self.assertEqual(field.prefix, "Targets:")

    def test_clearing_it_gives_the_room_back(self):
        field = self._field()
        field.setPrefix("Targets:")
        field.setPrefix("")
        self.assertEqual(field.prefix, "")
        self.assertEqual(field.textMargins().left(), 0)

    def test_other_text_margins_are_kept(self):
        field = self._field()
        field.setTextMargins(0, 3, 7, 4)
        field.setPrefix("Targets:")
        margins = field.textMargins()
        self.assertEqual((margins.top(), margins.right(), margins.bottom()), (3, 7, 4))

    def test_the_field_asks_for_the_room_its_prefix_takes(self):
        plain, labeled = self._field(), self._field()
        labeled.setPrefix("Max Deviation %:")
        self.assertGreater(labeled.sizeHint().width(), plain.sizeHint().width())

    def test_the_prefix_is_drawn_in_an_empty_field(self):
        plain, labeled = self._field(), self._field()
        labeled.setPrefix("Max Deviation %:")
        self.assertNotEqual(self._picture(labeled), self._picture(plain))

    def test_a_font_change_refits_the_text(self):
        field = self._field()
        field.setPrefix("Max Deviation %:")
        before = field.textMargins().left()
        font = field.font()
        font.setPointSize(font.pointSize() + 8)
        field.setFont(font)
        QtWidgets.QApplication.processEvents()
        self.assertGreater(field.textMargins().left(), before)


if __name__ == "__main__":
    unittest.main()
