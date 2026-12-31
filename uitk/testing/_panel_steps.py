# !/usr/bin/python
# coding=utf-8
"""How a :class:`uitk.testing.PanelStage` takes a step: aims, answers what a step
opened, and puts the panel away."""

import sys
from contextlib import ExitStack

from qtpy import QtCore, QtGui, QtTest, QtWidgets, shiboken

from uitk.testing.panel_reader import PanelReader, StageError
from uitk.testing.qt_wait import QtWait

Qt = QtCore.Qt


class _PanelStageInternal:
    """The steps' mechanics: aiming, and what a step's own dialogs are answered with."""

    BUTTONS = {"left": Qt.LeftButton, "right": Qt.RightButton, "middle": Qt.MiddleButton}
    #: Seconds a list, or the dialog an ``answer=`` is for, has to open in.
    OPENS_WITHIN = 2.0

    #: The stage open now, whichever class opened it; None without one.
    opened = None
    _pictures = None

    def __init__(self):
        self.panel = None
        self._guards = ExitStack()
        self._before = []  # windows that were there already: not this panel's
        self._given = False  # the panel was there already: its owner's to delete
        self._answers = None  # of the step being taken; None between steps
        self._fault = None  # the first thing that went wrong in it

    # ---- what is open ---------------------------------------------------------
    def _windows(self) -> list:
        own = [] if self.panel is None else [self.panel]
        return PanelReader.stacked(own, skip=self._before, strays=True)

    def _name(self) -> str:
        """What a person would call the panel."""
        if self.panel is None or not shiboken.isValid(self.panel):
            return "a panel"
        return self.panel.windowTitle() or PanelReader.describe(self.panel)

    def _reachable(self) -> list:
        """The windows a person could act in: over an open dialog, that one's only."""
        windows, modal = self._windows(), QtWidgets.QApplication.activeModalWidget()
        if modal is None:
            if not (windows or (self.panel and shiboken.isValid(self.panel))):
                raise StageError("the panel is gone: it closed and deleted itself")
            return windows or [self.panel]
        return windows[windows.index(modal) :] if modal in windows else [modal]

    @staticmethod
    def _asking():
        """The dialog or menu that has the person's attention, else None."""
        popup = QtWidgets.QApplication.activePopupWidget()
        if isinstance(popup, QtWidgets.QMenu):
            return popup
        return QtWidgets.QApplication.activeModalWidget() or popup

    # ---- a step ---------------------------------------------------------------
    def _step(self, act, answer=None):
        """What *act* returns, once Qt is quiet. A dialog or menu that blocks inside
        it is answered by the next of *answer*, or closed and named in the error."""
        if _PanelStageInternal.opened is not self:
            raise StageError("this stage is closed: no guard stands over a step of its")
        given = [] if answer is None else answer
        given = list(given) if isinstance(given, (list, tuple)) else [given]
        inner = self._answers is not None  # a step taken to answer another's dialog
        self._answers = given + (self._answers if inner else [])
        level, value = QtCore.QThread.currentThread().loopLevel(), None
        timer = QtCore.QTimer()
        timer.timeout.connect(lambda: self._look(level))
        with ExitStack() as after:
            if not inner:
                self._fault = None
                after.callback(setattr, self, "_answers", None)
                after.callback(setattr, sys, "excepthook", sys.excepthook)
                sys.excepthook = self._heard(sys.excepthook)
            after.callback(timer.stop)
            timer.start(50)
            try:
                value = act()
            except StageError as error:  # a fault before it is why
                if inner:
                    raise
                self._blame(str(error), error)
            self._quiet()
            while not inner and self._answers and not self._fault:
                self._answer_open()
        if self._fault and not inner:
            raise self._fault
        return value

    def _heard(self, hook):
        """*hook*, and what a slot raised is the step's fault: Qt only prints it."""

        def heard(kind, error, trace):
            hook(kind, error, trace)
            self._blame(f"it raised {kind.__name__}: {error}", error)

        return heard

    def _blame(self, words: str, cause=None) -> None:
        """Keep the step's first fault, to raise once Qt has returned."""
        if self._fault is None:
            self._fault = StageError(words)
            self._fault.__cause__ = cause

    def _look(self, level: int) -> None:
        """Answer what blocks: a loop of its own runs over the step's."""
        if QtCore.QThread.currentThread().loopLevel() > level:
            box = self._asking()
            if box is not None and box.isVisible():
                self._answer(box)

    def _answer_open(self) -> None:
        """An answer is left over: it is for a dialog that blocks nothing."""
        if QtWait.reached(self._asking, timeout_ms=self.OPENS_WITHIN * 1000):
            self._answer(self._asking())
        else:
            self._blame(f"nothing opened to be answered {self._answers[0]!r}")

    def _answer(self, box) -> None:
        if self._answers and not self._fault:
            answer = self._answers.pop(0)
            try:
                answer(self) if callable(answer) else self.click(answer)
                return
            except Exception as error:  # noqa: BLE001 - lost in Qt's loop: kept for the caller
                kind = "" if isinstance(error, StageError) else f"{type(error).__name__}: "
                self._blame(f"{kind}{error}", error)
        else:
            self._blame(self._question(box))
        if shiboken.isValid(box):
            box.reject() if hasattr(box, "reject") else box.close()
        if shiboken.isValid(box) and box.isVisible():
            box.hide()  # one that will not close still lets its loop go

    @staticmethod
    def _question(box) -> str:
        read = PanelReader.text
        if isinstance(box, QtWidgets.QMenu):
            choices, said = [read(a) for a in box.actions() if a.text()], ""
        else:
            shown = [w for w in box.findChildren(QtWidgets.QWidget) if w.isVisible()]
            choices = [read(w) for w in shown if isinstance(w, QtWidgets.QAbstractButton)]
            said = [read(w) for w in shown if isinstance(w, QtWidgets.QLabel)]
            said = f" saying {' / '.join(filter(None, said))[:200] or box.windowTitle()!r}"
        choices = ", ".join(repr(each) for each in choices if each) or "none"
        return (
            f"it opened {PanelReader.describe(box)}{said} and waits; "
            f"its choices: {choices}. Pass answer=..."
        )

    @staticmethod
    def _quiet() -> None:
        QtWait.pump(3)
        QtTest.QTest.qWait(20)  # what is put off by a zero timer, and one after it

    def _put_away(self) -> None:
        """Delete what the panel's builder made, with its timers, then take the guards
        down. A panel that was there already is left, with all it opened."""
        with self._guards:
            _PanelStageInternal.opened = None
            if not self._given:
                before = PanelReader.identities(self._before)
                for window in QtWidgets.QApplication.topLevelWidgets():
                    if PanelReader.identity(window) not in before:
                        window.deleteLater()
                QtCore.QCoreApplication.sendPostedEvents(
                    None, QtCore.QEvent.DeferredDelete
                )
            QtWait.pump(3)  # what is due now is due under the guards

    # ---- aiming ---------------------------------------------------------------
    @staticmethod
    def _point_of(at) -> QtCore.QPoint:
        return at if isinstance(at, QtCore.QPoint) else QtCore.QPoint(*at)

    def _aim(self, name, at=None):
        """``(widget, point on it or None)`` that *name* means, a row of an open menu first."""
        menu = QtWidgets.QApplication.activePopupWidget()
        if at is not None or not isinstance(menu, QtWidgets.QMenu):
            return self.find(name), at
        try:
            return PanelReader.row(menu, name)
        except StageError:
            try:
                return self.find(name), at
            except StageError:
                pass
            raise

    @staticmethod
    def _check_reach(widget) -> None:
        """Raise unless a person could act on *widget* now, naming what stops them."""
        say = PanelReader.describe
        if not widget.isVisible():
            hidden = widget
            while not hidden.isWindow() and not hidden.parentWidget().isVisible():
                hidden = hidden.parentWidget()
            raise StageError(f"{say(widget)} is not showing: {say(hidden)} is hidden")
        if not widget.isEnabled():
            raise StageError(f"{say(widget)} is disabled")

    def _spot(self, widget, at=None):
        """``(window handle, point in it)`` of *at* on *widget*, scrolled into view."""
        self._check_reach(widget)
        area = widget.parentWidget()
        while area is not None:
            if isinstance(area, QtWidgets.QScrollArea) and area.isAncestorOf(widget):
                area.ensureWidgetVisible(widget)
            area = area.parentWidget()
        window = widget.window()
        local = self._point_of(PanelReader.middle(widget) if at is None else at)
        spot = widget.mapTo(window, local)
        under = window.childAt(spot) or window
        through = widget.testAttribute(Qt.WA_TransparentForMouseEvents)
        if not (widget.isAncestorOf(under) or through):  # itself, or a part of it
            raise StageError(
                f"{PanelReader.describe(widget)} is covered at {local.x()}, {local.y()} "
                f"by {PanelReader.describe(under)}"
            )
        return window.windowHandle(), spot

    def _press(self, widget, at=None, button="left", times=1) -> None:
        window, spot = self._spot(widget, at)
        self._point(window, spot)
        mouse = (window, self.BUTTONS[button], Qt.NoModifier, spot)
        if times == 2:
            QtTest.QTest.mouseDClick(*mouse)
        else:
            for _ in range(times):
                QtTest.QTest.mouseClick(*mouse)

    @staticmethod
    def _point(window, spot) -> None:
        """The pointer goes along, for what asks where it is (a menu opens there).
        Offscreen it is Qt's own; elsewhere there is one, and it is a person's."""
        if QtWidgets.QApplication.instance().platformName() == "offscreen":
            QtGui.QCursor.setPos(window.mapToGlobal(spot))
