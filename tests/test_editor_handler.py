# !/usr/bin/python
# coding=utf-8
"""Tests for ``EditorHandler`` — the bundled editors as launcher rows.

Covers:
- Every ``sb.editors`` window is a row (kind ``editor``); the UI Browser
  lists itself
- ``handlers={"editor": None}`` opts a Switchboard out
- launch / close / is_visible / focus, and row refresh when an editor hides
  by any path
- ``launch_code``: the browser's snippet carries the registry, and opens the
  browser -- listing the registry -- in a fresh interpreter
"""

import os
import unittest

from conftest import QtBaseTestCase, setup_qt_application

app = setup_qt_application()

import pythontk as ptk
from qtpy import QtWidgets
from uitk.handlers.editor_handler import EditorHandler
from uitk.switchboard import Switchboard


def _write_ui(path, name):
    with open(path, "w", encoding="utf-8") as f:
        f.write(
            '<?xml version="1.0" encoding="UTF-8"?>\n<ui version="4.0">\n'
            f" <class>{name.capitalize()}</class>\n"
            f' <widget class="QMainWindow" name="{name}"/>\n</ui>\n'
        )


class _Base(QtBaseTestCase):
    def setUp(self):
        super().setUp()
        self.tmp = ptk.TempArtifacts("uitk_test_editor_handler", policy="scoped")
        self.dir = self.tmp.dir_path()
        _write_ui(os.path.join(self.dir, "alpha.ui"), "alpha")
        self.sb = Switchboard(ui_source=self.dir, log_level="WARNING")
        self.handler = self.sb.handlers.editor

    def tearDown(self):
        for name in self.sb.editors.names():
            editor = self.sb.editors.peek(name)
            if editor is not None:
                editor.hide()
                editor.deleteLater()
        self.sb.deleteLater()
        QtWidgets.QApplication.processEvents()
        self.tmp.cleanup()
        super().tearDown()


class EditorRows(_Base):
    def test_every_bundled_editor_is_a_row(self):
        self.assertIsInstance(self.handler, EditorHandler)
        rows = [e for e in self.sb.iter_handler_entries() if e.kind == "editor"]
        self.assertEqual(sorted(e.name for e in rows), sorted(self.sb.editors.names()))
        for entry in rows:
            self.assertIs(entry.handler, self.handler)
            self.assertFalse(entry.editable_tags)

    def test_every_bundled_editor_says_what_it_does(self):
        """The launcher's Description column: one short sentence each."""
        rows = [e for e in self.sb.iter_handler_entries() if e.kind == "editor"]
        self.assertTrue(rows)
        for entry in rows:
            with self.subTest(editor=entry.name):
                self.assertTrue(entry.description.endswith("."))
                self.assertLessEqual(len(entry.description), 80)

    def test_the_ui_browser_lists_itself(self):
        browser = self.sb.editors.get("ui_browser")
        self.assertIn("ui_browser", browser._model._names)
        self.assertIn("alpha", browser._model._names)

    def test_a_registered_ui_keeps_a_name_an_editor_also_has(self):
        """A host UI named like a bundled editor (``presets.ui``) keeps its row;
        the editor's row steps aside, and the others stay.

        Regression: the editor rows were listed unconditionally, and the
        browser keeps ONE row per name -- the last, which is the editor's (its
        handler registers after the UI handler) -- so the host's own
        ``preset_editor`` UI vanished from the launcher.
        """
        path = os.path.join(self.dir, "preset_editor.ui")
        _write_ui(path, "preset_editor")
        self.sb.register(ui_location=path)
        rows = [e for e in self.sb.iter_handler_entries() if e.name == "preset_editor"]
        self.assertEqual([e.kind for e in rows], ["ui_file"])
        editor_rows = {
            e.name for e in self.sb.iter_handler_entries() if e.kind == "editor"
        }
        self.assertEqual(editor_rows, set(self.sb.editors.names()) - {"preset_editor"})

    def test_a_switchboard_can_opt_out(self):
        sb = Switchboard(ui_source=self.dir, handlers={"editor": None})
        try:
            self.assertIsNone(getattr(sb.handlers, "editor", None))
            kinds = {e.kind for e in sb.iter_handler_entries()}
            self.assertEqual(kinds, {"ui_file"})
        finally:
            sb.deleteLater()


