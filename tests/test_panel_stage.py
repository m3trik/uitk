#!/usr/bin/python
# coding=utf-8
"""``uitk.testing.PanelStage``: a real panel opened unseen, driven as a hand would.

Each verb on a small panel of plain Qt widgets, and what each says when a step
cannot be taken (a wrong name, a hidden, disabled or covered widget, a missing row, a
dialog nobody answers): the error names what was there instead, and no dialog hangs
a step. What it keeps from the person at the computer is ``test_stage_guard.py``'s.
"""

import functools
import os
import sys
import time
from unittest import mock

from conftest import QtBaseTestCase
import pythontk as ptk
from qtpy import QtCore, QtGui, QtTest, QtWidgets, shiboken
from uitk.testing import PanelStage, StageError, StageGuard, TestSandbox


class Panel(QtWidgets.QWidget):
    """A small tool: what a stage has to find, press, fill in and be stopped by."""

    def __init__(self):
        super().__init__()
        self.said = []
        self.tabs = QtWidgets.QTabWidget(objectName="tabs")
        first, second = QtWidgets.QWidget(), QtWidgets.QWidget(objectName="page_two")
        self.tabs.addTab(first, "&First")
        self.tabs.addTab(second, "Second")
        QtWidgets.QVBoxLayout(self).addWidget(self.tabs)
        rows = QtWidgets.QVBoxLayout(first)

        def add(widget, layout=rows):
            layout.addWidget(widget)
            return widget

        self.create = add(QtWidgets.QPushButton("&Create", objectName="b000"))
        self.create.clicked.connect(lambda: self.said.append("create"))
        self.off = add(QtWidgets.QPushButton("Bake", objectName="b001", enabled=False))
        self.keep = add(QtWidgets.QCheckBox("Keep"))
        self.scope = add(QtWidgets.QComboBox(objectName="cmb000"))
        self.scope.addItems(["Selected", "Visible", "Scene"])
        self.width_ = add(QtWidgets.QDoubleSpinBox(objectName="s000", decimals=3))
        self.width_.setPrefix("Width: ")
        self.note = add(QtWidgets.QLineEdit("old", objectName="txt000"))
        self.note.returnPressed.connect(lambda: self.said.append("enter"))
        self.lines = add(QtWidgets.QPlainTextEdit(objectName="txt001"))
        self.lines.setFixedHeight(40)
        self.tree = add(QtWidgets.QTreeWidget(objectName="tree", columnCount=2))
        branch = QtWidgets.QTreeWidgetItem(self.tree, ["Rig", "3"])
        QtWidgets.QTreeWidgetItem(branch, ["Arm", "1"])
        self.tree.setFixedHeight(60)
        for words in ("Same", "Same"):
            add(QtWidgets.QPushButton(words), second.layout() or QtWidgets.QVBoxLayout(second))
        self.resize(320, 460)

    def on_create(self, act):
        self.create.clicked.connect(lambda: act())

    def ask(self, words="Delete 3 maps?"):
        box = QtWidgets.QMessageBox
        said = box.question(self, "Sure", words)
        self.said.append("yes" if said == box.Yes else "no")

    def menu(self, blocks=True):
        menu = QtWidgets.QMenu(self)
        menu.addAction("Rename\tF2", lambda: self.said.append("rename"))
        menu.addAction("Locked").setEnabled(False)
        spot = self.mapToGlobal(QtCore.QPoint(10, 10))
        menu.exec(spot) if blocks else menu.popup(spot)


class StageCase(QtBaseTestCase):
    """A stage over a :class:`Panel`, closed after the test."""

    def setUp(self):
        super().setUp()
        self.stage = PanelStage.open(Panel)
        self.addCleanup(self.stage.close)
        self.panel = self.stage.panel

    def fails(self, *says):
        """The next step raises a ``StageError`` that says each of *says*, in order."""
        return self.assertRaisesRegex(StageError, "(?s)" + ".*".join(says))


