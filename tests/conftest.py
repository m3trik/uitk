# !/usr/bin/python
# coding=utf-8
"""Base test configuration and utilities for UITK test suite.

This module provides common test infrastructure, fixtures, and utilities
used across all UITK test modules.
"""

import os
import sys
import logging
from pathlib import Path
from typing import Optional
from unittest import TestCase

# Add package root and test directory to path for imports
PACKAGE_ROOT = Path(__file__).parent.parent.absolute()
TEST_DIR = Path(__file__).parent.absolute()
if str(PACKAGE_ROOT) not in sys.path:
    sys.path.insert(0, str(PACKAGE_ROOT))
if str(TEST_DIR) not in sys.path:
    sys.path.insert(0, str(TEST_DIR))

# Headless unless a GUI is the point (CODE_STANDARD section 9): a bare
# ``pytest`` / ``python -m unittest`` run gets the platform the suite is written
# against, as run_tests.py does, before any QApplication reads it. An explicit
# value is honored; the opt-in interactive tests keep the native platform.
if not os.environ.get("INTERACTIVE_TESTS"):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


# Keep the whole test process off the real QSettings + preset stores. The redirect itself lives in
# the shipped package (``uitk.testing``) because those stores are process-wide and shared by every
# repo in the ecosystem, so tentacle/mayatk/blendertk suites need the identical one — see that
# module for why the Windows NativeFormat overloads have to be rewritten.
#
# Import-time, not a pytest fixture: it must run before the first ``QSettings`` is constructed, and
# it has to protect direct ``unittest`` / ``mayapy`` runs too (every test module imports this
# conftest before defining its cases).
# ``QtWait``, the bounded waits every Qt test here uses, is theirs to import from this module.
from uitk.testing import QtWait, TestSandbox  # noqa: E402,F401

QSETTINGS_SANDBOX_DIR, PRESETS_SANDBOX_DIR = TestSandbox.activate()
TestSandbox.sweep_scratch(os.path.dirname(os.path.abspath(__file__)))  # its scratch folder ages out


def setup_qt_application():
    """Ensure a QApplication instance exists for Qt-based tests.

    Returns:
        QApplication: The existing or newly created QApplication instance.
    """
    from qtpy import QtWidgets

    app = QtWidgets.QApplication.instance()
    if app is None:
        app = QtWidgets.QApplication(sys.argv)
    return app


class BaseTestCase(TestCase):
    """Base test case with common setup and utilities for UITK tests."""

    # Class-level logger
    logger: Optional[logging.Logger] = None

    @classmethod
    def setUpClass(cls):
        """Set up class-level resources."""
        cls.logger = logging.getLogger(cls.__name__)
        cls.logger.setLevel(logging.DEBUG)

    @classmethod
    def tearDownClass(cls):
        """Clean up class-level resources."""
        pass

    def setUp(self):
        """Set up test fixtures."""
        self.test_name = self._testMethodName
        if self.logger:
            self.logger.debug(f"Starting test: {self.test_name}")

    def tearDown(self):
        """Tear down test fixtures."""
        if self.logger:
            self.logger.debug(f"Completed test: {self.test_name}")