class EditorLifecycle(_Base):
    def test_launch_close_and_visibility(self):
        self.assertFalse(self.handler.is_visible("style_editor"))
        editor = self.handler.launch("style_editor")
        self.assertIs(editor, self.sb.editors.peek("style_editor"))
        self.assertTrue(self.handler.is_visible("style_editor"))
        self.handler.close("style_editor")
        self.assertFalse(self.handler.is_visible("style_editor"))

    def test_row_refreshes_when_an_editor_hides_by_any_path(self):
        """Wired at build, so a window opened outside the handler (a slot's
        ``sb.editors.show``) still refreshes its row."""
        editor = self.sb.editors.show("style_editor")
        seen = []
        self.sb.on_handler_entry_changed.connect(
            lambda handler, name: seen.append((handler, name))
        )
        editor.hide()
        QtWidgets.QApplication.processEvents()
        self.assertIn(("editor", "style_editor"), seen)

    def test_a_hide_is_relayed_after_it_returns_never_inside_it(self):
        """Qt sends a window its Hide from inside ``~QWidget`` too. Relayed
        synchronously, the browser's own model then emitted ``dataChanged``
        into its own view mid-destruction: a standalone launch died with an
        access violation at exit in about one run in eight. The relay waits
        for the next event-loop turn, and still arrives when the window is
        deleted right after hiding."""
        from qtpy import shiboken

        editor = self.sb.editors.show("style_editor")
        QtWidgets.QApplication.processEvents()
        seen = []
        self.sb.on_handler_entry_changed.connect(
            lambda handler, name: seen.append((handler, name))
        )
        editor.hide()
        self.assertEqual(seen, [], "the Hide was relayed inside hide() itself")
        QtWidgets.QApplication.processEvents()
        self.assertIn(("editor", "style_editor"), seen)

        seen.clear()
        editor.show()
        QtWidgets.QApplication.processEvents()
        seen.clear()
        shiboken.delete(editor)  # ~QWidget sends the Hide
        self.assertEqual(seen, [], "the destructor's Hide was relayed synchronously")
        QtWidgets.QApplication.processEvents()
        self.assertIn(("editor", "style_editor"), seen)

    def test_focus_and_close_never_build_an_editor(self):
        self.handler.focus("preset_editor")
        self.handler.close("preset_editor")
        self.assertIsNone(self.sb.editors.peek("preset_editor"))
        self.assertFalse(self.handler.is_visible("preset_editor"))


class EditorLaunchCode(_Base):
    def test_the_browsers_snippet_carries_the_registry(self):
        code = self.handler.launch_code("ui_browser")
        compile(code, "<launch_code>", "exec")
        self.assertIn("sb.register(", code)
        ui_dir = os.path.abspath(self.dir)
        if os.sep == "\\":
            ui_dir = ui_dir.replace("\\", "/")
        self.assertIn(f"ui_location={ui_dir!r},", code)
        self.assertIn("handler.sb.editors.show('ui_browser')", code)

    def test_an_editor_with_its_own_store_needs_no_sources(self):
        code = self.handler.launch_code("style_editor")
        self.assertNotIn(".register(", code)
        self.assertIn("handler.sb.editors.show('style_editor')", code)

    def test_unknown_editor_has_no_code(self):
        self.assertIsNone(self.handler.launch_code("nope"))

    def test_fresh_interpreter_opens_the_browser_over_the_registry(self):
        """The shelf-button case: a new session gets a browser that lists the
        same UIs -- and itself."""
        from conftest import run_launch_snippet

        probe = (
            "[ns['handler'].sb.editors.peek('ui_browser').isVisible(), "
            "sorted(ns['handler'].sb.editors.peek('ui_browser')._model._names), "
            "len(exec_calls)]"
        )
        visible, names, loops = run_launch_snippet(
            self.handler.launch_code("ui_browser"), probe
        )
        self.assertTrue(visible)
        self.assertIn("alpha", names)
        self.assertIn("ui_browser", names)
        self.assertEqual(loops, 1)


class DismissWithoutHeader(unittest.TestCase):
    """``BaseHandler._dismiss`` (every handler's ``close``) on a window with
    no header: unpinned first, since a pinned ``MainWindow`` vetoes a bare
    ``hide()`` -- the browser's Close did nothing to a dragged window."""

    class _PinnedWindow:
        """Vetoes ``hide`` while pinned, as a ``MainWindow`` does."""

        def __init__(self):
            self.pinned, self.visible = True, True

        def isVisible(self):
            return self.visible

        def set_pinned(self, on):
            self.pinned = on

        def hide(self):
            if not self.pinned:
                self.visible = False

    def test_a_pinned_window_without_a_header_is_unpinned_and_hidden(self):
        from uitk.handlers.base_handler import BaseHandler

        window = self._PinnedWindow()
        BaseHandler._dismiss(window)
        self.assertFalse(window.pinned)
        self.assertFalse(window.visible)


if __name__ == "__main__":
    unittest.main()