class TestSteps(StageCase):
    """What each verb does to the panel is what a hand does."""

    def test_click_by_name_and_by_words(self):
        self.stage.click("b000")
        self.stage.click("Create")
        self.assertEqual(self.panel.said, ["create", "create"])

    def test_words_mean_the_widget_that_shows_them(self):
        QtWidgets.QPushButton("Create", self.panel.tabs.widget(1))
        self.stage.click("Create")
        self.assertEqual(self.panel.said, ["create"])

    def test_a_wide_check_box_is_clicked_on_its_box(self):
        """Its middle is past its words, where a click does nothing."""
        self.assertFalse(self.panel.keep.hitButton(self.panel.keep.rect().center()))
        self.stage.click("Keep")
        self.assertTrue(self.panel.keep.isChecked())

    def test_double_click_leaves_no_button_held(self):
        """A button Qt believes held gets every later hover ignored: it ends on a release."""
        seen = []
        self.panel.note.mouseDoubleClickEvent = lambda event: seen.append("double")
        self.panel.note.mouseReleaseEvent = lambda event: seen.append("up")
        self.stage.click("txt000", times=2)
        self.assertEqual(seen, ["up", "double", "up"])

    def test_type_replaces_and_commits(self):
        self.stage.type("s000", "2.5")
        self.assertEqual(self.panel.width_.value(), 2.5)
        self.stage.type("txt000", "new")
        self.assertEqual((self.panel.note.text(), self.panel.said), ("new", ["enter"]))

    def test_type_can_leave_by_tab(self):
        self.stage.type("txt000", "new", enter=False)
        self.assertEqual((self.panel.note.text(), self.panel.said), ("new", []))
        self.assertFalse(self.panel.note.hasFocus())

    def test_a_field_of_many_lines_gets_no_enter(self):
        self.stage.type("txt001", "one line")
        self.assertEqual(self.panel.lines.toPlainText(), "one line")

    def test_choose_a_combo_row_a_tab_and_a_tree_row(self):
        self.stage.choose("cmb000", "Scene")
        self.assertEqual(self.panel.scope.currentText(), "Scene")
        self.panel.tree.expandAll()
        self.stage.choose("tree", "Arm")
        self.assertEqual(self.panel.tree.currentItem().text(0), "Arm")
        self.stage.choose("tabs", "Second")
        self.assertEqual(self.panel.tabs.currentIndex(), 1)

    def test_choose_opens_an_editable_combo_by_its_arrow(self):
        self.panel.scope.setEditable(True)
        self.stage.choose("cmb000", "Visible")
        self.assertEqual(self.panel.scope.currentText(), "Visible")

    def test_drag_presses_moves_and_lets_go(self):
        seen = []
        area = QtWidgets.QWidget(self.panel, objectName="canvas")
        area.setGeometry(0, 0, 200, 200)
        area.mousePressEvent = lambda e: seen.append(("press", e.position().toPoint()))
        area.mouseMoveEvent = lambda e: seen.append(("move", e.buttons()))
        area.mouseReleaseEvent = lambda e: seen.append(("up", e.position().toPoint()))
        area.show()
        self.stage.drag("canvas", (10, 20), (110, 60))
        self.assertEqual(seen[0], ("press", QtCore.QPoint(10, 20)))
        self.assertEqual(seen[-1], ("up", QtCore.QPoint(110, 60)))
        held = [buttons for kind, buttons in seen if kind == "move"]
        self.assertGreater(len(held), 4)
        self.assertEqual(set(held), {QtCore.Qt.LeftButton})
        self.stage.drag("canvas", QtCore.QPoint(1, 2), QtCore.QPoint(30, 40))
        self.assertEqual(seen[-1], ("up", QtCore.QPoint(30, 40)))

    def test_wait_returns_what_came_and_names_what_did_not(self):
        QtCore.QTimer.singleShot(60, lambda: self.panel.said.append("late"))
        self.assertEqual(self.stage.wait(lambda: self.panel.said, "a word"), ["late"])
        with self.fails("the map was never written", r"0\.1 s"):
            self.stage.wait(lambda: False, "the map was never written", seconds=0.1)

    def test_a_widget_scrolled_out_of_sight_is_brought_in(self):
        area = QtWidgets.QScrollArea(self.panel)
        body = QtWidgets.QWidget()
        rows = QtWidgets.QVBoxLayout(body)
        for i in range(40):
            last = QtWidgets.QPushButton(f"Row {i}")
            rows.addWidget(last)
        last.clicked.connect(lambda: self.panel.said.append("last"))
        area.setWidget(body)
        area.setGeometry(0, 0, 200, 120)
        area.show()
        self.stage.click("Row 39")
        self.assertEqual(self.panel.said, ["last"])

    def test_no_desktop_has_a_window_of_it(self):
        """With its panel, a menu and a dialog up: Windows lists none of this process's."""
        self.panel.setWindowTitle("Unseen panel")
        titles = []

        def look(stage):
            dialog = QtWidgets.QApplication.activeModalWidget()
            dialog.setWindowTitle("Unseen dialog")
            self.panel.menu(blocks=False)
            titles.extend(ptk.AppLauncher.get_window_titles(os.getpid()))
            QtWidgets.QApplication.activePopupWidget().close()
            stage.click("Yes")

        self.panel.on_create(self.panel.ask)
        self.stage.click("b000", answer=look)
        self.assertEqual(self.panel.said, ["create", "yes"])
        self.assertEqual(titles, [])

    def test_the_picture_holds_the_panel_and_what_it_has_open(self):
        alone = QtGui.QImage(self.stage.picture())
        self.assertEqual(alone.size(), self.panel.size())
        beside = QtWidgets.QDialog(self.panel, objectName="beside")
        corner = self.panel.geometry().topRight()
        beside.setGeometry(corner.x() + 1, corner.y(), 100, 50)
        beside.show()
        both = QtGui.QImage(self.stage.picture())
        self.assertGreaterEqual(both.width(), self.panel.width() + 100)
        one = QtGui.QImage(self.stage.picture("b000"))
        self.assertEqual(one.size(), self.panel.create.size())

    def test_a_panel_that_has_closed_has_no_picture(self):
        """A path came back with no file at it."""
        self.panel.close()
        with self.fails("nothing to picture"):
            self.stage.picture()
        with self.fails("nothing to picture"):
            self.stage.picture("b000")
        self.panel.setAttribute(QtCore.Qt.WA_DeleteOnClose)
        self.panel.show()
        self.panel.close()
        self.stage.settle()
        for step in (lambda: self.stage.click("b000"), lambda: self.stage.find("b000")):
            with self.fails("closed and deleted itself"):
                step()
        self.stage.close()
        with self.fails("this stage is closed"):
            self.stage.settle()


