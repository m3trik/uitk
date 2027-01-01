# !/usr/bin/python
# coding=utf-8
"""A tool's real panel opened where no one sees it, driven as a hand would, and photographed.

For a test and for an agent, in plain Python and in a host with no screen of its
own (a headless Maya, a background Blender)::

    with PanelStage.open(MyPanel) as stage:
        stage.choose("tabs", "Transfer")
        stage.type("Width", "0.2")
        stage.click("Delete", answer="Yes")   # the question it asks
        print(stage.picture())                # a PNG's path

A widget is named by its object name or by the words read on it. Input goes in
through the window, so Qt finds what is under it: a covered, hidden or disabled
widget takes no click, and the error says what stopped it.

pytest-qt's ``qtbot`` was weighed: it takes widgets, not the names and words a
person reads, answers no dialog, guards nothing, and runs only under pytest.
"""

from contextlib import suppress

import pythontk as ptk
from qtpy import QtCore, QtGui, QtTest, QtWidgets, shiboken

from uitk.managers.offscreen_app import OffscreenApp
from uitk.testing._panel_steps import _PanelStageInternal
from uitk.testing.panel_reader import PanelReader, StageError
from uitk.testing.qt_wait import QtWait
from uitk.testing.stage_guard import StageGuard
from uitk.testing.test_sandbox import TestSandbox

Qt = QtCore.Qt