class QtBaseTestCase(BaseTestCase):
    """Base test case for Qt widget tests.

    Provides automatic QApplication setup and widget cleanup.
    """

    app = None
    _widgets_to_cleanup = None

    @classmethod
    def setUpClass(cls):
        """Set up Qt application for the test class."""
        super().setUpClass()
        cls.app = setup_qt_application()

    def setUp(self):
        """Set up test fixtures with widget tracking."""
        super().setUp()
        self._widgets_to_cleanup = []
        self._qt_torn_down = False
        # Registered as a CLEANUP as well as running from tearDown, so the
        # flush cannot be skipped. unittest calls cleanups even where it
        # does NOT call tearDown -- a subclass setUp that raises after this
        # line -- and even when tearDown itself dies partway, which would
        # otherwise strand the DeferredDelete drain at the end of it.
        #
        # This is a GUARD, not a repair of a live defect: measured on this
        # suite, 89 subclasses override tearDown and all 89 chain via
        # ``super()``, and none override setUp without chaining. So nothing
        # bypasses the flush today; this keeps that true without anyone
        # having to remember, and test_conftest_teardown_backstop.py fails
        # if the registration is removed.
        #
        # Latched, so the flush still runs exactly ONCE per test: from
        # tearDown where the chain is intact (unchanged ordering for every
        # class that exists today), from here where it is not. Draining
        # twice would be correct but not free -- each pass is a bounded
        # ``processEvents`` slice, so a busy queue would pay 50ms x3 for the
        # redundant round on every one of ~4k tests.
        self.addCleanup(self._qt_teardown)

    # Drain the Qt event queue between tests so DeferredDelete events fire
    # inside tearDown instead of piling up across tests. Without this drain,
    # under PySide6 + offscreen QPA on Linux the backlog eventually SIGSEGVs
    # inside C++ event filters when a later test calls processEvents() and
    # Qt tries to deliver events to mid-destruction widgets. Set False on
    # subclasses that intentionally rely on cross-method Qt state (e.g.
    # input-sequence integration tests).
    _drain_qt_events_in_teardown: bool = True

    @staticmethod
    def _drain_qt_events(passes: int = 3) -> None:
        """Flush the Qt event queue (DeferredDelete, posted, timer events) so
        they fire here rather than leaking into another test. Used by tearDown
        (default), and by input-sequence tests that drain in setUp instead (to
        isolate from a prior test's leftovers without advancing their own
        not-yet-built state)."""
        QtWait.pump(passes=passes)

    def tearDown(self):
        """Clean up widgets created during the test."""
        super().tearDown()
        self._qt_teardown()

    def _qt_teardown(self):
        """Release grabs, destroy tracked widgets, drain the event queue.

        Runs from BOTH :meth:`tearDown` and the cleanup registered in
        :meth:`setUp`, and latches so the work happens once: whichever
        fires first does it. A subclass that chains to ``super().tearDown()``
        therefore behaves exactly as before this backstop existed.
        """
        if getattr(self, "_qt_torn_down", False):
            return
        self._qt_torn_down = True
        from qtpy import QtWidgets

        # Release any lingering mouse grab so it can't leak into the next test.
        # A test (or production code under test) that grabs the mouse and is
        # torn down without releasing leaves a dangling grabber — frequently on
        # a widget that's about to be deleted below — which non-deterministically
        # corrupts grab/hover/handoff assertions in whichever test happens to run
        # next. Releasing here, for every Qt test, fixes that class of
        # order-dependent flake at its root (rather than per-class tearDowns).
        grabber = QtWidgets.QWidget.mouseGrabber()
        if grabber is not None:
            try:
                grabber.releaseMouse()
            except RuntimeError:  # grabber already mid-destruction
                pass
        if self._widgets_to_cleanup:
            for widget in self._widgets_to_cleanup:
                try:
                    widget.deleteLater()
                except RuntimeError:
                    # Widget may already be deleted
                    pass
            self._widgets_to_cleanup.clear()
        if self._drain_qt_events_in_teardown:
            self._drain_qt_events()
        # Actually destroy deleteLater()'d widgets NOW. processEvents() never
        # handles DeferredDelete (Qt processes those only in a real event loop
        # or via an explicit sendPostedEvents call), so without this every
        # widget "deleted" above survives until process exit — where Qt's
        # static teardown destroys ~the whole suite's widgets at once and a
        # single event dispatched into a half-dead Python override segfaults
        # the runner (observed: Sequencer.event AV at exit, 0xC0000005).
        from qtpy import QtCore

        QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.DeferredDelete)

    def track_widget(self, widget):
        """Register a widget for automatic cleanup.

        Args:
            widget: A Qt widget to be cleaned up after the test.

        Returns:
            The widget (for chaining).
        """
        if self._widgets_to_cleanup is not None:
            self._widgets_to_cleanup.append(widget)
        return widget

    @staticmethod
    def qtest():
        """Return the QTest module for synthetic input simulation.

        Usage::

            QTest = self.qtest()
            QTest.mouseClick(button, Qt.LeftButton)
            QTest.keyClicks(line_edit, "hello")
        """
        from qtpy.QtTest import QTest

        return QTest