class TestItsLife(QtBaseTestCase):
    """One panel at a time, and nothing of it is left once it is closed."""

    def setUp(self):
        super().setUp()
        self.ticks = []

    def ticking(self, *then):
        """What builds a panel whose timer reports each tick; *then* is called last."""

        def build():
            panel = QtWidgets.QWidget()
            timer = QtCore.QTimer(panel, interval=5)
            timer.timeout.connect(lambda: self.ticks.append(StageGuard.is_up()))
            timer.start()
            self.dialog = QtWidgets.QDialog(objectName="a window of its own")
            self.dialog.show()
            for act in then:
                act()
            return panel

        return build

    def nothing_left(self):
        self.assertFalse(StageGuard.is_up())
        self.assertIsNone(PanelStage.opened)
        self.assertNotIn(False, self.ticks, "it ran on with no guard")
        self.ticks.clear()
        QtTest.QTest.qWait(40)
        self.assertEqual(self.ticks, [])
        self.assertFalse(shiboken.isValid(self.dialog))

    def test_closed_nothing_of_it_runs_on(self):
        with PanelStage.open(self.ticking()) as stage:
            stage.wait(lambda: self.ticks, "no tick")
        self.nothing_left()
        self.assertFalse(shiboken.isValid(stage.panel))
        stage.close()  # again: nothing to do

    def test_one_that_fails_to_open_is_closed_too(self):
        asks = lambda: QtWidgets.QMessageBox.information(None, "Note", "hello")
        later = lambda: QtCore.QTimer.singleShot(0, asks)
        for then, says in ((later, "saying 'hello'"), (lambda: 1 / 0, "zero")):
            with self.subTest(says):
                with self.assertRaisesRegex(Exception, says):
                    PanelStage.open(self.ticking(then))
                self.nothing_left()

    def test_a_window_that_was_there_may_be_deleted_meanwhile(self):
        """Asking Qt which window a deleted one was ended the process."""
        old = QtWidgets.QWidget()
        with PanelStage.open(QtWidgets.QWidget) as stage:
            shiboken.delete(old)
            self.addCleanup(os.remove, stage.picture())

    def test_a_window_handed_in_stays_its_owners(self):
        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        for given in (window, lambda: window):
            with PanelStage.open(given) as stage:
                self.assertIs(stage.panel, window)
            self.assertTrue(shiboken.isValid(window))
            self.assertFalse(window.isVisible())

    def test_a_window_built_over_the_persons_settings_is_not_opened(self):
        """Its stores were made before any guard: they would go on being theirs."""
        window = QtWidgets.QWidget()
        self.addCleanup(window.deleteLater)
        no_sandbox = mock.patch.object(TestSandbox, "is_active", return_value=False)
        with no_sandbox, self.assertRaisesRegex(StageError, "give what builds it"):
            PanelStage.open(window)
        self.assertFalse(window.isVisible())
        self.assertFalse(StageGuard.is_up())

    def test_a_second_is_refused(self):
        class Named(PanelStage):
            """A package's own stage is one too."""

        def second(stage):
            Named.open(QtWidgets.QWidget)

        def first():
            return QtWidgets.QWidget(windowTitle="Bevel")

        refused = functools.partial(self.assertRaisesRegex, StageError, "'Bevel' is open")
        with PanelStage.open(first) as stage:
            self.assertIs(Named.opened, stage)
            with refused():
                second(stage)
            ask = QtWidgets.QPushButton("Ask", stage.panel)
            ask.clicked.connect(lambda: QtWidgets.QMessageBox.information(ask, "", "?"))
            ask.show()
            with refused():
                stage.click("Ask", answer=second)
            self.assertTrue(StageGuard.is_up())
            stage.settle()  # still at work
        none_yet = mock.patch.object(PanelStage.__bases__[0], "_pictures", None)
        with none_yet, StageGuard.up():  # a sweep's: up before the first stage
            for kind in (Named, PanelStage):
                with kind.open(QtWidgets.QWidget) as stage:
                    self.addCleanup(os.remove, stage.picture())