class PanelStage(_PanelStageInternal):
    """A panel open where no one sees it, and a hand on it. Make one with :meth:`open`.

    While one is open the process reaches nothing of the person's: see
    :class:`uitk.testing.StageGuard`, which also names what it cannot hold back.
    One is open at a time: a person has two panels open to work in both, and what a
    panel opens is on its own stage already.

    Every step takes *answer* where a dialog may follow: the button or menu row to
    click, a function given the stage, or a list of them for several in turn.
    A dialog no answer is left for is closed, and the step raises with its text.

    Attributes:
        panel: The window that was opened.
        opened: On the class, the stage open now, else None: one left open is closed
            by it.
    """

    @classmethod
    def open(cls, panel, answer=None) -> "PanelStage":
        """Open *panel* offscreen: a window, or a callable that builds and returns one.

        Give the callable: the guards stand by the time it runs, and what it builds is
        deleted as the stage closes. A window is closed then and left to its owner; it
        is taken only from a process whose settings are a sandbox's.

        Raises:
            StageError: A stage is open; Qt runs on a desktop a person can see; or a
                guard could not be put up. Nothing was built then.
        """
        if cls.opened is not None:
            raise StageError(
                f"{cls.opened._name()!r} is open: close it first (PanelStage.opened)"
            )
        if isinstance(panel, QtWidgets.QWidget) and not TestSandbox.is_active():
            raise StageError(
                "no panel is opened: this one was built over the person's settings; "
                "give what builds it"
            )
        try:
            platform = OffscreenApp.ensure().platformName()
        except RuntimeError as error:
            raise StageError(str(error)) from None
        if platform not in ("offscreen", "minimal"):
            if not ptk.AppLauncher.on_hidden_desktop():
                raise StageError(
                    f"no panel is opened: Qt runs on {platform!r}, in front of a person"
                )
        stage, base = cls(), _PanelStageInternal
        if base._pictures is None or not StageGuard.is_up():
            # Allocated outside the sandbox, so a picture outlives it.
            base._pictures = ptk.TempArtifacts("panel_picture", max_age_days=1)
            base._pictures.path(extension=".png")
        try:
            stage._guards.enter_context(StageGuard.up())
        except Exception as error:
            raise StageError(f"no panel is opened: a guard is not up ({error})") from error
        base.opened = stage
        try:
            stage._before = QtWidgets.QApplication.topLevelWidgets()
            stage._step(lambda: stage._show(panel), answer)
        except BaseException:
            with suppress(Exception):  # what stopped it is the one to read
                stage.close()
            raise
        return stage

    def _show(self, panel) -> None:
        built = panel if isinstance(panel, QtWidgets.QWidget) else panel()
        if not isinstance(built, QtWidgets.QWidget):
            raise StageError(f"{panel!r} built no window but {built!r}")
        self.panel, mine = built.window(), PanelReader.identity(built.window())
        self._given = mine in PanelReader.identities(self._before)
        self._before = [
            window
            for window in filter(shiboken.isValid, self._before)
            if PanelReader.identity(window) != mine
        ]
        self.panel.show()

    def find(self, name: str) -> QtWidgets.QWidget:
        """The widget *name* means: its object name, else the words read on it. In an
        open dialog first; one that does not show is found too."""
        return PanelReader.find(name, self._reachable())

    def click(self, name, button="left", at=None, times=1, answer=None) -> None:
        """Click the widget or the open menu's row *name*, *times* over.

        *at* is a point in the widget's own pixels, its middle without one. Beside an
        open menu a click only closes it, as by hand.
        """
        self._step(lambda: self._press(*self._aim(name, at), button, times), answer)

    def type(self, name, text, enter=True, answer=None) -> None:
        """Replace what the field *name* holds with *text*, a key at a time, then press
        Enter; Tab with *enter* off (a form's Enter is its OK), and in a field of many
        lines neither."""

        def act():
            keys, field = QtTest.QTest, self.find(name)
            self._press(field)
            target = QtWidgets.QApplication.focusWidget()
            if target is None or not (target is field or field.isAncestorOf(target)):
                raise StageError(f"{PanelReader.describe(field)} takes no typing")
            if getattr(target, "isReadOnly", bool)():
                raise StageError(f"{PanelReader.describe(field)} is read-only")
            keys.keyClick(target, Qt.Key_A, Qt.ControlModifier)
            keys.keyClick(target, Qt.Key_Delete)
            keys.keyClicks(target, text)
            if not isinstance(target, (QtWidgets.QTextEdit, QtWidgets.QPlainTextEdit)):
                keys.keyClick(target, Qt.Key_Return if enter else Qt.Key_Tab)

        self._step(act, answer)

    def choose(self, name, item: str, answer=None) -> None:
        """Click the row *item* of *name*: a combo (opened first), a tab row, a menu, a
        list, a table or a tree."""

        def act():
            widget = self.find(name)
            if isinstance(widget, QtWidgets.QComboBox):
                self._drop(widget)
            self._press(*PanelReader.row(widget, item))

        self._step(act, answer)

    def _drop(self, combo) -> None:
        """Open *combo*'s list, by its arrow where its field takes typing."""
        at = None
        if combo.isEditable():
            option = QtWidgets.QStyleOptionComboBox()
            combo.initStyleOption(option)
            style = QtWidgets.QStyle
            arrow = combo.style().subControlRect(
                style.CC_ComboBox, option, style.SC_ComboBoxArrow, combo
            )
            at = arrow.center()
        self._press(combo, at)
        if not QtWait.reached(combo.view().isVisible, timeout_ms=self.OPENS_WITHIN * 1000):
            raise StageError(f"{PanelReader.describe(combo)} did not open its list")

    def drag(self, name, start, end, button="left", answer=None) -> None:
        """Press at *start* of the widget *name*, move to *end*, let go: points in its
        own pixels."""

        def act():
            widget = self.find(name)
            window, first = self._spot(widget, start)
            last = widget.mapTo(widget.window(), self._point_of(end))
            held = self.BUTTONS[button]
            self._point(window, first)
            QtTest.QTest.mousePress(window, held, Qt.NoModifier, first)
            for part in range(1, 9):
                spot = first + (last - first) * (part / 8.0)
                self._point(window, spot)
                QtTest.QTest.mouseMove(window, spot)
                QtTest.QTest.qWait(5)
            QtTest.QTest.mouseRelease(window, held, Qt.NoModifier, last)

        self._step(act, answer)

    def wait(self, ready, message: str, seconds=5.0, answer=None):
        """Let the panel run until *ready()* is true; returns what it gave.

        Raises:
            StageError: It never was within *seconds*: *message*.
        """
        got = [None]

        def asked():
            got[0] = ready()
            return got[0] or self._fault

        def act():
            if not QtWait.reached(asked, timeout_ms=seconds * 1000):
                raise StageError(f"{message} (waited {seconds:g} s)")
            return got[0]

        return self._step(act, answer)

    def settle(self, answer=None) -> None:
        """Let Qt finish what it has queued: after a change made by code, not by a step."""
        self._step(lambda: None, answer)

    def picture(self, name=None) -> str:
        """A screenshot of the panel and all it has open, or of the widget *name*: a
        PNG's path, in the temp folder, kept a day."""
        self.settle()
        windows, corner = self._windows(), QtCore.QPoint(0, 0)
        if not windows:
            raise StageError("there is nothing to picture: the panel has closed")
        path = str(self._pictures.path(extension=".png"))
        if name is not None:
            self.find(name).grab().save(path)
            return path
        frame = QtCore.QRect()
        for window in windows:
            frame |= QtCore.QRect(window.mapToGlobal(corner), window.size())
        canvas = QtGui.QPixmap(frame.size())
        canvas.fill(QtGui.QColor(38, 38, 38))
        painter = QtGui.QPainter(canvas)
        for window in windows:
            painter.drawPixmap(window.mapToGlobal(corner) - frame.topLeft(), window.grab())
        painter.end()
        canvas.save(path)
        return path

    def close(self, answer=None) -> None:
        """Close the panel and what it opened, delete what its builder made and take
        the guards down."""
        if self.opened is not self:
            return

        def act():
            for window in reversed(self._windows()):
                if shiboken.isValid(window):
                    window.close()

        try:
            self._step(act, answer)
        finally:
            self._put_away()

    def __enter__(self) -> "PanelStage":
        return self

    def __exit__(self, failed, *_error) -> None:
        try:
            self.close()
        except StageError:
            if failed is None:  # the step's own failure is the one to read
                raise