# ---------------------------------------------------------------------------
# First-paint stability harness
#
# uitk's anti-flash doctrine: all visual state must be FINAL by the time a
# window's show() returns — anything corrected on a later event-loop tick
# painted the un-final state first (the init "flash"). These helpers snapshot
# a widget tree at show-return and assert nothing visible mutates while the
# deferred-timer backlog drains.
#
# The deterministic flash reproducer (style-independent, offscreen-safe) is a
# PROPERTY-SELECTOR stylesheet: dynamic-property rules ([class="tight"]) do
# NOT re-evaluate when the property is set after the QSS is installed — the
# widget keeps the un-matched metrics until an unpolish/polish cycle (which
# show performs implicitly, hence the visible correction). Type-selector
# rules re-resolve immediately on modern Qt and CANNOT reproduce the bug.
# ---------------------------------------------------------------------------

# Two-rule reproducer: the type rule is the "floor" every button gets; the
# property rule is the collapsed final state that only applies post-repolish.
FIRST_PAINT_QSS = (
    "QPushButton { min-width: 80px; }\n"
    'QPushButton[class="tight"] { min-width: 8px; padding: 0px; font-size: 6pt; }'
)


def _widget_path(w, root):
    """Stable-ish identity for a widget within *root*'s tree."""
    parts = []
    cur = w
    while cur is not None and cur is not root:
        parent = cur.parentWidget()
        name = cur.objectName()
        if not name:
            # Disambiguate unnamed siblings by class + index within parent.
            sibs = (
                [c for c in parent.children() if type(c) is type(cur)]
                if parent is not None
                else [cur]
            )
            try:
                name = f"{type(cur).__name__}#{sibs.index(cur)}"
            except ValueError:
                name = type(cur).__name__
        parts.append(name)
        cur = parent
    parts.append(root.objectName() or type(root).__name__)
    return "/".join(reversed(parts))


def visual_state_snapshot(root, ignore=()):
    """Snapshot (visibility, geometry, icon) for every widget under *root*.

    ``ignore`` is an iterable of substrings — any widget whose path contains
    one is skipped (throwaway internals).
    """
    from qtpy import QtWidgets

    state = {}
    for w in [root] + root.findChildren(QtWidgets.QWidget):
        try:
            path = _widget_path(w, root)
            if any(s in path for s in ignore):
                continue
            geo = w.geometry()
            icon_key = None
            if isinstance(w, QtWidgets.QAbstractButton) and not w.icon().isNull():
                icon_key = w.icon().cacheKey()
            state[path] = (
                w.isVisible(),
                (geo.x(), geo.y(), geo.width(), geo.height()),
                icon_key,
            )
        except RuntimeError:
            pass  # C++ side died mid-walk
    return state


def rendered_text_width(text, font):
    """Natural px width *text* occupies when laid out in *font*.

    Unlike ``QFontMetrics.horizontalAdvance`` this resolves **tab stops** the
    way the renderer will, so it is the only honest way to ask whether a string
    containing a tab fits a field (see ``PrefixColumnMixin``).
    """
    from qtpy import QtGui

    layout = QtGui.QTextLayout(text, font)
    layout.beginLayout()
    line = layout.createLine()
    line.setLineWidth(1e6)
    layout.endLayout()
    return line.naturalTextWidth()


def diff_visual_state(before, after):
    """Human-readable per-widget deltas between two snapshots."""
    lines = []
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            lines.append(f"  {key}: {before.get(key)} -> {after.get(key)}")
    return lines


def assert_stable_after_show(testcase, window, pumps=20, settle_ms=12, ignore=()):
    """Show *window*; assert no visible state mutates once show() returns.

    The snapshot taken synchronously at show-return is the state the first
    paint renders (uitk's contract); draining ``pumps`` event-loop passes
    then flushes every ``singleShot(0, ...)`` correction — any diff is a
    user-visible init flash.
    """
    from qtpy import QtCore

    window.show()
    # Qt processes posted LayoutRequests BEFORE the first paint — flush them
    # so snapshot A is what the first paint actually renders. Without this,
    # a hand-built window's layout-assigned geometry (which lands pre-paint)
    # would read as a post-show "mutation" on styles with large native hints.
    QtCore.QCoreApplication.sendPostedEvents(None, QtCore.QEvent.LayoutRequest)
    before = visual_state_snapshot(window, ignore=ignore)
    QtWait.pump(passes=pumps, slice_ms=settle_ms)
    after = visual_state_snapshot(window, ignore=ignore)
    delta = diff_visual_state(before, after)
    if delta:
        testcase.fail(
            "visible state mutated after show() returned (init flash):\n"
            + "\n".join(delta)
        )


