# !/usr/bin/python
# coding=utf-8
"""A ToolBox stands at the page it shows: no page clipped behind a scrollbar,
none padded to a taller page's height, and its window follows the page."""

import os
import tempfile
import unittest

from qtpy import QtWidgets

from conftest import QtBaseTestCase, setup_qt_application

setup_qt_application()

_UI = """<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>Tools</class>
 <widget class="QMainWindow" name="tools">
  <widget class="QWidget" name="centralwidget">
   <layout class="QVBoxLayout" name="vlayout">
    <item>
     <widget class="ToolBox" name="toolbox">
      <widget class="QWidget" name="page_one">
       <attribute name="label"><string>One</string></attribute>
       <layout class="QVBoxLayout" name="layout_one">
        <item><widget class="QPushButton" name="b000"><property name="text"><string>Run</string></property></widget></item>
       </layout>
      </widget>
      <widget class="QWidget" name="page_two">
       <attribute name="label"><string>Two</string></attribute>
       <layout class="QVBoxLayout" name="layout_two">
        <item><widget class="QPushButton" name="b001"/></item>
        <item><widget class="QPushButton" name="b002"/></item>
        <item><widget class="QPushButton" name="b003"/></item>
       </layout>
      </widget>
     </widget>
    </item>
   </layout>
  </widget>
 </widget>
 <customwidgets>
  <customwidget>
   <class>ToolBox</class>
   <extends>QToolBox</extends>
   <header>uitk.widgets.toolBox</header>
   <container>1</container>
  </customwidget>
 </customwidgets>
 <resources/>
 <connections/>
</ui>
"""


class ToolBoxTestCase(QtBaseTestCase):
    def _page(self, rows: int) -> QtWidgets.QWidget:
        page = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(page)
        layout.setContentsMargins(1, 1, 1, 1)
        layout.setSpacing(1)
        for row in range(rows):
            button = QtWidgets.QPushButton(f"row {row}")
            button.setFixedHeight(19)
            layout.addWidget(button)
        return page

    def _window(self, *rows: int, **toolbox):
        """A shown window holding a ToolBox with a page of fixed rows per count."""
        from uitk import ToolBox

        window = self.track_widget(QtWidgets.QMainWindow())
        central = QtWidgets.QWidget()
        window.setCentralWidget(central)
        layout = QtWidgets.QVBoxLayout(central)
        layout.setContentsMargins(2, 2, 2, 2)
        box = ToolBox(**toolbox)
        layout.addWidget(box)
        pages = [self._page(count) for count in rows]
        for index, page in enumerate(pages):
            box.add(page, f"Page {index}")
        window.show()
        self._settle()
        return window, box, pages

    def _settle(self):
        for _ in range(8):
            QtWidgets.QApplication.processEvents()

    @staticmethod
    def _viewport(page):
        """The scroll area QToolBox keeps a page in."""
        return page.parentWidget().parentWidget()

    def _assert_fits(self, page):
        area = self._viewport(page)
        need = page.sizeHint().height()
        self.assertFalse(
            area.verticalScrollBar().isVisible(),
            "the page is clipped behind a scrollbar",
        )
        self.assertGreaterEqual(area.viewport().height(), need)
        self.assertLessEqual(
            area.viewport().height(), need + 2, "the page is padded past its rows"
        )


class TestThePageItShows(ToolBoxTestCase):
    def test_a_window_opens_at_the_first_pages_height(self):
        _window, _box, pages = self._window(2, 8)
        self._assert_fits(pages[0])

    def test_the_window_follows_the_page_taller_and_shorter(self):
        window, box, pages = self._window(2, 8)
        short = window.height()
        box.setCurrentIndex(1)
        self._settle()
        self._assert_fits(pages[1])
        self.assertGreater(window.height(), short)
        box.setCurrentIndex(0)
        self._settle()
        self._assert_fits(pages[0])
        self.assertEqual(window.height(), short)

    def test_a_box_deleted_before_its_queued_fit_raises_nothing(self):
        """A page change queues the window's fit; a box deleted before it runs
        (its window dropped, ``shiboken6.delete``) skips it."""
        import sys

        import shiboken6

        _window, box, _pages = self._window(2, 8)
        caught = []
        hook = sys.excepthook
        sys.excepthook = lambda *info: caught.append(info[1])
        try:
            box.setCurrentIndex(1)
            shiboken6.delete(box)
            self._settle()
        finally:
            sys.excepthook = hook
        self.assertEqual(caught, [])

    def test_the_width_a_person_set_is_kept(self):
        window, box, _pages = self._window(2, 8)
        window.resize(420, window.height())
        self._settle()
        box.setCurrentIndex(1)
        self._settle()
        self.assertEqual(window.width(), 420)

    def test_a_window_cannot_be_dragged_shorter_than_its_page(self):
        window, box, pages = self._window(2, 8)
        box.setCurrentIndex(1)
        self._settle()
        window.resize(window.width(), 40)
        self._settle()
        self._assert_fits(pages[1])

    def test_a_wide_page_widens_the_box_whichever_page_shows(self):
        """A page wider than the window would get a horizontal scrollbar,
        which takes the height its rows need."""
        window, box, pages = self._window(2, 3)
        wide = QtWidgets.QPushButton("a row that needs its width")
        wide.setFixedSize(520, 19)
        pages[1].layout().addWidget(wide)
        box.updateGeometry()
        self._settle()
        self.assertGreaterEqual(box.minimumSizeHint().width(), 520)
        self.assertGreaterEqual(
            window.width(), 520
        )  # on the narrow page too: the width never jumps
        box.setCurrentIndex(1)
        self._settle()
        area = self._viewport(pages[1])
        self.assertFalse(area.horizontalScrollBar().isVisible())
        self._assert_fits(pages[1])

    def test_the_window_stays_resizable_to_the_page_it_shows(self):
        """A window whose content is all fixed rows holds its maximum at the
        content (uitk's size grip): it follows the page, both ways."""
        window, box, pages = self._window(2, 8)
        box.setCurrentIndex(1)
        self._settle()
        self.assertGreaterEqual(window.maximumHeight(), window.height())
        self.assertGreaterEqual(
            window.maximumHeight(), window.minimumSizeHint().height()
        )

    def test_fit_window_off_leaves_the_window_alone(self):
        window, box, _pages = self._window(8, 2, fit_window=False)
        tall = window.height()
        box.setCurrentIndex(1)
        self._settle()
        self.assertEqual(window.height(), tall)

    def test_a_page_past_the_cap_scrolls(self):
        from uitk import ToolBox

        _window, box, pages = self._window(60)
        self.assertLessEqual(box.sizeHint().height(), ToolBox.MAX_HEIGHT)
        self.assertGreater(pages[0].sizeHint().height(), ToolBox.MAX_HEIGHT)