class TestWhatStopsAStep(StageCase):
    """Each error names what was there instead."""

    def test_a_wrong_name_lists_the_nearest_once(self):
        """Near by its name and by its words, it is one widget still."""
        self.panel.create.setObjectName("created")
        with self.fails("named or labeled 'Creat'", r"nearest: created 'Create' \(QPushButton\), (?!.*'Create')"):
            self.stage.click("Creat")

    def test_words_on_two_widgets_ask_for_a_name(self):
        self.stage.choose("tabs", "Second")
        with self.fails("'Same' is on 2 widgets"):
            self.stage.click("Same")

    def test_a_hidden_one_names_what_hides_it(self):
        self.panel.tabs.widget(1).findChildren(QtWidgets.QPushButton)[0].setObjectName("b9")
        with self.fails(r"b9 'Same' \(QPushButton\) is not showing: page_two .* is hidden"):
            self.stage.click("b9")

    def test_a_disabled_one(self):
        with self.fails("b001 'Bake'", "is disabled"):
            self.stage.click("Bake")

    def test_a_covered_one_names_the_cover(self):
        cover = QtWidgets.QFrame(self.panel, objectName="cover")
        cover.setGeometry(self.panel.rect())
        cover.show()
        with self.fails("b000", "is covered", "cover"):
            self.stage.click("b000")
        self.assertEqual(self.panel.said, [])
        cover.setAttribute(QtCore.Qt.WA_TransparentForMouseEvents)
        self.stage.click("b000")
        self.assertEqual(self.panel.said, ["create"])

    def test_a_point_off_the_widget(self):
        with self.fails("b000", "at 4000, 4", "panel|QWidget|Panel"):
            self.stage.click("b000", at=(4000, 4))

    def test_a_missing_row_lists_the_rows(self):
        with self.fails("cmb000 'Selected'", "no row 'All'", "'Selected', 'Visible', 'Scene'"):
            self.stage.choose("cmb000", "All")

    def test_a_row_in_a_closed_branch(self):
        with self.fails("'Arm'", "tree", "is not showing"):
            self.stage.choose("tree", "Arm")

    def test_what_takes_no_typing(self):
        with self.fails(r"b000 'Create' \(QPushButton\) takes no typing"):
            self.panel.create.setFocusPolicy(QtCore.Qt.NoFocus)
            self.stage.type("b000", "x")

    def test_what_only_shows_its_words(self):
        """A read-only field takes the keys and keeps what it holds: the step passed."""
        for name in ("txt000", "txt001", "s000"):
            field = self.stage.find(name)
            field.setReadOnly(True)
            with self.subTest(name), self.fails(name, "is read-only"):
                self.stage.type(name, "7")

    def test_behind_an_open_dialog(self):
        dialog = QtWidgets.QDialog(self.panel, objectName="dlg")
        dialog.open()
        with self.fails("nothing is named or labeled 'b000'"):
            self.stage.click("b000")
        dialog.reject()
        self.stage.click("b000")
        self.assertEqual(self.panel.said, ["create"])