# Test data paths (TEST_DIR already defined at top)
UITK_DIR = PACKAGE_ROOT / "uitk"
EXAMPLES_DIR = UITK_DIR / "examples"
WIDGETS_DIR = UITK_DIR / "widgets"


def get_test_resource_path(relative_path: str) -> Path:
    """Get the absolute path to a test resource.

    Args:
        relative_path: Path relative to the test directory.

    Returns:
        Absolute path to the resource.
    """
    return TEST_DIR / relative_path


def get_uitk_path(relative_path: str) -> Path:
    """Get the absolute path to a UITK module or resource.

    Args:
        relative_path: Path relative to the uitk package directory.

    Returns:
        Absolute path to the resource.
    """
    return UITK_DIR / relative_path


def write_ui_file(
    path, name: str, tags_csv: Optional[str] = None, description: Optional[str] = None
) -> None:
    """Write a minimal ``QMainWindow`` ``.ui`` file, for a registry fixture.

    Parameters:
        path: Destination file; its stem is the name the UI registers under.
        name: The ``QMainWindow``'s objectName.
        tags_csv: Optional ``uitk_tags`` dynamic property (comma-separated).
        description: Optional ``accessibleDescription`` of the root widget
            (the launcher's Description column).
    """
    tag_block = ""
    if tags_csv is not None:
        tag_block = (
            f'<property name="uitk_tags" stdset="0">'
            f"<string>{tags_csv}</string></property>"
        )
    if description is not None:
        from xml.sax.saxutils import escape

        tag_block += (
            f'<property name="accessibleDescription">'
            f"<string>{escape(description)}</string></property>"
        )
    content = f"""<?xml version="1.0" encoding="UTF-8"?>
<ui version="4.0">
 <class>QtUi</class>
 <widget class="QMainWindow" name="{name}">
  {tag_block}
 </widget>
</ui>
"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def run_launch_snippet(code, probe, extra_paths=(), host_app=False, timeout=180):
    """Run a ``launch_code`` snippet in a fresh interpreter; return *probe*'s value.

    The fresh process is the point -- the snippet must re-establish every
    dependency itself. It runs sandboxed (``TestSandbox``) under the offscreen
    platform, with ``QApplication.exec_`` swapped for a recorder so the "plain
    Python owns the loop" branch returns instead of blocking. ``host_app=True``
    creates the QApplication first, standing in for a DCC already running Qt.

    Parameters:
        code: The snippet.
        probe: Expression over ``ns`` (the snippet's globals) and
            ``exec_calls`` (the recorded loop runs); must be JSON-able.
        extra_paths: Prepended to the child's ``sys.path`` (a temp package).
        host_app: Pre-create the QApplication.
        timeout: Seconds before the child is killed.

    Returns:
        The decoded probe value.

    Raises:
        AssertionError: The child failed or printed no result (its output is
            in the message).
    """
    import json
    import subprocess

    marker = "@@LAUNCH_SNIPPET_RESULT@@"
    harness = "\n".join(
        [
            "import json",
            "from uitk.testing import TestSandbox",
            "TestSandbox.activate()",
            "from qtpy import QtWidgets",
            "exec_calls = []",
            "QtWidgets.QApplication.exec_ = lambda self: exec_calls.append(1) or 0",
            f"host = QtWidgets.QApplication([]) if {bool(host_app)!r} else None",
            "ns = {}",
            f"exec({code!r}, ns)",
            "scope = {'ns': ns, 'exec_calls': exec_calls}",
            f"print({marker!r} + json.dumps(eval({probe!r}, scope)))",
        ]
    )
    # The parent's own path, so the child imports the same (editable) packages.
    path = [str(p) for p in extra_paths] + [p for p in sys.path if p]
    env = dict(os.environ, PYTHONPATH=os.pathsep.join(path))
    env["QT_QPA_PLATFORM"] = "offscreen"
    out = subprocess.run(
        [sys.executable, "-c", harness],
        capture_output=True,
        text=True,
        env=env,
        timeout=timeout,
    )
    for line in out.stdout.splitlines():
        if line.startswith(marker):
            return json.loads(line[len(marker) :])
    raise AssertionError(
        f"launch snippet failed (rc={out.returncode}):\n{code}\n"
        f"--- stdout ---\n{out.stdout[-3000:]}\n--- stderr ---\n{out.stderr[-3000:]}"
    )