class TestRuleHeaders(ToolBoxTestCase):
    """Each tab is a rule header (a checkable ``Separator``): the open one
    lit, the rest muted until the pointer is over them."""

    def test_each_tab_is_a_rule_header_named_by_its_page(self):
        from uitk import ToolBox
        from uitk.widgets.separator import Separator

        _window, box, _pages = self._window(2, 3)
        for index in range(box.count()):
            header = box.header(index)
            self.assertIsInstance(header, Separator)
            self.assertTrue(header.isCheckable())
            self.assertEqual(header.title, f"Page {index}")
            self.assertEqual(header.parentWidget().height(), ToolBox.HEADER_HEIGHT)

    @staticmethod
    def _pointer_away(box):
        """The pointer off every tab (an offscreen window opens under it)."""
        from qtpy import QtCore

        for index in range(box.count()):
            QtWidgets.QApplication.sendEvent(
                box.header(index).parentWidget(), QtCore.QEvent(QtCore.QEvent.Leave)
            )

    def test_the_open_header_is_lit_and_the_rest_muted(self):
        _window, box, _pages = self._window(2, 3)
        self._pointer_away(box)
        self.assertEqual(
            [(box.header(i).isChecked(), box.header(i).isLit()) for i in range(2)],
            [(True, True), (False, False)],
        )
        box.setCurrentIndex(1)
        self._settle()
        self.assertEqual(
            [(box.header(i).isChecked(), box.header(i).isLit()) for i in range(2)],
            [(False, False), (True, True)],
        )

    def test_a_click_on_a_header_opens_its_page(self):
        from qtpy import QtCore
        from qtpy.QtTest import QTest

        _window, box, _pages = self._window(2, 3)
        header = box.header(1)
        QTest.mouseClick(
            header.parentWidget(), QtCore.Qt.LeftButton, pos=header.geometry().center()
        )
        self._settle()
        self.assertEqual(box.currentIndex(), 1)

    def test_a_closed_header_is_lit_while_the_pointer_is_over_it(self):
        from qtpy import QtCore, QtGui

        _window, box, _pages = self._window(2, 3)
        self._pointer_away(box)
        tab = box.header(1).parentWidget()
        QtWidgets.QApplication.sendEvent(
            tab,
            QtGui.QEnterEvent(
                QtCore.QPointF(4, 4), QtCore.QPointF(4, 4), QtCore.QPointF(4, 4)
            ),
        )
        self.assertTrue(box.header(1).isLit())
        QtWidgets.QApplication.sendEvent(tab, QtCore.QEvent(QtCore.QEvent.Leave))
        self.assertFalse(box.header(1).isLit())

    def test_a_renamed_or_removed_page_keeps_its_headers_in_step(self):
        _window, box, _pages = self._window(2, 3, 4)
        box.setItemText(2, "Renamed")
        self.assertEqual(box.header(2).title, "Renamed")
        box.removeItem(0)
        self._settle()
        self.assertEqual([box.header(i).title for i in range(2)], ["Page 1", "Renamed"])
        self.assertTrue(box.header(box.currentIndex()).isLit())


class TestInAUiFile(ToolBoxTestCase):
    def test_a_ui_files_pages_load_with_their_labels(self):
        from uitk import Switchboard, ToolBox

        folder = tempfile.mkdtemp()
        path = os.path.join(folder, "tools.ui")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(_UI)
        sb = Switchboard(ui_source=folder)
        ui = self.track_widget(sb.loaded_ui.tools)
        box = ui.toolbox
        self.assertIsInstance(box, ToolBox)
        self.assertEqual(
            [box.itemText(index) for index in range(box.count())], ["One", "Two"]
        )
        self.assertIs(box.widget(1), ui.page_two)


if __name__ == "__main__":
    unittest.main()