class TestItIsFound(QtBaseTestCase):
    def test_a_search_in_plain_words_lists_it(self):
        """Unfound, it is written again: a third of the suites have an opener of their own."""
        rows = list(ptk.ApiSurface._found_rows("uitk"))  # read once, not once a search
        for need in (
            "open a panel offscreen",
            "click a widget in a test",
            "screenshot of a tool panel",
        ):
            with mock.patch.object(ptk.ApiSurface, "_found_rows", return_value=rows):
                found = ptk.ApiSurface.search(need, ["uitk"], 5)
            targets = [row["target"] for row in found]
            stage = [t for t in targets if t.startswith("uitk.testing.panel_stage:")]
            self.assertTrue(stage, f"{need!r} finds {targets}")


class TestDialogs(StageCase):
    """A dialog or a menu that blocks inside a step is answered, or ends the step."""

    def test_an_answer_is_clicked(self):
        self.panel.on_create(self.panel.ask)
        self.stage.click("b000", answer="Yes")
        self.assertEqual(self.panel.said, ["create", "yes"])

    def test_unanswered_it_is_closed_and_read_out(self):
        self.panel.on_create(self.panel.ask)
        with self.fails("QMessageBox", "Delete 3 maps", "'Yes', 'No'", "answer="):
            self.stage.click("b000")
        self.assertEqual(self.panel.said, ["create", "no"])
        self.assertIsNone(QtWidgets.QApplication.activeModalWidget())

    def test_several_in_turn_and_one_from_another(self):
        self.panel.on_create(lambda: (self.panel.ask("One?"), self.panel.ask("Two?")))
        self.stage.click("b000", answer=["Yes", "No"])
        self.assertEqual(self.panel.said, ["create", "yes", "no"])
        dialog = QtWidgets.QDialog(self.panel)
        inside = QtWidgets.QPushButton("Remove", dialog)
        inside.clicked.connect(lambda: self.panel.ask("Really?"))
        inside.clicked.connect(dialog.accept)
        self.panel.said.clear()
        self.panel.on_create(dialog.exec)
        self.stage.click("b000", answer=["Yes", "No", "Remove", "Yes"])
        self.assertEqual(self.panel.said, ["create", "yes", "no", "yes"])

    def test_a_function_answers_with_steps_of_its_own(self):
        def rename():
            text, ok = QtWidgets.QInputDialog.getText(self.panel, "Name", "New name:")
            self.panel.said.append((text, ok))

        self.panel.on_create(rename)
        self.stage.click("b000", answer=self.fill)
        self.assertEqual(self.panel.said, ["create", ("arm", True)])

    @staticmethod
    def fill(stage):
        dialog = QtWidgets.QApplication.activeModalWidget()
        dialog.findChild(QtWidgets.QLineEdit).setObjectName("field")
        stage.type("field", "arm", enter=False)
        stage.click("OK")

    def test_a_wrong_answer_says_what_there_was(self):
        self.panel.on_create(self.panel.ask)
        with self.fails("'Maybe'", "showing|nearest", "'Yes'|'No'"):
            self.stage.click("b000", answer="Maybe")
        self.assertIsNone(QtWidgets.QApplication.activeModalWidget())

    def test_an_answer_nothing_asked_for(self):
        with mock.patch.object(PanelStage, "OPENS_WITHIN", 0.1):
            with self.fails("nothing opened to be answered 'Yes'"):
                self.stage.click("b000", answer="Yes")

    def test_a_dialog_that_blocks_nothing_stays_open(self):
        dialog = QtWidgets.QMessageBox(self.panel)
        dialog.setText("Done")
        ok = dialog.addButton("Fine", QtWidgets.QMessageBox.AcceptRole)
        ok.clicked.connect(lambda: self.panel.said.append("fine"))
        # Qt goes on running in the same click: the dialog is up, and nothing waits on it.
        self.panel.on_create(lambda: (dialog.open(), QtTest.QTest.qWait(150)))
        self.stage.click("b000")
        self.assertTrue(dialog.isVisible())
        self.stage.click("Fine")
        self.stage.click("b000", answer="Fine")
        self.assertEqual(self.panel.said, ["create", "fine"] * 2)

    def test_a_menu_blocking_or_not(self):
        self.panel.on_create(self.panel.menu)
        self.stage.click("b000", answer="Rename")
        with self.fails("QMenu", "'Rename', 'Locked'"):
            self.stage.click("b000")
        self.panel.create.clicked.disconnect()
        self.panel.on_create(lambda: self.panel.menu(blocks=False))
        self.stage.click("b000")
        with self.fails("'Locked'", "is disabled"):
            self.stage.click("Locked")
        self.stage.click("Rename")
        self.assertEqual(self.panel.said, ["create", "rename", "create", "rename"])

    def test_one_that_opens_later_or_as_the_panel_opens(self):
        """From a timer, inside a wait: nobody's click is on the stack."""
        QtCore.QTimer.singleShot(50, self.panel.ask)
        started = time.monotonic()
        with self.fails("Delete 3 maps"):
            self.stage.wait(lambda: False, "x", seconds=60)
        self.assertLess(time.monotonic() - started, 30, "it waited on for nothing")
        QtCore.QTimer.singleShot(50, self.panel.ask)
        self.stage.wait(lambda: self.panel.said[-1] == "yes", "x", answer="Yes")

        def build():
            panel = Panel()
            QtCore.QTimer.singleShot(0, panel.ask)
            return panel

        self.stage.close()
        with self.fails("Delete 3 maps"):
            PanelStage.open(build)

    def test_one_that_will_not_close_does_not_hang_the_step(self):
        class Stubborn(QtWidgets.QDialog):
            def reject(self):
                pass

            def closeEvent(self, event):
                event.ignore()

        self.panel.on_create(lambda: Stubborn(self.panel).exec())
        with self.fails("Stubborn"):
            self.stage.click("b000")

    def test_what_a_slot_raises_ends_the_step(self):
        """Qt prints it and goes on: the click would pass."""
        self.panel.on_create(lambda: 1 / 0)
        with mock.patch.object(sys, "excepthook") as printed:
            with self.fails("it raised ZeroDivisionError") as caught:
                self.stage.click("b000")
            printed.assert_called_once()
            self.assertIs(sys.excepthook, printed)
        self.assertIsInstance(caught.exception.__cause__, ZeroDivisionError)

    def test_an_error_in_an_answer_reaches_the_caller(self):
        self.panel.on_create(self.panel.ask)
        with self.fails("ZeroDivisionError"):
            self.stage.click("b000", answer=lambda stage: 1 / 0)
